"""One scan of a barcode or QR code at a module's barcode reader, and what
became of it: the verdict Odoo gave (when the person was waiting at the
reader), whether the module carried it out, and the passage it recorded.
"""

import json
import logging
import re
from datetime import datetime, timedelta, timezone

from odoo import api, fields, models

from .hr_rfid_barcode_validator import GRANTED

_logger = logging.getLogger(__name__)

# How long a verdict may wait for the module's answer before the scan counts
# as unconfirmed: the person at the reader has long walked on or away.
CONFIRMATION_WAIT_S = 60
# The start of a fiscal receipt the module accepted itself: the number of the
# fiscal device (8 characters), "*", the digits of the receipt number. The
# module keeps the receipt only as long as its memory slot (13 characters with
# EAN13: 4 digits of the number), so it is matched from the start, and the
# digits are those that came.
RECEIPT_CODE = re.compile(r"([0-9A-Za-z]{8})\*(\d+)")
# Results of the module for an answer of ours: carried out, and too late (the
# reader had stopped waiting). Every other number says the module could not
# carry out the command: it was malformed for it, or it had no room for it.
RESULT_DONE = 0
RESULT_TOO_LATE = 11
# What a result says; only these names are written to the log.
KNOWN_RESULT_FIELDS = {"id", "action", "result"}
# The largest number a record id or an integer field holds.
MAX_INTEGER = 2**31 - 1
# A clock earlier than this is not set (the firmware's own test).
MIN_PLAUSIBLE_TIMESTAMP = 1500000000
# A clock further ahead of ours, when the scan reached us, is not set either: a scan is
# not made tomorrow. A day covers a module set to the time of its place and not to UTC.
MAX_CLOCK_AHEAD_S = 24 * 3600


def unix_time(moment):
    """The Unix seconds of a moment as the database holds it (UTC)."""
    return moment.replace(tzinfo=timezone.utc).timestamp()


def whole_number(value):
    """A number of a module's report. Yes, no and a part of a number are refused:
    Python would read them as 1 and 0, and 0 says that the door was opened."""
    if isinstance(value, bool) or (isinstance(value, float) and not value.is_integer()):
        raise ValueError("not a whole number")
    return int(value)


def is_clock_set(timestamp, received_at):
    """Whether these Unix seconds are of a module whose clock was set when its
    request reached us (it may be handled again days later)."""
    latest = unix_time(received_at) + MAX_CLOCK_AHEAD_S
    return MIN_PLAUSIBLE_TIMESTAMP < timestamp <= latest


class HrRfidBarcodeScan(models.Model):
    _name = "hr.rfid.barcode.scan"
    _description = "Barcode Scan"
    _order = "scanned_at desc, id desc"
    _rec_name = "code"

    exchange_id = fields.Many2one(
        "hr.rfid.barcode.exchange",
        required=True,
        index=True,
        ondelete="cascade",
        readonly=True,
        help="The request of the module this scan came in.",
    )
    webstack_id = fields.Many2one(
        "hr.rfid.webstack",
        string="Module",
        required=True,
        index=True,
        ondelete="cascade",
        readonly=True,
        help="The module whose barcode reader scanned the code.",
    )
    company_id = fields.Many2one(
        "res.company",
        string="Company",
        related="webstack_id.company_id",
        store=True,
        index=True,
        help="The company the module belongs to.",
    )
    reader_id = fields.Many2one(
        "hr.rfid.reader",
        required=True,
        index=True,
        ondelete="cascade",
        readonly=True,
        help="The barcode reader that scanned the code.",
    )
    door_id = fields.Many2one(
        "hr.rfid.door",
        index=True,
        ondelete="set null",
        readonly=True,
        help="The door the barcode reader belongs to.",
    )
    scanned_at = fields.Datetime(
        string="Scanned at",
        required=True,
        index=True,
        readonly=True,
        default=fields.Datetime.now,
        help="When the code was scanned, by the clock of the module. When the "
        "module clock is not set it is the time the request reached us.",
    )
    code = fields.Char(
        readonly=True,
        help="What the reader read, without the prefix and suffix the module cuts off.",
    )
    raw_code = fields.Char(
        string="Code as read",
        readonly=True,
        help="What the reader read, with the prefix and suffix, when the module "
        "cut something off.",
    )
    fw_type = fields.Selection(
        selection=[
            ("0", "Opened by the module"),
            ("1", "Expired"),
            ("2", "Unknown to the module"),
            ("3", "Module clock not set"),
            ("4", "Passage repeated"),
            ("5", "Disabled"),
            ("6", "Wrong length"),
            ("7", "Wrong prefix or suffix"),
        ],
        string="Module said",
        readonly=True,
        help="What the module itself made of the code when it read it. A code "
        "it could not check on its own is asked of Odoo.",
    )
    code_kind = fields.Selection(
        selection=[("0", "Not stated"), ("1", "Barcode"), ("2", "Card")],
        string="Kind of code",
        readonly=True,
        help="How the module recognised the code: as a barcode or as a card number.",
    )
    is_quick = fields.Boolean(
        string="Asked at the reader",
        readonly=True,
        help="Yes when the person was waiting at the reader for the answer. "
        "No when the module reports an old scan from its memory: it is "
        "only recorded and never opens a door.",
    )
    validator_id = fields.Many2one(
        "hr.rfid.barcode.validator",
        string="Checked by",
        ondelete="set null",
        readonly=True,
        help="The validator that recognised the code and decided.",
    )
    verdict = fields.Selection(
        selection=[
            ("granted", "Open"),
            ("denied", "Refused"),
            ("unknown", "Unknown code"),
        ],
        string="Decision",
        readonly=True,
        help="What Odoo told the module to do. Empty for a scan that only "
        "reports history.",
    )
    # A code and not a text: a scan is written for a module, which has no language,
    # and read later by people who have one.
    reason = fields.Selection(
        selection=[
            ("unknown_code", "Unknown code"),
            ("no_holder", "The card has no holder"),
            ("no_access_now", "The card does not open this door now"),
        ],
        readonly=True,
        help="Why the code was refused. Unknown code: no validator recognised it. "
        "No holder: the card is given to nobody. Does not open this door now: check "
        "the access groups of the person, the time schedule, the expiry and the "
        "visits left. Empty for a code that was let in and for an old scan.",
    )
    state = fields.Selection(
        selection=[
            ("decided", "Waiting for the module"),
            ("confirmed", "Confirmed"),
            ("not_opened", "Not opened"),
            ("unconfirmed", "Not confirmed"),
            ("history", "History"),
        ],
        required=True,
        default="history",
        index=True,
        readonly=True,
        help="Waiting for the module: Odoo has answered and waits to hear that "
        "the module carried it out.\n"
        "Confirmed: the module carried the answer out.\n"
        "Not opened: the answer was to open, but the door stayed shut: the "
        "answer reached the reader too late, or the module could not carry it "
        "out (see the module result).\n"
        "Not confirmed: the module never reported back; the door may or may "
        "not have opened.\n"
        "History: an old scan from the memory of the module, recorded only.",
    )
    decided_at = fields.Datetime(
        string="Decided at",
        readonly=True,
        help="When Odoo gave its answer.",
    )
    result_code = fields.Integer(
        string="Module result",
        readonly=True,
        help="The result the module reported for the answer: 0 carried out, 11 too "
        "late. Any other number: the module could not carry out the answer.",
    )
    card_id = fields.Many2one(
        "hr.rfid.card",
        ondelete="set null",
        readonly=True,
        help="The access card the code stands for.",
    )
    employee_id = fields.Many2one(
        "hr.employee",
        ondelete="set null",
        readonly=True,
        help="The employee the code belongs to.",
    )
    contact_id = fields.Many2one(
        "res.partner",
        ondelete="set null",
        readonly=True,
        help="The contact the code belongs to.",
    )
    event_id = fields.Many2one(
        "hr.rfid.event.user",
        ondelete="set null",
        index="btree_not_null",
        readonly=True,
        help="The access event written for this scan: the request for "
        "instructions when the code was let in, the refusal when it was "
        "refused, the recorded pass of an old scan.",
    )
    pass_event_id = fields.Many2one(
        "hr.rfid.event.user",
        string="Pass event",
        ondelete="set null",
        index="btree_not_null",
        readonly=True,
        help="The pass written when the module confirmed that the door opened. "
        "This is the one attendance and visits count.",
    )
    system_event_id = fields.Many2one(
        "hr.rfid.event.system",
        string="System event",
        ondelete="set null",
        index="btree_not_null",
        readonly=True,
        help="The system event written when the code was not known, the clock of the "
        "module was not set, or the module could not carry out the answer.",
    )

    # ------------------------------------------------------------------
    # Time
    # ------------------------------------------------------------------
    @api.model
    def _bc_module_time(self, timestamp, received_at):
        """The moment of a scan from the module's Unix seconds; the time its
        request reached us when its clock is not set."""
        if not is_clock_set(timestamp, received_at):
            return received_at
        return datetime.fromtimestamp(timestamp, tz=timezone.utc).replace(tzinfo=None)

    # ------------------------------------------------------------------
    # Records written for a scan
    # ------------------------------------------------------------------
    def _bc_user_event(self, action, card=None, person=None, more=None):
        """The access event of this scan: ``action`` is 64 (asked), 1 (granted),
        2 (denied) or 4 (denied, repeated passage). Returns an empty record when
        the duplicate guard of the events dropped it. The guard tells two people
        by their card, so it is not asked about a scan with no card: the next
        person would be taken for a repeat.

        :param person: whom the code belongs to, when the validator said; else
            the holder of the card
        """
        self.ensure_one()
        vals = {
            "door_id": self.door_id.id,
            "reader_id": self.reader_id.id,
            "event_time": self.scanned_at,
            "event_action": action,
            "more_json": json.dumps(
                more or {"barcode": self.code, "module": self.webstack_id.serial}
            ),
            **self._bc_owner_vals(card, person or (card and card.get_owner())),
        }
        return (
            self.env["hr.rfid.event.user"]
            .with_context(anonymous_pass=not card)
            .create(vals)
        )

    def _bc_system_event(self, description, extra=None):
        """Write a system event about this scan (an unknown code, a clock that
        is not set) and return it; the caller links it to the scan. The code of
        a known person is not in it: the event is read by the company of the
        module, the scan of a guest is not."""
        self.ensure_one()
        payload = {
            "scan": self.id,
            "type": self.fw_type,
            "where": self.reader_id.number,
        }
        if not (self.card_id or self.employee_id or self.contact_id):
            payload["barcode"] = self.code
        payload.update(extra or {})
        return self.webstack_id.report_sys_ev(
            description,
            post_data=payload,
            sys_ev_dict={
                "door_id": self.door_id.id or False,
                "timestamp": self.scanned_at,
            },
        )

    def _bc_clock_event(self):
        """The system event that tells the clock of the module needs setting. It
        is about the module, not about the scan: one scan after another only
        counts it up."""
        return self.webstack_id._bc_tell(
            self.env._("The clock of the module is not set"),
            {"type": self.fw_type},
            door_id=self.door_id.id,
        )

    def _bc_owner_vals(self, card, person):
        """The card and its holder, as the fields of a scan and of an event."""
        vals = {"card_id": card.id if card else False}
        if person and person._name == "hr.employee":
            vals["employee_id"] = person.id
        elif person:
            vals["contact_id"] = person.id
        return vals

    # ------------------------------------------------------------------
    # The verdict of a scan somebody is waiting for
    # ------------------------------------------------------------------
    def _bc_give_verdict(self, validator, verdict):
        """Record the decision for a quick scan and return the command that
        tells the module what to do.

        :param validator: the validator that decided, empty for an unknown code
        :param verdict: its BarcodeVerdict, None for an unknown code
        :return: the command for the module (action 4 of the module's protocol)
        """
        self.ensure_one()
        vals = {
            "state": "decided",
            "decided_at": fields.Datetime.now(),
            "validator_id": validator.id,
        }
        if verdict is None:
            vals["verdict"] = "unknown"
            vals["reason"] = "unknown_code"
            granted = False
            vals["system_event_id"] = self._bc_system_event(
                self.env._("Could not find the card")
            ).id
        else:
            granted = verdict.decision == GRANTED
            vals.update(self._bc_owner_vals(verdict.card, verdict.person))
            vals["verdict"] = "granted" if granted else "denied"
            vals["reason"] = verdict.reason or False
            vals["event_id"] = self._bc_user_event(
                "64" if granted else "2", card=verdict.card, person=verdict.person
            ).id
        self.write(vals)
        return {
            "id": self.id,
            "action": 4,
            "cmd": {"reader": self.reader_id.number, "type": 0 if granted else 1},
        }

    # ------------------------------------------------------------------
    # The module's answer to a verdict
    # ------------------------------------------------------------------
    @api.model
    def _bc_apply_result(self, webstack, result):
        """The module reports how it carried out an answer of ours.

        Carried out: for an answer to open this is the passage - the pass is
        written now, with the time of the scan, so attendance, zones and visits
        count it. Too late: the answer came after the reader's wait was over,
        the door did not open and no pass is written. Any other result: the
        module could not carry out our command, which is a fault to look into
        and not a person who was too slow, so it is also told by a system event.

        :return: False when the result cannot be read
        """
        try:
            scan_id = whole_number(result["id"])
            code = whole_number(result.get("result"))
            if not 0 < scan_id <= MAX_INTEGER or not 0 <= code <= MAX_INTEGER:
                raise ValueError("not a result of a module")
        except (KeyError, TypeError, ValueError, OverflowError):
            _logger.warning(
                "Barcode module %s sent a result that cannot be read (fields: %s)",
                webstack.serial,
                ", ".join(sorted(KNOWN_RESULT_FIELDS & result.keys())) or "none",
            )
            return False
        scan = self.search([("id", "=", scan_id), ("webstack_id", "=", webstack.id)])
        if not scan:
            # A door may have opened for it, and no pass is written.
            _logger.warning(
                "Barcode module %s reports result %s for scan %s, which is not among "
                "its scans",
                webstack.serial,
                code,
                scan_id,
            )
            return True
        if scan.state not in ("decided", "unconfirmed"):
            # The module says again what it has already said.
            return True
        granted = scan.verdict == "granted"
        opened = granted and code == RESULT_DONE
        scan.write(
            {
                "result_code": code,
                "state": "not_opened" if granted and not opened else "confirmed",
            }
        )
        if opened:
            event = scan._bc_user_event(
                "1", card=scan.card_id, person=scan.employee_id or scan.contact_id
            )
            scan.pass_event_id = event
            event._count_the_visit(scan.reader_id)
        elif code not in (RESULT_DONE, RESULT_TOO_LATE):
            _logger.error(
                "Barcode module %s could not carry out the answer to scan %s: result %s",
                webstack.serial,
                scan.id,
                code,
            )
            event = scan._bc_system_event(
                self.env._(
                    "The barcode module could not carry out an answer of Odoo "
                    "(result %s), so the door stayed shut. If it happens again, "
                    "update the firmware of the module.",
                    code,
                ),
                extra={"result": code},
            )
            scan.system_event_id = scan.system_event_id or event
        return True

    @api.model
    def _bc_expire(self, webstack=None):
        """A verdict nobody confirmed within the wait becomes unconfirmed: the
        door may or may not have opened, so no pass is written for it."""
        domain = [
            ("state", "=", "decided"),
            (
                "decided_at",
                "<",
                fields.Datetime.now() - timedelta(seconds=CONFIRMATION_WAIT_S),
            ),
        ]
        if webstack:
            domain.append(("webstack_id", "=", webstack.id))
        self.search(domain).write({"state": "unconfirmed"})

    @api.model
    def _cron_expire_unconfirmed(self):
        self._bc_expire()

    # ------------------------------------------------------------------
    # A scan that only reports history
    # ------------------------------------------------------------------
    def _bc_record_history(self):
        """Record an old scan from the module's memory: a pass, a refusal or a
        system event as the module reported it, never an answer.

        Whose card the code is, is written first, whatever the module made of
        it: that decides who may read the scan, and that the system event does
        not repeat the code (the module may be shared with another company)."""
        self.ensure_one()
        Validator = self.env["hr.rfid.barcode.validator"]
        fw_type = int(self.fw_type)
        action = {0: "1", 1: "2", 5: "2", 4: "4"}.get(fw_type)
        vals = {"state": "history"}
        card = Validator._bc_find_card(self.webstack_id, self.code, self.door_id)
        if card:
            self.write(self._bc_owner_vals(card, card.get_owner()))
        if fw_type == 3:
            vals["system_event_id"] = self._bc_clock_event().id
        elif action:
            receipt = RECEIPT_CODE.match(self.code or "")
            if fw_type == 0 and receipt and self.code_kind == "0":
                # A fiscal receipt shown at the reader: a pass of nobody in
                # particular, with the receipt on it.
                event = self._bc_user_event(
                    action,
                    more={
                        "fiscal_device": receipt.group(1),
                        "receipt": receipt.group(2),
                    },
                )
                vals["event_id"] = event.id
            elif card:
                event = self._bc_user_event(action, card=card)
                event._count_the_visit(self.reader_id)
                vals["event_id"] = event.id
            else:
                vals["system_event_id"] = self._bc_system_event(
                    self.env._("Could not find the card")
                ).id
        else:
            descriptions = {
                2: self.env._("The code is not known to the module"),
                6: self.env._("The code has the wrong length"),
                7: self.env._("The code has the wrong prefix or suffix"),
            }
            vals["system_event_id"] = self._bc_system_event(descriptions[fw_type]).id
        self.write(vals)
