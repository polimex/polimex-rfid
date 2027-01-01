"""How a module (``hr.rfid.webstack``) and Odoo talk about its screen.

The module says that it has a screen, Odoo sends messages to it (``say``), and the
module tells what became of each (``said``). The contract is SCREEN_FROM_ODOO of the
firmware, sections 2 to 7a; questions with buttons are not in it yet.

For a module on top of this one:

- ``_screens_are_welcome``: whether the modules are told that Odoo talks to screens;
- ``_screen_say_after_event``: what to say after a passage;
- ``hr.rfid.screen._text_that_fits`` and ``hr.rfid.screen._say``;
- ``hr.rfid.screen.message._on_ended``: a message has ended.
"""

import logging
from collections import namedtuple
from functools import partial

from odoo import api, fields, models

from ..controllers import polimex
from ..controllers.polimex import RUN_AGAIN_ERRORS
from .hr_rfid_screen import MESSAGE_FRESH_S, SAID_BY_THE_MODULE
from .hr_rfid_webstack_io import _is_whole

_logger = logging.getLogger(__name__)

# What the module announces its screens with, and the sign that Odoo talks to them.
SCREENS = "screens"
# The kind of message in which the module tells what became of a message.
SAID = "said"
# What is kept of an announcement has to fit in the database.
SCREEN_NUMBER_MAX = 255
SCREEN_TEXT_MAX = 2**31 - 1
ALPHABET_NAME_MAX = 32
# A code entered under duress, taken or not (hr.rfid.event.system).
DURESS_EVENTS = (1, 2)
ENDS = {state for state, _label in SAID_BY_THE_MODULE}

WrittenEvent = namedtuple("WrittenEvent", ("event", "reader", "happened_at", "duress"))


class WrittenEvents:
    """The events written while one message with several of them is handled.

    Travels in the context. An object and not a list: Odoo gives the same
    environment for equal contexts, and two empty lists are equal.
    """

    def __init__(self):
        self.events = []


class HrRfidWebstackScreen(models.Model):
    # What a module can do is described by subject, a file for each.
    # pylint: disable-next=consider-merging-classes-inherited
    _inherit = "hr.rfid.webstack"

    has_screens = fields.Boolean(
        readonly=True,
        copy=False,
        help="The module says that it has at least one screen. Kept on the module, so that a "
        "passage at a module without a screen asks nothing about screens.",
    )

    # ------------------------------------------------------------------
    # For the module that decides what to say
    # ------------------------------------------------------------------
    @api.model
    def _screens_are_welcome(self):
        """Whether the modules are told that Odoo talks to their screens. Nothing
        here has anything to say, so they are not."""
        return False

    def _screen_say_after_event(self, screen, event):
        """What the screen has to show after this event; nothing by default.

        Called once for each screen that stands next to the reader, right after
        the event is written. What fails here is undone and logged; the event
        stays recorded and the module gets its usual answer.

        :param screen: one ``hr.rfid.screen``
        :param event: one ``hr.rfid.event.user``, or one ``hr.rfid.event.system``
            about a card nobody here knows
        :return: None, or a dict with the arguments of ``hr.rfid.screen._say``:
            ``text``, ``kind``, ``show_s``, ``lang`` and maybe ``until``, ``values``
        """
        return None

    # ------------------------------------------------------------------
    # The module says that it has a screen
    # ------------------------------------------------------------------
    @api.model
    def _screens_said(self, message):
        """What a heartbeat or a hello says of the screens, as it came."""
        cap = message.get("cap")
        return message.get(SCREENS) or (isinstance(cap, dict) and cap.get(SCREENS))

    @api.model
    def _screens_in(self, message):
        """The screens a heartbeat or a hello speaks of, by number. What cannot be
        read is passed over: a heartbeat is still one."""
        said = self._screens_said(message)
        return {
            screen["n"]: screen
            for screen in (said if isinstance(said, list) else ())
            if isinstance(screen, dict)
            and _is_whole(screen.get("n"), 1, SCREEN_NUMBER_MAX)
            and _is_whole(screen.get("text"), 1, SCREEN_TEXT_MAX)
        }

    @api.model
    def _screen_alphabets(self, names):
        return ", ".join(
            name
            for name in (names if isinstance(names, list) else ())
            if isinstance(name, str)
            and name.isprintable()
            and len(name) <= ALPHABET_NAME_MAX
        )

    def _screen_note_announced(self, message):
        """Keep which screens the module says it has now."""
        self.ensure_one()
        # An old module (10.3) reads a command and nothing else.
        if self.is_10_3():
            return
        said = self._screens_in(message)
        as_it_came = self._screens_said(message)
        if as_it_came and not (
            isinstance(as_it_came, list) and len(as_it_came) == len(said)
        ):
            module = self._bc_in_company_lang()
            module.with_context(keep_report=True)._bc_tell(
                module.env._(
                    "The module says it has a screen that Odoo cannot read, so nothing is "
                    "shown on it. Check whether there is newer firmware for the module."
                ),
                {SCREENS: as_it_came},
            )
        if not said and not self.has_screens:
            return
        self._screen_alone(
            self,
            lambda: self._screen_keep_announced(said),
            lambda env: env._(
                "What the module says of its screens could not be kept. The log of the server "
                "says why."
            ),
        )

    def _screen_keep_announced(self, said):
        """:param said: the screens that can be read, by number"""
        Screen = self.env["hr.rfid.screen"].sudo().with_context(active_test=False)
        known = Screen.search([("webstack_id", "=", self.id)])
        if said.keys() - set(known.mapped("number")):
            # Two messages at once would both add it: the second one waits here,
            # is run again and finds it.
            self._hold_while_a_controller_is_added()
        if self.has_screens != bool(said):
            self.has_screens = bool(said)
        gone = known.filtered(lambda s: s.announced and s.number not in said)
        gone.announced = False
        by_number = known.grouped("number")
        for number, screen in said.items():
            values = {
                "text_max": screen["text"],
                "alphabets": self._screen_alphabets(screen.get("abc")),
                "announced": True,
                "announced_at": fields.Datetime.now(),
            }
            if number in by_number:
                by_number[number].write(values)
            else:
                in_company_lang = self._bc_in_company_lang().env
                Screen.create(
                    {
                        **values,
                        "webstack_id": self.id,
                        "number": number,
                        "name": in_company_lang._("Screen %(number)s", number=number),
                    }
                )

    def _screen_sign(self, message):
        """The sign that messages for the screen will come, for a module that says
        it has one. Every other gets the answer it always got."""
        welcome = self._screens_are_welcome() and self._screens_in(message)
        return {SCREENS: 1} if welcome else {}

    @api.private
    def parse_heartbeat(self, post_data):
        result = super().parse_heartbeat(post_data)
        self._screen_note_announced(post_data)
        return result

    def _ws_on_hello_extra(self, data):
        result = super()._ws_on_hello_extra(data)
        self._screen_note_announced(data)
        return result

    def _ws_hello_ack_from(self, data):
        return {**super()._ws_hello_ack_from(data), **self._screen_sign(data)}

    # ------------------------------------------------------------------
    # A passage is answered on the screen
    # ------------------------------------------------------------------
    def _screen_event_written(self, event, reader, report):
        """An event of a card was written: ask what the screens next to its reader
        have to show. In a message with several events the question waits for the
        last of them.

        :param event: the record; empty for a card held at the reader, whose
            passage is recorded already
        :param report: the event as the controller reported it
        """
        duress = report["event_n"] in DURESS_EVENTS
        if (
            not self.has_screens
            or not event
            or (report["card"] == polimex.NO_CARD and not duress)
        ):
            return
        happened_at = fields.Datetime.to_datetime(self._time_of_report(report))
        written = WrittenEvent(event, reader, happened_at, duress)
        waiting = self.env.context.get("screen_written_events")
        if waiting is None:
            self._screen_answer_events([written], wait_for_reply=True)
        else:
            waiting.events.append(written)

    def _screen_answer_events(self, written, wait_for_reply=False):
        """Say what there is to say after these events, on each screen after the
        last of its own. A late one, and one under duress, brings nothing, and no
        earlier one comes in its place. How late it was is kept on the screen,
        until an event comes in time; duress is mentioned nowhere."""
        now = fields.Datetime.now()
        for screen in (
            self.env["hr.rfid.screen"]
            .sudo()
            .search([("webstack_id", "=", self.id), ("announced", "=", True)])
        ):
            last = next(
                (one for one in reversed(written) if one.reader in screen.reader_ids),
                None,
            )
            if not last or last.duress:
                continue
            behind = int((now - last.happened_at).total_seconds())
            late_by = behind if behind > MESSAGE_FRESH_S else 0
            if screen.late_by != late_by:
                screen.late_by = late_by
            if not late_by:
                self._screen_alone(
                    screen,
                    partial(self._screen_answer_event, screen, last, wait_for_reply),
                    lambda env: env._(
                        "A message for the screen could not be prepared. The log of the server "
                        "says why."
                    ),
                )

    def _screen_answer_event(self, screen, written, wait_for_reply):
        # pylint: disable-next=assignment-from-none
        words = self._screen_say_after_event(screen, written.event)
        if words:
            until = words.get("until") or screen._good_until(written.happened_at)
            words = {**words, "until": until}
            screen._say(**words, wait_for_reply=wait_for_reply)

    def _screen_alone(self, about, do, description):
        """Do something about the screens that must not cost anything else: what
        fails is undone, logged and written in the events of the module, where
        the administrator reads it. The passage and the answer stay.

        :param about: the screen, the message or the module it is done for
        :param do: what to do
        :param description: function of the environment, in the language of the
            company, that gives what the administrator reads
        :return: what ``do`` returned, or None when it failed
        """
        # What was waiting to be written fails here, as always, and is not taken
        # for an error about the screen.
        self.env.cr.flush()
        try:
            with self.env.cr.savepoint():
                return do()
        except RUN_AGAIN_ERRORS:
            # Another transaction wrote the same row; Odoo runs the whole report
            # again when this reaches it.
            raise
        except Exception as error:  # pylint: disable=broad-except
            _logger.warning(
                "Module %s: something about its screen failed for %s",
                self.serial,
                about,
                exc_info=True,
            )
            # The kind of the error only: its text may quote what is said to a person.
            failed = {"failed_for": str(about), "error": type(error).__name__}
        module = self._bc_in_company_lang()
        module.with_context(keep_report=True)._bc_tell(description(module.env), failed)
        return None

    def _ws_on_event_batch(self, data):
        if not self.has_screens:
            return super()._ws_on_event_batch(data)
        waiting = WrittenEvents()
        module = self.with_context(screen_written_events=waiting)
        super(HrRfidWebstackScreen, module)._ws_on_event_batch(data)
        # An event that failed was taken back after it was written. One under
        # duress keeps the screen silent in any case.
        written = [one for one in waiting.events if one.duress or one.event.exists()]
        return self.sudo()._screen_answer_events(written)

    def _screen_add_to_reply(self, post_data, result):
        """The answer to a request with what it says about the screen: the sign,
        and a message that waits. The answers to a heartbeat and to an event are
        the ones the module looks for it in."""
        if not self.has_screens or not {"heartbeat", "event"} & post_data.keys():
            return result
        added = self._screen_alone(
            self,
            lambda: self._screen_for_the_reply(post_data),
            lambda env: env._(
                "A message for the screen could not be sent. The log of the server says why."
            ),
        )
        return {**result, **(added or {})}

    def _screen_for_the_reply(self, post_data):
        sign = self._screen_sign(post_data)
        message = (
            self.env["hr.rfid.screen.message"]
            .sudo()
            .search(
                [
                    ("screen_id.webstack_id", "=", self.id),
                    ("screen_id.active", "=", True),
                    ("screen_id.announced", "=", True),
                    ("ended_at", "=", False),
                    ("state", "=", "waiting"),
                    ("until", ">=", fields.Datetime.now()),
                ],
                limit=1,
            )
        )
        if not message:
            return sign
        message.state = "sent"
        return {**sign, "say": message._for_the_module()}

    # ------------------------------------------------------------------
    # What became of a message
    # ------------------------------------------------------------------
    def _ws_handlers(self):
        return {**super()._ws_handlers(), SAID: self._ws_on_said}

    def _ws_on_said(self, data):
        self._ws_answer_a_block(data, SAID, "hr_rfid.said_ack", "_screen_take_said")

    def _screen_take_said(self, block):
        """Keep what became of a message; return what the module is told: 200 it
        was taken, 400 it cannot be read and is not wanted again.

        Whatever fails is raised: the caller takes everything back, the claim
        too, and tells the module to send it again.
        """
        self.ensure_one()
        if not (
            isinstance(block, dict)
            and _is_whole(block.get("boot"), 1)
            and _is_whole(block.get("n"), 0)
            and _is_whole(block.get("mid"), 1)
            and isinstance(block.get("st"), str)
            and block["st"] in ENDS
        ):
            module = self._bc_in_company_lang()
            return module._io_refuse_block(
                SAID,
                block,
                module.env._(
                    "The module reported what became of a message on its screen, and Odoo could "
                    "not read it."
                ),
            )
        if self._io_is_handled(SAID, block):
            return 200
        message = (
            self.env["hr.rfid.screen.message"]
            .sudo()
            .search(
                [
                    ("id", "=", block["mid"]),
                    ("screen_id.webstack_id", "=", self.id),
                    ("ended_at", "=", False),
                ]
            )
        )
        if not message:
            # Unknown, or it has ended here already.
            _logger.info(
                "Module %s says that message %s is %s; nothing waits for that",
                self.serial,
                block["mid"],
                block["st"],
            )
        message._end(block["st"])
        return 200
