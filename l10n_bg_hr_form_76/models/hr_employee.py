from datetime import date, datetime, time
from zoneinfo import ZoneInfo

from odoo import fields, models

# The public holidays: no person on them. Read for a person, core keeps a
# holiday of another company out (resource/models/resource_calendar.py, the
# company check in _leave_intervals_batch); read for the schedule alone, every
# company's holidays with no schedule come in.
PUBLIC_HOLIDAYS = [('count_as', '=', 'absence'), ('resource_id', '=', False)]


class HrEmployee(models.Model):
    _inherit = 'hr.employee'

    corporate_internal_number = fields.Char(
        # Not on the public profile: without a group core refuses the whole
        # employee to whoever is not from HR (hr.employee._check_private_fields).
        groups="hr.group_hr_user",
        help="The employee's own number in the company, for example the payroll number. "
        "Printed in its column of Form 76 when it is filled in.",
    )

    def f76_intervals(self, specific_date):
        """Check if a specific date is a non-working day for the employee.

        Returns 'Н' if it's a holiday/weekend, False if it's a working day.
        Note: For batch processing, prefer ReportForm76._get_holiday_map() instead.
        """
        self.ensure_one()
        employee_resource = self.resource_id

        if isinstance(specific_date, str):
            specific_date = datetime.strptime(specific_date, '%Y-%m-%d').date()
        elif not isinstance(specific_date, date):
            raise ValueError("specific_date must be a string 'YYYY-MM-DD' or datetime.date")

        # The day in the person's own zone, the one the daily figures are
        # filed under (hr.employee._local_tz), each end localized on its own
        # so a day the clocks change keeps its real length.
        tz = ZoneInfo(self._local_tz())
        start_dt = datetime.combine(specific_date, time.min, tzinfo=tz)
        end_dt = datetime.combine(specific_date, time.max, tzinfo=tz)

        cal = employee_resource.calendar_id
        intervals = cal._attendance_intervals_batch(start_dt, end_dt)[False]
        global_leaves = cal._leave_intervals(
            start_dt, end_dt, employee_resource, domain=PUBLIC_HOLIDAYS)

        return (global_leaves and 'Н') or (not intervals and 'Н') or False
