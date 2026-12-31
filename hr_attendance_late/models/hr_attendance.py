from collections import defaultdict
from datetime import timedelta

from odoo import api, fields, models


class HrAttendance(models.Model):
    _inherit = 'hr.attendance'

    @api.model_create_multi
    def create(self, vals_list):
        res = super().create(vals_list)
        employee_dates = self._get_employee_dates_for_recalc(res)
        self._batch_update_extra_attendance(employee_dates)
        return res

    def write(self, vals):
        employee_dates_before = self._get_employee_dates_for_recalc(self)
        result = super(HrAttendance, self).write(vals)

        if any(field in vals for field in ['employee_id', 'check_in', 'check_out']):
            employee_dates_after = self._get_employee_dates_for_recalc(self)
            for emp, dates in employee_dates_after.items():
                employee_dates_before[emp] |= dates
            self._batch_update_extra_attendance(employee_dates_before)

        return result

    def unlink(self):
        employee_dates = self._get_employee_dates_for_recalc(self)
        super().unlink()
        self._batch_update_extra_attendance(employee_dates)

    def _get_employee_dates_for_recalc(self, attendances):
        """Group attendances by employee and collect unique dates.

        Returns:
            dict: {employee: set(date1, date2, ...)}

        Pattern: Similar to hr.attendance._get_attendances_dates()

        The day a stay is counted on (hr.employee._working_day_of) and the
        local days it begins and ends: a row left there by an older version goes.
        """
        employee_dates = defaultdict(set)
        for attendance in attendances:
            employee = attendance.employee_id
            if attendance.check_in:
                begins, ends = (
                    employee._schedule_day(moment)
                    for moment in (attendance.check_in, attendance.check_out or attendance.check_in))
                employee_dates[employee] |= {employee._working_day_of(attendance.check_in), begins, ends}
                evening_rows, morning_rows = employee._rows_at_midnight(ends)
                if employee.resource_calendar_id.daily_ranges_are_shifts and evening_rows and morning_rows:
                    # Whether they were on the shift until midnight says whose
                    # day the next stay is: of that evening or of the morning.
                    shift_begins = employee._schedule_moment(ends, min(evening_rows.mapped('hour_from')))
                    if not attendance.check_out or attendance.check_out > shift_begins:
                        employee_dates[employee].add(ends + timedelta(days=1))
        return employee_dates

    def _batch_update_extra_attendance(self, employee_dates):
        """Batch update attendance extra data for multiple employees and dates.

        Args:
            employee_dates (dict): {employee: set(dates)}
        """
        # Skip if we're in a migration context to avoid recursive calls
        if self.env.context.get('migration_mode'):
            return

        for employee, dates in employee_dates.items():
            if not dates:
                continue
            min_date = min(dates)
            max_date = max(dates)
            employee.with_context(migration_mode=True).update_extra_attendance_data(
                from_datetime=min_date,
                to_datetime=max_date,
                overwrite_existing=True
            )
