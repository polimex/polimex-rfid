# -*- coding: utf-8 -*-
from collections import defaultdict
from dateutil.rrule import rrule, DAILY

from odoo import api, fields, models
from datetime import datetime, timedelta, time, date
from pytz import timezone, UTC
import logging

from odoo.tools import float_compare

_logger = logging.getLogger(__name__)


class HrEmployee(models.Model):
    _inherit = 'hr.employee'

    attendance_extra_ids = fields.One2many(
        comodel_name='hr.attendance.extra',
        inverse_name='employee_id',
        groups='hr_attendance.group_hr_attendance_user'
    )

    @api.model
    def _total_time(self, time_ranges):
        return sum((end - start).total_seconds() for start, end in time_ranges)

    @api.model
    def _intersection_time(self, time_ranges1, time_ranges2):
        # intersection = [(max(start1, start2), min(end1, end2)) for start1, end1 in time_ranges1 for start2, end2 in
        #                 time_ranges2 if end1 and end2 and end1 > start2 and end2 > start1]
        intersection = [(max(start1, start2), min(end1, end2))
                        for start1, end1 in time_ranges1
                        for start2, end2 in time_ranges2
                        if end1 and end2 and start1 <= end2 and start2 <= end1]
        return intersection

    def _line_to_tz_datetime(self, for_date, line, tz):
        """Convert resource calendar line to UTC datetime range."""
        ht = line.hour_to
        dt = for_date
        if float_compare(ht, 24.00, 2) == 0:
            ht = 0.0
            dt = for_date + timedelta(days=1)
        return (
            tz.localize(
                datetime.combine(for_date,
                                 time(hour=int(line.hour_from),
                                      minute=int((line.hour_from % 1) * 60)))).astimezone(UTC).replace(tzinfo=None),
            tz.localize(
                datetime.combine(dt,
                                 time(hour=int(ht),
                                      minute=int((ht % 1) * 60)))).astimezone(UTC).replace(tzinfo=None)
        )

    def _convert_day_period_to_utc(self, day_period, tz, for_date):
        """Convert day period tuple to UTC time tuple."""
        start_time_local = datetime.combine(for_date, day_period[0])
        end_time_local = datetime.combine(for_date, day_period[1])

        start_time_utc = tz.localize(start_time_local).astimezone(UTC)
        end_time_utc = tz.localize(end_time_local).astimezone(UTC)

        day_period_utc = (start_time_utc.time(), end_time_utc.time())
        return day_period_utc

    def update_extra_attendance_data(self, from_datetime, to_datetime=None, overwrite_existing=False):
        # Validate input dates
        if not from_datetime:
            _logger.warning('update_extra_attendance_data called without from_datetime')
            return

        to_datetime = to_datetime or from_datetime

        for e in self:
            _logger.info('Attendance extra calculation for %s' % e.name)
            tz = timezone(e.resource_calendar_id.tz) if e.resource_calendar_id.tz else UTC

            # Batch prefetch - ONE query for all attendance_extra records in period
            period_start = datetime.combine(from_datetime, datetime.min.time())
            period_end = datetime.combine(to_datetime, datetime.max.time())

            existing_extras = self.env['hr.attendance.extra'].sudo().search([
                ('employee_id', '=', e.id),
                ('for_date', '>=', from_datetime),
                ('for_date', '<=', to_datetime),
            ])
            # Group by date for O(1) lookup
            extras_by_date = {extra.for_date: extra for extra in existing_extras}

            # Batch prefetch - ONE query for all attendances in period
            all_attendances = self.env['hr.attendance'].search([
                ('employee_id', '=', e.id),
                '|',
                '&',
                ('check_in', '>=', period_start),
                ('check_in', '<=', period_end),
                '&',
                ('check_in', '<', period_start),
                '|',
                ('check_out', '>=', period_start),
                ('check_out', '=', False)
            ], order='check_in')

            # Pre-group calendar lines by weekday (cache)
            calendar_lines_by_weekday = defaultdict(list)
            for line in e.resource_calendar_id.attendance_ids:
                calendar_lines_by_weekday[line.dayofweek].append(line)

            # Prepare bulk operations
            extras_to_create = []
            extras_to_update = []
            extras_to_unlink = self.env['hr.attendance.extra']

            current_date = from_datetime
            while current_date <= to_datetime:
                # Use O(1) dict lookup instead of search
                attendance_extra_id = extras_by_date.get(current_date)
                if not overwrite_existing and attendance_extra_id:
                    current_date += timedelta(days=1)
                    continue

                # Filter attendances for current date from pre-fetched recordset
                current_date_start = datetime.combine(current_date, datetime.min.time())
                current_date_end = datetime.combine(current_date, datetime.max.time())

                attendances = all_attendances.filtered(
                    lambda a: (a.check_in >= current_date_start and a.check_in < current_date_end) or
                             (a.check_in < current_date_start and (not a.check_out or a.check_out >= current_date_start))
                )

                # Process attendances, including those without check_out
                attendance_ranges = []
                now = datetime.now()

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
                        # Missing check_out - apply zone rules
                        zone = att.in_zone_id if hasattr(att, 'in_zone_id') else None
                        if zone and zone.max_time_in_zone > 0:
                            max_duration = timedelta(hours=zone.max_time_in_zone)
                            time_in_zone = now - check_in
                            if time_in_zone > max_duration:
                                # Auto-close with actual time worked, capped at max_time_in_zone
                                # This uses real worked hours instead of fixed auto_close_time_for_zone
                                check_out = check_in + max_duration
                                _logger.info('Auto-closing attendance for %s on %s at max duration %.1f hours (zone: %s, actual: %.1f)',
                                            e.name, current_date.strftime('%Y-%m-%d'),
                                            zone.max_time_in_zone, zone.name, time_in_zone.total_seconds() / 3600)
                            else:
                                # Still within max time - use current time
                                check_out = now
                        else:
                            # No zone or no max time configured - use current time
                            check_out = now
                            if (now - check_in) > timedelta(hours=24):
                                _logger.warning('Attendance without check_out for %s exceeds 24 hours on %s',
                                               e.name, current_date.strftime('%Y-%m-%d'))
                    
                    attendance_ranges.append((check_in, check_out))
                
                # Check if we have any attendance data to process
                if not attendance_ranges:
                    # No attendance records for this day
                    if overwrite_existing and attendance_extra_id:
                        extras_to_unlink |= attendance_extra_id
                    current_date += timedelta(days=1)
                    continue

                # Use pre-grouped calendar lines
                weekday = str(current_date.weekday())
                line_ids = calendar_lines_by_weekday.get(weekday, [])
                work_time_ranges = [self._line_to_tz_datetime(current_date, line, tz) for line in line_ids]

                shift_number = None
                if e.resource_calendar_id.daily_ranges_are_shifts:
                    shift_intersections = [self._total_time(self._intersection_time([wr], attendance_ranges))
                                           for wr in work_time_ranges]
                    if shift_intersections:
                        max_shift_time = max(shift_intersections)
                        shift_number = shift_intersections.index(max_shift_time)
                        work_time_ranges = [work_time_ranges[shift_number]]

                try:
                    att_extra_vals = self.get_work_time_details(
                        for_date=current_date,
                        work_time_ranges=work_time_ranges,
                        attendance_ranges=attendance_ranges,
                        day_period=self._convert_day_period_to_utc((time(6, 0), time(22, 0)), tz, current_date)
                    )
                except Exception as ex:
                    _logger.error('ERROR in Attendance extra calculation for %s on date %s: %s' % (e.name, current_date, str(ex)))
                    _logger.error('Work ranges: %s' % work_time_ranges)
                    _logger.error('Attendance ranges: %s' % attendance_ranges)
                    current_date += timedelta(days=1)
                    continue

                if shift_number is not None:
                    att_extra_vals['shift_number'] = shift_number + 1
                if att_extra_vals.get('theoretical_work_time', None) is not None and att_extra_vals['theoretical_work_time'] > 20:
                    att_extra_vals['theoretical_work_time'] = min(att_extra_vals['theoretical_work_time'], e.resource_calendar_id.hours_per_day)

                if att_extra_vals and (sum(att_extra_vals.values()) - att_extra_vals.get('theoretical_work_time', 0.0)) > 0:
                    if e.department_id.ignore_early_come_time >= att_extra_vals['early_come_time']:
                        att_extra_vals['early_come_time'] = 0
                    if e.department_id.ignore_late_time >= att_extra_vals['late_time']:
                        att_extra_vals['actual_work_time'] += att_extra_vals['late_time']
                        att_extra_vals['actual_work_time_day'] += att_extra_vals['late_time']
                        att_extra_vals['late_time'] = 0
                    if e.department_id.ignore_early_leave_time >= att_extra_vals['early_leave_time']:
                        att_extra_vals['actual_work_time'] += att_extra_vals['early_leave_time']
                        att_extra_vals['actual_work_time_day'] += att_extra_vals['early_leave_time']
                        att_extra_vals['early_leave_time'] = 0
                    if e.department_id.ignore_overtime >= att_extra_vals['overtime']:
                        att_extra_vals['overtime'] = 0
                        att_extra_vals['overtime_night'] = 0
                    if e.department_id.ignore_extra_time >= att_extra_vals['extra_time']:
                        att_extra_vals['extra_time'] = 0
                        att_extra_vals['extra_night'] = 0

                    # Collect for batch operations
                    if attendance_extra_id:
                        extras_to_update.append((attendance_extra_id, att_extra_vals))
                    else:
                        att_extra_vals.update({
                            'employee_id': e.id,
                            'for_date': current_date
                        })
                        extras_to_create.append(att_extra_vals)

                current_date += timedelta(days=1)

            # Batch operations - execute once at the end
            if extras_to_create:
                self.env['hr.attendance.extra'].sudo().create(extras_to_create)
            for extra, vals in extras_to_update:
                extra.sudo().write(vals)
            if extras_to_unlink:
                extras_to_unlink.sudo().unlink()

    @api.model
    def get_work_time_details(self, for_date, work_time_ranges, attendance_ranges,
                              day_period=(time(6, 0), time(22, 0))):

        def day_time_intersection():
            return [
                (datetime.combine(for_date - timedelta(days=1), day_period[0]),
                 datetime.combine(for_date - timedelta(days=1), day_period[1])),
                (datetime.combine(for_date, day_period[0]), datetime.combine(for_date, day_period[1])),
                (datetime.combine(for_date + timedelta(days=1), day_period[0]),
                 datetime.combine(for_date + timedelta(days=1), day_period[1])),
            ]

        def day_time(time_ranges):
            if not time_ranges:
                return 0
            return self._total_time(self._intersection_time(time_ranges, day_time_intersection()))

        def early_time(work_time_ranges, attendance_ranges):
            if not attendance_ranges or not work_time_ranges:
                return 0

            first_attendance, first_work = attendance_ranges[0][0], work_time_ranges[0][0]
            return max(0, (first_work - first_attendance).total_seconds())

        def late_time(work_time_ranges, attendance_ranges):
            if not attendance_ranges or not work_time_ranges:
                return 0
            first_attendance, first_work = attendance_ranges[0][0], work_time_ranges[0][0]
            return max(0, (first_attendance - first_work).total_seconds())

        def early_leave_time(work_time_ranges, attendance_ranges):
            attendance_ranges = [range for range in attendance_ranges if range[1]]
            if not attendance_ranges:
                return 0
            last_attendance, last_work = (attendance_ranges[-1][1] or attendance_ranges[-1][0]), work_time_ranges[-1][1]
            return max(0, (last_work - last_attendance).total_seconds())

        def overtime(work_time_ranges, attendance_ranges):
            attendance_ranges = [range for range in attendance_ranges if range[1]]
            if not work_time_ranges or not attendance_ranges:
                return 0
            overtime_intersec = [(work_time_ranges[-1][1], work_time_ranges[-1][1] + timedelta(days=1))]
            overtime_ranges = self._intersection_time(attendance_ranges, overtime_intersec)
            return self._total_time(overtime_ranges)

        def overtime_night(work_time_ranges, attendance_ranges):
            attendance_ranges = [range for range in attendance_ranges if range[1]]
            if not work_time_ranges or not attendance_ranges:
                return 0
            # Overtime begins where the schedule ends, not where the person left.
            overtime_intersec = [(work_time_ranges[-1][1], work_time_ranges[-1][1] + timedelta(days=1))]
            overtime_ranges = self._intersection_time(attendance_ranges, overtime_intersec)
            overtime_day_ranges = self._intersection_time(overtime_ranges, day_time_intersection())
            return self._total_time(overtime_ranges) - self._total_time(overtime_day_ranges)

        def extra_time(work_time_ranges, attendance_ranges):
            attendance_ranges = [range for range in attendance_ranges if range[1]]
            if not work_time_ranges and attendance_ranges:
                return self._total_time(attendance_ranges)
            return 0

        def extra_night(work_time_ranges, attendance_ranges):
            attendance_ranges = [range for range in attendance_ranges if range[1]]
            if not work_time_ranges and attendance_ranges:
                extra_day_intersec = self._intersection_time(attendance_ranges, day_time_intersection())
                extra_day_time = self._total_time(extra_day_intersec)
                return extra_time(work_time_ranges, attendance_ranges) - extra_day_time
            else:
                return 0

        # Only build debug strings if debug logging is enabled
        if _logger.isEnabledFor(logging.DEBUG):
            debug_msg = 'Work Ranges:\n'
            for start_time, end_time in work_time_ranges:
                formatted_start_time = start_time.strftime('%Y-%m-%d %H:%M')
                formatted_end_time = end_time.strftime('%Y-%m-%d %H:%M') if end_time else "-"
                debug_msg += f'{formatted_start_time} - {formatted_end_time}\n'
            debug_msg += 'Attendance Ranges:\n'
            for start_time, end_time in attendance_ranges:
                formatted_start_time = start_time.strftime('%Y-%m-%d %H:%M')
                formatted_end_time = end_time.strftime('%Y-%m-%d %H:%M') if end_time else "-"
                debug_msg += f'{formatted_start_time} - {formatted_end_time}\n'
            debug_msg += f"Daily period:\n{day_period[0].strftime('%H:%M')} - {day_period[1].strftime('%H:%M')}\n"
            _logger.debug(debug_msg)

        theoretical_work_time = self._total_time(work_time_ranges)
        extra_time_value = extra_time(work_time_ranges, attendance_ranges)
        extra_night_time = extra_night(work_time_ranges, attendance_ranges)

        if extra_time_value > 0:
            early_come_time = 0
            late_time_value = 0
            early_leave_time_value = 0
            overtime_value = 0
            overtime_night_time = 0
        else:
            early_come_time = early_time(work_time_ranges, attendance_ranges)
            late_time_value = late_time(work_time_ranges, attendance_ranges)
            early_leave_time_value = early_leave_time(work_time_ranges, attendance_ranges)
            overtime_value = overtime(work_time_ranges, attendance_ranges)
            overtime_night_time = overtime_night(work_time_ranges, attendance_ranges)

        list_of_intersection = self._intersection_time(work_time_ranges, attendance_ranges)
        actual_work_time = self._total_time(list_of_intersection)
        actual_work_time_day = day_time(list_of_intersection)
        actual_work_time_night = actual_work_time - actual_work_time_day
        # actual_work_time_night = night_time(list_of_intersection)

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

        # Only build result debug strings if debug logging is enabled
        if _logger.isEnabledFor(logging.DEBUG):
            debug_msg = ''
            for key, value in data.items():
                debug_msg += f"{key.replace('_', ' ').title()}: {value:.2f} hours\n"
            debug_msg += '-----------------------------------------------------------\n'
            _logger.debug(debug_msg)

        # Improved assertion handling with more detailed error messages
        try:
            # Check for negative times
            for key, value in [
                ('theoretical_work_time', theoretical_work_time),
                ('actual_work_time', actual_work_time),
                ('actual_work_time_day', actual_work_time_day),
                ('actual_work_time_night', actual_work_time_night),
                ('early_come_time', early_come_time),
                ('late_time', late_time_value),
                ('early_leave_time', early_leave_time_value),
                ('overtime', overtime_value),
                ('extra_time', extra_time_value)
            ]:
                if value < 0:
                    raise ValueError(f"Negative time found for {key}: {value/3600:.2f} hours")

            # Check work time consistency with tolerance for floating point errors
            time_diff = abs(actual_work_time - (actual_work_time_day + actual_work_time_night))
            if time_diff > 0.01:  # Allow 0.01 second difference for floating point errors
                raise ValueError(f"Total actual work time ({actual_work_time/3600:.2f}h) doesn't match "
                               f"day ({actual_work_time_day/3600:.2f}h) + night ({actual_work_time_night/3600:.2f}h) work time. "
                               f"Difference: {time_diff} seconds")

            # Check extra time consistency
            if extra_time_value > 0:
                non_zero_times = []
                if early_come_time > 0:
                    non_zero_times.append(f'early_come_time={early_come_time/3600:.2f}h')
                if late_time_value > 0:
                    non_zero_times.append(f'late_time={late_time_value/3600:.2f}h')
                if early_leave_time_value > 0:
                    non_zero_times.append(f'early_leave_time={early_leave_time_value/3600:.2f}h')
                if overtime_value > 0:
                    non_zero_times.append(f'overtime={overtime_value/3600:.2f}h')

                if non_zero_times:
                    raise ValueError(f"Extra time found ({extra_time_value/3600:.2f}h) but other times are not zero: {', '.join(non_zero_times)}")

        except ValueError as e:
            _logger.error(f"Attendance calculation validation error: {str(e)}")
            _logger.error(f"For date: {for_date}, Data: {data}")
            raise

        return data
