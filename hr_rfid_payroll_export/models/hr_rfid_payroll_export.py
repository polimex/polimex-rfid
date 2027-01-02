import base64
import hashlib
import io
import logging
import os
import posixpath
import secrets
import shutil
import tempfile
from contextlib import contextmanager
from datetime import UTC, datetime, time, timedelta
from zoneinfo import ZoneInfo

from odoo import api, fields, models
from odoo.exceptions import UserError, ValidationError
from odoo.sql_db import PG_CONCURRENCY_EXCEPTIONS_TO_RETRY
from odoo.tools.binary import BinaryBytes

_logger = logging.getLogger(__name__)

# Seconds the SFTP server may take to answer at each stage (connection,
# greeting, login) before the delivery gives up with a clear message.
SFTP_TIMEOUT = 10
# Fields of hr.employee a payroll system may know a person by, in the order
# they are offered. One that is not installed (registration_number comes with
# the payroll app of Odoo Enterprise) is simply not offered.
EMPLOYEE_IDENTIFIER_FIELDS = ("registration_number", "identification_id", "barcode")
CARD_IDENTIFIER = "card"
# Event code of a pass the controller let through (hr_rfid action_selection);
# the attendance of the set is built from the same code.
GRANTED = "1"
SOURCES = ("passes", "attendance")
# The most whole days a file may reach back: a year. Every file reads all the
# passes of its days again, so a mistyped number must not make it read years.
MAX_DAYS_BACK = 366


def error_reason(error):
    """The reason of an error in a person's message: the system's own text.

    EOFError() (paramiko's answer when the server closes the connection) has no
    text: then its kind says what happened.
    """
    return getattr(error, "strerror", None) or str(error) or type(error).__name__


def sftp_errors():
    """What an SFTP call raises when the server or the connection fails.

    Called only once a session was opened, so the library is there. EOFError is
    paramiko's answer when the server closes the connection.
    """
    # Imported here on purpose: the module installs without the library.
    import paramiko

    return (paramiko.SSHException, OSError, EOFError)


def clean_host(host):
    """An SFTP server address as it is connected to: without spaces around it."""
    return (host or "").strip()


def sftp_host_problem(host):
    """Why a server address cannot be looked up, or False.

    The name is turned into what the network looks up (IDNA) the way the
    connection does it (socket.getaddrinfo): an empty part ('sftp..example.com')
    or a part longer than 63 characters is refused there.
    """
    try:
        clean_host(host).encode("idna")
    except UnicodeError as error:
        return str(error)
    return False


def host_key_fingerprint(key):
    """A server key as OpenSSH prints it (ssh-keygen -lf): type and SHA256."""
    digest = base64.b64encode(hashlib.sha256(key.asbytes()).digest()).decode()
    return f"{key.get_name()} SHA256:{digest.rstrip('=')}"


class HostKeyChanged(Exception):
    """The SFTP server showed another key than the one the export trusts."""

    def __init__(self, seen):
        super().__init__(seen)
        self.seen = seen


class HostKeyRefused(UserError):
    """Nothing was sent: the server's key is not the trusted one (it is kept
    on the export as the offered key, to be compared and trusted by a person)."""


def notify_then_reload(title, message, kind="success"):
    """A notification, then the form reloaded to show what the action changed."""
    return {
        "type": "ir.actions.client",
        "tag": "display_notification",
        "params": {
            "title": title,
            "message": message,
            "type": kind,
            # A problem stays until it is read; good news goes by itself.
            "sticky": kind != "success",
            "next": {"type": "ir.actions.client", "tag": "soft_reload"},
        },
    }


class PinnedHostKeyPolicy:
    """paramiko's MissingHostKeyPolicy (paramiko/client.py) for one trusted key.

    No known_hosts file is loaded, so paramiko asks this policy about the key of
    every connection. With no key trusted yet (the first set-up of this
    server), the key is accepted and kept in ``seen`` - the export stores it
    only after the work succeeded. Once a key is trusted, any other key stops
    the connection before the login.
    """

    def __init__(self, trusted):
        self.trusted = trusted
        self.seen = None

    def missing_host_key(self, client, hostname, key):
        self.seen = host_key_fingerprint(key)
        if self.trusted and self.seen != self.trusted:
            raise HostKeyChanged(self.seen)


class HrRfidPayrollExport(models.Model):
    _name = "hr.rfid.payroll.export"
    _inherit = "mail.thread"
    _description = "Payroll export profile"
    _order = "name, id"

    name = fields.Char(
        required=True,
        tracking=True,
        help="What this export is called in the list, e.g. the payroll system "
        "and the site it serves: 'HeRMeS - head office'.",
    )
    company_id = fields.Many2one(
        "res.company",
        required=True,
        index=True,
        default=lambda self: self.env.company,
        help="The file holds the passes through the doors of this company - the "
        "doors of its access control modules - or the attendance of its "
        "employees. It cannot be changed once the export has made a file.",
    )
    target = fields.Selection(
        selection=[],
        string="Payroll system",
        required=True,
        tracking=True,
        help="The payroll system that reads the file. It decides the file's "
        "name, its layout and what it takes - passes or attendance. Each "
        "system comes with its own module.",
    )
    source = fields.Selection(
        selection=[
            ("passes", "Passes through the doors"),
            ("attendance", "Attendance by day"),
        ],
        string="What is exported",
        required=True,
        compute="_compute_source",
        store=True,
        readonly=False,
        precompute=True,
        tracking=True,
        help="Passes: every entry and exit through a reader with a direction, "
        "only when the door let the person through. Attendance: one line per "
        "person and day with the first arrival and the last departure. Some "
        "payroll systems take only one of the two.",
    )
    days_back = fields.Integer(
        string="Days back",
        required=True,
        default=3,
        tracking=True,
        help="How many whole days before today go into the file, together with "
        "today so far. With 3, a file made on the 7th holds the 4th, 5th and "
        "6th and the 7th until the moment it is made. From 1 to 366. Each "
        "person's day is counted in their own time zone. When the daily file "
        "was not handed over for longer, the next one starts from the last day "
        "handed over, but not from before the export was switched on.",
    )
    employee_identifier = fields.Selection(
        selection="_selection_employee_identifier",
        string="Person is known by",
        required=True,
        tracking=True,
        help="Which number of the person the payroll system knows them by. A "
        "person who has no such number is left out of the file and named in "
        "the run, so it can be filled in.",
    )
    delivery = fields.Selection(
        selection=[
            ("download", "Keep for download"),
            ("folder", "Folder on the server"),
            ("sftp", "SFTP server"),
        ],
        required=True,
        default="download",
        tracking=True,
        help="Where the file goes after it is made. Keep for download: it stays "
        "only on the run. Folder: written into a folder on the server Odoo "
        "runs on, e.g. a folder the payroll server shares. SFTP: sent to the "
        "payroll system's SFTP server. Every run keeps its file either way.",
    )
    folder_path = fields.Char(
        string="Folder",
        tracking=True,
        # Carried into a copy by copy_data/copy: a manager's Duplicate keeps the
        # administrator's folder without being able to set one.
        copy=False,
        groups="base.group_system",
        help="Full path of the folder on the Odoo server the file is written "
        "into. The folder must exist and Odoo must be allowed to write there; "
        "the file in it is replaced on every run. Only an administrator of the "
        "system can set it, because it is a place on the server itself.",
    )
    folder_path_display = fields.Char(
        string="Folder on the server",
        compute="_compute_folder_path_display",
        help="The folder on the Odoo server the file is written into. Only an "
        "administrator of the system can change it.",
    )
    sftp_host = fields.Char(
        string="SFTP server",
        tracking=True,
        help="Address of the payroll system's SFTP server, as its "
        "administrator gave it.",
    )
    sftp_port = fields.Integer(
        string="SFTP port",
        default=22,
        help="Port of the SFTP server; 22 unless its administrator said otherwise.",
    )
    sftp_user = fields.Char(
        string="SFTP user",
        tracking=True,
        help="User name for the SFTP server.",
    )
    sftp_password = fields.Char(
        string="SFTP password",
        groups="hr_rfid.hr_rfid_group_manager",
        help="Password of the SFTP user. Only access control managers can see "
        "or change it.",
    )
    sftp_path = fields.Char(
        string="SFTP folder",
        tracking=True,
        help="Folder on the SFTP server the file goes into, written with "
        "forward slashes. Empty means the folder the user lands in.",
    )
    sftp_host_key = fields.Char(
        string="Trusted server key",
        readonly=True,
        copy=False,
        tracking=True,
        help="The SFTP server's key, remembered at the first delivery or test "
        "that worked. Odoo sends the file only to a server that shows this "
        "key, so no other machine can pose as it.",
    )
    sftp_host_key_offered = fields.Char(
        string="Key the server shows now",
        readonly=True,
        copy=False,
        tracking=True,
        help="Another key than the trusted one, shown by the SFTP server at the "
        "last delivery or test; nothing was sent to it. Compare it with the key "
        "the server's administrator gives you. Only when they match, press "
        "'Trust the new server key'.",
    )
    auto_run = fields.Boolean(
        string="Run every day",
        tracking=True,
        help="Make and deliver the file once a day, at the hour below. When off, "
        "a file is made only with 'Generate now'.",
    )
    run_hour = fields.Float(
        string="At",
        default=6.0,
        tracking=True,
        help="Hour of the day the daily file is made, in the company's time "
        "zone. The schedule checks every hour, so the file is made within the "
        "hour after this time, once a day.",
    )
    run_ids = fields.One2many(
        "hr.rfid.payroll.export.run",
        "profile_id",
        string="Runs",
        help="Every file this export has made, newest first, with what "
        "happened to its delivery.",
    )
    run_count = fields.Integer(
        compute="_compute_last_run",
        help="How many files this export has made.",
    )
    last_run_id = fields.Many2one(
        "hr.rfid.payroll.export.run",
        string="Last run",
        compute="_compute_last_run",
        help="The most recent file this export made.",
    )
    # Read off last_run_id in the same compute, not as related fields: a
    # related path through a non-stored compute cannot be recomputed by the ORM.
    last_run_state = fields.Selection(
        selection=lambda self: (
            self.env["hr.rfid.payroll.export.run"]
            ._fields["state"]
            ._description_selection(self.env)
        ),
        string="Last run result",
        compute="_compute_last_run",
        help="What happened with the most recent file: delivered, made but not "
        "delivered, or not made at all.",
    )
    last_run_started = fields.Datetime(
        string="Last run at",
        compute="_compute_last_run",
        help="When the most recent file was made.",
    )
    last_run_message = fields.Text(
        string="Last run problem",
        compute="_compute_last_run",
        help="What went wrong with the most recent file, if anything.",
    )

    @api.constrains("days_back")
    def _check_days_back(self):
        for profile in self:
            if not 1 <= profile.days_back <= MAX_DAYS_BACK:
                raise ValidationError(
                    self.env._(
                        "Days back must be from 1 to %(most)s (export %(export)s).",
                        most=MAX_DAYS_BACK,
                        export=profile.name,
                    )
                )

    @api.constrains("run_hour")
    def _check_run_hour(self):
        for profile in self:
            if not 0 <= profile.run_hour < 24:
                raise ValidationError(
                    self.env._(
                        "The hour of the daily run must be between 00:00 and "
                        "23:59 (export %s).",
                        profile.name,
                    )
                )

    @api.constrains("target", "source")
    def _check_source_allowed(self):
        labels = dict(self._fields["source"]._description_selection(self.env))
        for profile in self:
            if profile.source not in profile._allowed_sources():
                raise ValidationError(
                    self.env._(
                        "%(system)s does not take %(what)s. Choose another "
                        "'What is exported'.",
                        system=profile._target_label(),
                        what=labels.get(profile.source, profile.source),
                    )
                )

    @api.constrains("delivery", "folder_path", "sftp_host", "sftp_user", "sftp_port")
    def _check_delivery_settings(self):
        for profile in self:
            if (
                profile.delivery == "folder"
                and not (profile.sudo().folder_path or "").strip()
            ):
                raise ValidationError(
                    self.env._(
                        "Fill in the folder the file is written into (export %s). "
                        "Only an administrator of the system can set it.",
                        profile.name,
                    )
                )
            if profile.delivery == "sftp":
                if (
                    not clean_host(profile.sftp_host)
                    or not (profile.sftp_user or "").strip()
                ):
                    raise ValidationError(
                        self.env._(
                            "Fill in the SFTP server and the SFTP user (export %s).",
                            profile.name,
                        )
                    )
                if not 0 < profile.sftp_port < 65536:
                    raise ValidationError(
                        self.env._(
                            "The SFTP port must be a number from 1 to 65535 "
                            "(export %s).",
                            profile.name,
                        )
                    )
                host_problem = sftp_host_problem(profile.sftp_host)
                if host_problem:
                    raise ValidationError(profile._sftp_address_refusal(host_problem))

    def _sftp_address_refusal(self, reason):
        """What to tell about an SFTP server address that cannot be looked up."""
        self.ensure_one()
        return self.env._(
            "%(server)s cannot be the address of a server (%(reason)s). Correct "
            "the SFTP server of the export %(export)s as its administrator gave "
            "it, e.g. sftp.example.com.",
            server=clean_host(self.sftp_host),
            reason=reason,
            export=self.name,
        )

    def _sftp_server(self):
        """The SFTP server as it is connected to and named: (address, port)."""
        self.ensure_one()
        return clean_host(self.sftp_host), self.sftp_port

    @api.model
    def _selection_employee_identifier(self):
        employee_fields = self.env["hr.employee"]._fields
        options = [
            (name, employee_fields[name]._description_string(self.env))
            for name in EMPLOYEE_IDENTIFIER_FIELDS
            if name in employee_fields
        ]
        options.append((CARD_IDENTIFIER, self.env._("RFID card number")))
        return options

    def _compute_folder_path_display(self):
        for profile in self:
            profile.folder_path_display = profile.sudo().folder_path

    def copy_data(self, default=None):
        vals_list = super().copy_data(default=default)
        may_set_folder = self._has_field_access(self._fields["folder_path"], "write")
        if may_set_folder and (not default or "folder_path" not in default):
            for profile, vals in zip(self, vals_list, strict=True):
                vals["folder_path"] = profile.sudo().folder_path
        for profile, vals in zip(self, vals_list, strict=True):
            # The copy talks to the same server: it trusts the same key, never
            # the first one it is shown. Another server learns its own (write()).
            same_server = (
                clean_host(vals.get("sftp_host")),
                vals.get("sftp_port"),
            ) == profile._sftp_server()
            if same_server and "sftp_host_key" not in (default or {}):
                vals["sftp_host_key"] = profile.sftp_host_key
        return vals_list

    def copy(self, default=None):
        """Duplicate; the copy keeps the folder the administrator set.

        Only an administrator of the system may set a folder, so the copy of an
        access control manager is created with the right to it - after the
        manager's own rights to read the original and to create an export are
        checked. A copy with values of its own goes the ordinary way.
        """
        if default or self.env.su:
            return super().copy(default)
        self.check_access("read")
        self.browse().check_access("create")
        return super(HrRfidPayrollExport, self.sudo()).copy().with_env(self.env)

    def write(self, vals):
        if "company_id" in vals:
            made = self.filtered(
                lambda p: p.run_ids and p.company_id.id != vals["company_id"]
            )
            if made:
                raise UserError(
                    self.env._(
                        "The export %s has already made files for its company, so "
                        "its company cannot change. Make a new export for the "
                        "other company.",
                        made[0].name,
                    )
                )
        # A trusted key belongs to one server: another address or port is
        # another server, whose key is learnt anew at its first delivery.
        moved = self.browse()
        if {"sftp_host", "sftp_port"} & vals.keys() and "sftp_host_key" not in vals:
            moved = self.filtered(
                lambda p: (
                    p._sftp_server()
                    != (
                        clean_host(vals.get("sftp_host", p.sftp_host)),
                        vals.get("sftp_port", p.sftp_port),
                    )
                )
            )
        result = super().write(vals)
        if moved:
            moved.write({"sftp_host_key": False, "sftp_host_key_offered": False})
        return result

    @api.ondelete(at_uninstall=True)
    def _unlink_runs_with_their_files(self):
        """The runs of a deleted export go with their files.

        The database would delete the runs by itself (ondelete cascade), but
        not their files: those are attachments, deleted only when the runs are
        deleted as records. Also when the module of a payroll system is removed.
        """
        self.sudo().run_ids.unlink()

    @api.depends("target")
    def _compute_source(self):
        for profile in self:
            allowed = profile._allowed_sources()
            if profile.source not in allowed:
                profile.source = allowed[0]

    @api.depends("run_ids.state", "run_ids.started", "run_ids.message")
    def _compute_last_run(self):
        runs = self.env["hr.rfid.payroll.export.run"]
        groups = runs._read_group(
            [("profile_id", "in", self.ids)],
            groupby=["profile_id"],
            aggregates=["__count", "id:max"],
        )
        by_profile = {
            profile.id: (count, last_id) for profile, count, last_id in groups
        }
        for profile in self:
            count, last_id = by_profile.get(profile.id, (0, False))
            last_run = runs.browse(last_id)
            profile.run_count = count
            profile.last_run_id = last_run
            profile.last_run_state = last_run.state
            profile.last_run_started = last_run.started
            profile.last_run_message = last_run.message

    # ------------------------------------------------------------------
    # Hooks a payroll system's module overrides (call super() otherwise)
    # ------------------------------------------------------------------

    def _allowed_sources(self):
        """What this profile's payroll system can take, in order of preference."""
        return list(SOURCES)

    def _build_file(self, rows):
        """Turn the rows into the payroll system's file.

        :param rows: list of dicts made by ``_rows_<source>`` with ``identifier``
            added; sorted by local time (passes) or by day (attendance)
        :return: (content as bytes, file name)
        """
        self.ensure_one()
        raise UserError(
            self.env._(
                "No file layout is installed for %s. Install the module of this "
                "payroll system.",
                self._target_label(),
            )
        )

    def _identifier_problem(self, value):
        """Why a person cannot go into the file with this number, or False."""
        self.ensure_one()
        if not value:
            return self.env._("has no %s", self._identifier_label())
        return False

    # ------------------------------------------------------------------
    # Labels and time
    # ------------------------------------------------------------------

    def _target_label(self):
        self.ensure_one()
        selection = dict(self._fields["target"]._description_selection(self.env))
        return selection.get(self.target, self.target or "")

    def _identifier_label(self):
        self.ensure_one()
        selection = dict(
            self._fields["employee_identifier"]._description_selection(self.env)
        )
        return selection.get(self.employee_identifier, self.employee_identifier)

    def _profile_tz(self):
        """The zone the company's days are counted in: the one of the company.

        Without it, the zone of the company's own contact, then UTC
        - never the zone of whoever presses the button or of the scheduler's
        user, so the same export counts the same days for everyone. The daily
        hour and "today" of the schedule are read here. The days of each person
        in the file are read in their own zone (_employee_tz).
        """
        self.ensure_one()
        company = self.company_id
        return ZoneInfo(company.tz or company.partner_id.tz or "UTC")

    @staticmethod
    def _employee_tz(employee):
        """A person's own zone - the rule of the whole set (hr.employee._local_tz)."""
        return ZoneInfo(employee._local_tz())

    def _local_now(self):
        now = fields.Datetime.now().replace(tzinfo=UTC)
        return now.astimezone(self._profile_tz())

    def _period(self):
        """The days the file covers: ``days_back`` whole days and today."""
        self.ensure_one()
        today = self._local_now().date()
        return today - timedelta(days=self.days_back), today

    def _scheduled_period(self):
        """The days of the daily file: none is lost to a stop of the schedule.

        From the last day of the last file the schedule handed over, when that
        is before the usual first day - that day was not over then. A file made
        by hand does not count here: it holds the usual days only, and made
        after a longer stop it would hide the ones before them.

        While nothing was handed over yet, from the first day of the files
        that failed. The days before the schedule was switched on are not of
        it: counted as for a file made at that moment.
        """
        self.ensure_one()
        usual_from, date_to = self._period()
        runs = self.env["hr.rfid.payroll.export.run"].sudo()
        by_the_schedule = [("profile_id", "=", self.id), ("scheduled", "=", True)]
        handed_over = runs.search(
            [*by_the_schedule, ("state", "=", "done")],
            order="period_to desc",
            limit=1,
        )
        owed_from = (
            handed_over.period_to
            or runs.search(
                [*by_the_schedule, ("period_from", "!=", False)],
                order="period_from",
                limit=1,
            ).period_from
            or usual_from
        )
        switched_on = self._switched_on_at()
        if switched_on:
            day = self._to_local(switched_on, self._profile_tz()).date()
            owed_from = max(owed_from, day - timedelta(days=self.days_back))
        return min(usual_from, owed_from), date_to

    def _switched_on_at(self):
        """When 'Run every day' was last switched on, by the chatter.

        :return: naive UTC datetime, or False - on since the export was made
        """
        self.ensure_one()
        change = (
            self.env["mail.tracking.value"]
            .sudo()
            .search(
                [
                    ("mail_message_id.model", "=", self._name),
                    ("mail_message_id.res_id", "=", self.id),
                    ("field_id.name", "=", "auto_run"),
                    ("new_value_integer", "=", 1),
                ],
                order="id desc",
                limit=1,
            )
        )
        return change.mail_message_id.date

    @staticmethod
    def _query_window(date_from, date_to):
        """UTC moments wide enough for every zone; rows are cut per person after."""
        start = datetime.combine(date_from - timedelta(days=1), time.min)
        end = datetime.combine(date_to + timedelta(days=2), time.min)
        return start, end

    @staticmethod
    def _to_local(moment, tz):
        return moment.replace(tzinfo=UTC).astimezone(tz).replace(tzinfo=None)

    # ------------------------------------------------------------------
    # Rows
    # ------------------------------------------------------------------

    def _collect_rows(self, date_from, date_to):
        self.ensure_one()
        if self.source == "passes":
            return self._rows_passes(date_from, date_to)
        return self._rows_attendance(date_from, date_to)

    def _rows_passes(self, date_from, date_to):
        """Granted passes of people through the company's doors, in local time.

        The company of a pass is the company of the door it happened at - its
        reader's module (the path hr_rfid itself deletes old events by: the one
        of the controller, or the module whose own barcode reader it is), not
        the person's employer of today. The direction is the set's own rule
        (hr.rfid.event.user._direction: the reader's type, or the work code at
        a reader that asks for one); a pass whose direction cannot be told is
        left out.

        Read as superuser on purpose: the file is the company's, and a
        department rule of the person who presses the button must not cut it.
        The company is filtered explicitly. Archived people are included - a
        person who left yesterday still worked the days before.
        """
        self.ensure_one()
        start, end = self._query_window(date_from, date_to)
        events = (
            self.env["hr.rfid.event.user"]
            .sudo()
            .with_context(active_test=False)
            .search(
                [
                    ("event_action", "=", GRANTED),
                    ("employee_id", "!=", False),
                    "|",
                    (
                        "reader_id.controller_id.webstack_id.company_id",
                        "=",
                        self.company_id.id,
                    ),
                    (
                        "reader_id.barcode_webstack_id.company_id",
                        "=",
                        self.company_id.id,
                    ),
                    ("event_time", ">=", start),
                    ("event_time", "<", end),
                ],
                order="event_time, id",
            )
        )
        rows = []
        for event in events:
            employee = event.employee_id
            local = self._to_local(event.event_time, self._employee_tz(employee))
            if not date_from <= local.date() <= date_to:
                continue
            direction = event._direction()
            if not direction:
                continue
            rows.append(
                {
                    "employee": employee,
                    "card": event.card_id,
                    "time": local,
                    "direction": direction,
                }
            )
        rows.sort(
            key=lambda row: (
                row["time"],
                row["employee"].name or "",
                row["employee"].id,
            )
        )
        return rows

    def _rows_attendance(self, date_from, date_to):
        """One row per person and day of work: first arrival, last departure, hours.

        The day is the one the attendance of the set gives the stay
        (hr.employee._day_of_a_stay): the local day of the check-in, or the day
        of the daily figures where they are installed. The arrival may then
        carry the date before it - in at 23:50 for a shift from midnight. The
        hours core's time rules cut off a stay are of the day it began.
        """
        self.ensure_one()
        start, end = self._query_window(date_from, date_to)
        attendances = (
            self.env["hr.attendance"]
            .sudo()
            .with_context(active_test=False)
            .search(
                [
                    ("employee_id.company_id", "=", self.company_id.id),
                    *self.env["hr.attendance"]._of_a_person_domain(),
                    ("check_in", ">=", start),
                    ("check_in", "<", end),
                ],
                order="check_in, id",
            )
        )
        days = {}
        for attendance in attendances:
            employee = attendance.employee_id
            tz = self._employee_tz(employee)
            check_in = self._to_local(attendance.check_in, tz)
            # As everybody else asks it: an archived version of the contract is
            # no schedule of theirs.
            day = employee.with_context(active_test=True)._day_of_a_stay(
                attendance._whole_stay().check_in
            )
            if not date_from <= day <= date_to:
                continue
            check_out = attendance.check_out and self._to_local(
                attendance.check_out, tz
            )
            row = days.get((employee.id, day))
            if row is None:
                days[(employee.id, day)] = {
                    "employee": employee,
                    "card": None,
                    "day": day,
                    "check_in": check_in,
                    "check_out": check_out,
                    "worked_hours": attendance.worked_hours,
                }
                continue
            if check_out and (not row["check_out"] or check_out > row["check_out"]):
                row["check_out"] = check_out
            row["worked_hours"] += attendance.worked_hours
        return sorted(
            days.values(),
            key=lambda row: (
                row["day"],
                row["employee"].name or "",
                row["employee"].id,
            ),
        )

    def _identify(self, rows):
        """Give every row the person's number; leave out the people without one.

        A person is decided as a whole: when any of their rows has no usable
        number (by card, one pass may come from a card that is gone), all of
        their rows are left out - never half of their days in the file.

        :return: (rows kept, {employee: reason})
        """
        self.ensure_one()
        identifier = self.employee_identifier
        if (
            identifier != CARD_IDENTIFIER
            and identifier not in self.env["hr.employee"]._fields
        ):
            # Chosen when the module that brings this number was installed.
            raise UserError(
                self.env._(
                    "The number this export knows people by (%s) is no longer in "
                    "the system - the module that brought it was removed. Choose "
                    "another 'Person is known by' on the export.",
                    identifier,
                )
            )
        numbered, skipped = [], {}
        for row in rows:
            value, problem = self._identifier_of(row)
            problem = problem or self._identifier_problem(value)
            if problem:
                skipped.setdefault(row["employee"], problem)
            numbered.append(dict(row, identifier=value))
        kept = [row for row in numbered if row["employee"] not in skipped]
        return kept, skipped

    def _identifier_of(self, row):
        """(number, problem) of the person of a row, by the chosen identifier."""
        employee = row["employee"]
        if self.employee_identifier != CARD_IDENTIFIER:
            value = employee.sudo()[self.employee_identifier]
            return (value or "").strip(), False
        card = row["card"]
        if card is None:
            # Attendance has no card of its own: the person's card, when one.
            # The rows come from an active_test=False search, so the archived
            # cards would be in the list too: only the active ones count.
            cards = employee.sudo().hr_rfid_card_ids.filtered("active")
            if len(cards) > 1:
                return "", self.env._("has more than one active card")
            card = cards
        if not card:
            return "", self.env._("has no card in the system for this pass")
        return (card.sudo().number or "").strip(), False

    # ------------------------------------------------------------------
    # Making a run
    # ------------------------------------------------------------------

    def _make_run(self, scheduled=False, period=None):
        """Build the file and keep it as a run. Nothing is delivered here.

        :param scheduled: made by the daily schedule, not by a person
        :param period: (first day, last day) already counted; else counted now
        :raises UserError: when the file cannot be made
        """
        self.ensure_one()
        started = fields.Datetime.now()
        date_from, date_to = period or self._period()
        rows, skipped = self._identify(self._collect_rows(date_from, date_to))
        content, filename = self._build_file(rows)
        note = "\n".join(
            f"{employee.name}: {reason}"
            for employee, reason in sorted(
                skipped.items(), key=lambda item: (item[0].name or "", item[0].id)
            )
        )
        return self._create_run(
            started,
            (date_from, date_to),
            {
                "row_count": len(rows),
                "skipped_count": len(skipped),
                "skipped_note": note or False,
                "file": BinaryBytes(content),
                "file_name": filename,
                "state": "done",
                "scheduled": scheduled,
            },
        )

    def _record_failed_run(self, started, period, message):
        """Keep a scheduled run that could not make its file, with the reason.

        :param period: the days the file was to cover; None when even they
            could not be counted (the run then names no days)
        """
        self.ensure_one()
        return self._create_run(
            started,
            period or (False, False),
            {"state": "failed", "message": message, "scheduled": True},
        )

    def _create_run(self, started, period, values):
        """Keep a run of this export: its days, its company, and ``values``.

        The run's company is written here once, from the export, and stays: the
        file holds the passes at that company's doors.
        """
        self.ensure_one()
        date_from, date_to = period
        return (
            self.env["hr.rfid.payroll.export.run"]
            .sudo()
            .create(
                {
                    "profile_id": self.id,
                    "company_id": self.company_id.id,
                    "started": started,
                    "period_from": date_from,
                    "period_to": date_to,
                    **values,
                }
            )
        )

    def action_generate(self):
        """Make the file now, deliver it as the profile says, open the run."""
        self.ensure_one()
        run = self._make_run()
        run._attempt_delivery()
        return run._get_form_action()

    def action_view_runs(self):
        self.ensure_one()
        action = self.env["ir.actions.act_window"]._for_xml_id(
            "hr_rfid_payroll_export.hr_rfid_payroll_export_run_action"
        )
        action["domain"] = [("profile_id", "=", self.id)]
        action["context"] = {"default_profile_id": self.id}
        return action

    # ------------------------------------------------------------------
    # Delivery
    # ------------------------------------------------------------------

    def _deliver(self, content, filename):
        """Hand the file over as the profile says.

        :raises UserError: with what went wrong, in the user's words
        """
        self.ensure_one()
        if self.delivery == "folder":
            self._deliver_folder(content, filename)
        elif self.delivery == "sftp":
            self._deliver_sftp(content, filename)

    def _existing_folder(self):
        """The export's folder on the server; it must exist (it is not created).

        Read as superuser: only an administrator of the system sees the path,
        but the export of an access control manager is still delivered there.
        """
        self.ensure_one()
        folder = (self.sudo().folder_path or "").strip()
        if not os.path.isdir(folder):
            raise UserError(
                self.env._(
                    "The folder %s does not exist on the Odoo server. Ask whoever "
                    "runs the server to create it, or an administrator of the "
                    "system to set another folder on the export.",
                    folder,
                )
            )
        return folder

    def _deliver_folder(self, content, filename):
        """Write next to the final name, then swap it in.

        The payroll system may read the file at any moment; it must never see
        half of it. A file in the same folder is renamed over the old one in
        one step (os.replace), and keeps the old one's permissions.
        """
        folder = self._existing_folder()
        final_path = os.path.join(folder, filename)
        temp_path = None
        try:
            handle, temp_path = tempfile.mkstemp(
                dir=folder, prefix=f".{filename}.", suffix=".tmp"
            )
            with os.fdopen(handle, "wb") as temp_file:
                temp_file.write(content)
            if os.path.exists(final_path):
                shutil.copymode(final_path, temp_path)
            else:
                os.chmod(temp_path, 0o644)
            os.replace(temp_path, final_path)
        except OSError as error:
            if temp_path:
                self._discard_temp_file(temp_path)
            raise UserError(
                self.env._(
                    "The file could not be written into the folder %(folder)s "
                    "(%(reason)s). Check that Odoo may write there and that the "
                    "disk is not full, then deliver the file again.",
                    folder=folder,
                    reason=error_reason(error),
                )
            ) from error

    def _discard_temp_file(self, temp_path):
        """Remove a temporary file after a failure; the failure is what counts."""
        try:
            os.unlink(temp_path)
        except FileNotFoundError:
            # Never made, or already renamed: nothing to remove.
            return
        except OSError as error:
            _logger.warning(
                "Payroll export %s: the temporary file %s stayed in the folder: %s",
                self.name,
                temp_path,
                error,
            )

    @contextmanager
    def _sftp_session(self):
        """An open SFTP session to the profile's server, closed after use.

        :raises UserError: when the library is missing or the server cannot be
            reached, refuses the login, or fails during the work
        """
        self.ensure_one()
        try:
            # Imported here on purpose: the module installs without the library.
            import paramiko
        except ImportError as error:
            raise UserError(
                self.env._(
                    "Sending over SFTP needs the SFTP library (paramiko) on the "
                    "Odoo server. Ask whoever runs the server to install it, or "
                    "choose another delivery."
                )
            ) from error
        trusted = self.sftp_host_key or False
        policy = PinnedHostKeyPolicy(trusted)
        client = paramiko.SSHClient()
        client.set_missing_host_key_policy(policy)
        host, port = self._sftp_server()
        try:
            try:
                client.connect(
                    hostname=host,
                    port=port,
                    username=self.sftp_user.strip(),
                    password=self.sftp_password or None,
                    timeout=SFTP_TIMEOUT,
                    banner_timeout=SFTP_TIMEOUT,
                    auth_timeout=SFTP_TIMEOUT,
                    look_for_keys=False,
                    allow_agent=False,
                )
            except ValueError as error:
                # socket.getaddrinfo refuses a name it cannot look up
                # (UnicodeError: an empty part or one over 63 characters).
                # Caught at the connection only: a ValueError of the work
                # after it is not a problem of the address.
                raise UserError(self._sftp_address_refusal(error)) from error
            sftp = client.open_sftp()
            try:
                sftp.get_channel().settimeout(SFTP_TIMEOUT)
                yield sftp
            finally:
                sftp.close()
        except HostKeyChanged as error:
            # Kept for the person to compare with the administrator's key; the
            # trusted key stays until they press the button.
            self.sftp_host_key_offered = error.seen
            raise HostKeyRefused(
                self.env._(
                    "The SFTP server %(server)s shows another key (%(seen)s) than "
                    "the one Odoo trusts, so nothing was sent to it. Ask its "
                    "administrator for the key of the server; only if it is this "
                    "one, press 'Trust the new server key' on the export.",
                    server=host,
                    seen=error.seen,
                )
            ) from error
        except sftp_errors() as error:
            raise UserError(
                self.env._(
                    "Odoo could not work with the SFTP server %(server)s:%(port)s "
                    "(%(reason)s). Check the server's address and port, the user "
                    "and the password, and the folder, or ask the server's "
                    "administrator whether it is reachable from the Odoo server.",
                    server=host,
                    port=port,
                    reason=error_reason(error),
                )
            ) from error
        finally:
            client.close()
        if not trusted and policy.seen:
            # The first contact that worked: from now on only this key passes.
            self.sftp_host_key = policy.seen
        if self.sftp_host_key_offered:
            # The trusted key answered again: the other one is no longer shown.
            self.sftp_host_key_offered = False

    def action_trust_new_host_key(self):
        """Trust exactly the key the person saw on the form and compared.

        The button sends the key it shows (context ``shown_key``). When the
        server showed yet another key since the page was opened (a scheduled
        retry met it), that one is refused: the person never compared it.
        Nothing is learnt at the next contact either: whatever answers then
        must show this key, so a machine that poses as the server is refused.
        """
        self.ensure_one()
        if not self.sftp_host_key_offered:
            raise UserError(
                self.env._(
                    "The SFTP server has shown no other key; there is nothing new "
                    "to trust."
                )
            )
        if self.env.context.get("shown_key") != self.sftp_host_key_offered:
            raise UserError(
                self.env._(
                    "The SFTP server has shown another key (%s) since this page "
                    "was opened, so nothing was trusted. Reload the page, compare "
                    "the key it shows with the one the server's administrator "
                    "gives you, and trust it only if they match.",
                    self.sftp_host_key_offered,
                )
            )
        self.write(
            {
                "sftp_host_key": self.sftp_host_key_offered,
                "sftp_host_key_offered": False,
            }
        )

    def _sftp_remote_path(self, filename):
        folder = (self.sftp_path or "").strip()
        return posixpath.join(folder, filename) if folder else filename

    def _deliver_sftp(self, content, filename):
        """Upload under a temporary name in the same folder, then swap it in.

        Like the folder delivery: the payroll system must never read half a
        file. A failed upload leaves the old file as it was.
        """
        final_path = self._sftp_remote_path(filename)
        token = secrets.token_hex(4)
        temp_path = self._sftp_remote_path(f".{filename}.{token}.tmp")
        with self._sftp_session() as sftp:
            try:
                sftp.putfo(io.BytesIO(content), temp_path)
                self._sftp_replace(
                    sftp,
                    temp_path,
                    final_path,
                    self._sftp_remote_path(f".{filename}.{token}.old"),
                )
            except Exception:
                # Whatever stopped the work, the half-way upload goes; the
                # error itself is raised on unchanged.
                self._sftp_discard(sftp, temp_path)
                raise

    def _sftp_replace(self, sftp, temp_path, final_path, backup_path):
        """Rename the new file over the old one.

        posix-rename (an OpenSSH extension) replaces it in one step. A server
        without the extension answers with a bare error, without an errno
        (paramiko sftp_client._convert_status maps only "no such file" and
        "permission denied"); there the old file is first moved aside, the new
        one renamed in, and the old one removed - a moment without the file,
        never half of one. When the new one cannot be renamed in, the old one
        is put back.
        """
        try:
            sftp.posix_rename(temp_path, final_path)
            return
        except OSError as error:
            # A server that did not answer in time (socket timeout, no errno
            # either) may have renamed it all the same: never work around that.
            if isinstance(error, TimeoutError) or error.errno is not None:
                raise
        try:
            sftp.rename(final_path, backup_path)
        except FileNotFoundError:
            # The first delivery into this folder: there is no old file.
            backup_path = None
        try:
            sftp.rename(temp_path, final_path)
        except Exception as error:
            # Also a connection lost between the two renames: the old file
            # is then still under the aside name and must be found.
            if backup_path:
                self._sftp_put_back(sftp, backup_path, final_path, error)
            raise
        if backup_path:
            self._sftp_discard(sftp, backup_path)

    def _sftp_put_back(self, sftp, backup_path, final_path, error):
        """Return the old file to its name after the new one could not go in.

        :raises UserError: when it cannot be returned - naming where it is now
        """
        try:
            sftp.rename(backup_path, final_path)
        except sftp_errors() as back_error:
            _logger.warning(
                "Payroll export %s: the old file stays on the SFTP server as %s "
                "(it could not be put back as %s: %s)",
                self.name,
                backup_path,
                final_path,
                back_error,
            )
            raise UserError(
                self.env._(
                    "The new file could not be put in place on the SFTP server "
                    "(%(reason)s), and the old file could not be put back either: "
                    "it is now %(backup)s on the server. Ask the server's "
                    "administrator to rename it back to %(final)s, or deliver the "
                    "file again once the server works.",
                    reason=error_reason(error),
                    backup=backup_path,
                    final=final_path,
                )
            ) from error

    def _sftp_discard(self, sftp, path):
        """Remove a file of our own on the server; a failure here only logs.

        A temporary upload after a failure (the failure is what counts), or the
        old file moved aside once the new one is in place.
        """
        try:
            sftp.remove(path)
        except FileNotFoundError:
            # The upload failed before the temporary file was made.
            return
        except sftp_errors() as error:
            # Also a connection lost: it must not replace the error that is
            # being raised, nor fail a file that is already in place.
            _logger.warning(
                "Payroll export %s: the file %s stayed on the SFTP server: %s",
                self.name,
                path,
                error,
            )

    def action_test_delivery(self):
        """Check the way the file goes out, without writing anything."""
        self.ensure_one()
        if self.delivery == "folder":
            folder = self._existing_folder()
            if not os.access(folder, os.W_OK):
                raise UserError(
                    self.env._(
                        "Odoo is not allowed to write into the folder %s. Ask "
                        "whoever runs the server to give it the right.",
                        folder,
                    )
                )
            message = self.env._("Odoo can write into the folder %s.", folder)
        elif self.delivery == "sftp":
            try:
                with self._sftp_session() as sftp:
                    folder = (self.sftp_path or "").strip() or "."
                    sftp.listdir(folder)
                    # The folder as the server names it: with no folder set,
                    # the one the user lands in, not '/'.
                    folder = sftp.normalize(folder)
            except HostKeyRefused as error:
                # Answered, not raised: a raised error would undo the key the
                # server showed, which the form must now offer to trust.
                return notify_then_reload(
                    self.env._("The SFTP server shows another key"),
                    str(error),
                    kind="danger",
                )
            message = self.env._(
                "Odoo logged in to %(server)s and sees the folder %(folder)s.",
                server=self._sftp_server()[0],
                folder=folder,
            )
        else:
            raise UserError(
                self.env._(
                    "This export keeps the file for download only; there is no "
                    "delivery to test."
                )
            )
        # The first test that works remembers the server's key: show it.
        return notify_then_reload(self.env._("Delivery works"), message)

    # ------------------------------------------------------------------
    # Schedule
    # ------------------------------------------------------------------

    def _last_run_time(self):
        """The last moment the daily hour has passed, as naive UTC.

        Today's hour once it has passed, else yesterday's - on the company's
        wall clock. A late hour (23:30) is then still served after midnight
        by the hourly check, the day it belongs to.
        """
        self.ensure_one()
        tz = self._profile_tz()
        # 23:59 at most: run_hour is below 24, but rounding may reach it.
        hour, minute = divmod(min(round(self.run_hour * 60), 24 * 60 - 1), 60)
        day = self._local_now().date()

        def at_the_hour(day):
            local = datetime.combine(day, time(hour, minute), tzinfo=tz)
            return local.astimezone(UTC).replace(tzinfo=None)

        # Compared in UTC: two moments of one zone are compared by the clock on
        # the wall, which shows an hour twice when summer time ends.
        moment = at_the_hour(day)
        if moment > fields.Datetime.now():
            moment = at_the_hour(day - timedelta(days=1))
        return moment

    def _is_due(self):
        """No file was handed over since the daily hour last passed.

        Only a run that ended done counts - made by hand or by the schedule. A
        file that was not made or not delivered is tried again at the next
        hourly check.
        """
        self.ensure_one()
        return (
            not self.env["hr.rfid.payroll.export.run"]
            .sudo()
            .search_count(
                [
                    ("profile_id", "=", self.id),
                    ("state", "=", "done"),
                    ("started", ">=", self._last_run_time()),
                ],
                limit=1,
            )
        )

    @api.model
    def _cron_run_due_exports(self):
        profiles = self.search([("auto_run", "=", True)])
        cron = self.env["ir.cron"]
        cron._commit_progress(remaining=len(profiles))
        for profile in profiles:
            try:
                profile._run_scheduled()
            except PG_CONCURRENCY_EXCEPTIONS_TO_RETRY as error:
                # Another transaction changed the same rows at the same time:
                # not a fault of this export. Its savepoint is rolled back and
                # the exports after it go on. Only logged, not raised: the
                # export is due again at the next check anyway, and a raised
                # error would count as a failure of the whole scheduled action
                # (ir.cron deactivates an action that keeps failing).
                _logger.warning(
                    "Payroll export %s: tried again at the next check, the same "
                    "records were changed at the same time: %s",
                    profile.name,
                    error,
                )
            if not cron._commit_progress(processed=1):
                # Out of time: the scheduler runs the rest right after.
                break

    def _run_scheduled(self):
        """One daily run when due; a failure is kept on a run, never stops the others.

        A run and the notice to the followers about it are kept together or
        not at all.

        :raises: the database's concurrency errors, each from inside a rolled
            back savepoint, for the cron to go on with the other exports
        """
        self.ensure_one()
        started = fields.Datetime.now()
        period = None
        try:
            with self.env.cr.savepoint():
                # Counted once: the failed run below keeps the same days.
                period = self._scheduled_period()
                if not self._is_due():
                    return
                run = self._make_run(scheduled=True, period=period)
                if not run._attempt_delivery():
                    self._announce_failure(run)
                return
        except PG_CONCURRENCY_EXCEPTIONS_TO_RETRY:
            raise
        except UserError as error:
            _logger.warning(
                "Payroll export %s: the file was not made: %s", self.name, error
            )
            message = str(error)
        except Exception:
            # Any fault of one export (logged with its traceback) is kept on
            # its run and must not stop the exports after it.
            _logger.exception("Payroll export %s: the file was not made", self.name)
            message = self.env._(
                "The file was not made because of an error in the system. The "
                "server log of this time has the details."
            )
        try:
            with self.env.cr.savepoint():
                run = self._record_failed_run(started, period, message)
                self._announce_failure(run)
        except PG_CONCURRENCY_EXCEPTIONS_TO_RETRY:
            raise
        except Exception:
            # Nothing is left to keep the failure on but the log; the exports
            # after this one still run.
            _logger.exception(
                "Payroll export %s: the failure could not be kept on a run: %s",
                self.name,
                message,
            )

    def _announce_failure(self, run):
        """Tell the export's followers the daily file did not reach payroll.

        Once per streak of the schedule: its hourly retries of the same trouble
        stay on the runs. A file made by hand that failed neither starts nor
        continues a streak - the person who pressed the button saw it; one made
        by hand that was handed over ends it.
        """
        self.ensure_one()
        previous = (
            self.env["hr.rfid.payroll.export.run"]
            .sudo()
            .search(
                [
                    ("profile_id", "=", self.id),
                    ("id", "!=", run.id),
                    "|",
                    ("scheduled", "=", True),
                    ("state", "=", "done"),
                ],
                order="started desc, id desc",
                limit=1,
            )
        )
        if previous.state in ("failed", "delivery_failed"):
            return
        if run.state == "failed":
            body = self.env._("The daily file was not made: %s", run.message)
        else:
            body = self.env._(
                "The daily file was made but not delivered: %s It is tried again "
                "every hour; 'Deliver again' on the run sends it once the cause "
                "is fixed.",
                run.message,
            )
        self.message_post(body=body, subtype_xmlid="mail.mt_comment")
