# -*- coding: utf-8 -*-
from odoo import api, fields, models
from odoo.tools.date_utils import localized
from odoo.tools.intervals import Intervals
from datetime import UTC, datetime, timedelta, time
from functools import wraps
from itertools import pairwise, zip_longest
from zoneinfo import ZoneInfo
import logging

from odoo.addons.hr_attendance_multi_rfid.models.hr_attendance import (
    A_SCHEDULE_REACHES_MIDNIGHT_WITHIN,
    reaches_midnight,
)
from odoo.addons.hr_attendance_multi_rfid.models.hr_employee import NightShift

_logger = logging.getLogger(__name__)

# On a calendar whose rows are shifts, two rows that meet at midnight are one
# shift up to this many hours (22-24 and 0-6, 18-24 and 0-6); longer, they are
# two shifts that follow one another (16-24 and 0-8).
A_SHIFT_ON_TWO_ROWS_IS_UP_TO = 12

# Whoever comes for a shift that begins at midnight badges the evening before.
# Up to this long before midnight they are early for it; earlier, it is a stay
# of the evening. An hour is what other systems give an early arrival.
EARLY_FOR_MIDNIGHT = timedelta(minutes=60)

# In the context: a stay is judged as the attendance of the doors judges it by
# itself, by the day the clock showed when the person came in.
JUDGED_BY_THE_CLOCK = "stay_judged_by_the_clock"

# In the context: the answers already given while one question is worked out.
ANSWERS_SO_FAR = "answers_about_stays_so_far"


class Answers(dict):
    """Told apart by identity: Odoo hashes and compares what a context holds."""

    __hash__ = object.__hash__
    __eq__ = object.__eq__
    __ne__ = object.__ne__


def asked_once(method):
    """Answer the same question about a stay once while another is worked out.

    Whose a stay is depends on the stays before it, and each of them is asked
    about more than once: with every forgotten one that runs into the next
    shift the questions would multiply. The answers live as long as the
    outermost question and nothing is written meanwhile.
    """
    @wraps(method)
    def answer(self, *args, **kwargs):
        context = self.env.context
        if ANSWERS_SO_FAR not in context:
            self = self.with_context(**{ANSWERS_SO_FAR: Answers()})
        answers = self.env.context[ANSWERS_SO_FAR]
        question = (
            method, self._ids, args, tuple(sorted(kwargs.items())), context.get(JUDGED_BY_THE_CLOCK))
        if question not in answers:
            answers[question] = method(self, *args, **kwargs)
        return answers[question]

    return answer


class HrEmployee(models.Model):
    _name = 'hr.employee'
    _inherit = 'hr.employee'

    attendance_extra_ids = fields.One2many(
        comodel_name='hr.attendance.extra',
        inverse_name='employee_id',
        groups='hr_attendance.group_hr_attendance_officer',
        help="Daily roll-up records computed for this employee by the Recompute Extra Attendance wizard or the nightly cron — late minutes, overtime, extra time per working day.",
    )
    # Without them a person whose absences were all taken away by a time off
    # looks like one whose attendance was never calculated.
    day_off_measured_from = fields.Date(
        string='First Calculated Day Off',
        readonly=True,
        copy=False,
        groups='hr_attendance.group_hr_attendance_officer',
        help="The first scheduled day calculated with no daily figures because "
             "of time off or a public holiday. When the time off is refused, "
             "the figures come back from this day on.",
    )
    day_off_measured_to = fields.Date(
        string='Last Calculated Day Off',
        readonly=True,
        copy=False,
        groups='hr_attendance.group_hr_attendance_officer',
        help="The last scheduled day calculated with no daily figures because "
             "of time off or a public holiday. For an archived employee, no "
             "figures come back after it.",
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

    @api.model
    def _day_period_ranges(self, for_date, day_period):
        """The hours that are "day" (not night) around a date, day by day.

        Far from Greenwich they run over midnight in UTC: six in the morning
        to ten at night in New York is 11:00 to 03:00 of the next day.
        """
        begins, ends = day_period
        length = timedelta(days=1) if ends < begins else timedelta()
        days = (for_date + timedelta(days=offset) for offset in (-1, 0, 1))
        return [(datetime.combine(day, begins), datetime.combine(day, ends) + length) for day in days]

    @api.model
    def _late_and_early_leave_ranges(self, work_time_ranges, owed_ranges, attendance_ranges):
        """The time a person was missing from what they owed that day.

        Late from where the owed hours begin to the first check-in, early from
        the last check-out to where they end. Approved time off in between is
        not missing time, with the breaks inside it; any other break of the
        schedule is counted, as it always was.
        Whoever came once all of it was over is late by all of it, no more.

        :param work_time_ranges: the schedule of the day
        :param owed_ranges: the same less the person's approved time off
        :param attendance_ranges: the stays of the day, in order
        :return: (late, early leave) - two lists of (start, stop)
        """
        # Ranges cut to one shift of the day may touch it with no length.
        owed = [(start, stop) for start, stop in owed_ranges if start < stop]
        if not owed or not attendance_ranges:
            return [], []
        begins, ends = owed[0][0], owed[-1][1]
        nobody = self.browse()

        def as_intervals(ranges):
            return Intervals([(start, stop, nobody) for start, stop in ranges if start < stop])

        time_off = as_intervals(work_time_ranges) - as_intervals(owed)
        off_from, off_until = {start for start, _stop, _ in time_off}, {stop for _start, stop, _ in time_off}
        # Off before the break and after it: the break is of the time off.
        time_off |= as_intervals(
            (stop, start) for (_begun, stop), (start, _over) in pairwise(work_time_ranges)
            if stop in off_until and start in off_from)
        came, left = attendance_ranges[0][0], attendance_ranges[-1][1]
        return tuple(
            [(start, stop) for start, stop, _nobody in as_intervals([missing]) - time_off]
            for missing in ((begins, min(came, ends)), (max(left, begins), ends)))

    def _working_day(self, for_date, calendar=None):
        """The bounds of a day of the daily figures for this person.

        From their local midnight to the next one - or, where a shift runs
        through that midnight, from or to the end of the shift: ten at night
        to six is one day of work, the day of the evening it began in.

        A floating calendar has no hours a night could be read from: there
        every day begins at midnight.

        The schedule of the day lies between them. A stay may begin before it:
        early for a shift from midnight (_is_early_for_midnight).

        :param for_date: date - a day of the person's own calendar
        :param calendar: the working calendar; the one in force for the person
                         that day when not given
        :return: (opens, closes, night) - naive UTC datetimes, and the shift
                 the day ends with (_shift_running_at_the_start_of) or None
        """
        self.ensure_one()
        calendar = calendar or self._calendar_in_force(for_date)
        midnight, next_midnight = self._local_days_window(for_date, for_date)
        # The shift that ends in this day is of the schedule of its evening.
        last_night = self._shift_running_at_the_start_of(for_date)
        night = self._shift_running_at_the_start_of(for_date + timedelta(days=1), calendar)
        return (
            last_night.ends.astimezone(UTC).replace(tzinfo=None) if last_night else midnight,
            night.ends.astimezone(UTC).replace(tzinfo=None) if night else next_midnight,
            night)

    def _shift_running_at_the_start_of(self, day, calendar=None):
        """The shift over the midnight a day begins with, on any calendar.

        On one whose rows are shifts of their own (Daily Ranges Are Shifts)
        the work may go round the clock and still hold a night shift: a row
        cannot run past midnight, so ten at night to six is entered as two.

        :param calendar: the one in force that evening when not given
        :return: NightShift, as hr.employee._night_shift_through, or None
        """
        self.ensure_one()
        if self.env.context.get(JUDGED_BY_THE_CLOCK):
            return super()._shift_running_at_the_start_of(day, calendar)
        evening = day - timedelta(days=1)
        calendar = calendar or self._calendar_in_force(evening)
        if not calendar.daily_ranges_are_shifts or calendar._is_flexible():
            return self._night_shift_through(day, calendar)
        evening_begins, next_midnight = self._local_days_bounds(evening, day)
        midnight = self._local_days_bounds(day, day)[0]
        rows = self._schedule_rows(calendar, evening_begins, next_midnight)
        before = [row for row in rows if row[0] < midnight and reaches_midnight(row[1], midnight)]
        after = [row for row in rows if row[0] == midnight and not reaches_midnight(row[1], next_midnight)]
        if not before or not after:
            return None
        night = [before[-1], after[0]]
        if sum(row[2].duration_hours for row in night) > A_SHIFT_ON_TWO_ROWS_IS_UP_TO:
            return None
        return NightShift(night[0][0], night[1][1], night)

    def _shifts_of_the_day(self, day):
        """The rows of the schedule in force on a day, with no day off taken out.

        :return: list of core's intervals in the person's own zone, in order;
                 empty where the hours are flexible
        """
        self.ensure_one()
        calendar = self._calendar_in_force(day)
        if not calendar or calendar._is_flexible():
            return []
        return self._schedule_rows(calendar, *self._local_days_bounds(day, day))

    def _schedule_breaks(self, calendar, begins, ends, **kwargs):
        """None where every row is a shift: between two of them nobody is on a break."""
        if calendar.daily_ranges_are_shifts:
            return []
        return super()._schedule_breaks(calendar, begins, ends, **kwargs)

    def _shifts_of_the_working_day(self, day):
        """The rows of a day of the daily figures as shifts, a night one whole.

        :return: [(begins, ends)] - naive UTC, in order
        """
        self.ensure_one()
        last_night = self._shift_running_at_the_start_of(day)
        tonight = self._shift_running_at_the_start_of(day + timedelta(days=1))
        midnight = self._local_days_bounds(day, day)[1]
        shifts = [
            (row[0], midnight if reaches_midnight(row[1], midnight) else row[1])
            for row in self._shifts_of_the_day(day)
            if (not last_night or row[0] >= last_night.ends)
            and (not tonight or row[0] < tonight.begins)
        ]
        if tonight:
            # Also where the schedule changed that day, and the shift before
            # it runs past the beginning of this one.
            shifts.append((tonight.begins, tonight.ends))
        return [tuple(edge.astimezone(UTC).replace(tzinfo=None) for edge in shift) for shift in shifts]

    @asked_once
    def _shift_come_for(self, check_in):
        """The shift a stay that began at a moment is for.

        As the day of it is chosen (_working_day_of): the one that was on,
        unless the next begins nearer and they were not there for most of it.

        :param check_in: naive UTC datetime
        :return: (begins, ends) - naive UTC; None when no shift of the day lay
                 ahead, or the rows of the schedule are not shifts
        """
        self.ensure_one()
        day = self._working_day_of(check_in)
        if not self._calendar_in_force(day).daily_ranges_are_shifts:
            return None
        shifts = self._shifts_of_the_working_day(day)
        for (begins, ends), following in zip_longest(shifts, shifts[1:]):
            if check_in >= ends:
                continue
            if following and following[0] - check_in < check_in - begins:
                stays = self._stays_since(begins, check_in)
                if not self._was_there_most(stays, begins, check_in):
                    continue
                if self._shift_come_for(stays[-1].check_in) == following:
                    # Already here for the next one, only badging again.
                    continue
            return begins, ends
        return None

    def _is_the_shift_come_for(self, check_in, shift):
        """Whether that is the shift a stay that began at a moment is for.

        :param shift: NightShift
        """
        come_for = self._shift_come_for(check_in)
        return bool(come_for) and come_for[0] == shift.begins.astimezone(UTC).replace(tzinfo=None)

    def _there_at_the_latest(self, check_in):
        """Until when whoever came at a moment may still be at work.

        People work two shifts in a row and badge out after the second, so the
        shift they came for and, where it goes on, the one after it. A pause
        within the company's tolerance is no pause. The next day's schedule may
        be another one, and its first row is what they stay on for all the same.

        :return: naive UTC datetime; None when they came for no shift
        """
        self.ensure_one()
        shift = self._shift_come_for(check_in)
        if not shift:
            return None
        day = self._working_day_of(check_in)
        ahead = self._shifts_of_the_working_day(day) + self._shifts_of_the_working_day(day + timedelta(days=1))
        pause = timedelta(hours=self.company_id.auto_check_out_tolerance)
        return next((ends for begins, ends in ahead if shift[1] <= begins <= shift[1] + pause), shift[1])

    def _shift_before_the_one_from_midnight(self, day):
        """Where one shift ends and another begins at the midnight after a day.

        Not where a night shift runs through that midnight, nor where the work
        never stops: there no shift begins at it. Read from the schedule as it
        stands, each side from the one in force on its own day; a holiday
        takes no shift out of it.

        :param day: date - the day that ends with the midnight
        :return: (began, midnight) - naive UTC datetimes: the beginning of the
                 shift that ends at that midnight, the midnight itself when
                 none does. None when no shift begins at it.
        """
        self.ensure_one()
        tomorrow = day + timedelta(days=1)
        calendar = self._calendar_in_force(tomorrow)
        # Most schedules have no such row: the answer without a query.
        if not any(
                not row.hour_from and row.dayofweek == str(tomorrow.weekday())
                for row in calendar.attendance_ids):
            return None
        if self._shift_running_at_the_start_of(tomorrow):
            return None
        day_begins, midnight = self._local_days_bounds(day, day)
        if not any(row[0] == midnight for row in self._shifts_of_the_day(tomorrow)):
            return None
        began = midnight
        evening = [row for row in self._shifts_of_the_day(day) if reaches_midnight(row[1], midnight)]
        if evening:
            began = evening[-1][0]
            # The same schedule with work on both sides and no night: it goes on
            # since the midnight before or until the next one.
            never_stops = not calendar.daily_ranges_are_shifts and calendar == self._calendar_in_force(day)
            if began == day_begins or never_stops:
                return None
        return tuple(edge.astimezone(UTC).replace(tzinfo=None) for edge in (began, midnight))

    def _is_early_for_midnight(self, moment, day):
        """Whether a stay that began late on a day is for the shift from midnight.

        Not for whoever is still on the shift that ends at that midnight
        (_was_there_most) and only badges again.

        :param moment: naive UTC datetime
        :param day: the person's own day of that moment
        """
        self.ensure_one()
        if self._local_days_window(day, day)[1] - moment > EARLY_FOR_MIDNIGHT:
            return False
        shifts = self._shift_before_the_one_from_midnight(day)
        if not shifts:
            return False
        began, midnight = shifts
        if began == midnight:
            return True
        stays = self._stays_since(began, moment, still_here=True)
        if stays and self._working_day_of(stays[-1].check_in) > day:
            # Already here for the shift from midnight, only badging again.
            return True
        return not self._was_there_most(stays, began, moment)

    def _stays_since(self, began, moment, still_here=False):
        """The person's stays that reach into the time from `began` to `moment`.

        :param began: naive UTC datetime
        :param moment: naive UTC datetime; a stay begun at it or later is none
        :param still_here: also those with no exit yet
        :return: hr.attendance in the order they began
        """
        self.ensure_one()
        left = [("check_out", ">", began)]
        if still_here:
            left = ["|", ("check_out", "=", False), *left]
        parts = self.env["hr.attendance"].search(
            [
                ("employee_id", "=", self.id),
                *self.env["hr.attendance"]._of_a_person_domain(),
                ("check_in", "<", moment),
                *left,
            ],
            order="check_in",
        )
        return parts._whole_stays()

    @api.model
    def _was_there_most(self, stays, began, moment):
        """Whether these stays fill most of a shift since the person came on it.

        A badge-out that never happened is no time at work: such a stay lasts
        as long as the daily figures count it, or not at all
        (hr.attendance._measured_until).

        :param stays: _stays_since, of the same two moments
        :param began: naive UTC datetime, the beginning of the shift
        :param moment: naive UTC datetime until which it is asked; a stay with
                       no exit yet lasts until it, or until nobody would still
                       be at work (_there_at_the_latest)
        """
        there = []
        for stay in stays:
            left = stay._left_at()
            until = min(left or moment, moment)
            # A stay begun and over within the shift cannot have outlasted a
            # day. Asking about such a one would ask about each before it
            # again: twice the questions with every stay of a night.
            if stay.forgotten_badge or stay.check_in < began:
                until = stay._measured_until(until)[0]
            if until and not left:
                until = min(until, self._there_at_the_latest(stay.check_in) or until)
            if until and until > began:
                there.append((max(stay.check_in, began), until))
        if not there:
            return False
        was_there = sum((until - since for since, until in there), timedelta())
        return was_there * 2 > moment - there[0][0]

    def _day_of_a_stay(self, check_in):
        """The day of the daily figures, for whoever judges or exports a stay."""
        if self.env.context.get(JUDGED_BY_THE_CLOCK):
            return super()._day_of_a_stay(check_in)
        return self._working_day_of(check_in)

    def _only_of_the_working_day(self, stays, day, surely=lambda stay: False):
        """Those of these stays that are of one day of the daily figures.

        Whose a stay in a night is depends on the one before it, so each
        answer is kept for the next: all of a night cost as many questions as
        there are stays in it.

        :param stays: hr.attendance of this person
        :param surely: a stay that is of the day without asking
        """
        self.ensure_one()
        if ANSWERS_SO_FAR not in self.env.context:
            self = self.with_context(**{ANSWERS_SO_FAR: Answers()})
        return stays.sorted("check_in").filtered(
            lambda stay: surely(stay) or self._working_day_of(stay._whole_stay().check_in) == day)

    @asked_once
    def _working_day_of(self, moment, leaving=False):
        """The day of the daily figures a stay that began at a moment belongs to.

        The person's own day - except inside last evening's night shift, which
        is of the evening it began, and shortly before a shift that begins at
        midnight, which is of the next day (_is_early_for_midnight).

        Where every row of the schedule is a shift, the next one may begin as
        the night one ends. Whoever has been there for most of the night since
        they came is still on it; anybody else is on the shift whose beginning
        is nearer - ten minutes before the morning one is early for it.

        :param moment: naive UTC datetime
        :param leaving: the moment is the end of a stay, and nobody leaves
                        early for the next shift
        :return: date
        """
        self.ensure_one()
        day = self._local_day(moment)
        night = self._shift_running_at_the_start_of(day)
        if not night or moment >= night.ends.astimezone(UTC).replace(tzinfo=None):
            if not leaving and self._is_early_for_midnight(moment, day):
                return day + timedelta(days=1)
            return day
        evening = day - timedelta(days=1)
        if not self._calendar_in_force(evening).daily_ranges_are_shifts:
            return evening
        begins = night.begins.astimezone(UTC).replace(tzinfo=None)
        stays = self._stays_since(begins, moment)
        if stays:
            last = stays[-1].check_in
            if self._local_day(last) == day and self._working_day_of(last) == day:
                # Already here for the morning, only badging again.
                return day
            if self._was_there_most(stays, begins, moment):
                return evening
        # Nearer than the beginning of the night is the next shift of the day,
        # where there is one.
        later = [row[0] for row in self._shifts_of_the_day(day) if row[0] >= night.ends]
        return day if later and later[0] - localized(moment) < moment - begins else evening

    def _stays_of_working_day(self, for_date, working_day=None):
        """The stays a row of the daily figures is made of, in order, each by the
        record it began with (hr.attendance._parts_of_the_stay).

        :param working_day: _working_day() of that day, when the caller has it
        """
        self.ensure_one()
        opens, closes, _night = working_day or self._working_day(for_date)
        midnight, next_midnight = self._local_days_window(for_date, for_date)
        # Shortly before either midnight a stay may be of the shift from it.
        stays = self.env["hr.attendance"].search(
            [
                ("employee_id", "=", self.id),
                *self.env["hr.attendance"]._of_a_person_domain(),
                ("source_attendance_id", "=", False),
                ("check_in", ">=", midnight - EARLY_FOR_MIDNIGHT),
                ("check_in", "<", closes),
            ],
            order="check_in",
        )
        return self._only_of_the_working_day(
            stays, for_date, lambda stay: opens <= stay.check_in < next_midnight - EARLY_FOR_MIDNIGHT)

    def _get_scheduled_work_ranges(self, calendar, for_date, tz, owed=False, working_day=None):
        """Scheduled work ranges of one working day, as sorted naive-UTC
        ``(start, stop)`` tuples. The day is the person's own, a night shift
        whole on the day it begins (_working_day) - and so a holiday or a day
        off on that day takes the whole of it, and one on the next day only
        the hours after midnight.

        Built on core ``resource.calendar._work_intervals_batch`` so the
        theoretical schedule is exactly what the rest of Odoo considers
        working time:

        * only work is planned - an 8-12 / 13-17 calendar plans 8 hours, not 9;
        * schedules of more than one week are honoured, and the day is read in
          the zone given - the person's own (hr.employee._local_tz), as core reads
          the hours a day is worth.

        Two questions are asked of the same day, and they are NOT the same:

        * ``owed=False`` - IS this a working day at all? Only company-wide
          absences (public holidays: resource-less calendar leaves) can
          answer no. A holiday is nobody's workday, so presence on it is
          extraordinary work and is paid as such.
        * ``owed=True`` - what did THIS person owe? Their own validated time
          off comes off as well: somebody on approved leave owes nothing and
          is not a no-show. But their day remains a working day - if they do
          come in, they work ordinary hours, not premium ones. Charging a
          rest-day premium for the morning somebody worked before their
          afternoon off is not what "leave" means.

        Each calendar row stays a distinct range (core keeps the intervals
        distinct), so shift detection over ``daily_ranges_are_shifts``
        calendars keeps working per row.

        :param calendar: resource.calendar to read (may be empty)
        :param for_date: the local calendar day (date)
        :param tz: ZoneInfo the day is read in - the person's own
        :param owed: also take this person's own validated time off off the
                     day (what they owed), instead of only the company-wide
                     holidays (whether it is a working day at all)
        :param working_day: _working_day() of that day, when the caller has it
        :return: list of naive-UTC (start, stop) tuples sorted by start
        """
        self.ensure_one()
        if not calendar:
            return []
        opens, closes, night = working_day or self._working_day(for_date, calendar)
        # A holiday entered as a whole day ends a second before midnight and
        # leaves that second of a row that runs to 24:00.
        ranges = [
            (start, stop) for start, stop in self._work_ranges_between(calendar, opens, closes, owed=owed)
            if stop - start > A_SCHEDULE_REACHES_MIDNIGHT_WITHIN]
        if night:
            begins = night.begins.astimezone(UTC).replace(tzinfo=None)
            _midnight, next_midnight = self._local_days_window(for_date, for_date)
            if not any(begins <= start < next_midnight for start, _stop in ranges):
                ranges = [row for row in ranges if row[0] < next_midnight]
        return ranges

    def _work_ranges_between(self, calendar, start, stop, owed=False, days_off=True):
        """Scheduled work between two moments - see _get_scheduled_work_ranges.

        :param start: naive UTC datetime
        :param stop: naive UTC datetime
        :param days_off: False - the bare schedule, nobody's time off and no
                         holiday taken off it
        """
        self.ensure_one()
        tz = ZoneInfo(self._local_tz())
        # A resource-less leave is one that belongs to nobody in particular -
        # the shape core's Time Off -> Public Holidays creates
        # (resource_calendar_leaves.py:47-49). Restricting the domain to those
        # keeps a person's own leave out of the answer.
        leaves_domain = None if owed else [('resource_id', '=', False)]
        intervals = calendar._work_intervals_batch(
            localized(start).astimezone(tz), localized(stop).astimezone(tz),
            resources_per_tz={tz: self.resource_id},
            domain=leaves_domain, compute_leaves=days_off,
        )[self.resource_id.id]
        return sorted(
            (start.astimezone(UTC).replace(tzinfo=None),
             stop.astimezone(UTC).replace(tzinfo=None))
            for start, stop, _meta in intervals
        )

    def _remember_days_off(self, days):
        """Keep that these days were measured, although they have no row.

        The time off that took their figures away may be refused later
        (resource.calendar.leaves._days_by_person).

        :param days: dates, at least one
        """
        self.ensure_one()
        # Whoever approves time off may see nothing of the attendance.
        person = self.sudo()
        first = min(filter(None, [person.day_off_measured_from, *days]))
        last = max(filter(None, [person.day_off_measured_to, *days]))
        if (first, last) != (person.day_off_measured_from, person.day_off_measured_to):
            person.write({'day_off_measured_from': first, 'day_off_measured_to': last})

    def _recompute_daily_figures(self, from_date, to_date):
        """Measure again every day of the period a rebuild has just replayed.

        The rebuild is asked for a period, not for a list of days, and the
        operator reads the daily figures afterwards. The write hooks on
        hr.attendance already refresh the days whose records changed; this
        covers the rest - above all the days with no passage at all, which are
        most of them on a real installation and which nothing else would ever
        touch again.

        Overwriting is the point: these rows exist and hold what an older
        calculation said.
        """
        not_measured = super()._recompute_daily_figures(from_date, to_date)
        return not_measured + self.update_extra_attendance_data(
            from_date, to_date, overwrite_existing=True)

    def update_extra_attendance_data(self, from_datetime, to_datetime=None, overwrite_existing=False):
        """Update attendance extra records for employees in date range.
        
        This method calculates additional attendance metrics like late time,
        early leave, overtime, etc. based on attendance records and work schedules.
        
        :param from_datetime: Start date for calculation
        :param to_datetime: End date for calculation (defaults to from_datetime)
        :param overwrite_existing: Whether to recalculate existing records
        :return: [(employee id, date)] - the days that could not be measured
                 and keep what they had; the days after them are measured
        """
        def convert_day_period_to_utc(day_period, tz, for_date):
            """Convert local day/night period times to UTC, as on that day.

            The offset is the one of the day measured, not of today: a winter
            day recomputed in summer would otherwise move the 22:00 night
            boundary by an hour.
            """
            start_time_local = datetime.combine(for_date, day_period[0])
            end_time_local = datetime.combine(for_date, day_period[1])

            start_time_utc = start_time_local.replace(tzinfo=tz).astimezone(UTC)
            end_time_utc = end_time_local.replace(tzinfo=tz).astimezone(UTC)

            day_period_utc = (start_time_utc.time(), end_time_utc.time())
            return day_period_utc

        to_datetime = to_datetime or from_datetime
        not_measured = []
        for e in self:
            days_off = []
            _logger.info('Attendance extra calculation for %s' % e.name)
            current_date = from_datetime
            # The person's own zone (_local_tz): the schedule, the day and the
            # night boundary are all read in it, as core reads the hours a
            # day is worth (hr_employee.py, _get_expected_attendances).
            tz = ZoneInfo(e._local_tz())
            while current_date <= to_datetime:
                # The schedule the person was on that day, as core chooses it:
                # a past day measured again keeps its own.
                calendar = e._calendar_in_force(current_date)
                # A flexible-hours calendar plans no rows at all: measured against
                # it every day reads "unscheduled" and the whole presence lands in
                # extra_time at the rest-day/holiday premium. There is nothing to
                # be late against, so no daily measurement rows are produced -
                # core's auto check-out cron excludes these people for the same
                # reason (hr_attendance.py, _cron_auto_check_out_tolerance).
                if calendar._is_flexible():
                    current_date += timedelta(days=1)
                    continue
                attendance_extra_id = self.env['hr.attendance.extra'].sudo().search([
                    ('employee_id', '=', e.id),
                    ('for_date', '=', current_date),
                ])
                if not overwrite_existing and attendance_extra_id:
                    current_date += timedelta(days=1)
                    continue

                # A shift belongs, whole, to the day it STARTED on. Crossing
                # midnight is ordinary work - people are on shift at midnight -
                # and the evening that runs to 01:00 is that evening's work,
                # not the next morning's. Counting it on both days was the
                # other half of the same mistake: eight hours worked showed as
                # sixteen, and a record that had been left open for months
                # lent its whole length to every day it touched.
                # (Owner's decision, 24.08.2026.) The day is the person's own:
                # cut at UTC midnight, a stay begun between 00:00 and 03:00 in
                # Sofia was filed under the day before, against that day's
                # schedule. And a night shift is one day (_working_day):
                # read page by page, ten at night to six was two hours of work
                # and six of overtime.
                working_day = e._working_day(current_date, calendar)
                night = working_day[2]

                # Without core's marks of missed days: fed into the measurement
                # one turns a no-show day into "came at midnight" (8h
                # early_come, 0h worked) and starves the absence branch that
                # should have fired instead.
                attendances = e._stays_of_working_day(current_date, working_day)

                # Process attendances, including those without check_out
                attendance_ranges = []
                # The stays that can earn overtime: all of them, except what
                # the system only estimated after a schedule (see below).
                overtime_ranges = []
                now = fields.Datetime.now()
                
                for att in attendances:
                    check_in = att.check_in
                    check_out = att._left_at()
                    if check_out:
                        # Normal case - has check_out
                        # Validate check_out is after check_in
                        if check_out < check_in:
                            _logger.warning('Invalid attendance found: check_out (%s) before check_in (%s) for %s on %s. Skipping.',
                                          check_out.strftime('%H:%M'), check_in.strftime('%H:%M'), 
                                          e.name, current_date.strftime('%Y-%m-%d'))
                            continue  # Skip this invalid record
                    else:
                        # Missing check_out - measure up to now, or up to the
                        # point the installation would have settled the stay.
                        # Context 'attendance_calc_time' can be used for testing
                        calc_time = self.env.context.get('attendance_calc_time', now)
                        check_out = calc_time

                    # A stay the installation would have settled by itself is
                    # a badge-out that never happened. The sweep settles the
                    # RECORD; until it comes round, the measurement must not
                    # hand this day the hours such a record carries - and where
                    # the company counts nothing for a forgotten badge, the day
                    # gets nothing, which is the point of that setting.
                    check_out, never_badged_out = att._measured_until(check_out)
                    if not check_out:
                        continue
                    there = att._there_until(check_out)
                    attendance_ranges += there
                    # Nor overtime for what the system estimated: such a stay
                    # earns nothing past the end of the schedule the person
                    # came in under (owner's decision, 16.11.2026). Credited
                    # to that end, it has nothing after it. Where no end lay
                    # ahead - somebody in for the evening, after their
                    # schedule - every credited hour is the estimate, and
                    # nobody is paid a premium for an estimate. An operator
                    # who enters the real check-out takes the mark off, and
                    # the hours earn what they earn.
                    #
                    # A stay credited to the end of its schedule stays among
                    # those that can: on a calendar whose rows are shifts of
                    # their own, or one that never stops, this measurement
                    # reads the hours after midnight as overtime (it knows the
                    # day), and they are scheduled work that must not fall off
                    # the row.
                    if not never_badged_out or att._end_of_the_schedule_ahead():
                        overtime_ranges += there

                # Scheduled work ranges for the day (empty on a non-working
                # day). Built on the core calendar intervals so lunch breaks
                # are NOT part of the theoretical time and validated leaves /
                # public holidays clear the schedule for the day. Computed once
                # here and reused both for the absence-row theoretical time
                # below and the presence calculation further down.
                work_time_ranges = e._get_scheduled_work_ranges(
                    calendar, current_date, tz, working_day=working_day)
                # What this person owed: the same day minus their own leave.
                owed_ranges = e._get_scheduled_work_ranges(
                    calendar, current_date, tz, owed=True, working_day=working_day)

                # Check if we have any attendance data to process
                if not attendance_ranges:
                    # No badge at all on a SCHEDULED working day = an absence
                    # (no-show). Record it as a measurement row with only the
                    # planned time filled in, so absence reporting ("who was
                    # missing", absence rate, absences per department) can be
                    # counted directly: theoretical_work_time > 0 and
                    # actual_work_time = 0. Non-working days stay rowless.
                    planned_time = (self._total_time(owed_ranges) / 3600.0) if owed_ranges else 0.0
                    # A night nobody came to is missed once its day is over,
                    # as core counts it; whoever comes after midnight after
                    # all has the day measured again.
                    if planned_time > 0 and current_date < e._local_day(now):
                        absence_vals = {
                            'theoretical_work_time': planned_time,
                            'actual_work_time': 0, 'actual_work_time_day': 0,
                            'actual_work_time_night': 0, 'late_time': 0,
                            'early_leave_time': 0, 'early_come_time': 0,
                            'overtime': 0, 'overtime_night': 0,
                            'extra_time': 0, 'extra_night': 0,
                            'first_in': 0, 'last_out': 0,
                        }
                        if attendance_extra_id:
                            attendance_extra_id.sudo().write(absence_vals)
                        else:
                            absence_vals.update({'employee_id': e.id,
                                                 'for_date': current_date})
                            self.env['hr.attendance.extra'].sudo().create(absence_vals)
                    elif overwrite_existing and attendance_extra_id:
                        attendance_extra_id.unlink()
                    if (not planned_time and calendar and current_date <= e._local_day(now)
                            and e._work_ranges_between(calendar, *working_day[:2], days_off=False)):
                        days_off.append(current_date)
                    current_date += timedelta(days=1)
                    continue

                shift_number = None
                # Only pick a shift when the day actually has scheduled ranges.
                # On a non-working day (empty work_time_ranges) an attendance is
                # extra/rest-day work: leave the ranges empty so the non-working
                # day path below computes extra_time. Guarding here also avoids
                # max([]) raising on shift calendars when someone badges on a day
                # off - which would otherwise crash attendance creation via the
                # create hook.
                if calendar.daily_ranges_are_shifts and work_time_ranges:
                    # Handle shift-based schedules
                    # Every row is a shift, but for the one over midnight.
                    night_begins = night and night.begins.astimezone(UTC).replace(tzinfo=None)
                    shifts = [[wr] for wr in work_time_ranges if not night or wr[0] < night_begins]
                    if len(shifts) < len(work_time_ranges):
                        shifts.append(work_time_ranges[len(shifts):])
                    shift_intersections = [
                        self._total_time(self._intersection_time(shift, attendance_ranges)) for shift in shifts]
                    work_time_ranges = shifts[shift_intersections.index(max(shift_intersections))]
                    # Its place on the page of the day, the end of last night
                    # counted: the same shift has the same number every day.
                    midnight, _next_midnight = e._local_days_window(current_date, current_date)
                    shift_number = len(e._work_ranges_between(calendar, midnight, work_time_ranges[0][0]))
                    # What was owed is this shift, not every shift of the day.
                    owed_ranges = self._intersection_time(owed_ranges, work_time_ranges)
                
                # Calculate attendance metrics with improved error handling
                day_period = convert_day_period_to_utc((time(6, 0), time(22, 0)), tz, current_date)
                try:
                    att_extra_vals = self.get_work_time_details(
                        for_date=current_date,
                        work_time_ranges=work_time_ranges,
                        owed_ranges=owed_ranges,
                        attendance_ranges=attendance_ranges,
                        overtime_ranges=overtime_ranges,
                        day_period=day_period,
                    )
                except Exception as ex:
                    _logger.error('ERROR in Attendance extra calculation for %s on %s: %s', 
                                  e.name, current_date.strftime('%Y-%m-%d'), str(ex), exc_info=True)
                    not_measured.append((e.id, current_date))
                    current_date += timedelta(days=1)
                    continue

                if shift_number is not None:
                    att_extra_vals['shift_number'] = shift_number + 1

                # Cap theoretical_work_time at calendar hours_per_day if exceeds 20 hours
                # This prevents errors from misconfigured calendars or overlapping attendance periods.
                # A shift over midnight may well be a day and a night long (duty from eight to eight).
                if not night and att_extra_vals.get('theoretical_work_time', None) is not None and att_extra_vals['theoretical_work_time'] > 20:
                    att_extra_vals['theoretical_work_time'] = min(att_extra_vals['theoretical_work_time'], calendar.hours_per_day)

                # Apply department tolerance settings. A day already there is
                # written also when nothing is left to say of it: it would
                # keep the lateness of a time off approved since.
                if attendance_extra_id or (
                        sum(att_extra_vals.values()) - att_extra_vals.get('theoretical_work_time', 0.0)) > 0:
                    if e.department_id.ignore_early_come_time >= att_extra_vals['early_come_time']:
                        att_extra_vals['early_come_time'] = 0
                    for place, (name, tolerated) in enumerate((
                        ('late_time', e.department_id.ignore_late_time),
                        ('early_leave_time', e.department_id.ignore_early_leave_time),
                    )):
                        if not 0 < att_extra_vals[name] <= tolerated:
                            continue
                        # Within tolerance it is actual work time, day or night
                        # by the hours it was missing from.
                        missing = self._late_and_early_leave_ranges(
                            work_time_ranges, owed_ranges, attendance_ranges)[place]
                        by_day = self._total_time(self._intersection_time(
                            missing, self._day_period_ranges(current_date, day_period))) / 3600
                        att_extra_vals['actual_work_time'] += att_extra_vals[name]
                        att_extra_vals['actual_work_time_day'] += by_day
                        att_extra_vals['actual_work_time_night'] += att_extra_vals[name] - by_day
                        att_extra_vals[name] = 0
                    if e.department_id.ignore_overtime >= att_extra_vals['overtime']:
                        att_extra_vals['overtime'] = 0
                        att_extra_vals['overtime_night'] = 0
                    if e.department_id.ignore_extra_time >= att_extra_vals['extra_time']:
                        att_extra_vals['extra_time'] = 0
                        att_extra_vals['extra_night'] = 0

                    # First badge-in / last badge-out of the day as local-time
                    # hour fractions (e.g. 8.25 = 08:15) - the "came at / left
                    # at" columns clients expect on working-time reports. Added
                    # AFTER the record-creation gate above so they never change
                    # which days produce a record.
                    first_in_dt = localized(min(r[0] for r in attendance_ranges)).astimezone(tz)
                    last_out_dt = localized(max(r[1] for r in attendance_ranges)).astimezone(tz)
                    att_extra_vals['first_in'] = (first_in_dt.hour + first_in_dt.minute / 60.0
                                                  + first_in_dt.second / 3600.0)
                    att_extra_vals['last_out'] = (last_out_dt.hour + last_out_dt.minute / 60.0
                                                  + last_out_dt.second / 3600.0)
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
            if days_off:
                e._remember_days_off(days_off)
        # Counted from the attendances each time it is read: nothing else tells
        # a row already read in this request that they have changed.
        self.env['hr.attendance.extra'].invalidate_model(['attendance_count'])
        return not_measured

    @api.model
    def get_work_time_details(self, for_date, work_time_ranges, attendance_ranges,
                              day_period=(time(6, 0), time(22, 0)),
                              owed_ranges=None, overtime_ranges=None):
        """Calculate detailed work time metrics for a specific date.
        
        This method analyzes attendance records against work schedules to calculate:
        - Theoretical vs actual work time
        - Late arrivals and early departures
        - Overtime and extra time
        - Day vs night time split
        
        :param for_date: Date to calculate for
        :param work_time_ranges: List of scheduled work periods
        :param attendance_ranges: List of actual attendance periods, in order,
                                  each with its end
        :param day_period: Time range considered as "day" (vs "night")
        :param owed_ranges: The schedule less the person's approved time off:
                            the theoretical time, late arrival and early
                            departure are measured on it. The whole schedule
                            when not given.
        :param overtime_ranges: The attendance periods that can earn overtime;
                                all of them when not given. The caller leaves
                                out what the system only estimated after a
                                schedule had ended.
        :return: Dictionary with calculated time metrics in hours
        """

        def day_time_intersection():
            """Get day period ranges for previous, current and next day."""
            return self._day_period_ranges(for_date, day_period)

        def day_time(time_ranges):
            """Calculate time during day period from time ranges."""
            if not time_ranges:
                return 0
            return self._total_time(self._intersection_time(time_ranges, day_time_intersection()))

        def early_time(work_time_ranges, attendance_ranges):
            """Calculate early arrival time (arrived before work start).

            Before the schedule, not before the end of a morning off: hours
            inside the schedule are actual work time already, and a report
            adds the two.
            """
            if not attendance_ranges or not work_time_ranges:
                return 0

            first_attendance, first_work = attendance_ranges[0][0], work_time_ranges[0][0]
            return max(0, (first_work - first_attendance).total_seconds())

        def overtime(work_time_ranges, attendance_ranges):
            """Calculate overtime (work after scheduled end)."""
            # Filter out attendances without check_out
            attendance_ranges = [range for range in attendance_ranges if range[1]]
            if not work_time_ranges or not attendance_ranges:
                return 0
            overtime_intersec = [(work_time_ranges[-1][1], work_time_ranges[-1][1] + timedelta(days=1))]
            after_the_schedule = self._intersection_time(attendance_ranges, overtime_intersec)
            return self._total_time(after_the_schedule)

        def overtime_night(work_time_ranges, attendance_ranges):
            """Calculate night portion of overtime."""
            # Filter out attendances without check_out
            attendance_ranges = [range for range in attendance_ranges if range[1]]
            if not work_time_ranges or not attendance_ranges:
                return 0
            # Overtime = presence AFTER the SCHEDULED end of the day. The
            # window must open at the schedule end (work_time_ranges), not at
            # the end of the attendance itself - intersecting the attendance
            # with a window that starts where the attendance ends is always
            # empty, which made night overtime permanently zero.
            overtime_intersec = [(work_time_ranges[-1][1], work_time_ranges[-1][1] + timedelta(days=1))]
            after_the_schedule = self._intersection_time(attendance_ranges, overtime_intersec)
            overtime_day_ranges = self._intersection_time(after_the_schedule, day_time_intersection())
            return self._total_time(after_the_schedule) - self._total_time(overtime_day_ranges)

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
        debug_msg += f"{day_period[0].strftime('%H:%M')} - {day_period[1].strftime('%H:%M')}" + '\n'
        _logger.debug(debug_msg)

        # Calculate all time metrics
        # What the person owed is measured on THEIR day (own leave taken
        # off); whether the day is a working day at all - and therefore
        # whether presence is premium extra - stays on work_time_ranges.
        owed = work_time_ranges if owed_ranges is None else owed_ranges
        theoretical_work_time = self._total_time(owed)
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
            late_time_value, early_leave_time_value = map(self._total_time, self._late_and_early_leave_ranges(
                work_time_ranges, owed, attendance_ranges))
            earning_overtime = attendance_ranges if overtime_ranges is None else overtime_ranges
            overtime_value = overtime(work_time_ranges, earning_overtime)
            overtime_night_time = overtime_night(work_time_ranges, earning_overtime)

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
