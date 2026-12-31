# -*- coding: utf-8 -*-
import logging
from collections import defaultdict, namedtuple
from datetime import datetime, time, timedelta

from pytz import UTC, timezone

from odoo import api, fields, models
from odoo.tools import float_compare

_logger = logging.getLogger(__name__)

A_MINUTE = 1 / 60  # in hours: a calendar row typed until 23:59 reaches midnight
# On a calendar whose rows are shifts, two rows that meet at midnight are one
# shift up to this many hours (22-24 and 0-6, 18-24 and 0-6); longer, they are
# two shifts that follow one another (16-24 and 0-8).
A_SHIFT_ON_TWO_ROWS_IS_UP_TO = 12
# Whoever comes for a shift that begins at midnight badges the evening before.
# Up to this long before midnight they are early for it; earlier, it is a stay
# of the evening. An hour is what other systems give an early arrival.
EARLY_FOR_MIDNIGHT_MINUTES = 60

# A shift over midnight: its first and its last moment, naive UTC, and its
# calendar rows on either side of that midnight.
NightShift = namedtuple('NightShift', ('begins', 'ends', 'evening_rows', 'morning_rows'))


class HrEmployee(models.Model):
    _inherit = 'hr.employee'

    attendance_extra_ids = fields.One2many(
        comodel_name='hr.attendance.extra',
        inverse_name='employee_id',
        groups='hr_attendance.group_hr_attendance_officer'
    )

    @api.model
    def _total_time(self, time_ranges):
        """Calculate total time from a list of time ranges.
        
        :param time_ranges: List of tuples (start_datetime, end_datetime)
        :return: Total seconds covered by all time ranges
        """
        return sum((end - start).total_seconds() for start, end in time_ranges)

    @api.model
    def _intersection_time(self, time_ranges1, time_ranges2):
        """Find intersections between two lists of time ranges.
        
        :param time_ranges1: First list of time ranges
        :param time_ranges2: Second list of time ranges
        :return: List of intersecting time ranges
        """
        intersection = [(max(start1, start2), min(end1, end2))
                        for start1, end1 in time_ranges1
                        for start2, end2 in time_ranges2
                        if end1 and end2 and start1 <= end2 and start2 <= end1]
        return intersection

    def _schedule_tz(self):
        """The zone the days of this person are read in: the one of their
        calendar, and their own where they have none."""
        self.ensure_one()
        return timezone(self.resource_calendar_id.tz or self._get_tz())

    def _schedule_moment(self, day, hour):
        """That hour of a day on the wall, as naive UTC; 24 is the midnight it ends with, -1 an hour before it."""
        self.ensure_one()
        wall = datetime.combine(day, time.min) + timedelta(minutes=round(hour * 60))
        return self._schedule_tz().localize(wall).astimezone(UTC).replace(tzinfo=None)

    def _schedule_day(self, moment):
        """The date a moment (naive UTC) has on the wall."""
        self.ensure_one()
        return UTC.localize(moment).astimezone(self._schedule_tz()).date()

    def _schedule_rows(self, day):
        """The calendar rows of a day, in the calendar's own order: of its
        weekday, and on a two-week calendar of its week."""
        self.ensure_one()
        calendar = self.resource_calendar_id
        rows = calendar.attendance_ids.filtered(
            lambda row: row.dayofweek == str(day.weekday()) and not row.display_type)
        if calendar.two_weeks_calendar:
            week = str(rows.get_week_type(day))
            rows = rows.filtered(lambda row: row.week_type == week)
        return rows

    def _timed_rows(self, day):
        """Those of them that last, by the clock."""
        return self._schedule_rows(day).filtered(lambda row: row.hour_from < row.hour_to).sorted('hour_from')

    def _rows_at_midnight(self, evening):
        """The calendar rows that reach the midnight after a day, and those that begin at it."""
        self.ensure_one()
        before, after = self._timed_rows(evening), self._timed_rows(evening + timedelta(days=1))
        return (
            before.filtered(lambda row: float_compare(24 - row.hour_to, A_MINUTE, 2) <= 0),
            after.filtered(lambda row: not row.hour_from))

    def _night_shift_from(self, evening):
        """The shift that begins on a day and runs through the midnight after it.

        A calendar row cannot run past midnight, so ten at night to six is
        entered as two: until 24:00 (or 23:59) and from 00:00 of the next day.
        The rows that go straight on from one another around that midnight are
        one shift, of the day it began.

        Where every row is a shift of its own (Daily Ranges Are Shifts), only
        the two rows that meet at midnight are joined, and only up to
        A_SHIFT_ON_TWO_ROWS_IS_UP_TO hours: longer, they are two shifts.

        :param evening: date
        :return: NightShift; None when nothing runs through that midnight, or
                 when the work has been going on since the midnight before or
                 goes on until the next one - it has no night to speak of.
        """
        self.ensure_one()
        until_midnight, from_midnight = self._rows_at_midnight(evening)
        if not until_midnight or not from_midnight:
            return None
        if self.resource_calendar_id.daily_ranges_are_shifts:
            before, after = until_midnight[-1], from_midnight[0]
            begins, ends = before.hour_from, after.hour_to
            if 24 - begins + ends > A_SHIFT_ON_TWO_ROWS_IS_UP_TO:
                return None
        else:
            def goes_on(stop, start):
                return float_compare(start - stop, A_MINUTE, 2) <= 0

            before, after = self._timed_rows(evening), self._timed_rows(evening + timedelta(days=1))
            begins, ends = 24, 0
            for row in reversed(before):
                if goes_on(row.hour_to, begins):
                    begins = min(begins, row.hour_from)
            for row in after:
                if goes_on(ends, row.hour_from):
                    ends = max(ends, row.hour_to)
            if not begins or goes_on(ends, 24):
                return None
            before = before.filtered(lambda row: row.hour_from >= begins)
            after = after.filtered(lambda row: row.hour_to <= ends)
        return NightShift(
            self._schedule_moment(evening, begins),
            self._schedule_moment(evening + timedelta(days=1), ends),
            before, after)

    def _is_early_for_midnight(self, moment, day):
        """Whether a stay that began late on a day is for the shift from the next midnight.

        Not where a night shift runs through that midnight: the stay is of
        that night. Nor for whoever is still on the shift that ends at it
        (_was_there_most) and only badged again. Nor where the work never stops: there nobody is
        early for anything.

        :param moment: naive UTC datetime
        :param day: the date that moment has on the wall
        """
        self.ensure_one()
        if self._schedule_moment(day, 24) - moment > timedelta(minutes=EARLY_FOR_MIDNIGHT_MINUTES):
            return False
        until_midnight, from_midnight = self._rows_at_midnight(day)
        if not from_midnight or self._night_shift_from(day):
            return False
        if not until_midnight:
            return True
        begins = min(until_midnight.mapped('hour_from'))
        if not begins or not self.resource_calendar_id.daily_ranges_are_shifts:
            return False
        began = self._schedule_moment(day, begins)
        stays = self.env['hr.attendance'].search([
            ('employee_id', '=', self.id),
            ('check_in', '<', moment),
            '|', ('check_out', '=', False), ('check_out', '>', began),
        ], order='check_in')
        if stays and self._working_day_of(stays[-1].check_in) > day:
            # Already here for the shift from midnight, only badging again.
            return True
        return not self._was_there_most(stays, began, moment)

    @api.model
    def _was_there_most(self, stays, began, moment):
        """Whether these stays fill most of a shift since the person came on it.

        :param stays: hr.attendance in the order they began, all of them on the shift
        :param began: naive UTC datetime, the beginning of the shift
        :param moment: naive UTC datetime until which it is asked
        """
        if not stays:
            return False
        came = max(began, stays[0].check_in)
        there = sum(
            (min(stay.check_out or moment, moment) - max(stay.check_in, began) for stay in stays),
            timedelta())
        return there * 2 > moment - came

    def _working_day_of(self, moment):
        """The day a stay that began at a moment is counted on, whole.

        The day on the wall (_schedule_tz) - except inside last evening's
        night shift, which is of the evening it began, and shortly before a
        shift that begins at midnight, which is of the next day
        (_is_early_for_midnight).

        Where every row of the schedule is a shift, the next one may begin as
        the night one ends. Whoever has been there for most of the night since
        they came is still on it; anybody else is on the shift whose beginning
        is nearer - ten minutes before the morning one is early for it.

        :param moment: naive UTC datetime
        :return: date
        """
        self.ensure_one()
        day = self._schedule_day(moment)
        evening = day - timedelta(days=1)
        night = self._night_shift_from(evening)
        if not night or moment >= night.ends:
            return day + timedelta(days=1) if self._is_early_for_midnight(moment, day) else day
        if not self.resource_calendar_id.daily_ranges_are_shifts:
            return evening
        stays = self.env['hr.attendance'].search([
            ('employee_id', '=', self.id),
            ('check_in', '<', moment),
            ('check_out', '>', night.begins),
        ], order='check_in')
        if stays:
            last = stays[-1].check_in
            if last >= self._schedule_moment(day, 0) and self._working_day_of(last) == day:
                # Already here for the morning, only badging again.
                return day
            if self._was_there_most(stays, night.begins, moment):
                return evening
        # Nearer than the beginning of the night is the next shift of the day,
        # where there is one. What begins at midnight is the night, also when
        # it is entered twice.
        later = self._timed_rows(day).filtered('hour_from') - night.morning_rows
        if later and self._schedule_moment(day, later[0].hour_from) - moment < moment - night.begins:
            return day
        return evening

    def _stays_of_working_days(self, from_day, to_day):
        """The attendances of each of these days, in the order they began.

        :return: dict {date: hr.attendance}; it may hold the days next to them
        """
        self.ensure_one()
        stays = defaultdict(self.env['hr.attendance'].browse)
        # An hour before: early for a shift from midnight. A day more: the
        # night of the last day is entered after its midnight.
        for stay in self.env['hr.attendance'].search([
            ('employee_id', '=', self.id),
            ('check_in', '>=', self._schedule_moment(from_day, -EARLY_FOR_MIDNIGHT_MINUTES / 60)),
            ('check_in', '<', self._schedule_moment(to_day, 48)),
        ], order='check_in'):
            stays[self._working_day_of(stay.check_in)] |= stay
        return stays

    def _working_day_ranges(self, day):
        """The schedule of a day with a night shift whole on the day it begins.

        :return: list of (place of the row among those of the day, (start, stop))
        """
        self.ensure_one()
        rows = self._schedule_rows(day)
        last_night = self._night_shift_from(day - timedelta(days=1))
        night = self._night_shift_from(day)
        ranges = [
            (place, (self._schedule_moment(day, row.hour_from), self._schedule_moment(day, row.hour_to)))
            for place, row in enumerate(rows)
            if not last_night or row not in last_night.morning_rows]
        if night:
            joined, *later = night.morning_rows
            next_day = day + timedelta(days=1)
            place = list(rows).index(night.evening_rows[-1])
            ranges = [
                (n, (start, self._schedule_moment(next_day, joined.hour_to)) if n == place else (start, stop))
                for n, (start, stop) in ranges]
            ranges += [
                (place, (self._schedule_moment(next_day, row.hour_from), self._schedule_moment(next_day, row.hour_to)))
                for row in later]
            ranges.sort(key=lambda numbered: numbered[1])
        return ranges

    def _day_period(self, day):
        """Six in the morning and ten at night of a day, in UTC."""
        self.ensure_one()
        return self._schedule_moment(day, 6), self._schedule_moment(day, 22)

    def update_extra_attendance_data(self, from_datetime, to_datetime=None, overwrite_existing=False):
        """Update attendance extra records for employees in date range.
        
        This method calculates additional attendance metrics like late time,
        early leave, overtime, etc. based on attendance records and work schedules.
        
        :param from_datetime: Start date for calculation
        :param to_datetime: End date for calculation (defaults to from_datetime)
        :param overwrite_existing: Whether to recalculate existing records
        """
        to_datetime = to_datetime or from_datetime
        for e in self:
            _logger.info('Attendance extra calculation for %s' % e.name)
            current_date = from_datetime
            while current_date <= to_datetime:
                attendance_extra_id = self.env['hr.attendance.extra'].sudo().search([
                    ('employee_id', '=', e.id),
                    ('for_date', '=', current_date),
                ])
                if not overwrite_existing and attendance_extra_id:
                    current_date += timedelta(days=1)
                    continue

                # A stay belongs whole to the day it began, also past midnight
                attendances = e._stays_of_working_days(current_date, current_date)[current_date]
                
                # Process attendances, including those without check_out
                attendance_ranges = []
                now = fields.Datetime.now()
                
                for att in attendances:
                    check_in = att.check_in
                    if att.check_out:
                        # Normal case - has check_out
                        check_out = att.check_out
                        # Validate check_out is after check_in
                        if check_out < check_in:
                            _logger.warning('Invalid attendance found: check_out (%s) before check_in (%s) for %s on %s. Skipping.',
                                          check_out.strftime('%H:%M'), check_in.strftime('%H:%M'), 
                                          e.name, current_date.strftime('%Y-%m-%d'))
                            continue  # Skip this invalid record
                    else:
                        # Missing check_out - apply zone rules or use context time
                        # Context 'attendance_calc_time' can be used for testing
                        calc_time = self._context.get('attendance_calc_time', now)
                        
                        # Check if we have zone configuration (from hr_rfid module)
                        zone = getattr(att, 'in_zone_id', None) if hasattr(att, 'in_zone_id') else None
                        if zone and hasattr(zone, 'max_time_in_zone') and zone.max_time_in_zone > 0:
                            max_duration = timedelta(hours=zone.max_time_in_zone)
                            time_in_zone = calc_time - check_in
                            if time_in_zone > max_duration:
                                # Auto-close with configured duration when max time exceeded
                                auto_close_hours = getattr(zone, 'auto_close_time_for_zone', 8.0)
                                check_out = check_in + timedelta(hours=auto_close_hours)
                                _logger.info('Auto-closing attendance for %s on %s after %.1f hours (zone: %s)',
                                            e.name, current_date.strftime('%Y-%m-%d'), 
                                            auto_close_hours, zone.name)
                            else:
                                # Still within max time - use calculation time
                                check_out = calc_time
                        else:
                            # No zone or no max time configured - use calculation time
                            check_out = calc_time
                            if (calc_time - check_in) > timedelta(hours=24):
                                _logger.warning('Attendance without check_out for %s exceeds 24 hours on %s',
                                               e.name, current_date.strftime('%Y-%m-%d'))
                    
                    attendance_ranges.append((check_in, check_out))

                # Check if we have any attendance data to process
                if not attendance_ranges:
                    if overwrite_existing and attendance_extra_id:
                        attendance_extra_id.unlink()
                    current_date += timedelta(days=1)
                    continue

                # Get work schedule for the day
                numbered_ranges = e._working_day_ranges(current_date)
                work_time_ranges = [row_range for _place, row_range in numbered_ranges]
                shift_number = None
                if e.resource_calendar_id.daily_ranges_are_shifts and work_time_ranges:
                    # Handle shift-based schedules
                    shift_intersections = [self._total_time(self._intersection_time([wr], attendance_ranges)) for
                                           wr in work_time_ranges]
                    max_shift_time = max(shift_intersections)
                    shift_number, shift_range = numbered_ranges[shift_intersections.index(max_shift_time)]
                    work_time_ranges = [shift_range]
                
                # Calculate attendance metrics with improved error handling
                try:
                    att_extra_vals = self.get_work_time_details(
                        for_date=current_date,
                        work_time_ranges=work_time_ranges,
                        attendance_ranges=attendance_ranges,
                        day_periods=[
                            e._day_period(current_date + timedelta(days=days)) for days in (-1, 0, 1)],
                    )
                except Exception as ex:
                    _logger.error('ERROR in Attendance extra calculation for %s on %s: %s', 
                                  e.name, current_date.strftime('%Y-%m-%d'), str(ex), exc_info=True)
                    current_date += timedelta(days=1)
                    continue

                if shift_number is not None:
                    att_extra_vals['shift_number'] = shift_number + 1
                elif attendance_extra_id and any(attendance_extra_id.mapped('shift_number')):
                    # The row holds the shift of a schedule that has none now.
                    att_extra_vals['shift_number'] = 0

                # Calculate worked_hours as sum of all attendance worked_hours for this date
                # This is the total physical presence time, regardless of schedule
                att_extra_vals['worked_hours'] = sum(
                    att.worked_hours for att in attendances if att.worked_hours
                )

                if att_extra_vals.get('theoretical_work_time', None) is not None and att_extra_vals['theoretical_work_time'] > 20:
                    # Rows entered twice or a wrong schedule: the hours of a day of the calendar
                    # instead. A day and a night on duty may be that long - from its beginning
                    # to its end, not more.
                    limit = e.resource_calendar_id.hours_per_day
                    if e._night_shift_from(current_date):
                        limit = (max(stop for _start, stop in work_time_ranges)
                                 - min(start for start, _stop in work_time_ranges)).total_seconds() / 3600
                    att_extra_vals['theoretical_work_time'] = min(att_extra_vals['theoretical_work_time'], limit)

                # Apply department tolerance settings
                # A row that is there is written also when nothing is left to say.
                if attendance_extra_id or (
                        sum(att_extra_vals.values()) - att_extra_vals.get('theoretical_work_time', 0.0)) > 0:
                    if e.department_id.ignore_early_come_time >= att_extra_vals['early_come_time']:
                        att_extra_vals['early_come_time'] = 0
                    if e.department_id.ignore_late_time >= att_extra_vals['late_time']:
                        # If late time is within tolerance, add it to actual work time
                        att_extra_vals['actual_work_time'] += att_extra_vals['late_time']
                        att_extra_vals['actual_work_time_day'] += att_extra_vals['late_time']
                        att_extra_vals['late_time'] = 0
                    if e.department_id.ignore_early_leave_time >= att_extra_vals['early_leave_time']:
                        # If early leave is within tolerance, add it to actual work time
                        att_extra_vals['actual_work_time'] += att_extra_vals['early_leave_time']
                        att_extra_vals['actual_work_time_day'] += att_extra_vals['early_leave_time']
                        att_extra_vals['early_leave_time'] = 0
                    if e.department_id.ignore_overtime >= att_extra_vals['overtime']:
                        att_extra_vals['overtime'] = 0
                        att_extra_vals['overtime_night'] = 0
                    if e.department_id.ignore_extra_time >= att_extra_vals['extra_time']:
                        att_extra_vals['extra_time'] = 0
                        att_extra_vals['extra_night'] = 0

                    # Create or update attendance extra record
                    if attendance_extra_id:
                        attendance_extra_id.sudo().write(att_extra_vals)
                    else:
                        att_extra_vals.update({
                            'employee_id': e.id,
                            'for_date': current_date
                        })
                        self.env['hr.attendance.extra'].sudo().create(att_extra_vals)
                current_date += timedelta(days=1)

    @api.model
    def get_work_time_details(self, for_date, work_time_ranges, attendance_ranges,
                              day_period=(time(6, 0), time(22, 0)), day_periods=None):
        """Calculate detailed work time metrics for a specific date.
        
        This method analyzes attendance records against work schedules to calculate:
        - Theoretical vs actual work time
        - Late arrivals and early departures
        - Overtime and extra time
        - Day vs night time split
        
        :param for_date: Date to calculate for
        :param work_time_ranges: List of scheduled work periods
        :param attendance_ranges: List of actual attendance periods
        :param day_period: Time range considered as "day" (vs "night")
        :param day_periods: The same as moments, (start, end) of each day a stay may reach into
        :return: Dictionary with calculated time metrics in hours
        """

        def day_time_intersection():
            """Get day period ranges for previous, current and next day."""
            # The day before and the day after too: a stay may reach into them.
            return day_periods or [
                tuple(datetime.combine(for_date + timedelta(days=days), clock) for clock in day_period)
                for days in (-1, 0, 1)]

        def day_time(time_ranges):
            """Calculate time during day period from time ranges."""
            if not time_ranges:
                return 0
            return self._total_time(self._intersection_time(time_ranges, day_time_intersection()))

        def early_time(work_time_ranges, attendance_ranges):
            """Calculate early arrival time (arrived before work start)."""
            if not attendance_ranges or not work_time_ranges:
                return 0

            first_attendance, first_work = attendance_ranges[0][0], work_time_ranges[0][0]
            return max(0, (first_work - first_attendance).total_seconds())

        def late_time(work_time_ranges, attendance_ranges):
            """Calculate late arrival time (arrived after work start)."""
            if not attendance_ranges or not work_time_ranges:
                return 0
            first_attendance, first_work = attendance_ranges[0][0], work_time_ranges[0][0]
            return max(0, (first_attendance - first_work).total_seconds())

        def early_leave_time(work_time_ranges, attendance_ranges):
            """Calculate early leave time (left before work end)."""
            # Filter out attendances without check_out
            attendance_ranges = [range for range in attendance_ranges if range[1]]
            if not attendance_ranges or not work_time_ranges:
                return 0
            last_attendance, last_work = (attendance_ranges[-1][1] or attendance_ranges[-1][0]), work_time_ranges[-1][1]
            return max(0, (last_work - last_attendance).total_seconds())

        def overtime(work_time_ranges, attendance_ranges):
            """Calculate overtime (work after scheduled end)."""
            # Filter out attendances without check_out
            attendance_ranges = [range for range in attendance_ranges if range[1]]
            if not work_time_ranges or not attendance_ranges:
                return 0
            overtime_intersec = [(work_time_ranges[-1][1], work_time_ranges[-1][1] + timedelta(days=1))]
            overtime_ranges = self._intersection_time(attendance_ranges, overtime_intersec)
            return self._total_time(overtime_ranges)

        def overtime_night(work_time_ranges, attendance_ranges):
            """Calculate night portion of overtime."""
            # Filter out attendances without check_out
            attendance_ranges = [range for range in attendance_ranges if range[1]]
            if not work_time_ranges or not attendance_ranges:
                return 0
            # Overtime begins where the schedule ends, not where the person left.
            overtime_intersec = [(work_time_ranges[-1][1], work_time_ranges[-1][1] + timedelta(days=1))]
            overtime_ranges = self._intersection_time(attendance_ranges, overtime_intersec)
            overtime_day_ranges = self._intersection_time(overtime_ranges, day_time_intersection())
            return self._total_time(overtime_ranges) - self._total_time(overtime_day_ranges)

        def extra_time(work_time_ranges, attendance_ranges):
            """Calculate extra time (attendance on non-working day)."""
            # Filter out attendances without check_out
            attendance_ranges = [range for range in attendance_ranges if range[1]]
            if not work_time_ranges and attendance_ranges:
                return self._total_time(attendance_ranges)
            return 0

        def extra_night(work_time_ranges, attendance_ranges):
            """Calculate night portion of extra time."""
            # Filter out attendances without check_out
            attendance_ranges = [range for range in attendance_ranges if range[1]]
            if not work_time_ranges and attendance_ranges:
                extra_day_intersec = self._intersection_time(attendance_ranges, day_time_intersection())
                extra_day_time = self._total_time(extra_day_intersec)
                return extra_time(work_time_ranges, attendance_ranges) - extra_day_time
            else:
                return 0

        # Log debug information
        debug_msg = ''
        debug_msg += 'Work Ranges:\n'
        for start_time, end_time in work_time_ranges:
            formatted_start_time = start_time.strftime('%Y-%m-%d %H:%M')
            formatted_end_time = end_time.strftime('%Y-%m-%d %H:%M') if end_time else "-"
            debug_msg += f'{formatted_start_time} - {formatted_end_time}' + '\n'
        debug_msg += 'Attendance Ranges:\n'
        for start_time, end_time in attendance_ranges:
            formatted_start_time = start_time.strftime('%Y-%m-%d %H:%M')
            formatted_end_time = end_time.strftime('%Y-%m-%d %H:%M') if end_time else "-"
            debug_msg += f'{formatted_start_time} - {formatted_end_time}' + '\n'
        debug_msg += 'Daily period:\n'
        debug_msg += ', '.join(f"{begins} - {ends}" for begins, ends in day_time_intersection()) + '\n'
        _logger.debug(debug_msg)

        # Calculate all time metrics
        theoretical_work_time = self._total_time(work_time_ranges)
        extra_time_value = extra_time(work_time_ranges, attendance_ranges)
        extra_night_time = extra_night(work_time_ranges, attendance_ranges)

        if extra_time_value > 0:
            # On non-working days, no early/late/overtime calculations
            early_come_time = 0
            late_time_value = 0
            early_leave_time_value = 0
            overtime_value = 0
            overtime_night_time = 0
        else:
            # Calculate deviations from schedule
            early_come_time = early_time(work_time_ranges, attendance_ranges)
            late_time_value = late_time(work_time_ranges, attendance_ranges)
            early_leave_time_value = early_leave_time(work_time_ranges, attendance_ranges)
            overtime_value = overtime(work_time_ranges, attendance_ranges)
            overtime_night_time = overtime_night(work_time_ranges, attendance_ranges)

        # Calculate actual work time
        list_of_intersection = self._intersection_time(work_time_ranges, attendance_ranges)
        actual_work_time = self._total_time(list_of_intersection)
        actual_work_time_day = day_time(list_of_intersection)
        actual_work_time_night = actual_work_time - actual_work_time_day

        # Prepare return data (convert seconds to hours)
        data = {
            "theoretical_work_time": theoretical_work_time / 3600,
            "actual_work_time": actual_work_time / 3600,
            "actual_work_time_day": actual_work_time_day / 3600,
            "actual_work_time_night": actual_work_time_night / 3600,
            "early_come_time": early_come_time / 3600,
            "late_time": late_time_value / 3600,
            "early_leave_time": early_leave_time_value / 3600,
            "overtime": overtime_value / 3600,
            "overtime_night": overtime_night_time / 3600,
            "extra_time": extra_time_value / 3600,
            "extra_night": extra_night_time / 3600
        }

        # Log calculated values
        debug_msg = ''
        for key, value in data.items():
            debug_msg += f"{key.replace('_', ' ').title()}: {value:.2f} hours" + '\n'
        debug_msg += '-----------------------------------------------------------\n'
        _logger.debug(debug_msg)

        # Validate calculated times before returning
        self._validate_time_calculations(
            theoretical_work_time, actual_work_time, actual_work_time_day, 
            actual_work_time_night, early_come_time, late_time_value,
            early_leave_time_value, overtime_value, extra_time_value
        )

        return data
    
    def _validate_time_calculations(self, theoretical_work_time, actual_work_time, 
                                   actual_work_time_day, actual_work_time_night,
                                   early_come_time, late_time_value, early_leave_time_value,
                                   overtime_value, extra_time_value):
        """Validate calculated time values for consistency.
        
        This method ensures all calculated times are valid:
        - No negative values
        - Day + night time equals total time
        - Extra time calculations are consistent
        
        :raises ValueError: If validation fails
        """
        time_values = {
            'theoretical_work_time': theoretical_work_time,
            'actual_work_time': actual_work_time,
            'actual_work_time_day': actual_work_time_day,
            'actual_work_time_night': actual_work_time_night,
            'early_come_time': early_come_time,
            'late_time': late_time_value,
            'early_leave_time': early_leave_time_value,
            'overtime': overtime_value,
            'extra_time': extra_time_value
        }
        
        # Check for negative times
        negative_times = [(k, v) for k, v in time_values.items() if v < 0]
        if negative_times:
            error_msg = "Negative time values found: " + ", ".join([f"{k}={v/3600:.2f}h" for k, v in negative_times])
            _logger.error(error_msg)
            raise ValueError(error_msg)
        
        # Check total work time consistency with improved tolerance for floating point errors
        time_diff = abs(actual_work_time - (actual_work_time_day + actual_work_time_night))
        if time_diff > 0.01:  # Allow 0.01 second difference for floating point errors
            error_msg = (f"Total actual work time ({actual_work_time/3600:.2f}h) doesn't match "
                        f"day ({actual_work_time_day/3600:.2f}h) + night ({actual_work_time_night/3600:.2f}h) work time. "
                        f"Difference: {time_diff} seconds")
            _logger.error(error_msg)
            raise ValueError(error_msg)
        
        # Check extra time consistency
        if extra_time_value > 0:
            # When working on non-scheduled day, other deviation times should be zero
            non_zero_times = [(k, v) for k, v in {
                'early_come_time': early_come_time,
                'late_time': late_time_value,
                'early_leave_time': early_leave_time_value,
                'overtime': overtime_value
            }.items() if v > 0]
            if non_zero_times:
                warning_msg = f"Extra time found ({extra_time_value/3600:.2f}h) but other times are not zero: " + ", ".join([f"{k}={v/3600:.2f}h" for k, v in non_zero_times])
                _logger.warning(warning_msg)