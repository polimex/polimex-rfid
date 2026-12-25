from collections import defaultdict
from datetime import timedelta

from odoo import api, models


class HrAttendance(models.Model):
    _name = 'hr.attendance'
    _inherit = 'hr.attendance'

    @api.model_create_multi
    def create(self, vals_list):
        res = super().create(vals_list)
        employee_dates = self._get_employee_dates_for_recalc(res)
        self._measure_after_a_change(employee_dates)
        return res

    def write(self, vals):
        employee_dates_before = self._get_employee_dates_for_recalc(self)
        result = super(HrAttendance, self).write(vals)

        if any(field in vals for field in ['employee_id', 'check_in', 'check_out']):
            employee_dates_after = self._get_employee_dates_for_recalc(self)
            for emp, dates in employee_dates_after.items():
                employee_dates_before[emp] |= dates
            self._measure_after_a_change(employee_dates_before)

        return result

    def unlink(self):
        employee_dates = self._get_employee_dates_for_recalc(self)
        result = super().unlink()
        self._measure_after_a_change(employee_dates)
        return result

    def _measure_after_a_change(self, employee_dates):
        """Measure these days; a person who changed them learns what failed.
        A passage through a door has nobody at a screen (it comes with sudo); a
        rebuild says it on the line of the person."""
        failed = self._batch_update_extra_attendance(employee_dates)
        if failed and not self.env.su and not self.env.context.get('days_not_measured_are_reported'):
            self.env['hr.employee']._warn_on_the_screen(self.env._(
                "The attendance is saved, but the daily figures could not be "
                "calculated and stay as they were for: %(days)s. Your system "
                "administrator can see what happened.",
                days=self.env['hr.employee']._name_days_not_measured(failed)))

    def _get_employee_dates_for_recalc(self, attendances):
        """Group attendances by employee and collect unique dates.

        Returns:
            dict: {employee: set(date1, date2, ...)}

        Pattern: Similar to hr.attendance._get_attendances_dates()

        The days are the ones the daily figures are filed under
        (hr.employee._working_day_of) - not the UTC dates of the two moments.
        """
        employee_dates = defaultdict(set)
        for attendance in attendances:
            employee = attendance.employee_id
            if not attendance._of_a_person():
                # Core's mark of a day nobody came, put at its midnight: it is
                # about that day, not about the shift that ends in it.
                employee_dates[employee].add(employee._local_day(attendance.check_in))
                continue
            if attendance.check_in:
                day = employee._working_day_of(attendance.check_in)
                employee_dates[employee].add(day)
                if (employee._calendar_in_force(day).daily_ranges_are_shifts
                        and employee._shift_running_at_the_start_of(day + timedelta(days=1))):
                    # How long they stayed says whether the next stay before
                    # its end is still of this night.
                    employee_dates[employee].add(day + timedelta(days=1))
            if attendance.check_out:
                employee_dates[employee].add(employee._working_day_of(attendance.check_out))
        return employee_dates

    def _batch_update_extra_attendance(self, employee_dates):
        """Measure days again: people with the same days together, days in a
        row at once, and none of those between two days that are apart.

        Args:
            employee_dates (dict): {employee: set(dates)}

        Returns:
            list: (employee id, date) of the days that could not be measured
        """
        # Skip if we're in a migration context to avoid recursive calls
        if self.env.context.get('migration_mode'):
            return []

        people_by_period = {}
        for employee, dates in employee_dates.items():
            # Days in a row differ from their place in the order by the same.
            in_a_row = defaultdict(list)
            for place, day in enumerate(sorted(dates)):
                in_a_row[day - timedelta(days=place)].append(day)
            for period in in_a_row.values():
                key = period[0], period[-1]
                people_by_period[key] = people_by_period.get(key, employee) | employee
        not_measured = []
        for (first, last), people in sorted(people_by_period.items(), key=lambda item: item[0]):
            not_measured += people.with_context(migration_mode=True).update_extra_attendance_data(
                first, last, overwrite_existing=True)
        return not_measured
