from collections import defaultdict
from datetime import UTC, timedelta

from odoo import api, models

from .hr_employee import EARLY_FOR_MIDNIGHT, JUDGED_BY_THE_CLOCK, asked_once


class HrAttendance(models.Model):
    _name = 'hr.attendance'
    _inherit = 'hr.attendance'

    @api.model_create_multi
    def create(self, vals_list):
        res = super().create(vals_list)
        if self.env.context.get('skip_time_rules'):
            # Core's time rules cut a stay in two: it is as long as it was.
            return res
        employee_dates = self._get_employee_dates_for_recalc(res)
        self._measure_after_a_change(employee_dates)
        return res

    def write(self, vals):
        # A refused attendance is none (_of_a_person_domain).
        refusal = 'state' in vals and (vals['state'] == 'refused' or 'refused' in self.mapped('state'))
        moved = (any(field in vals for field in ['employee_id', 'check_in', 'check_out'])
                 and not self.env.context.get('skip_time_rules'))
        if not refusal and not moved:
            return super().write(vals)
        employee_dates_before = self._get_employee_dates_for_recalc(self)
        result = super().write(vals)
        for emp, dates in self._get_employee_dates_for_recalc(self).items():
            employee_dates_before[emp] |= dates
        self._measure_after_a_change(employee_dates_before)
        return result

    def unlink(self):
        if self.env.context.get('skip_time_rules'):
            return super().unlink()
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
        A part core's time rules cut off a stay is of the day of the stay.
        """
        employee_dates = defaultdict(set)
        # sudo: the day is found by the schedule of the person, and whoever
        # corrects a stay may open neither that nor their contract. Core still
        # judges the change itself.
        self = self.sudo()
        for part in attendances.sudo():
            attendance, left = part._whole_stay(), part._left_at()
            employee = part.employee_id
            if attendance.in_mode == 'technical':
                # Core's mark of a day nobody came, put at its midnight: it is
                # about that day, not about the shift that ends in it.
                employee_dates[employee].add(employee._local_day(attendance.check_in))
                continue
            if attendance.check_in:
                day = employee._working_day_of(attendance.check_in)
                employee_dates[employee].add(day)
                entered_on = employee._local_day(attendance.check_in)
                if entered_on != day and self.env['hr.attendance.extra'].search_count([
                        ('employee_id', '=', employee.id), ('for_date', '=', entered_on)], limit=1):
                    # Of the shift before or after it. An earlier version may
                    # have filed the stay under the day it was entered on.
                    employee_dates[employee].add(entered_on)
                employee_dates[employee] |= self._days_of_whoever_badged_again(attendance)
                if (employee._calendar_in_force(day).daily_ranges_are_shifts
                        and employee._shift_running_at_the_start_of(day + timedelta(days=1))):
                    # How long they stayed says whether the next stay before
                    # its end is still of this night.
                    employee_dates[employee].add(day + timedelta(days=1))
            if left:
                employee_dates[employee].add(employee._working_day_of(left, leaving=True))
        return employee_dates

    @api.model
    def _days_of_whoever_badged_again(self, attendance):
        """The two days a later stay may move between when this one changes.

        Whether they were on the shift until midnight says whose the entry
        shortly before midnight is: of that evening, or early for the shift
        that begins then (hr.employee._is_early_for_midnight).

        :return: set of dates; empty when no such entry follows
        """
        employee = attendance.employee_id
        day = employee._local_day(attendance._left_at() or attendance.check_in)
        shifts = employee._shift_before_the_one_from_midnight(day)
        if not shifts:
            return set()
        midnight = shifts[1]
        again = self.search_count(
            [
                ("employee_id", "=", employee.id),
                *self._of_a_person_domain(),
                ("check_in", ">", attendance.check_in),
                ("check_in", ">=", midnight - EARLY_FOR_MIDNIGHT),
                ("check_in", "<", midnight),
            ],
            limit=1,
        )
        return {day, day + timedelta(days=1)} if again else set()

    @asked_once
    def _measured_until(self, until):
        """The end this stay counts to, and whether the system estimated it.

        A stay nobody badged out of ends where the installation settles it.

        :param until: naive UTC datetime - its check-out, or the moment an open
                      stay is measured at
        :return: (naive UTC datetime, estimated); (False, True) when nothing
                 of the stay counts
        """
        self.ensure_one()
        if not self.forgotten_badge and not self.stay_is_not_credible():
            return until, False
        settled = self._settled_check_out()
        return settled and min(until, settled), True

    def _there_until(self, until):
        """When the person was there in this stay: once, or with the gaps between
        the records somebody corrected after core's time rules had cut it.

        :param until: naive UTC datetime the stay counts to (_measured_until)
        :return: [(begins, ends)] - naive UTC, in order
        """
        self.ensure_one()
        there = []
        for part in self._parts_of_the_stay():
            begins, ends = part.check_in, min(part.check_out or until, until)
            if there and begins <= there[-1][1]:
                there[-1] = there[-1][0], max(there[-1][1], ends)
            elif not there or begins < ends:
                there.append((begins, ends))
        return there

    def _earlier_stays_of_the_day(self, shift, day, since):
        """Only those of the working day this stay is of, the early one included.

        Whoever came before midnight for the shift from it began that day the
        evening before; whoever was on another shift was on another day. Where
        every row is a shift, an early one may lie anywhere in the shift
        before, and on a night shift only its own stays count.
        """
        self.ensure_one()
        employee = self.employee_id
        if self.env.context.get(JUDGED_BY_THE_CLOCK):
            return super()._earlier_stays_of_the_day(shift, day, since)
        opens = since
        if since == employee._local_days_window(day, day)[0]:
            since -= EARLY_FOR_MIDNIGHT
        of_shifts = employee._calendar_in_force(day).daily_ranges_are_shifts
        if of_shifts:
            before = employee._shift_running_at_the_start_of(day)
            begins = [before.begins.astimezone(UTC).replace(tzinfo=None)] if before else []
            if shift:
                begins = [began for began, _ended in employee._shifts_of_the_working_day(day)[:-1]]
            since = min([since, *begins[-1:]])
        earlier = employee._only_of_the_working_day(
            super()._earlier_stays_of_the_day(shift, day, since), day)
        if not of_shifts or not shift:
            return earlier
        return earlier.filtered(
            lambda stay: stay.check_in >= opens or employee._is_the_shift_come_for(stay.check_in, shift))

    def _is_on_last_night(self, shift):
        """Never: whoever is on it is of the day it began (_working_day_of).

        Whoever came before its end and is of the new day came for the morning.
        """
        if self.env.context.get(JUDGED_BY_THE_CLOCK):
            return super()._is_on_last_night(shift)
        return False

    def _is_for_tonight(self, shift, opens):
        """Also whoever came for it while the shift before was still on."""
        return super()._is_for_tonight(shift, opens) or (
            not self.env.context.get(JUDGED_BY_THE_CLOCK)
            and self.employee_id._is_the_shift_come_for(self.check_in, shift))

    def _is_of_shifts(self):
        """Whether the rows of the schedule of this stay are shifts of their own."""
        self.ensure_one()
        return not self.env.context.get(JUDGED_BY_THE_CLOCK) and self._calendar_of_the_day().daily_ranges_are_shifts

    def _as_the_doors_judge_it(self):
        """This stay as the attendance of the doors would judge it by itself.

        People work two shifts in a row and badge out properly. Where the rows
        are shifts, the shift or the day the daily figures give a stay may be
        shorter than the day by the clock, and must not cut what was badged.

        :return: [hr.attendance] - this stay and, on a night shift, one begun
                 at the midnight in it: the next shift is of that day. Empty
                 where the rows are not shifts.
        """
        self.ensure_one()
        if not self._is_of_shifts():
            return []
        by_the_clock = self.with_context(**{JUDGED_BY_THE_CLOCK: True})
        judged = [by_the_clock]
        shift = self._night_shift()[0]
        if shift:
            morning = shift.ends.date()
            midnight = self.employee_id._local_days_window(morning, morning)[0]
            judged.append(by_the_clock.new({"employee_id": self.employee_id.id, "check_in": midnight}))
        return judged

    def _max_allowed_stay_hours(self):
        """Never less than the attendance of the doors allows on its own."""
        return max(
            super()._max_allowed_stay_hours(),
            *(stay._max_allowed_stay_hours() for stay in self._as_the_doors_judge_it()),
            0.0,
        )

    def _allowed_and_earlier_hours(self):
        """Of the same answers, the one that leaves the person most time."""
        return max(
            [
                super()._allowed_and_earlier_hours(),
                *(stay._allowed_and_earlier_hours() for stay in self._as_the_doors_judge_it()),
            ],
            key=lambda hours: hours[0] - hours[1],
        )

    def stay_is_not_credible(self):
        """The answer of the doors first: what they allow is always allowed.

        They ask nothing about the stays before this one but how long those
        were. Whose shift it is may depend on the one before it, that one's on
        the one before, and so on through a history nobody has settled yet.
        """
        self.ensure_one()
        self = self._whole_stay()
        employee = self.employee_id
        if not self.env.context.get(JUDGED_BY_THE_CLOCK):
            day = employee._local_day(self.check_in)
            # The day of a stay is one of these three (_working_day_of).
            around = (day - timedelta(days=1), day, day + timedelta(days=1))
            if all(employee._calendar_in_force(near).daily_ranges_are_shifts for near in around):
                by_the_clock = self.with_context(**{JUDGED_BY_THE_CLOCK: True})
                # Without a measure of their own the doors allow anything.
                if by_the_clock._max_allowed_stay_hours() and not by_the_clock.stay_is_not_credible():
                    return False
        return super().stay_is_not_credible()

    @asked_once
    def _settled_check_out(self):
        """A stay somebody badged out of, however late, is credited no less
        than the attendance of the doors credits it - the one of whoever was
        early for midnight apart: it is of the shift from there.
        """
        settled = super()._settled_check_out()
        employee = self.employee_id
        if (
            not self.check_out
            # Nothing is credited, and there is nothing to compare.
            or employee.company_id.forgotten_badge_policy == "ignore"
            or not self._is_of_shifts()
            or employee._day_of_a_stay(self.check_in) > employee._local_day(self.check_in)
        ):
            return settled
        by_the_clock = self.with_context(**{JUDGED_BY_THE_CLOCK: True})._settled_check_out()
        return max(filter(None, (settled, by_the_clock)), default=False)

    def _credit_within_the_schedule(self, credit, earlier, scheduled_end):
        """Where the rows are shifts: until the end of the one they came for.

        Whoever came early for it, or was out for a part of it, is credited the
        rest of it whole - while that is within the limit of the stay. What is
        credited past the limit would depend on when the task runs.
        """
        credit = super()._credit_within_the_schedule(credit, earlier, scheduled_end)
        whole = (scheduled_end - self.check_in).total_seconds() / 3600.0
        if credit >= whole or not self._is_of_shifts():
            return credit
        return whole if whole + earlier <= self._max_allowed_stay_hours() else credit

    def _end_of_the_schedule_ahead(self):
        """Where every row of the schedule is a shift: the end of the one they came for.

        The day goes on with the next one, and nobody came for it.
        """
        end = super()._end_of_the_schedule_ahead()
        if not end or not self._is_of_shifts():
            return end
        shift = self.employee_id._shift_come_for(self.check_in)
        return min(end, shift[1]) if shift else end

    def _is_left_behind_by(self, moment):
        """An entry for another day of work, when nobody could still be here.

        Where the rows are shifts, the limit is the whole day's, and the next
        entry often comes inside it: in at 23:50 every evening is every 24
        hours. Whoever works two shifts in a row and passes an inner door on
        the second is still here (hr.employee._there_at_the_latest).
        """
        self.ensure_one()
        company = self.employee_id.company_id
        if not company._closes_by_tolerance() or not self._is_of_shifts():
            return super()._is_left_behind_by(moment)
        employee = self.employee_id
        until = employee._there_at_the_latest(self.check_in)
        if not until or moment <= until + timedelta(hours=company.auto_check_out_tolerance):
            return super()._is_left_behind_by(moment)
        return employee._working_day_of(moment) != employee._working_day_of(self.check_in)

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
            # sudo: see _get_employee_dates_for_recalc.
            not_measured += people.sudo().with_context(migration_mode=True).update_extra_attendance_data(
                first, last, overwrite_existing=True)
        return not_measured
