"""The small screens of the modules, and the messages Odoo sends to them.

A screen comes from what its module says about itself; how the messages travel is
in ``hr_rfid_webstack_screen``. What to say is decided by a module on top of this
one, never here.
"""

import logging
from datetime import timedelta

from odoo import api, fields, models
from odoo.exceptions import ValidationError
from odoo.fields import Command

from .each_by_itself import each_by_itself

_logger = logging.getLogger(__name__)

#: How old an event may be to still be answered on the screen, and how long a
#: message is good for when nobody says until when: after it the person is gone.
MESSAGE_FRESH_S = 30
#: How long a message may stand on the screen, in seconds (contract with the
#: module, SCREEN_FROM_ODOO, section 4).
SHOW_MIN_S, SHOW_MAX_S = 3, 60
#: After the latest moment for a message: the longest it may stand, and a minute
#: for the answer to come. No answer by then is none (section 5).
ANSWER_WAIT_S = 120 + 60
MESSAGES_KEPT_DAYS = 30
GC_UNLINK_LIMIT = 1000
SHORTENED = "..."

#: How a message may end by the words of the module.
SAID_BY_THE_MODULE = [
    ("shown", "Shown"),
    ("answer", "Answered"),
    ("timeout", "Nobody Answered"),
    ("closed", "Closed Without an Answer"),
    ("replaced", "Replaced by a Newer One"),
    ("late", "Too Late to Be Shown"),
    ("no_screen", "No Screen"),
    ("bad", "Could Not Be Shown"),
    ("insecure", "Refused Without Encryption"),
]


class HrRfidScreen(models.Model):
    _name = "hr.rfid.screen"
    _description = "Screen Next to a Door"
    _order = "webstack_id, number"

    name = fields.Char(
        required=True,
        help="Where the screen is, in the words of the people who look after the site.",
    )
    active = fields.Boolean(
        default=True,
        help="An archived screen gets no messages from Odoo.",
    )
    webstack_id = fields.Many2one(
        "hr.rfid.webstack",
        string="Module",
        required=True,
        readonly=True,
        ondelete="cascade",
        help="The module the screen is connected to. It says by itself that it has a screen.",
    )
    company_id = fields.Many2one(
        related="webstack_id.company_id",
        help="The company of the module.",
    )
    number = fields.Integer(
        required=True,
        readonly=True,
        help="The number the module gives to the screen.",
    )
    reader_ids = fields.Many2many(
        "hr.rfid.reader",
        "hr_rfid_screen_reader_rel",
        "screen_id",
        "reader_id",
        string="Next to Readers",
        domain="[('webstack_id', '=', webstack_id)]",
        help="The readers the screen stands next to. Only a card at one of them brings a message to "
        "the screen; without a reader it shows nothing from Odoo.",
    )
    text_max = fields.Integer(
        string="Longest Text (Bytes)",
        readonly=True,
        help="The longest message the screen takes, as the module says. A Cyrillic or Greek letter "
        "takes two bytes. A longer message is not sent.",
    )
    alphabets = fields.Char(
        readonly=True,
        help="The alphabets the screen can write, as the module names them. For information.",
    )
    announced = fields.Boolean(
        string="Connected",
        readonly=True,
        help="The module says that the screen is there. When it stops saying so, the screen is "
        "missing: it gets no messages and keeps its settings.",
    )
    announced_at = fields.Datetime(
        string="Last Reported",
        readonly=True,
        help="When the module last said that it has this screen. A module connected in real time "
        "says it only when it connects.",
    )
    late_by = fields.Integer(
        string="Last Card Came Late By (Seconds)",
        readonly=True,
        help="How many seconds after its own time the last card reached Odoo, when that was too late "
        "for a message. Zero as soon as a card comes in time.",
    )
    why_empty = fields.Char(
        string="Why the Screen Is Empty",
        compute="_compute_why_empty",
        help="Why the last card brought nothing to the screen. Empty when it came in time. Computed "
        "from how late the last card came.",
    )

    _number_uniq = models.Constraint(
        "UNIQUE(webstack_id, number)",
        "The module already has a screen with this number.",
    )

    @api.depends("late_by")
    @api.depends_context("lang")
    def _compute_why_empty(self):
        for screen in self:
            screen.why_empty = bool(screen.late_by) and self.env._(
                "The last card came %(seconds)s seconds after its own time, too late for a message. "
                "Check the clock of the controller, unless the module was out of touch.",
                seconds=screen.late_by,
            )

    @api.constrains("reader_ids")
    def _check_readers_of_the_module(self):
        for screen in self:
            if screen.reader_ids.controller_id.webstack_id - screen.webstack_id or any(
                not reader.controller_id for reader in screen.reader_ids
            ):
                raise ValidationError(
                    self.env._(
                        "Screen %(screen)s can stand only next to readers of its own module. Remove "
                        "the readers of another module.",
                        screen=screen.name,
                    )
                )

    def _text_that_fits(self, compose, variable):
        """The text with its variable part made shorter, when it is too long for
        the screen. The rest is never cut: a sentence without its end may mean
        something else, and one too long without the variable part is refused.

        :param compose: function of the variable part that gives the whole text;
            the part stands in it once
        :param variable: what may be made shorter, e.g. the name of a door
        """
        self.ensure_one()
        text = compose(variable)
        if len(text.encode()) <= self.text_max:
            return text
        room = self.text_max - len(compose(SHORTENED).encode())
        if room <= 0:
            return compose("")
        begins = variable.encode()[:room].decode(errors="ignore").rstrip()
        return compose(begins + SHORTENED)

    @api.model
    def _good_until(self, happened_at):
        """The latest moment for a message about what happened then. A controller
        whose clock runs ahead does not keep the message longer."""
        happened_at = min(happened_at, fields.Datetime.now())
        return happened_at + timedelta(seconds=MESSAGE_FRESH_S)

    def _say(
        self, text, kind, show_s, lang, until=None, values=None, wait_for_reply=False
    ):
        """Send a message to the screen; return its ``hr.rfid.screen.message``.

        A message the screen cannot show is not sent and not cut: its record has
        the state ``bad``, or ``no_screen`` when there is no screen to show it.

        :param text: the whole text, in the language of the person
        :param kind: a technical name for whoever composed it
        :param show_s: for how many seconds it stands, 3 to 60
        :param lang: language code; the screen writes its own words in it
        :param until: the latest moment it may come out (UTC)
        :param values: more fields of the record, of the module that composed it
        :param wait_for_reply: it goes with the answer to the request being
            handled, not over the real-time connection
        """
        self.ensure_one()
        module = self.webstack_id.sudo()
        text = str(text)
        message = (
            self.env["hr.rfid.screen.message"]
            .sudo()
            .create(
                {
                    "screen_id": self.id,
                    "kind": kind,
                    "text": text,
                    "show_s": show_s,
                    "lang": lang.split("_")[0],
                    "until": until
                    or fields.Datetime.now() + timedelta(seconds=MESSAGE_FRESH_S),
                    **(values or {}),
                }
            )
        )
        if not (self.active and self.announced):
            message._end("no_screen")
            return message
        size = len(text.encode())
        if not (text and size <= self.text_max and SHOW_MIN_S <= show_s <= SHOW_MAX_S):
            _logger.warning(
                "A message (%s) was not sent to screen %s: %s bytes of at most %s, for %s seconds",
                kind,
                self.id,
                size,
                self.text_max,
                show_s,
            )
            message._end("bad")
            return message
        # The newest wins. One already sent is replaced by the module itself.
        message.search(
            [
                ("screen_id", "=", self.id),
                ("state", "=", "waiting"),
                ("id", "!=", message.id),
            ]
        )._end("replaced")
        if (
            not wait_for_reply
            and module.ws_online
            and module._ws_send("hr_rfid.say", message._for_the_module())
        ):
            message.state = "sent"
        return message


class HrRfidScreenMessage(models.Model):
    _name = "hr.rfid.screen.message"
    _description = "Message on a Screen Next to a Door"
    _order = "id desc"
    _rec_name = "kind"

    screen_id = fields.Many2one(
        "hr.rfid.screen",
        required=True,
        readonly=True,
        index=True,
        ondelete="cascade",
        help="The screen the message was meant for.",
    )
    kind = fields.Char(
        required=True,
        readonly=True,
        help="What the message was about, as named by the module that composed it.",
    )
    text = fields.Char(
        readonly=True,
        groups="hr_rfid.hr_rfid_group_officer",
        help="What the screen has to show. It is deleted as soon as the message has ended.",
    )
    show_s = fields.Integer(
        string="Seconds on the Screen",
        readonly=True,
        help="For how long the message stands on the screen.",
    )
    lang = fields.Char(
        string="Language",
        readonly=True,
        help="The language of the words the screen itself puts around the message.",
    )
    until = fields.Datetime(
        required=True,
        readonly=True,
        help="The latest moment at which the message may come out on the screen.",
    )
    state = fields.Selection(
        [
            ("waiting", "Waiting for the Module"),
            ("sent", "Sent"),
            *SAID_BY_THE_MODULE,
            ("no_answer", "No Answer From the Module"),
        ],
        required=True,
        readonly=True,
        default="waiting",
        help="What became of the message. Shown means that it stood on the screen long enough to be read.",
    )
    ended_at = fields.Datetime(
        readonly=True,
        help="When Odoo learned what became of the message. Empty while it is on its way.",
    )

    _on_its_way_idx = models.Index("(until) WHERE ended_at IS NULL")

    def _for_the_module(self):
        """The message as it travels. Its number is the one of the record: the
        module tells by it what became of the message."""
        self.ensure_one()
        return {
            "mid": self.id,
            "scr": self.screen_id.number,
            "text": self.text,
            "show_s": self.show_s,
            "until": fields.Datetime.to_string(self.until),
            "lang": self.lang,
        }

    def _end(self, state):
        """Keep what became of the messages. A message ends once; its text does
        not stay."""
        for message in self:
            if message.ended_at:
                continue
            message.write(
                {"state": state, "ended_at": fields.Datetime.now(), "text": False}
            )
            message.screen_id.webstack_id._screen_alone(
                message,
                message._on_ended,
                lambda env: env._(
                    "A message on the screen has ended, but what had to follow from it was not "
                    "done. The log of the server says why."
                ),
            )

    def _on_ended(self):
        """Called once for each message that has ended, with its last ``state``.
        For the module that composed it, e.g. to mark a note as shown.

        The end is written already and stays. An error here undoes only what was
        done here; it is logged and told in the events of the module, and this is
        NOT called again for the message. Only a clash with another transaction
        (RUN_AGAIN_ERRORS) runs everything again, the end too."""
        self.ensure_one()

    def _unanswered(self):
        """Those whose time has passed: to go out, or for the module to say what
        became of them."""
        now = fields.Datetime.now()
        answered_by = now - timedelta(seconds=ANSWER_WAIT_S)
        return self.filtered(
            lambda message: (
                not message.ended_at
                and message.until < (now if message.state == "waiting" else answered_by)
            )
        )

    @api.model
    def _cron_end_unanswered(self):
        """End the messages nobody told us about: one that never went out is too
        late, one that did has no answer."""
        each_by_itself(
            self.search(
                [("ended_at", "=", False), ("until", "<", fields.Datetime.now())]
            ),
            lambda messages: messages._unanswered(),
            lambda message: message._end(
                "late" if message.state == "waiting" else "no_answer"
            ),
            lambda message: (message.screen_id.webstack_id, message.screen_id.name),
            lambda message, name, refusal: message.env._(
                "A message for %(name)s is over, but this was refused: %(reason)s\n"
                "It is tried again every minute.",
                name=name,
                reason=refusal,
            ),
        )

    @api.autovacuum
    def _gc_screen_messages(self):
        old = self.sudo().search(
            [
                (
                    "create_date",
                    "<",
                    fields.Datetime.now() - timedelta(days=MESSAGES_KEPT_DAYS),
                )
            ],
            limit=GC_UNLINK_LIMIT,
        )
        old.unlink()
        return len(old), len(old) == GC_UNLINK_LIMIT


class HrRfidCtrlScreen(models.Model):
    _inherit = "hr.rfid.ctrl"

    def write(self, vals):
        """A controller moved to another module leaves the screens of the old one:
        a screen shows only what happens at its own module."""
        result = super().write(vals)
        if "webstack_id" in vals:
            readers = self.reader_ids
            # sudo: who may move a controller need not see the screens.
            screens = self.env["hr.rfid.screen"].sudo().with_context(active_test=False)
            screens.search(
                [
                    ("reader_ids", "in", readers.ids),
                    ("webstack_id", "!=", vals["webstack_id"]),
                ]
            ).write({"reader_ids": [Command.unlink(reader.id) for reader in readers]})
        return result
