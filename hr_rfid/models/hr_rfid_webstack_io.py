"""What a module (``hr.rfid.webstack``) tells about itself: its own inputs and
outputs, and whether it has a password.

These are the contacts on the module, and the ones of the devices connected to it,
not the ones of its controllers. The module
sends a block for every change, by a report or over the real-time connection, and
sends it again until it is told "accepted". A block without a change carries only
the state of everything; it is also how the module says that a device connected to
it stopped answering or answers again.
"""

import logging

from odoo import api, fields, models

_logger = logging.getLogger(__name__)

# The kind of message the block comes in, and the sign that a module can send it
# and that Odoo takes it.
IO_EVENT = "io_event"
# The same for the inputs and outputs of the devices connected to the module. They
# are numbered after its own, and two more states come with them: None is a number
# nothing stands behind, IO_SILENT is one whose device does not answer.
IO_POINTS = "io_points"
IO_SILENT = -1
# The start number of the module and the number of the block are 32 bits.
IO_NUMBER_MAX = 2**32 - 1


def _is_whole(value, lowest, highest=IO_NUMBER_MAX):
    # "true" is a number for Python and not for the module.
    return type(value) is int and lowest <= value <= highest


def _silent_points(report):
    """The inputs and outputs whose device does not answer, by kind and number."""
    return [
        [kind, number]
        for kind in ("in", "out")
        for number, on in enumerate(report.get(kind, ()), start=1)
        if on == IO_SILENT
    ]


class HrRfidWebstackIo(models.Model):
    _inherit = "hr.rfid.webstack"

    io_report = fields.Json(
        string="Inputs and Outputs as Reported",
        readonly=True,
        copy=False,
        help="The newest state of the inputs and outputs of the module and of the devices "
        "connected to it, as the module sent it. Inputs and Outputs show it in words.",
    )
    io_reported_at = fields.Datetime(
        string="Reported At",
        readonly=True,
        copy=False,
        help="When the module last told the state of its inputs and outputs. Empty for a "
        "module that never did.",
    )
    io_inputs = fields.Char(
        string="Inputs",
        compute="_compute_io_texts",
        help="The inputs of the module and of the devices connected to it, as it last reported "
        "them: closed means that the contact is closed, no answer that the device of this input "
        "does not answer the module. Computed from the last report of the module, not stored.",
    )
    io_outputs = fields.Char(
        string="Outputs",
        compute="_compute_io_texts",
        help="The outputs of the module and of the devices connected to it, as it last reported "
        "them: on means that the relay is switched on, no answer that the device of this output "
        "does not answer the module. Computed from the last report of the module, not stored.",
    )
    io_lost = fields.Integer(
        string="Changes Not Received",
        compute="_compute_io_texts",
        help="How many changes of its inputs and outputs the module had to drop since it was last "
        "started, because it could not send them in time. They are not in the system events. "
        "Computed from the last report of the module, not stored.",
    )
    no_password = fields.Selection(
        [
            ("admin", "For Its Settings"),
            ("sdk", "For Commands"),
            ("both", "For Settings and Commands"),
        ],
        string="Without a Password",
        readonly=True,
        copy=False,
        help="Which password is not set on the module, as the module itself says. Empty when it "
        "has them, and for a module with older firmware, which does not say it.",
    )

    @api.depends("io_report")
    @api.depends_context("lang")
    def _compute_io_texts(self):
        for module in self:
            report = module.io_report or {}
            module.io_inputs = self._io_states_text("in", report.get("in", ()))
            module.io_outputs = self._io_states_text("out", report.get("out", ()))
            module.io_lost = report.get("lost", 0)

    def _io_states_text(self, kind, states):
        """The states in words; the ones without an answer come last, together."""
        words = {
            ("in", 1): lambda number: self.env._("%(number)s closed", number=number),
            ("in", 0): lambda number: self.env._("%(number)s open", number=number),
            ("out", 1): lambda number: self.env._("%(number)s on", number=number),
            ("out", 0): lambda number: self.env._("%(number)s off", number=number),
        }
        parts = [
            ", ".join(
                words[kind, on](number)
                for number, on in enumerate(states, start=1)
                if on in (0, 1)
            )
        ]
        silent = [str(n) for n, on in enumerate(states, start=1) if on == IO_SILENT]
        if silent:
            parts.append(
                self.env._("no answer: %(numbers)s", numbers=", ".join(silent))
            )
        return "; ".join(filter(None, parts))

    # ------------------------------------------------------------------
    # Inputs and outputs
    # ------------------------------------------------------------------
    @api.model
    def _io_is_announced(self, said):
        """Whether the module says that it can send its changes. Only such a
        module is told that they are welcome; every other one gets the answer it
        always got."""
        return isinstance(said, dict) and said.get(IO_EVENT) == 1

    @api.model
    def _io_welcome(self, said):
        """What the answer to the module says of its inputs and outputs: that the
        changes are welcome, and those of the connected devices too, each only
        when the module says that it can send them."""
        if not self._io_is_announced(said):
            return {}
        welcome = {IO_EVENT: 1}
        if said.get(IO_POINTS) == 1:
            welcome[IO_POINTS] = 1
        return welcome

    @api.model
    def _io_read_block(self, block):
        """The block of the module, or None when it cannot be read."""
        if not isinstance(block, dict):
            return None
        said = {
            "boot": block.get("boot"),
            "n": block.get("n"),
            "in": block.get("in"),
            "out": block.get("out"),
            "lost": block.get("lost", 0),
        }
        if not (
            _is_whole(said["boot"], 1)
            and _is_whole(said["n"], 0)
            and _is_whole(said["lost"], 0)
            and all(
                isinstance(states, list)
                and all(on is None or _is_whole(on, IO_SILENT, 1) for on in states)
                for states in (said["in"], said["out"])
            )
        ):
            return None
        change = [block.get(name) for name in ("kind", "num", "on")]
        if change != [None, None, None]:
            kind, number, on = change
            if (
                kind not in ("in", "out")
                or not _is_whole(number, 1, len(said[kind]))
                or not _is_whole(on, 0, 1)
            ):
                return None
            said["change"] = (kind, number, on)
        try:
            said["at"] = fields.Datetime.to_datetime(block.get("ts") or None)
        except (TypeError, ValueError):
            return None
        return said

    @api.model
    def _io_block_name(self, block):
        """The two numbers by which the module knows which block an answer is
        for. A number that is none is not repeated: the answer is signed, and
        not everything can be."""
        block = block if isinstance(block, dict) else {}
        return {
            name: block.get(name) if _is_whole(block.get(name), 0) else None
            for name in ("boot", "n")
        }

    def _io_refuse_block(self, kind, block, description):
        """Write down a block that cannot be read; return what the module is told.

        :param kind: the name of the block in the message
        :param description: what the administrator reads, in the company's language
        """
        _logger.warning("Module %s sent an unreadable %s block", self.serial, kind)
        # The module does not send it again: this event is its only copy.
        self.with_context(keep_report=True)._bc_tell(description, {kind: block})
        return 400

    def _io_is_handled(self, kind, block):
        """Whether this block was handled already; if not, it is claimed. Each
        kind has its own numbers."""
        Dedup = self.env["hr.rfid.ws.dedup"]
        key = Dedup._message_key(kind, block["boot"], block["n"])
        return Dedup._is_handled_or_claim(self, *key)

    def _io_take_block(self, block):
        """Handle one block; return what the module is told: 200 it was taken, 400
        it cannot be read and is not wanted again.

        Whatever fails is raised: the caller takes everything back, the claim
        too, and tells the module to send the block again.
        """
        self.ensure_one()
        module = self._bc_in_company_lang()
        said = self._io_read_block(block)
        if said is None:
            return module._io_refuse_block(
                IO_EVENT,
                block,
                module.env._(
                    "The module reported a change of its inputs or outputs that Odoo could not read."
                ),
            )
        if "change" in said:
            if self._io_is_handled(IO_EVENT, said):
                return 200
            module._io_record_change(said, block)
        else:
            module._io_record_loss(said, block)
            module._io_record_silence(said, block)
        self._io_keep_state(said)
        return 200

    def _io_known(self, said):
        """The state kept from the same start of the module, if there is one."""
        known = self.io_report or {}
        return known if known.get("boot") == said["boot"] else {}

    def _io_is_late(self, said):
        """Whether a newer block of the same start was here before this one."""
        return said["n"] < self._io_known(said).get("n", 0)

    def _io_newly_lost(self, said):
        """How many changes the module had to drop since it was last heard."""
        return said["lost"] - self._io_known(said).get("lost", 0)

    def _io_record_loss(self, said, block):
        """Write in the system events that changes were dropped, when the state
        alone says so. The state kept after it holds the number, so the next
        change does not say it again."""
        lost = self._io_newly_lost(said)
        if lost > 0:
            self.with_context(sys_ev_own_row=True)._bc_tell(
                self.env._("Changes that did not reach Odoo: %(count)s", count=lost),
                {IO_EVENT: block},
            )

    def _io_record_silence(self, said, block):
        """Write in the system events which inputs and outputs stopped answering
        and which answer again, one event for all that stopped and one for all
        that are back: a device has many.

        Only a block without a change says it. One with a change may already show
        it, but its time is that of the change. After a loss the module sends the
        state alone, so what the lost blocks would have said is settled by it.
        Compared with what was told last whatever start it is from: a device that
        stopped while the module restarted has stopped all the same.
        """
        if self._io_is_late(said):
            return
        before = self._io_told_silent()
        now = _silent_points(said)
        stopped = [point for point in now if point not in before]
        # One that is no longer connected did not come back.
        back = [
            [kind, number]
            for kind, number in before
            if said[kind][number - 1 : number] in ([0], [1])
        ]
        texts = []
        if stopped:
            texts.append(
                self.env._("No answer from: %(points)s", points=self._io_names(stopped))
            )
        if back:
            texts.append(
                self.env._("Answering again: %(points)s", points=self._io_names(back))
            )
        for text in texts:
            self._io_tell(self._io_with_its_time(text, said), said, block)

    def _io_told_silent(self):
        """The inputs and outputs of which the system events say that they do not
        answer."""
        return (self.io_report or {}).get("silent", [])

    def _io_tell(self, text, said, block):
        """Write an event with the time the module gave. Every change is a row: a
        contact that closed twice in five minutes did it at two moments, and both
        are asked about."""
        self.with_context(sys_ev_own_row=True)._bc_tell(
            text,
            {IO_EVENT: block},
            timestamp=said["at"] or fields.Datetime.now(),
        )

    def _io_with_its_time(self, text, said):
        """The text, which says so when the module gave no time."""
        if said["at"]:
            return text
        return self.env._(
            "%(change)s. The module did not say when it happened, so the time is when Odoo received it",
            change=text,
        )

    def _io_names(self, points):
        """These inputs and outputs in words."""
        return ", ".join(
            self.env._("input %(number)s", number=number)
            if kind == "in"
            else self.env._("output %(number)s", number=number)
            for kind, number in points
        )

    def _io_record_change(self, said, block):
        """Write the change in the system events, with the changes before it that
        the module had to drop since it was last heard."""
        kind, number, on = said["change"]
        if kind == "in":
            text = (
                self.env._("Input %(number)s closed", number=number)
                if on
                else self.env._("Input %(number)s open", number=number)
            )
        else:
            text = (
                self.env._("Output %(number)s on", number=number)
                if on
                else self.env._("Output %(number)s off", number=number)
            )
        text = self._io_with_its_time(text, said)
        lost = self._io_newly_lost(said)
        if lost > 0:
            text = self.env._(
                "%(change)s. Changes before it that did not reach Odoo: %(count)s",
                change=text,
                count=lost,
            )
        self._io_tell(text, said, block)

    def _io_keep_state(self, said):
        """Keep the state unless a newer one is here: a block may come late. The
        number starts again with every start of the module; the state alone may
        carry the number of the last change."""
        known = self._io_known(said)
        if self._io_is_late(said):
            if said["lost"] > known["lost"]:
                # Written with this one; the next late one must not say it again.
                self.io_report = {**known, "lost": said["lost"]}
            return
        self.write(
            {
                "io_report": {
                    **{name: said[name] for name in ("boot", "n", "in", "out", "lost")},
                    "silent": self._io_told_silent()
                    if "change" in said
                    else _silent_points(said),
                },
                "io_reported_at": fields.Datetime.now(),
            }
        )

    # ------------------------------------------------------------------
    # Password
    # ------------------------------------------------------------------
    def _note_no_password(self, health):
        """Keep which password the module says it does not have. It says so every
        time while it holds, so silence means that it has them."""
        self.ensure_one()
        names = health.get("no_password") if isinstance(health, dict) else None
        names = names if isinstance(names, list) else []
        admin, sdk = "admin" in names, "sdk" in names
        missing = (
            "both" if admin and sdk else "admin" if admin else "sdk" if sdk else False
        )
        # Heartbeats are frequent, and a write refreshes every open screen.
        if self.no_password != missing:
            self.no_password = missing
