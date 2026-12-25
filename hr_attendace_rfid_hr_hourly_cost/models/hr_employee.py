# Copyright 2026 Polimex Holding Ltd.
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
from collections import defaultdict

from odoo import models

from .hr_attendance_extra import KNOWN_CHANGES


class HrEmployee(models.Model):
    _inherit = "hr.employee"

    def write(self, vals):
        """The first hourly cost is also that of the days that had none.

        A person starts on the first and the cost is entered on the fifth: the
        days between are calculated with no rate, not with a rate of zero.
        """
        without = self.browse()
        if vals.get("hourly_cost"):
            without = self.filtered(lambda person: not person.sudo().hourly_cost)
        result = super().write(vals)
        if without:
            # Whoever enters the cost may see no attendance at all.
            self.env["hr.attendance.extra"].sudo().search(
                [
                    ("employee_id", "in", without.ids),
                    ("hourly_cost", "in", (False, 0)),
                ]
            ).hourly_cost = vals["hourly_cost"]
        return result

    def _hourly_cost_changes(self):
        """The history of the hourly cost, as core tracks it.

        The field is tracked (hr_hourly_cost/models/hr_employee.py:9-10); a
        monetary one is kept in old_value_float and new_value_float
        (mail/models/mail_tracking_value.py:94-99), its moment is the date of
        the message.

        :return: {employee id: [(naive UTC moment, old, new)]}, in order
        """
        found = (
            self.env["mail.tracking.value"]
            .sudo()  # only administrators read it; the days are of these people
            .search(
                [
                    ("field_id.model", "=", "hr.employee"),
                    ("field_id.name", "=", "hourly_cost"),
                    ("mail_message_id.model", "=", "hr.employee"),
                    ("mail_message_id.res_id", "in", self.ids),
                ]
            )
        )
        changes = defaultdict(list)
        for change in found.sorted(
            lambda value: (value.mail_message_id.date, value.id)
        ):
            changes[change.mail_message_id.res_id].append(
                (
                    change.mail_message_id.date,
                    change.old_value_float,
                    change.new_value_float,
                )
            )
        return dict(changes)

    def update_extra_attendance_data(
        self, from_datetime, to_datetime=None, overwrite_existing=False
    ):
        people = self.with_context(**{KNOWN_CHANGES: self._hourly_cost_changes()})
        if overwrite_existing:
            # Days brought from another system come without a rate: the transfer
            # writes them with SQL.
            people.env["hr.attendance.extra"].sudo().search(
                [
                    ("employee_id", "in", self.ids),
                    ("for_date", ">=", from_datetime),
                    ("for_date", "<=", to_datetime or from_datetime),
                    ("hourly_cost", "in", (False, 0)),
                ]
            )._compute_hourly_cost()
        return super(HrEmployee, people).update_extra_attendance_data(
            from_datetime, to_datetime, overwrite_existing=overwrite_existing
        )
