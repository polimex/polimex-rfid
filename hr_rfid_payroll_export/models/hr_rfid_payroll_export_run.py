import base64
import logging
from datetime import timedelta

from odoo import api, fields, models
from odoo.exceptions import UserError
from odoo.tools import format_date

from .hr_rfid_payroll_export import notify_then_reload

_logger = logging.getLogger(__name__)

# Days a run keeps its file. The payroll system has read it long before; the
# run itself stays as the record of what was handed over and when.
FILE_RETENTION_DAYS = 90


class HrRfidPayrollExportRun(models.Model):
    _name = "hr.rfid.payroll.export.run"
    _description = "Payroll export run"
    _order = "started desc, id desc"

    name = fields.Char(
        compute="_compute_name",
        help="The export and the moment this file was made.",
    )
    profile_id = fields.Many2one(
        "hr.rfid.payroll.export",
        string="Export",
        required=True,
        readonly=True,
        index=True,
        ondelete="cascade",
        help="The export this file was made for.",
    )
    company_id = fields.Many2one(
        "res.company",
        required=True,
        readonly=True,
        index=True,
        help="Company whose doors the passes in the file are from, as it was "
        "when the file was made.",
    )
    started = fields.Datetime(
        string="Made at",
        required=True,
        readonly=True,
        default=fields.Datetime.now,
        help="When the file was made.",
    )
    period_from = fields.Date(
        string="From",
        readonly=True,
        help="First day in the file.",
    )
    period_to = fields.Date(
        string="To",
        readonly=True,
        help="Last day in the file; when it is the day the file was made, the "
        "file holds that day up to the moment it was made.",
    )
    row_count = fields.Integer(
        string="Lines",
        readonly=True,
        help="How many lines the file holds.",
    )
    skipped_count = fields.Integer(
        string="People left out",
        readonly=True,
        help="How many people were left out because the payroll system could "
        "not know them by the chosen number. Their names are below.",
    )
    skipped_note = fields.Text(
        string="Left out",
        readonly=True,
        help="Each person left out of the file and why. Fill in what is missing "
        "on the employee and make the file again.",
    )
    file = fields.Binary(
        attachment=True,
        readonly=True,
        help="The file as it was made and handed over.",
    )
    file_name = fields.Char(
        readonly=True,
        help="Name of the file, as the payroll system expects it.",
    )
    file_removed = fields.Boolean(
        readonly=True,
        help=f"On when the file was deleted {FILE_RETENTION_DAYS} days after it "
        "was made. The run stays as the record of what was handed over and when.",
    )
    can_deliver_again = fields.Boolean(
        compute="_compute_can_deliver_again",
        help="On when this file was not delivered and is still the newest file "
        "of its export, so sending it again cannot replace a newer one.",
    )
    scheduled = fields.Boolean(
        string="By the schedule",
        readonly=True,
        help="On when the daily schedule made this file; off when a person "
        "pressed 'Generate now'.",
    )
    delivered = fields.Boolean(
        readonly=True,
        help="On when the file reached its folder or SFTP server. Off for a "
        "file kept for download only and for a delivery that failed.",
    )
    state = fields.Selection(
        selection=[
            ("done", "Done"),
            ("delivery_failed", "Not delivered"),
            ("failed", "Not made"),
        ],
        string="Result",
        required=True,
        readonly=True,
        default="done",
        help="Done: the file was made and handed over as the export says. Not "
        "delivered: the file was made but did not reach its folder or SFTP "
        "server; fix the cause and press 'Deliver again'. Not made: the file "
        "could not be made; the message says why.",
    )
    message = fields.Text(
        readonly=True,
        help="What went wrong, when something did.",
    )

    @api.depends("profile_id.name", "started")
    def _compute_name(self):
        for run in self:
            name = run.profile_id.name or ""
            if run.started:
                local = fields.Datetime.context_timestamp(run, run.started)
                name = f"{name} - {local:%Y-%m-%d %H:%M}"
            run.name = name

    # Not stored: the dependencies only drop the cached value when one changes.
    @api.depends(
        "state",
        "file_removed",
        "profile_id.delivery",
        "profile_id.run_ids.state",
        "profile_id.run_ids.started",
    )
    def _compute_can_deliver_again(self):
        for run in self:
            run.can_deliver_again = not run._deliver_again_refusal()

    def _deliver_again_refusal(self):
        """Why this file cannot be delivered again, or False.

        The one list of conditions: the button is hidden by it and the action
        refuses by it.
        """
        self.ensure_one()
        if self.state != "delivery_failed":
            return self.env._(
                "Only a file that was not delivered can be delivered again."
            )
        if self.file_removed:
            return self.env._(
                "The file of this run was deleted %s days after it was made. "
                "Make a new one with 'Generate now' on the export.",
                FILE_RETENTION_DAYS,
            )
        if self.profile_id.delivery == "download":
            return self.env._(
                "The export now keeps its files for download only, so there "
                "is nowhere to deliver this one. Download it from this run."
            )
        newer = self._newer_file()
        if newer and newer.period_from > self.period_from:
            profile = self.profile_id
            if profile.auto_run and profile._scheduled_period()[0] <= self.period_from:
                return self.env._(
                    "A newer file of this export was made since (%(newer)s), and "
                    "this one would replace it. The next daily file holds its "
                    "days.",
                    newer=newer.name,
                )
            return self.env._(
                "A newer file of this export was made since (%(newer)s), and this "
                "one would replace it. Raise 'Days back' on the export until it "
                "reaches %(day)s, then make a new file with 'Generate now'.",
                newer=newer.name,
                day=format_date(self.env, self.period_from),
            )
        if newer:
            return self.env._(
                "A newer file of this export was made since (%(newer)s); it "
                "holds these days too, and this one would replace it. Deliver "
                "that one instead, or make a new one with 'Generate now' on "
                "the export.",
                newer=newer.name,
            )
        return False

    def _newer_file(self):
        """A run of the same export made after this one that holds a file."""
        self.ensure_one()
        return (
            self.sudo()
            .search(
                [
                    ("profile_id", "=", self.profile_id.id),
                    ("state", "!=", "failed"),
                    "|",
                    ("started", ">", self.started),
                    "&",
                    ("started", "=", self.started),
                    ("id", ">", self.id),
                ],
                order="started desc, id desc",
                limit=1,
            )
            .with_env(self.env)
        )

    def _attempt_delivery(self):
        """Hand the file over as its export says; a failure is kept on the run.

        :return: True when delivered (or kept for download), False otherwise
        """
        self.ensure_one()
        profile = self.profile_id
        if profile.delivery == "download":
            self.sudo().write({"state": "done", "delivered": False, "message": False})
            return True
        content = base64.b64decode(self.sudo().with_context(bin_size=False).file or b"")
        try:
            if self.row_count and not content:
                # A file with lines reads back empty: its stored copy is gone
                # (a database restored without its files). An empty file must
                # never replace the good one at the payroll system.
                raise UserError(
                    self.env._(
                        "The file of this run (%s lines) is missing from the "
                        "files of the database, so nothing was sent. Make a new "
                        "file with 'Generate now' on the export.",
                        self.row_count,
                    )
                )
            profile._deliver(content, self.file_name)
        except UserError as error:
            _logger.warning(
                "Payroll export %s: delivery failed: %s", profile.name, error
            )
            self.sudo().write(
                {"state": "delivery_failed", "delivered": False, "message": str(error)}
            )
            return False
        self.sudo().write({"state": "done", "delivered": True, "message": False})
        return True

    def action_deliver_again(self):
        """Send the same file again, after the cause of the failure is fixed.

        Only the newest file of the export: an older one would replace, under
        the same name, a file that already holds the days after it.
        """
        self.ensure_one()
        refusal = self._deliver_again_refusal()
        if refusal:
            raise UserError(refusal)
        if self._attempt_delivery():
            return notify_then_reload(
                self.env._("Delivered"),
                self.env._("The file %s was delivered.", self.file_name),
            )
        return notify_then_reload(
            self.env._("Not delivered"), self.message, kind="danger"
        )

    @api.autovacuum
    def _gc_expired_files(self):
        """Delete the files of runs older than FILE_RETENTION_DAYS; keep the runs.

        Also the files whose run no longer exists (a run deleted by the database
        alone, without its files): they hold the passes of people too.
        """
        limit = fields.Datetime.now() - timedelta(days=FILE_RETENTION_DAYS)
        Run = self.sudo()
        # Asked of the files, not of the runs: a run that never had a file (an
        # empty one, or not made) is not looked at again every day.
        attachments = (
            self.env["ir.attachment"]
            .sudo()
            .search(
                [
                    ("res_model", "=", self._name),
                    ("res_field", "=", "file"),
                    "|",
                    ("res_id", "in", Run._search([("started", "<", limit)])),
                    ("res_id", "not in", Run._search([])),
                ]
            )
        )
        runs = Run.browse(set(attachments.mapped("res_id"))).exists()
        orphans = len(attachments.filtered(lambda a: a.res_id not in runs.ids))
        attachments.unlink()
        runs.write({"file_removed": True})
        runs.invalidate_recordset(["file"])
        _logger.info(
            "Payroll export: deleted the files of %s runs older than %s days and "
            "%s files of runs that no longer exist",
            len(runs),
            FILE_RETENTION_DAYS,
            orphans,
        )

    def _get_form_action(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "res_model": self._name,
            "res_id": self.id,
            "view_mode": "form",
            "views": [(False, "form")],
            "target": "current",
        }
