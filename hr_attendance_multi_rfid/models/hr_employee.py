import logging
from collections import defaultdict, namedtuple
from datetime import date, datetime, time, timedelta
from itertools import chain
from zoneinfo import ZoneInfo

from odoo import _, api, exceptions, fields, models
from odoo.tools import format_date
from odoo.tools.date_utils import to_timezone

from .hr_attendance import (
    A_SCHEDULE_REACHES_MIDNIGHT_WITHIN,
    LONGEST_BREAK,
    LONGEST_BREAK_OF_A_NIGHT,
    reaches_midnight,
    stay_outlasts,
    work_goes_on_since,
    work_goes_on_until,
)

_logger = logging.getLogger(__name__)

# An attendance without a check-out has not ended yet: for the rebuild's
# overlap arithmetic it runs to the end of time.
STILL_OPEN = datetime.max

# How many days a message names one by one; a holiday is of the whole company.
DAYS_NAMED_IN_A_MESSAGE = 5

# How many of the passages after a rebuilt period are read at a time: a night
# usually ends at the first of them.
PASSAGES_READ_ON_AT_A_TIME = 20
# Given only to a passage through a zone that follows the person.
REASONS_OF_A_FOLLOWED_PASSAGE = ('already_inside', 'superseded', 'nothing_to_close', 'manual_record')

# A shift over midnight: its first and its last moment, and the rows of work in
# it as core gives them (start, stop, records).
NightShift = namedtuple('NightShift', ('begins', 'ends', 'work'))


class HrEmployee(models.Model):
    _name = "hr.employee"
    _inherit = "hr.employee"

    def _last_stay(self, before=None):
        """The person's last attendance, open or not.

        Core's last_attendance_id may be its own mark of a missed day
        (hr.attendance._of_a_person_domain).

        :param before: naive UTC datetime - begun by then
        """
        self.ensure_one()
        begun = [('check_in', '<=', before)] if before else []
        return self.env['hr.attendance'].search([
            *begun,
            *self.env['hr.attendance']._of_a_person_domain(),
            ('employee_id', '=', self.id),
        ], order='check_in desc', limit=1)

    def _last_open_checkin(self, zone_id=None, before_dt=None):
        """Find the last open check-in for this employee.
        
        :param zone_id: Optional zone to filter by
        :param before_dt: Optional datetime to find check-ins before this time
        :return: hr.attendance record or False
        """
        self.ensure_one()
        if zone_id is not None:
            domain = [
                ('employee_id', '=', self.id),
                ('check_out', '=', False),
                ('in_zone_id', '=', zone_id),
            ]
            if before_dt is not None:
                domain.append(('check_in', '<=', before_dt))
            _last = self.env['hr.attendance'].search(domain, limit=1)
            if _last:
                return _last
        domain = [
            ('employee_id', '=', self.id),
            ('check_out', '=', False),
        ]
        if before_dt is not None:
            domain.append(('check_in', '<', before_dt))
        return self.env['hr.attendance'].search(domain, limit=1)

    def attendance_action_change_with_date(self, action_date, zone_id=None):
        """ Check In/Check Out action with support for out-of-order events.
        
        This method handles both real-time and historical attendance events:
        - Check In: Creates a new attendance record
        - Check Out: Finds and updates the appropriate attendance record
        
        For out-of-order events:
        - Check In: Always creates new attendance (may be inserted between existing ones)
        - Check Out: Finds the correct open attendance based on event time
        
        :param action_date: The datetime of the attendance action
        :param zone_id: Optional zone ID for the attendance
        :return: The created or modified attendance record
        """
        self.ensure_one()

        # First, look for an open attendance that could be closed by this event
        # This handles out-of-order check-outs properly
        open_attendance = self.env['hr.attendance'].search([
            ('employee_id', '=', self.id),
            ('check_out', '=', False),
            ('check_in', '<', action_date)  # Check-in must be before this event
        ], order='check_in desc', limit=1)
        
        # Determine if this should be a check-out based on:
        # 1. Existence of an open attendance that started before this event
        # 2. Current attendance state (for real-time events)
        should_check_out = open_attendance and (
            self.attendance_state == 'checked_in' or 
            self.env.context.get('force_check_out', False)
        )
        
        if should_check_out:
            # Validate that check_out is after check_in
            if action_date < open_attendance.check_in:
                _logger.warning(
                    'Attempted to set check_out (%s) before check_in (%s) for employee %s. '
                    'Setting check_out to check_in + 1 minute to maintain data integrity.',
                    action_date, open_attendance.check_in, self.name
                )
                # Set check_out to check_in + 1 minute to maintain valid record
                action_date = open_attendance.check_in + timedelta(minutes=1)
            
            # A machinery write, so the record stays rebuildable. The
            # no_validity_check a historical replay sets travels along on its
            # own: with_context ADDS to the context this code already runs
            # under, it does not replace it.
            open_attendance.with_context(
                rfid_machinery_write=True).check_out = action_date
            return open_attendance
        
        # For check-in or when no suitable open attendance found
        if self.attendance_state != 'checked_in' or not open_attendance:
            # Create new attendance record, stamped as made by the RFID
            # machinery so a rebuild can tell it from a typed-in one.
            vals = {
                'employee_id': self.id,
                'check_in': action_date,
                'in_zone_id': zone_id,
                'in_mode': 'rfid',
            }

            # A historical event's no_validity_check is already in the context
            # this create runs under, so the constraints are bypassed without
            # it having to be re-stated here.
            return self.env['hr.attendance'].create(vals)
        
        # If we get here, something went wrong
        raise exceptions.UserError(
            _('Cannot perform check out on %(empl_name)s, '
              'could not find corresponding check in. Your '
              'attendances have probably been modified manually '
              'by human resources.') % {'empl_name': self.name}
        )

    def _local_days_window(self, from_date, to_date):
        """These days of this person's calendar, as the moments that bound them.

        The operator picks days; door events and attendance records are
        moments. A day is only a day somewhere, so it is measured where the
        person works: their last day ends when midnight passes for them, not
        when it passes in London (_local_tz). Core turns a chosen day into a
        moment the same way
        (odoo/addons/hr_holidays/wizard/hr_leave_generate_multi_wizard.py:77-78),
        each end localized on its own, so a day on which the clocks change is
        23 or 25 hours long, as it was lived.

        The last day is included whole, so the window ends where the next day
        begins and the bound is "before", not "up to".

        :return: (start, end) - naive UTC datetimes, as stored in the database
        """
        self.ensure_one()
        today = self._local_day(fields.Datetime.now())
        start, end = self._local_days_bounds(
            fields.Date.to_date(from_date) or today,
            fields.Date.to_date(to_date) or today)
        as_stored = to_timezone(None)
        return as_stored(start), as_stored(end)

    def _local_days_bounds(self, from_date, to_date):
        """The same days, as moments in this person's own zone.

        What core's calendar methods take: they read the day off the bounds'
        own date (hr_employee.py, _get_expected_attendances), so a bound
        in UTC would hand them the day before. Each end is localized on its
        own (see _local_days_window).
        """
        self.ensure_one()
        tz = ZoneInfo(self._local_tz())
        return (datetime.combine(from_date, time.min, tz),
                datetime.combine(to_date + timedelta(days=1), time.min, tz))

    def _day_of_a_stay(self, check_in):
        """The day whose schedule a stay is judged by, and whose work it is.

        The day the clock showed when the person came in. A module that files
        some stays under another day answers here (hr_attendance_late: in at
        23:50 for a shift from midnight is of the next one), so that the
        verdict on a stay, its credit and the export to payroll follow it.
        A stay begun after midnight on last evening's shift is recognized
        whichever of the two days is answered (hr.attendance._night_shift).

        On a schedule with no work up to midnight the answer has to depend on
        the schedule, the weekday and the clock alone: the check of a whole
        history asks once for all such entries (limits_of_days).

        :param check_in: naive UTC datetime
        :return: date - a day of the person's own calendar
        """
        self.ensure_one()
        return self._local_day(check_in)

    def _schedule_rows(self, calendar, begins, ends):
        """The rows of a schedule in a stretch of this person's time.

        As the schedule stands: no holiday and no leave taken out.

        :param begins: zone-aware, as _local_days_bounds gives it; `ends` too
        :return: [(start, stop, records)] - core's intervals, in order
        """
        self.ensure_one()
        return list(
            calendar._attendance_intervals_batch(
                begins,
                ends,
                resources_per_tz={ZoneInfo(self._local_tz()): self.resource_id},
            )[self.resource_id.id]
        )

    def _schedule_breaks(self, calendar, begins, ends, longest=LONGEST_BREAK):
        """The breaks of a schedule in a stretch of this person's time.

        The time between two rows of its work, also over midnight. None on a
        schedule without hours of the clock.

        :param begins: zone-aware, as _local_days_bounds gives it; `ends` too
        :param longest: what is longer than this is no break
        :return: [(start, stop)], in order
        """
        self.ensure_one()
        if not calendar or calendar._is_flexible() or calendar._is_duration_based():
            return []
        # With the rows around it: a break may begin or end outside.
        rows = self._schedule_rows(calendar, begins - longest, ends + longest)
        between = []
        reached = None
        for start, stop, _records in rows:
            if reached and A_SCHEDULE_REACHES_MIDNIGHT_WITHIN < start - reached <= longest:
                between.append((max(reached, begins), min(start, ends)))
            reached = max(reached or stop, stop)
        return [(start, stop) for start, stop in between if start < stop]

    def _break_hours_between(self, check_in, check_out):
        """How much of the breaks of this person's schedule lies in a stay.

        Each day by the schedule in force on it.

        :param check_in: naive UTC datetime; `check_out` too
        :return: hours
        """
        self.ensure_one()
        # sudo: whoever badges in, or an officer entering a stay, may have no
        # access to the schedule or the contract; only hours leave this method.
        person = self.sudo()
        as_stored = to_timezone(None)
        hours = 0.0
        day, last_day = person._local_day(check_in), person._local_day(check_out)
        while day <= last_day:
            breaks = person._schedule_breaks(
                person._calendar_in_force(day), *person._local_days_bounds(day, day))
            for start, stop in breaks:
                begins, ends = max(as_stored(start), check_in), min(as_stored(stop), check_out)
                hours += max((ends - begins).total_seconds(), 0.0) / 3600.0
            day += timedelta(days=1)
        return hours

    def _calendar_in_force(self, day):
        """The working schedule this person is on that day, as core chooses it.

        :param day: date
        :return: resource.calendar
        """
        self.ensure_one()
        versions = self.sudo()._get_versions_with_contract_overlap_with_period(day, day)
        in_force = versions.filtered(lambda v: v.date_start <= day <= (v.date_end or date.max))
        calendar = in_force[:1].resource_calendar_id if versions else self.resource_calendar_id
        return calendar or self.company_id.resource_calendar_id

    def _night_shift_through(self, day, calendar=None):
        """The shift that is running when a day of this person's calendar begins.

        The one answer behind the limit of a stay, the hours it is credited
        and the row of the daily figures it is filed under. Read from the
        schedule as it stands, with no holiday and no leave taken out: Tuesday
        being a holiday does not make Monday night two hours long. And from
        the schedule of the evening it began in, whatever the person moves to
        at midnight.

        :param day: date - the day that begins while the shift is running
        :param calendar: resource.calendar; the one in force that evening when
                         not given
        :return: NightShift, zone-aware; None when nothing runs through that
                 midnight, or when the work has been going on since the
                 midnight before or goes on until the next one: a schedule
                 that does not stop has no night shift.
        """
        self.ensure_one()
        evening = day - timedelta(days=1)
        calendar = calendar or self._calendar_in_force(evening)
        if not calendar or calendar._is_flexible() or not calendar._works_until_midnight():
            return None
        evening_begins, next_midnight = self._local_days_bounds(evening, day)
        midnight = self._local_days_bounds(day, day)[0]
        work = self._schedule_rows(calendar, evening_begins, next_midnight)
        # Cut at midnight: each half belongs to the side it is asked about on.
        breaks = [
            part for bounds in ((evening_begins, midnight), (midnight, next_midnight))
            for part in self._schedule_breaks(calendar, *bounds, longest=LONGEST_BREAK_OF_A_NIGHT)
        ]
        begins = work_goes_on_since(
            [row for row in work if row[0] < midnight], midnight,
            [row for row in breaks if row[0] < midnight])
        ends = work_goes_on_until(
            [row for row in work if row[0] >= midnight], midnight,
            [row for row in breaks if row[0] >= midnight])
        if (not evening_begins < begins < midnight < ends
                or reaches_midnight(ends, next_midnight)):
            return None
        return NightShift(begins, ends, [row for row in work if begins <= row[0] and row[1] <= ends])

    def _shift_running_at_the_start_of(self, day, calendar=None):
        """The shift over the midnight a day begins with, as stays are judged by it.

        A module that knows more nights than the clock shows answers here,
        and answers _day_of_a_stay by the same ones (hr_attendance_late).

        :return: NightShift or None - _night_shift_through
        """
        self.ensure_one()
        return self._night_shift_through(day, calendar)

    def _ordinary_shift_hours(self, calendar):
        """How long an ordinary day of work is on this calendar, in hours.

        Core's average (hours_per_day) - except where a shift runs through
        midnight. Core divides the hours by the pages of the calendar that
        hold any (resource_calendar.py, _compute_hours_per_day), and five nights
        stand on six pages: 6.67 hours for a night of eight. There the hours
        are divided by the days on which work begins.
        """
        self.ensure_one()
        average = calendar.hours_per_day or 0.0
        if not calendar or calendar._is_flexible() or not calendar._works_until_midnight():
            return average
        monday = self._local_day(fields.Datetime.now())
        monday -= timedelta(days=monday.weekday())
        hours = begins = 0
        over_midnight = False
        # Two weeks, for the schedules that alternate them.
        for day in (monday + timedelta(days=n) for n in range(14)):
            day_begins, day_ends = self._local_days_bounds(day, day)
            rows = self._schedule_rows(calendar, day_begins, day_ends)
            last_night = self._night_shift_through(day, calendar)
            over_midnight |= bool(last_night)
            # By the clock of the schedule: the night the clocks change in is no shorter.
            hours += sum(row[2].duration_hours for row in rows)
            begins += any(row[0] >= (last_night.ends if last_night else day_begins) for row in rows)
        return hours / begins if over_midnight and begins else average

    def _shift_goes_on_until(self, shift):
        """Where the work of a shift over midnight ends for this person.

        A holiday or their own leave from midnight on ends it there; when
        nothing of the shift is left they came in although they were free,
        and stayed for the shift as it stands in the schedule.

        :param shift: _night_shift_through
        :return: zone-aware datetime
        """
        self.ensure_one()
        calendar = self._calendar_in_force(shift.begins.date())
        # The leaves core takes off a working day (_get_expected_attendances).
        left = calendar._work_intervals_batch(
            shift.begins, shift.ends,
            resources_per_tz={ZoneInfo(self._local_tz()): self.resource_id},
            domain=[('company_id', 'in', [False, self.company_id.id]), ('count_as', '=', 'absence')],
        )[self.resource_id.id]
        return max(
            (stop for start, stop, _meta in left if stop - start > A_SCHEDULE_REACHES_MIDNIGHT_WITHIN),
            default=shift.ends)

    def _recalc_clear_domain(self, period_start, period_end):
        """Which of this person's attendance a rebuild is asking to remove.

        What the RFID machinery itself made for the period (in_mode 'rfid'),
        inside it and nothing outside it - never what somebody typed in. A
        record entered by hand (manual, kiosk, systray, or anything else)
        cannot be worked out again from the door events, so deleting it would
        lose it for good; it is never asked for. Nor is one somebody refused,
        which would come back approved; and a part core's time rules cut from
        a stay goes where its stay goes (hr.attendance._parts_of_the_stay).
        """
        self.ensure_one()
        return [
            ('check_in', '>=', period_start),
            ('check_in', '<', period_end),
            ('employee_id', '=', self.id),
            ('in_mode', '=', 'rfid'),
            ('state', '!=', 'refused'),
            ('source_attendance_id', '=', False),
        ]

    @api.model
    def _recalc_attendance_context(self, judged_stands=False):
        """Resolve, once, what counts as an attendance door.

        Every employee in a rebuild is measured against the same zones and the
        same readers; reading them again for each person would repeat the same
        searches for nothing.

        :param judged_stands: a passage that made attendance when it came goes
            on making it, and one no zone followed goes on making none,
            whatever the zones and the tags of the person are now. For the
            replay nobody asked for: only a person who presses the button
            applies the present settings to days gone by
        """
        att_zone_ids = self.env['hr.rfid.zone'].search([('attendance', "=", True)])
        doors_with_attendance = att_zone_ids.mapped('door_ids')
        zones_by_door = dict.fromkeys(doors_with_attendance.ids, att_zone_ids.browse())
        for zone in att_zone_ids:
            for door in zone.door_ids:
                zones_by_door[door.id] |= zone
        return {
            'zones_by_door': zones_by_door,
            'judged_stands': judged_stands,
            'doors': doors_with_attendance,
            # Does ANY attendance zone follow only certain departments or
            # tags? Asked once here so that the installations which have none
            # - most of them - skip the per-employee question below entirely.
            'has_restricted_zones': bool(att_zone_ids.filtered(
                lambda z: z.permitted_department_ids or z.permitted_employee_category_ids)),
        }

    def recalc_attendance(self, from_date=None, to_date=None):
        """Recalculate attendance records from RFID events.

        This method processes RFID events to recreate attendance records,
        handling out-of-order events and various edge cases.

        Everything is done in one transaction here. A rebuild covering more
        than a handful of people belongs in the background - see
        hr.attendance.recalc.run, which drives the same per-employee work one
        committed person at a time.

        :param from_date: Start date for recalculation (default: 30 days ago)
        :param to_date: End date for recalculation (default: today)
        """
        # "Today" of the operator who asks, as core defaults a chosen day
        # (fields.Date.context_today), not of the server's UTC clock.
        today = fields.Date.context_today(self)
        if from_date is None:
            from_date = today - timedelta(days=30)
        to_date = to_date or today

        # The real chokepoint: every caller passes through here, so this is
        # where a module that forbids rebuilding gets its say. The hook itself
        # is declared in hr_rfid, which every module in this family depends on,
        # so no load order can leave a do-nothing version of it in front of the
        # one that actually refuses.
        self._check_recalc_allowed(from_date, to_date)

        ctx = self._recalc_attendance_context()
        for employee_id in self:
            employee_id._recalc_attendance_one(from_date, to_date, ctx)

    def _recompute_daily_figures(self, from_date, to_date):
        """The daily measurements of the period a rebuild has just replayed.

        Nothing to do here - this module makes attendance, it does not measure
        it. hr_attendance_late overrides this and recomputes its daily rows.

        It exists because rebuilding the attendance is only half of what the
        operator asked for. The measurements are recomputed by the write hooks
        of the records the rebuild touches, so the days that HAVE attendance
        come out right - and every other day in the period keeps whatever it
        was last told. Measured on a customer database after a rebuild of one
        June: 83 of 148 daily rows still carried the old figures, all of them
        days with no passage at all, which is what the operator was looking at
        and rightly called wrong.

        :return: [(employee id, date)] - the days that could not be measured
        """
        return []

    @api.model
    def _name_days_not_measured(self, days):
        """These days in words: the first few by name, how many more there are.

        :param days: [(employee id, date)], as _recompute_daily_figures gives
        """
        people = self.sudo().with_context(active_test=False)
        named = ", ".join(
            f"{people.browse(person_id).name} ({format_date(self.env, day)})"
            for person_id, day in days[:DAYS_NAMED_IN_A_MESSAGE])
        more = len(days) - DAYS_NAMED_IN_A_MESSAGE
        if more > 0:
            return self.env._("%(days)s and %(count)s more", days=named, count=more)
        return named

    @api.model
    def _warn_on_the_screen(self, message):
        """A warning that stays before whoever is working until they close it."""
        self.env.user._bus_send(
            'simple_notification', {'type': 'warning', 'sticky': True, 'message': message})

    def _replayed_stay(self, check_in, check_out, zone):
        """A record of the rebuild.

        Old passages bypass the overlap check the way live ones do: an open
        check-in inserted into the past would otherwise be refused.
        """
        self.ensure_one()
        return self.env['hr.attendance'].with_context(no_validity_check=True).create({
            'check_in': check_in,
            'check_out': check_out,
            'employee_id': self.id,
            'in_zone_id': zone.id,
            'in_mode': 'rfid',
            # A closed stay of the rebuild ended at a door, as the live one.
            **({'out_mode': 'rfid'} if check_out else {}),
        })

    def _passages_after(self, moment, doors):
        """The person's granted passages from a moment on, a few at a time.

        For the rebuild, which reads past its last day only for as long as the
        stay it is building needs.
        """
        self.ensure_one()
        Passage = self.env['hr.rfid.event.user']
        read = 0
        while passages := Passage.search([
            ('employee_id', '=', self.id),
            ('door_id', 'in', doors.ids),
            ('event_time', '>=', moment),
            ('event_action', '=', '1'),
        ], order='event_time, id', limit=PASSAGES_READ_ON_AT_A_TIME, offset=read):
            yield from passages
            read += len(passages)

    def _outlived_its_day(self, check_in, moment, limits):
        """hr.attendance._settle_before_new_entry's question, for an open stay
        with no record yet.

        :param limits: {check_in: (the stay, allowed hours, earlier hours)},
                       kept by the caller for the length of the replay
        """
        self.ensure_one()
        if check_in not in limits:
            stay = self.env['hr.attendance'].new({'employee_id': self.id, 'check_in': check_in})
            limits[check_in] = (stay, *stay._allowed_and_earlier_hours())
        stay, allowed, earlier = limits[check_in]
        return (stay_outlasts(check_in, moment, allowed, earlier)
                or stay._at_new_entry(moment)._is_left_behind_by(moment))

    def _who_follows_the_passages(self, event_ids, ctx, period_end):
        """Which of the doors of a rebuild actually follow THIS person.

        A zone limited to certain departments or tags is skipped on every live
        passage (hr.rfid.zone._check_employee_permit), so a rebuild that
        ignored the limit handed people attendance in zones that never tracked
        them - the same day told two different stories depending on which
        machine wrote it. A door shared with a zone that does follow them stays
        in, exactly as the live loop over zones leaves it in.

        :return: two functions of a passage: the zones that follow the person
            there, and whether it is followed at all
        """
        self.ensure_one()
        # Asked once per department and day, and once per event below: a big
        # tenant replays hundreds of thousands of them.
        zones_by_door = ctx['zones_by_door']
        passed_on = defaultdict(self.env['hr.rfid.zone'].browse)
        if ctx['has_restricted_zones']:
            for event in event_ids:
                passed_on[self._local_day(event.event_time)] |= zones_by_door[event.door_id.id]
        followed_on = {}

        def zones_that_follow(event):
            of_the_door = zones_by_door[event.door_id.id]
            if not ctx['has_restricted_zones']:
                return of_the_door
            if event.event_time >= period_end:
                # Read for the end of a stay begun before; what else the person
                # passed through on that day is not known here.
                return of_the_door._that_follow(self, event.department_id)
            day = self._local_day(event.event_time)
            asked = event.department_id, day
            if asked not in followed_on:
                followed_on[asked] = passed_on[day]._that_follow(
                    self, event.department_id, event.event_time)
            return of_the_door & followed_on[asked]

        # Read before anything is marked anew.
        judged = {}
        for event in event_ids if ctx['judged_stands'] else ():
            reason = event.no_attendance_reason
            if event.in_or_out in ('in', 'out') or reason in REASONS_OF_A_FOLLOWED_PASSAGE:
                judged[event.id] = True
            elif reason == 'not_tracked_here':
                judged[event.id] = False

        def is_followed(event):
            return judged[event.id] if event.id in judged else bool(zones_that_follow(event))

        return zones_that_follow, is_followed

    def _recalc_attendance_one(self, from_date, to_date, ctx):
        """Rebuild attendance for ONE employee, from the events in the period.

        Split out of recalc_attendance unchanged, so the background job can do
        one person, commit, and carry on. Deleting the period and replaying it
        is only consistent as a whole, which makes one person the smallest
        piece of work that can safely be committed on its own.

        :param ctx: the zones and readers from _recalc_attendance_context()
        :return: what was done, for the rebuild's report
        """
        self.ensure_one()
        # Asked again here: the background job calls this method directly, and
        # a rebuild that became forbidden while it was queued must not run.
        self._check_recalc_allowed(from_date, to_date)

        doors_with_attendance = ctx['doors']
        # Kept under its old name so the rebuilding code below reads exactly as
        # it did when it was the body of a loop over several employees.
        employee_id = self
        attendance_count = 0

        # The period the operator asked for. Both the events replayed and the
        # attendance deleted are cut to the same two moments: anything else
        # would delete a day it never replays, or replay a day it never
        # cleared. Past the end only what a stay begun in the period needs is
        # read: a night that began on the last day ends the morning after it.
        period_start, period_end = self._local_days_window(from_date, to_date)

        # Get all relevant events for this employee
        event_ids = self.env['hr.rfid.event.user'].search([
            ('employee_id', '=', employee_id.id),
            ('door_id', 'in', doors_with_attendance.mapped('id')),
            ('event_time', '>=', period_start),
            ('event_time', '<', period_end),
            ('event_action', '=', '1')  # Only granted access events
        ], order='event_time')

        if not event_ids:  # no events for processing
            # Still their period, still asked for: the figures are recomputed
            # even where there was nothing to replay.
            return {
                'event_count': 0, 'attendance_count': 0,
                'not_measured': self._recompute_daily_figures(from_date, to_date)}

        zones_that_follow, is_followed = employee_id._who_follows_the_passages(
            event_ids, ctx, period_end)

        # Remove the attendance this system made for the period, and only
        # that - what a person typed in by hand is theirs, not ours to replay.
        made_here = self.env['hr.attendance'].search(
            self._recalc_clear_domain(period_start, period_end))
        (made_here | made_here._parts_of_the_stays()).unlink()

        # What survived the clearing is a person's word - records typed in,
        # taken over or refused by an operator. The replay treats each as
        # settled ground: door events falling under one are consumed (the
        # person's record already accounts for them), and no machine record may
        # overlap one. Without this, the operator's 9:00-17:30 next to that
        # day's door events replayed into a SECOND overlapping record: the day
        # counted twice. An OPEN preserved record (no check-out yet) owns
        # everything from its check-in on: the human's standing statement wins
        # until they close or remove it and rebuild again.
        preserved = self.env['hr.attendance'].search([
            ('check_in', '>=', period_start),
            ('check_in', '<', period_end),
            ('employee_id', '=', employee_id.id),
            # Core's mark of a missed day is not a person's word - and treating
            # it as one would hand it the whole night: a 22:00-06:00 shift
            # straddles that midnight second and would never be replayed again.
            ('in_mode', '!=', 'technical'),
        ])
        # But for the parts core's time rules cut from a stay that began before
        # the period: they are that stay's.
        parts_carried = preserved.filtered(lambda a: a.in_mode == 'rfid' and a.state != 'refused')
        preserved -= parts_carried
        # A stay that began BEFORE the period and reaches into it. The clearing
        # above leaves it alone, because it began before the period, so the
        # passages inside the period that it already accounts for must not be
        # replayed a second time. They were: the entry inside it and its own
        # exit became a stay of their own over the first one and the day held
        # two overlapping records. Measured on a customer copy with the
        # rebuild starting on the 2nd of a month: 88 stays crossed the start,
        # and the exits of most were written off as "Nothing open to close".
        carried = self.env['hr.attendance'].search([
            ('employee_id', '=', employee_id.id),
            ('check_in', '<', period_start),
            '|', ('check_out', '=', False), ('check_out', '>=', period_start),
            ('in_mode', '!=', 'technical'),
        ], order='check_in')
        # A person's record from before the period is their word exactly like
        # one inside it, and is treated the same way below.
        carried_by_hand = carried.filtered(lambda a: a.in_mode != 'rfid' or a.state == 'refused')
        carried_ours = ((carried - carried_by_hand) | parts_carried)._whole_stays()
        carried_spans = [(a.check_in, a._left_at()) for a in carried_ours if a.check_out]
        # One of ours still open when the period starts is the stay the
        # person is in: the replay carries on from it, as the live machinery
        # would at their next passage, instead of leaving it open under every
        # stay that follows. Only the latest can be carried on -
        # the live machinery also settles the last open stay
        # (_last_open_checkin).
        ongoing = carried_ours.filtered(lambda a: not a.check_out)[-1:]

        # An open record (no check-out) runs to STILL_OPEN, so both questions
        # below are ordinary interval arithmetic on closed spans.
        preserved_spans = [(a.check_in, a.check_out or STILL_OPEN)
                           for a in preserved | carried_by_hand]

        def within_an_earlier_stay(moment):
            return any(start <= moment <= stop for start, stop in carried_spans)

        earlier_exits = {stop for _start, stop in carried_spans}

        def settled_by_a_person(moment):
            return any(start <= moment <= stop for start, stop in preserved_spans)

        def collides_with_a_person(start, stop):
            stop = stop or STILL_OPEN
            return any(start <= p_stop and p_start <= stop
                       for p_start, p_stop in preserved_spans)

        def zone_of(event):
            """The attendance zone this passage happened in.

            A door can belong to more than one; the first that follows the
            person is taken, because everything asked of it here (does it move
            the check-in, does it reopen the last stay, which zone is written
            on the record) needs one answer. Reading a field off the whole set raised "Expected
            singleton" and the background worker turned that into
            "Something went wrong" for EVERY person in the rebuild - one
            shared door was enough.
            """
            # Without one that follows the person any more, the passage counted
            # when it came.
            return (zones_that_follow(event) or ctx['zones_by_door'][event.door_id.id])[:1]

        # Asked once per stay, not per passage: repeated entries are the
        # commonest passage there is, and the person's day is the same for all
        # of them.
        stay_limits = {}

        # Process events to create attendance records
        presence = [None, None]  # [check_in, check_out]
        in_zone = self.env['hr.rfid.zone']
        if ongoing:
            presence[0] = ongoing.check_in
            in_zone = ongoing.in_zone_id

        def recorded_stay(check_in, check_out):
            """The record of a stay the replay has just settled.

            The stay carried on from before the period is that same record,
            written; any other stay is a new record.
            """
            nonlocal ongoing
            if not ongoing:
                return self._replayed_stay(check_in, check_out, in_zone)
            stay, ongoing = ongoing, self.env['hr.attendance']
            vals = {}
            if check_in != stay.check_in:
                vals['check_in'] = check_in
            if check_out and check_out != stay.check_out:
                vals['check_out'] = check_out
            if vals:
                stay.with_context(no_validity_check=True, rfid_machinery_write=True).write(vals)
            return stay

        # The first stay begun after the period - of anybody's making, core's
        # mark of a missed day too: core keeps no stay that runs over another.
        # It is not this rebuild's, so reading on stops there.
        next_stay = self.env['hr.attendance'].search([
            ('employee_id', '=', employee_id.id),
            ('check_in', '>=', period_end),
        ], order='check_in', limit=1)

        previous_attendance_id = None
        # The passage that opened the presence currently being built. Kept so
        # that when it turns out to stand for nothing, the reason lands on THE
        # ENTRY itself rather than on whatever event happened to come last.
        # The empty recordset, not None, so every marker call below is safe
        # whether or not an entry is open.
        checkin_event = self.env['hr.rfid.event.user']
        # Passages nothing could be made of because they carry no direction.
        # Counted, and said once at the end - a line per passage would drown
        # the log of a rebuild that reads hundreds of thousands of them.
        without_direction = 0

        for e in chain(event_ids, self._passages_after(period_end, doors_with_attendance)):
            # Read on for a stay of the period; everything else about these
            # passages is another day's and keeps what it says.
            beyond = e.event_time >= period_end
            if beyond and not presence[0] and not previous_attendance_id:
                break
            # The direction the live zones read (hr.rfid.event.user._direction:
            # the work code where the reader asks for one, else its type); a
            # passage with no reader has none.
            direction = e._direction() if e.reader_id else False
            # As a live exit: a stay begun in a zone ends there, also when the
            # person changed their department or tag while inside.
            ends_the_stay = direction == 'out' and presence[0] and e.door_id in in_zone.door_ids
            if not ends_the_stay and not is_followed(e):
                if not beyond:
                    e._rewrite_no_attendance('not_tracked_here')
                continue

            # Events the stay from before the period already accounts for.
            # Its own exit says so; an entry inside it was made by someone
            # already inside; anything else keeps what it says.
            if within_an_earlier_stay(e.event_time):
                if direction == 'in':
                    e._rewrite_no_attendance('already_inside')
                elif direction == 'out' and e.event_time in earlier_exits:
                    e._mark_attendance('out')
                continue

            # Events already accounted for by a person's record are consumed.
            if settled_by_a_person(e.event_time):
                if beyond:
                    break
                e._rewrite_no_attendance('manual_record')
                continue

            at_the_next_stay = beyond and next_stay and e.event_time >= next_stay.check_in

            # Handle check-in events (entry readers)
            if direction == 'in':
                # The same rule a live entry follows: a stay that has outlived
                # the person's day is settled, and this entry begins a new one.
                # A failure here is the whole person's: the rebuild undoes them
                # and reports it (hr.attendance.recalc.run._run_one_employee).
                if presence[0] and self._outlived_its_day(presence[0], e.event_time, stay_limits):
                    if collides_with_a_person(presence[0], e.event_time):
                        # The same answer as a pair that straddles their record:
                        # their statement stands, the machine writes nothing
                        # around it.
                        checkin_event._rewrite_no_attendance('manual_record')
                        ongoing = self.env['hr.attendance']
                    else:
                        previous_attendance_id = recorded_stay(presence[0], False)
                        previous_attendance_id._at_new_entry(e.event_time).autoclose_attendance()
                        attendance_count += 1
                    presence = [None, None]
                    checkin_event = self.env['hr.rfid.event.user']

                # After the period an entry begins another day of theirs
                # or finds the person inside; it never moves the check-in out
                # of the days asked for.
                if beyond and (not presence[0] or at_the_next_stay):
                    break

                # Create new check-in or override existing based on zone settings
                if not presence[0] or (in_zone.overwrite_check_in and not beyond):
                    # A later entry replaces this one; the earlier passage no
                    # longer stands for any attendance.
                    checkin_event._rewrite_no_attendance('superseded')
                    presence[0] = e.event_time
                    checkin_event = e
                    e._mark_attendance('in')
                    in_zone = zone_of(e)
                else:
                    # Already checked in and this zone keeps the first entry.
                    # By far the commonest silent discard: measured on a live
                    # installation, 1417 of 1420 unexplained passages were this.
                    e._rewrite_no_attendance('already_inside')

            # Handle check-out events (exit readers)
            elif direction == 'out':
                if at_the_next_stay:
                    break
                if presence[0]:
                    # Normal check-out for open attendance
                    presence[1] = e.event_time
                    e._mark_attendance('out')
                elif previous_attendance_id:
                    # Out-of-order check-out - update previous attendance if allowed
                    in_zone = zone_of(e)
                    left_at = previous_attendance_id._left_at()
                    if in_zone.overwrite_check_out and left_at and (e.event_time - left_at) < timedelta(hours=8):
                        previous_attendance_id.with_context(
                            no_validity_check=True, rfid_machinery_write=True,
                        )._as_one_record().check_out = e.event_time
                        e._mark_attendance('out')
                    elif beyond:
                        break
                    else:
                        e._rewrite_no_attendance('nothing_to_close')
                else:
                    e._rewrite_no_attendance('nothing_to_close')

            elif not beyond:
                # Neither an entry nor an exit: the passage carries no reader
                # at all (the events are found by door, not by reader), so
                # there is no direction to read it as. Named rather than left
                # blank - and note the live machinery does NOT agree here: it
                # treats anything that is not an entry reader as an exit
                # (hr_rfid/models/hr_rfid_event_user.py, in create()), so such
                # a passage reads differently before and after a rebuild.
                without_direction += 1
                e._rewrite_no_attendance('direction_unknown')

            # Create attendance record when we have both check-in and check-out
            if all(presence):
                if collides_with_a_person(presence[0], presence[1]):
                    # The pair straddles a person's record (in-event before
                    # it, out-event after): their statement stands, the
                    # machine does not write over or around it.
                    e._rewrite_no_attendance('manual_record')
                    checkin_event._rewrite_no_attendance('manual_record')
                    presence = [None, None]
                    checkin_event = self.env['hr.rfid.event.user']
                    ongoing = self.env['hr.attendance']
                    continue
                previous_attendance_id = recorded_stay(presence[0], presence[1])
                attendance_count += 1
                presence = [None, None]
                checkin_event = self.env['hr.rfid.event.user']

        # Handle last open attendance (check-in without check-out).
        if presence[0] and not presence[1]:
            if collides_with_a_person(presence[0], None):
                # The last entry runs into attendance a person entered by
                # hand: theirs stands, and the passage says so instead of
                # ending the day as an unexplained blank.
                checkin_event._rewrite_no_attendance('manual_record')
            else:
                recorded_stay(presence[0], False)
                attendance_count += 1

        if without_direction:
            _logger.warning(
                "%s passages of %s could not be read as an arrival or a "
                "departure and were left out of the attendance: they carry no "
                "reader. Each one says so in Why Not Counted.",
                without_direction, employee_id.display_name)

        # The whole period the operator asked for, not only the days this
        # replay happened to touch.
        not_measured = self._recompute_daily_figures(from_date, to_date)

        return {'event_count': len(event_ids), 'attendance_count': attendance_count,
                'not_measured': not_measured}
