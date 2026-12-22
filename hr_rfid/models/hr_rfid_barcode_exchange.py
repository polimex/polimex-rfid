"""The inbox of the barcode endpoint: one record per request of a module.

The request is written down BEFORE it is handled, in a savepoint of its own,
so that a request that cannot be handled is still kept as it came and can be
handled again (a button and a cron) - the module is answered "accepted" either
way and forgets what it sent. The handling of the request is in
:meth:`HrRfidBarcodeExchange._process`.
"""

import hashlib
import json
import logging
from datetime import timedelta

from odoo import api, exceptions, fields, models

from ..controllers import polimex
from .hr_rfid_barcode_scan import is_clock_set, unix_time, whole_number

_logger = logging.getLogger(__name__)

# Seconds within which a scan the module reports is still the one the person
# is waiting for at the reader (the firmware's own wait is 10 s).
QUICK_SCAN_WINDOW_S = 10
# A scan older than this opens nothing, also when the module says that somebody
# waits for it: nobody waits that long, so it is an old request sent again or a
# clock that is behind. The clocks may differ as much as Kerberos lets them (RFC 4120).
QUICK_SCAN_MAX_AGE_S = 300
# Dedup key slot reserved for barcode scans (a controller number is never negative).
BARCODE_CTRL_ID_NUM = -1
# ``ERROR_BAD_JSON_RECEIVED`` of the firmware: it could not read our answer.
MODULE_ERROR_BAD_ANSWER = 67
# Failed requests handled again by the cron, and how many times at most.
REPROCESS_BATCH = 50
REPROCESS_MAX_ATTEMPTS = 3
GC_UNLINK_LIMIT = 1000
# A module reads at most 2048 bytes of an answer (the firmware's buffer); stay under it.
REPLY_MAX_BYTES = 1900
# A code longer than this is told from its repeat by its digest: the index of
# the claims cannot hold a long text.
CLAIMED_CODE_MAX_CHARS = 100
# The same for its time: a claim keeps this many characters of it.
CLAIMED_TIME_MAX_CHARS = 20
# No reader port of a module gives a longer code (its buffer holds 6144 bytes).
CODE_MAX_CHARS = 8192
# Far past any clock; a bigger number cannot be taken from a time in seconds.
MAX_UNIX_TIME = 10**12
# What a module adds to an error it reports is kept up to this length.
ERROR_DETAIL_MAX_CHARS = 200


def compact_json(commands):
    """The commands as the module reads them: a bare JSON array, no spaces."""
    return json.dumps(commands, separators=(",", ":"))


def _clean_text(value):
    """What the module sent as text the database can hold: no zero bytes and
    no halves of a character (JSON lets both through)."""
    text = str(value or "").replace("\x00", "")
    return text.encode("utf-8", "replace").decode("utf-8")


def _dicts_of(value):
    """The objects of a list the module sent, and how many things in it cannot
    be read as one (something that is no list at all is one such thing)."""
    if value is None:
        return [], 0
    if not isinstance(value, list):
        return [], 1
    items = [item for item in value if isinstance(item, dict)]
    return items, len(value) - len(items)


class HrRfidBarcodeExchange(models.Model):
    _name = "hr.rfid.barcode.exchange"
    _inherit = "balloon.mixin"
    _description = "Barcode Exchange"
    _order = "id desc"
    _rec_name = "webstack_id"

    webstack_id = fields.Many2one(
        "hr.rfid.webstack",
        string="Module",
        required=True,
        index=True,
        ondelete="cascade",
        readonly=True,
        help="The module that sent the request.",
    )
    company_id = fields.Many2one(
        "res.company",
        string="Company",
        related="webstack_id.company_id",
        store=True,
        index=True,
        help="The company the module belongs to.",
    )
    received_at = fields.Datetime(
        string="Received at",
        required=True,
        index=True,
        readonly=True,
        default=fields.Datetime.now,
        help="When the request reached us.",
    )
    kind = fields.Selection(
        selection=[
            ("quick", "Scan asked at the reader"),
            ("batch", "Old scans"),
            ("results", "Answers of the module"),
            ("unknown", "Other"),
        ],
        required=True,
        default="unknown",
        readonly=True,
        help="What the request carried: a scan somebody is waiting for, old "
        "scans from the memory of the module, or the module reporting how "
        "it carried out our answers. Other: an error the module reported, "
        "or a request that is not handled yet.",
    )
    body = fields.Text(
        string="Request",
        readonly=True,
        groups="base.group_system",
        help="The request exactly as the module sent it, with its key left out. It "
        "holds the codes of everybody who scanned, also of the companies the module "
        "is shared with, so only the system administrator sees it.",
    )
    body_is_latin1 = fields.Boolean(
        string="Not UTF-8",
        readonly=True,
        help="The module sent characters that are not UTF-8 text; they were read "
        "as Latin-1.",
    )
    reply = fields.Text(
        readonly=True,
        help="What the module was answered.",
    )
    state = fields.Selection(
        selection=[
            ("received", "Received"),
            ("done", "Handled"),
            ("failed", "Failed"),
        ],
        required=True,
        default="received",
        index=True,
        readonly=True,
        help="Handled: the scans in it are recorded; the ones that could not be "
        "read, if any, are counted under Error.\n"
        "Failed: handling stopped with an error; the request is kept and "
        "can be handled again.",
    )
    error = fields.Text(
        readonly=True,
        help="What went wrong when the request was handled. The technical details "
        "are in the server log.",
    )
    attempts = fields.Integer(
        readonly=True,
        copy=False,
        help="How many times handling this request was tried again after it failed.",
    )
    scan_ids = fields.One2many(
        "hr.rfid.barcode.scan",
        "exchange_id",
        string="Scans",
        readonly=True,
        help="The scans this request carried.",
    )

    # ------------------------------------------------------------------
    # Handling
    # ------------------------------------------------------------------
    def _run(self, reprocess=False):
        """Handle the request and record the outcome. Returns the reply for the module.

        A failure of the handling leaves the request ``failed`` with the error,
        a system event of the module tells the people who look after it, and
        the module is answered with no commands: what it sent is kept here.
        A conflict of the database is not a failure of the request - it is
        raised for Odoo to run the whole request again.
        """
        self.ensure_one()
        # Also when a user who reads another language handles it again.
        self = self.with_env(self.webstack_id._bc_in_company_lang().env)
        try:
            with self.env.cr.savepoint():
                reply, unreadable = self._process(reprocess=reprocess)
        except polimex.RUN_AGAIN_ERRORS:
            raise
        except Exception:  # noqa: BLE001 - recorded on the request, which stays to be handled again
            # What broke is for the log only; the person on the screen is told
            # what to do, and the number to find it in the log by.
            _logger.exception(
                "Barcode request %s of module %s could not be handled",
                self.id,
                self.webstack_id.serial,
            )
            self.write(
                {
                    "state": "failed",
                    "attempts": self.attempts + (1 if reprocess else 0),
                    "error": self._bc_failure_text(),
                }
            )
            self._bc_tell_of_the_failure(reprocess)
            return []
        reply = self._bc_fit_reply(reply)
        error = False
        if unreadable:
            error = self.env._(
                "%s of the scans or answers in this request could not be read "
                "and are not recorded.",
                unreadable,
            )
        self.write({"state": "done", "error": error, "reply": compact_json(reply)})
        return reply

    def _bc_failure_text(self):
        """What the operator is told of a request that could not be handled."""
        return self.env._(
            "The request could not be handled. Handle it again; if it "
            "fails again, give your administrator its number: %s.",
            self.id,
        )

    def _bc_fit_reply(self, commands):
        """As many of the commands, from the first, as the module can read. The
        scan of a dropped one is never confirmed and becomes "Not confirmed"."""
        kept = list(commands)
        while kept and len(compact_json(kept)) > REPLY_MAX_BYTES:
            kept.pop()
        if len(kept) < len(commands):
            _logger.warning(
                "Barcode request %s of module %s: %s of its %s answers do not fit in "
                "one reply and are not sent",
                self.id,
                self.webstack_id.serial,
                len(commands) - len(kept),
                len(commands),
            )
        return kept

    def _bc_tell_of_the_failure(self, reprocess):
        """A system event of the module when its request fails, and one more when
        the attempts to handle it again are used up: the requests themselves
        are a technical screen few people open."""
        if not reprocess:
            description = self.env._(
                "A barcode request of this module could not be handled, and nobody was "
                "let in for it. It is kept and handled again by itself, up to %s times.",
                REPROCESS_MAX_ATTEMPTS,
            )
        elif self.attempts == REPROCESS_MAX_ATTEMPTS:
            description = self.env._(
                "A barcode request of this module could still not be handled after %s "
                "attempts, so its scans are not recorded. Ask your administrator to "
                "look into the cause and handle the request again from Barcode exchange.",
                REPROCESS_MAX_ATTEMPTS,
            )
        else:
            return
        try:
            with self.env.cr.savepoint():
                self.webstack_id._bc_tell(description, {"barcode_request": self.id})
        except polimex.RUN_AGAIN_ERRORS:
            raise
        except Exception:  # noqa: BLE001 - what broke may be the events themselves
            _logger.exception(
                "The failure of barcode request %s could not be told by a system event; "
                "the request itself is kept as failed",
                self.id,
            )

    def action_reprocess(self):
        """Handle a failed request again. The module was answered long ago, so
        its scans are recorded as history and no answer is given to them.

        Who may handle requests is asked once, here; the handling itself runs
        as it does when the module sends one, because it writes scans, events
        and readers nobody writes by hand. The requests themselves are read
        only for everybody: what is in one is handled as sent by its module."""
        if not self.env.su and not (
            self.env.user.has_group("hr_rfid.hr_rfid_group_manager")
            or self.env.user.has_group("base.group_system")
        ):
            raise exceptions.AccessError(
                self.env._(
                    "Only a manager of the access control can handle a request again. "
                    "Ask one to do it."
                )
            )
        self.check_access("read")
        failed = self.sudo().filtered(lambda e: e.state == "failed")
        for exchange in failed:
            exchange._run(reprocess=True)
        still_failed = failed.filtered(lambda e: e.state == "failed")
        if still_failed:
            action = self.balloon_warning(
                self.env._("The request could not be handled this time either"),
                still_failed[0]._bc_failure_text(),
                sticky=True,
            )
        else:
            action = self.balloon_success(
                self.env._("The request is handled"),
                self.env._("Its scans are recorded. No door was opened for them."),
            )
        # Shows the form again as it is now.
        action["params"]["next"] = {"type": "ir.actions.act_window_close"}
        return action

    @api.model
    def _cron_reprocess_failed(self):
        """Handle the failed requests again, each one kept as soon as it is
        done: a conflict or the end of the time takes back none of the others."""
        failed = self.search(
            [
                ("state", "=", "failed"),
                ("attempts", "<", REPROCESS_MAX_ATTEMPTS),
            ],
            limit=REPROCESS_BATCH,
            order="id",
        )
        cron = self.env["ir.cron"]
        cron._commit_progress(remaining=len(failed))
        for exchange in failed:
            try:
                with self.env.cr.savepoint():
                    # Somebody may have handled or deleted it since the search.
                    if exchange.exists() and exchange.state == "failed":
                        exchange._run(reprocess=True)
            except polimex.RUN_AGAIN_ERRORS as error:
                # Not a failure of the request, so it is not counted as an
                # attempt; raised, it would count as one of the whole action.
                _logger.warning(
                    "Barcode request %s is handled at the next run, the same records "
                    "were changed at the same time: %s",
                    exchange.id,
                    error,
                )
            if not cron._commit_progress(processed=1):
                # Out of time: the scheduler runs the rest right after.
                break

    def _process(self, reprocess=False):
        """What the request says: the module's answers first, then the scans.

        :param reprocess: the request is handled again after a failure; no
            scan of it is answered, because nobody is waiting at the reader
        :return: ``(commands, unreadable)``: the commands for the module - only
            a scan somebody waits for gets one, an answer to ``results`` never
            does - and how many scans or answers could not be read
        """
        self.ensure_one()
        webstack = self.webstack_id
        Scan = self.env["hr.rfid.barcode.scan"]
        data = json.loads(self.body)
        results, bad_results = _dicts_of(data.get("results"))
        events, bad_events = _dicts_of(data.get("events"))
        unreadable = bad_results + bad_events
        for result in results:
            if not Scan._bc_apply_result(webstack, result):
                unreadable += 1
        Scan._bc_expire(webstack)
        if "err" in data:
            self._bc_report_module_error(data)
        reply = []
        for event in events:
            said = self._bc_read_event(event)
            if said is None:
                unreadable += 1
                continue
            command = self._bc_scan_of(said, len(events), reprocess)
            if command:
                reply.append(command)
        if reply:
            self.kind = "quick"
        elif events:
            self.kind = "batch"
        elif results:
            self.kind = "results"
        else:
            self.kind = "unknown"
        if unreadable:
            webstack._bc_tell(
                self.env._(
                    "Some of what the barcode module sent could not be read and is not "
                    "recorded. Update the firmware of the module; if it happens again, "
                    "tell your administrator."
                ),
                {"barcode_request": self.id, "unreadable": unreadable},
            )
        return reply, unreadable

    def _bc_report_module_error(self, data):
        """The module reports an error of its own: a system event of the module,
        so that whoever looks after it sees it without opening the requests."""
        self.ensure_one()
        error = data.get("err")
        if error == MODULE_ERROR_BAD_ANSWER:
            description = self.env._(
                "The barcode module could not read the answer of Odoo"
            )
        else:
            description = self.env._(
                "The barcode module reported error %s", _clean_text(error)[:50] or "0"
            )
        self.webstack_id._bc_tell(
            description,
            {
                name: _clean_text(data[name])[:ERROR_DETAIL_MAX_CHARS]
                for name in ("err", "additional_info")
                if name in data
            },
        )

    def _bc_read_event(self, event):
        """What one scan of the request says, or None when it cannot be read."""
        self.ensure_one()
        try:
            event_type = whole_number(event.get("type"))
            if not 0 <= event_type <= 7:
                raise ValueError(event_type)
            where = whole_number(event.get("where") or 0)
            if not 0 <= where <= 2:
                raise ValueError("a module has the reader ports 0, 1 and 2")
            timestamp = whole_number(event.get("timestamp") or 0)
            code_kind = whole_number(event.get("bc_t") or 0)
            scanned_at = self.env["hr.rfid.barcode.scan"]._bc_module_time(
                timestamp, self.received_at
            )
            raw_code = _clean_text(event.get("data"))
            code = _clean_text(event.get("code")) or raw_code
            if not code:
                raise ValueError("no code at all")
            if max(len(raw_code), len(code)) > CODE_MAX_CHARS:
                raise ValueError("a code longer than any reader gives")
        except (TypeError, ValueError, OverflowError, OSError):
            # The code opens a door for whoever shows it: never to the log.
            _logger.warning(
                "Barcode module %s sent a scan that cannot be read (type %s, a code of "
                "%s characters); request %s",
                self.webstack_id.serial,
                event["type"] if isinstance(event.get("type"), int) else "unreadable",
                len(_clean_text(event.get("code") or event.get("data"))),
                self.id,
            )
            return None
        # ``data`` is the scan as read; ``code`` (quick events of type 2 and 6, and
        # of type 3 from newer software that finds its prefix) the scan without its
        # prefix and suffix. A scan kept in the module's memory comes back with
        # ``data`` already without them and no ``code``,
        # so the code without the prefix is the one the scan is known by.
        return {
            "type": event_type,
            "where": where,
            "timestamp": timestamp,
            "scanned_at": scanned_at,
            "code_kind": str(code_kind) if code_kind in (1, 2) else "0",
            "raw_code": raw_code,
            "code": code,
            "quick": event["q"] == 1 if "q" in event else None,
            # What the module keeps comes back with this field and 0 in it;
            # firmware 1.66 and 1.69 send a scan at once without the field.
            "may_be_kept": "bc_t" in event and not code_kind,
        }

    def _bc_is_quick(self, said, count):
        """Whether somebody is waiting at the reader for the answer to this scan.

        A firmware that tells (``q``) is believed. Older firmware does not, so
        the rule is the one of the contract: a lone scan of a code the module
        could not check (unknown, wrong length, wrong prefix) that was seconds
        old when it reached us, or of a module whose clock is not set. A scan
        with port 0 comes from the memory of the module: a scan asked at the
        reader names the reader, 1 or 2. Some builds name the reader of a kept
        scan too; one with no time would open the door later, with nobody at it,
        so it is taken for a kept one unless it cannot be.
        """
        self.ensure_one()
        if said["quick"] is not None:
            return said["quick"]
        if count != 1 or not said["where"]:
            return False
        if said["type"] == 3:
            return not said["may_be_kept"]
        return (
            said["type"] in (2, 6, 7) and abs(self._bc_age(said)) <= QUICK_SCAN_WINDOW_S
        )

    def _bc_age(self, said):
        """How many seconds old the scan was when it reached us. The time comes
        from outside and may be a number no date has."""
        said_at = max(-MAX_UNIX_TIME, min(said["timestamp"], MAX_UNIX_TIME))
        return unix_time(self.received_at) - said_at

    def _bc_is_too_old_to_open(self, said):
        """Whether the clock of the module says that this scan is an old one. A
        clock that is not set says nothing."""
        return is_clock_set(said["timestamp"], self.received_at) and (
            self._bc_age(said) > QUICK_SCAN_MAX_AGE_S
        )

    def _bc_seen_before(self, said):
        """Whether this scan is already recorded: the module sends it again when
        our answer is lost, and keeps the one it stopped waiting for.

        A module that says its clock is not set (type 3, or the time 0) may give
        every scan the same time, so nothing tells a new scan from a repeated one:
        each is recorded. A repeat then does no harm, while a scan taken for a
        repeat would be lost. Any other time is the module's own, also one that
        cannot be true: the repeat brings the same.

        The scan itself is looked for first, because the claims are deleted after
        a few days (a scan with a time that cannot be true was given another, so only
        its claim is there); the claim settles two requests handled at the same
        moment."""
        if not said["timestamp"] or said["type"] == 3:
            return False
        code = said["code"]
        credible = is_clock_set(said["timestamp"], self.received_at)
        if credible and self.env["hr.rfid.barcode.scan"].search_count(
            [
                ("webstack_id", "=", self.webstack_id.id),
                ("scanned_at", "=", said["scanned_at"]),
                ("fw_type", "=", str(said["type"])),
                ("code", "=", code),
            ],
            limit=1,
        ):
            return True
        if len(code) > CLAIMED_CODE_MAX_CHARS:
            code = hashlib.sha256(code.encode()).hexdigest()
        moment = str(said["timestamp"])
        if len(moment) > CLAIMED_TIME_MAX_CHARS:
            moment = hashlib.sha256(moment.encode()).hexdigest()[
                :CLAIMED_TIME_MAX_CHARS
            ]
        return not self.env["hr.rfid.ws.dedup"]._claim(
            self.webstack_id,
            BARCODE_CTRL_ID_NUM,
            0,
            moment,
            "bc|%s|%s" % (said["type"], code),
        )

    def _bc_scan_of(self, said, count, reprocess):
        """Record one scan of the request, unless it was recorded before.
        Returns the command that answers it, None unless it is answered."""
        self.ensure_one()
        webstack = self.webstack_id
        Scan = self.env["hr.rfid.barcode.scan"]
        if self._bc_seen_before(said):
            _logger.info(
                "Barcode scan again from module %s: already recorded", webstack.serial
            )
            return None
        # A quick event names the reader (1, 2); a scan from the module's
        # memory names the port (0 = UART0 = reader 1, 2 = UART2 = reader 2),
        # as firmware 1.66 does; an older 2.0 build sent the reader there too.
        # Only port 0 differs from its reader.
        reader = webstack._bc_reader(said["where"] or 1)
        quick = self._bc_is_quick(said, count) and not reprocess
        if quick and self._bc_is_too_old_to_open(said):
            quick = False
            webstack._bc_tell(
                self.env._(
                    "Nobody was let in for a scan more than %s minutes old. Check the "
                    "clock of the module: when it is behind, no code opens the door.",
                    QUICK_SCAN_MAX_AGE_S // 60,
                ),
                {"barcode_request": self.id},
            )
        code, raw_code = said["code"], said["raw_code"]
        scan = Scan.create(
            {
                "exchange_id": self.id,
                "webstack_id": webstack.id,
                "reader_id": reader.id,
                "door_id": reader.door_ids[:1].id,
                "scanned_at": said["scanned_at"],
                "code": code,
                "raw_code": raw_code if raw_code != code else False,
                "fw_type": str(said["type"]),
                "code_kind": said["code_kind"],
                "is_quick": quick,
            }
        )
        if not quick:
            scan._bc_record_history()
            return None
        # When the clock of the module is not set, the answer is given by the
        # time of Odoo, and the operator is told the clock needs setting.
        clock_event = scan._bc_clock_event() if said["type"] == 3 else None
        validator, verdict = self.env["hr.rfid.barcode.validator"]._bc_decide(scan)
        command = scan._bc_give_verdict(validator, verdict)
        if clock_event and not scan.system_event_id:
            scan.system_event_id = clock_event
        return command

    # ------------------------------------------------------------------
    # Retention
    # ------------------------------------------------------------------
    @api.autovacuum
    def _gc_barcode_exchanges(self):
        """Delete the requests (and their scans) older than the event life time
        of their company, like the access events they produced. Those of a module
        of no company are kept as long as a new company keeps its events."""
        deleted = 0
        has_more = False
        Company = self.env["res.company"]
        lifetimes = [
            (company.id, company.event_lifetime) for company in Company.search([])
        ]
        by_default = Company.default_get(["event_lifetime"]).get("event_lifetime")
        if by_default:
            lifetimes.append((False, by_default))
        for company_id, days in lifetimes:
            cutoff = fields.Datetime.now() - timedelta(days=int(days))
            old = self.sudo().search(
                [
                    ("company_id", "=", company_id),
                    ("received_at", "<", cutoff),
                ],
                limit=GC_UNLINK_LIMIT,
            )
            deleted += len(old)
            has_more = has_more or len(old) == GC_UNLINK_LIMIT
            old.unlink()
        return deleted, has_more
