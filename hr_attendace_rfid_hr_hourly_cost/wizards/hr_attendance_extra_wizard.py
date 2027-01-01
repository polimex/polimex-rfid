# Copyright 2026 Polimex Holding Ltd.
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
from odoo import fields, models

from ..models.hr_attendance_extra import AT_THE_PRESENT_COST


class HrAttendanceExtraWizard(models.TransientModel):
    _inherit = "hr.attendance.extra.wizard"

    at_present_cost = fields.Boolean(
        string="At Present Hourly Cost",
        help="On: the days in the period that have no row yet cost what the hour of "
        "the employee costs today. Off: each of them costs what the hour cost "
        "on that day. Days that already have a row keep their cost.",
    )

    def execute(self):
        """Past days cost what the hour cost then, unless asked otherwise."""
        asked = self.with_context(**{AT_THE_PRESENT_COST: self.at_present_cost})
        return super(HrAttendanceExtraWizard, asked).execute()
