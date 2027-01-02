import logging
from collections import defaultdict
from datetime import timedelta
from itertools import pairwise

from odoo import api, fields, models
from odoo.exceptions import UserError
from odoo.tools.date_utils import localized, sum_intervals, to_timezone
from odoo.tools.float_utils import float_compare

from .limits_of_days import LimitsOfDays

_logger = logging.getLogger(__name__)

# What counts as a forgotten badge is not a number chosen here, and it is
# asked in exactly ONE place: Settings -> Attendances -> Automatic Check-Out,
# with its tolerance (res.company.auto_check_out / auto_check_out_tolerance,
# core). Per person: the hours their own schedule says for THAT day, plus the
# tolerance. What is then recorded is the company's Forgotten Badge policy,
# right beside it (owner's decision, 24.08.2026).
#
# The zones used to carry a second pair of hours answering the same question
# with a different number - 12 against core's 10 on the installation this came
# from - and neither the operator nor the code could say which one was in
# force. Those fields are gone; the migration carries what they said onto the
# company. Crossing midnight is never the criterion: it is ordinary work.

# Why old data can make a settling write fail: core's overlap check (a
# ValidationError, which is a UserError), or its time rules on a day with
# overlapping stays (a ValueError). Concurrency errors must stay out of this
# list: Odoo retries the request or the task only if they reach it
# (odoo/http/retrying.py), and a passage or a stay absorbed here would simply be
# lost.
SETTLING_REFUSED = (UserError, ValueError)

# How far past check-in plus the credited hours _end_after_worked_hours looks
# for the end: the unpaid breaks a credited day can step over. A schedule's
# breaks come nowhere near it, and the search is seventeen halvings.
UNPAID_TIME_A_CREDITED_DAY_MAY_SPAN = timedelta(hours=24)

# A schedule of Odoo 20 has no rows for its breaks (resource.calendar.attendance
# lost day_period "lunch"): a break is the time between two rows of work. Longer
# than this it is no break but the time between two shifts.
LONGEST_BREAK = timedelta(hours=3)
# A shift over midnight goes on through a break no longer than this. Four hours
# of one night and the day shift that begins two hours later are two shifts.
LONGEST_BREAK_OF_A_NIGHT = timedelta(hours=1)

# Core ends a schedule row that runs to 24:00 on the last microsecond of the
# day, not at midnight (odoo/tools/date_utils.py:75, float_to_time), and a row
# somebody typed as 23:59 ends a minute before it. A day whose schedule ends
# within this of the next day has reached midnight.
A_SCHEDULE_REACHES_MIDNIGHT_WITHIN = timedelta(minutes=1)


def stay_outlasts(start, end, allowed, earlier=0.0):
    """Whether a stay from start to end ran past what the person's day allows.

    The one comparison behind every verdict on a stay: the record the sweep
    looks at, the passage that finds a stay still open, and the replay of old
    passages, which has no record yet.

    :param allowed: hr.attendance._max_allowed_stay_hours(); 0.0 means nothing
                    here can call this stay forgotten
    :param earlier: hours the person's earlier stays of that day already took
                    from it, as core's own check-out rule counts them
    """
    if float_compare(allowed, 0.0, precision_digits=2) <= 0:
        return False
    stayed = (end - start).total_seconds() / 3600.0 + earlier
    return float_compare(stayed, allowed, precision_digits=2) > 0


def reaches_midnight(moment, midnight):
    """Whether a scheduled end is that midnight, as core writes one.

    :param moment: the end of a schedule interval, at or before the midnight
    :param midnight: the first moment of the day after it
    """
    return midnight - moment <= A_SCHEDULE_REACHES_MIDNIGHT_WITHIN


def last_scheduled_moment(intervals):
    """Where the scheduled work in core's intervals of a day ends."""
    return max(stop for _start, stop, _meta in intervals)


def work_goes_on_until(intervals, moment, breaks=()):
    """Where the scheduled work that goes straight on from a moment ends.

    A break of the schedule does not end the work: ten at night to six with
    half an hour off at two is still one night.

    :param intervals: core's work intervals of one day
    :param breaks: the breaks of the same day, hr.employee._schedule_breaks
    :return: the moment itself when nothing is scheduled to go on from it
    """
    scheduled = sorted(
        [(start, stop, True) for start, stop, _meta in intervals]
        + [(start, stop, False) for start, stop in breaks])
    reached = end = moment
    for start, stop, is_work in scheduled:
        if start > reached:
            break
        reached = max(reached, stop)
        if is_work:
            end = max(end, stop)
    return end


def work_goes_on_since(intervals, moment, breaks=()):
    """Where the scheduled work that runs straight up to a moment began.

    The other side of work_goes_on_until, a break of the schedule included.

    :return: the moment itself when nothing scheduled runs up to it
    """
    scheduled = sorted(
        [(stop, start, True) for start, stop, _meta in intervals]
        + [(stop, start, False) for start, stop in breaks], reverse=True)
    reached = began = moment
    for stop, start, is_work in scheduled:
        if not reaches_midnight(stop, reached):
            break
        reached = min(reached, start)
        if is_work:
            began = min(began, start)
    return began


class HrAttendance(models.Model):
    _name = 'hr.attendance'
    _inherit = 'hr.attendance'

    department_id = fields.Many2one(
        store=True,
        help="Employee's department at the time of this attendance record. This field is stored "
             "to maintain historical accuracy even if the employee later changes departments."
    )

    check_in = fields.Datetime(
        index=True,
        help="Date and time when the employee checked in to work. This is automatically recorded "
             "when entering an RFID attendance zone or can be manually set by HR managers."
    )

    check_out = fields.Datetime(
        index=True,
        help="Date and time when the employee checked out from work. This is automatically recorded "
             "when leaving an RFID attendance zone or can be manually set by HR managers."
    )
    in_zone_id = fields.Many2one(
        'hr.rfid.zone',
        help="The RFID zone where this attendance session is taking place. Set when checking in "
             "and cleared when checking out. Used to track which area the employee is working in.",
    )
    forgotten_badge = fields.Boolean(
        string="Forgotten Badge",
        readonly=True, index=True,
        help="Set by the system when this stay outlasted what the working "
             "schedule and the tolerance allow, so somebody clearly forgot to "
             "badge. What was then recorded depends on the company's "
             "Forgotten Badge setting: the hours may have been settled (the "
             "record also reads Automatically Checked-Out), or nothing was "
             "counted for that day and the real hours have to be entered by "
             "hand.",
    )
    break_by_schedule = fields.Float(
        compute='_compute_break_by_schedule',
        help="Hours of unpaid break the person's working schedule holds between the "
             "check-in and the check-out, e.g. 1 for a lunch hour. Calculated, not "
             "saved. While somebody edits the times, a break that differs from it was "
             "entered by them and is left as it is.",
    )

    # Every attendance the RFID machinery creates is stamped 'rfid', so a
    # rebuild can tell its own records from what a person typed in by hand
    # (manual/kiosk/systray). On uninstall the records fall back to the
    # field's default ('manual') rather than being deleted.
    in_mode = fields.Selection(
        selection_add=[('rfid', "RFID")],
        ondelete={'rfid': 'set default'},
    )
    # The exit says who made it, as core says it for the kiosk and the
    # systray (hr_attendance/models/hr_attendance.py, out_mode set by every
    # channel): a badge at the door is not a time somebody typed in.
    out_mode = fields.Selection(
        selection_add=[('rfid', "RFID")],
        ondelete={'rfid': 'set default'},
    )

    @api.model
    def _of_a_person_domain(self):
        """The records of people, without core's own marks of missed days.

        Core's absence detection writes a one-second 'technical' record at the
        midnight of every no-show (hr_attendance.py, _cron_absence_detection),
        and its rules for missing hours write those hours as attendance too
        (marked here as 'technical', _get_time_rule_output_vals): nobody came
        or left. A refused attendance is one the company says did not happen.
        Everything that reads attendance as presence asks here.

        :return: a domain, a list to be put among other conditions
        """
        return [('in_mode', '!=', 'technical'), ('state', '!=', 'refused')]

    def _of_a_person(self):
        """Those of these records that _of_a_person_domain speaks of."""
        return self.filtered_domain(self._of_a_person_domain())

    # Core's time rules (hr.time.rule) give extra hours a kind of their own by
    # cutting a stay: eight to seven becomes eight to five and, as another
    # attendance, five to seven (source_attendance_id). The person came once
    # and left once all the same.

    def _whole_stay(self):
        """The record a stay began with: this one, or the one it was cut from."""
        self.ensure_one()
        stay = self
        while stay.source_attendance_id:
            stay = stay.source_attendance_id
        return stay

    def _whole_stays(self):
        """The stays these records are parts of, each once, in order."""
        return self.browse().union(part._whole_stay() for part in self).sorted('check_in')

    def _parts_of_the_stay(self):
        """All the records core's time rules cut this stay into, in order."""
        self.ensure_one()
        parts = cut = self._whole_stay()
        while cut := cut.overtime_attendance_ids._of_a_person() - parts:
            parts |= cut
        return parts.sorted('check_in')

    def _parts_of_the_stays(self):
        """All the records of the stays these ones are parts of."""
        return self.browse().union(stay._parts_of_the_stay() for stay in self)

    def _left_at(self):
        """When the person left, whichever part of the stay is asked.

        :return: naive UTC datetime; False while they are still here
        """
        self.ensure_one()
        if not self._whole_stay().check_out:
            return False
        return max(self._parts_of_the_stay().mapped('check_out'))

    def _as_one_record(self):
        """The stay in one piece again, for whoever is about to move its end.

        Core does not take back what its rules cut off when the times change,
        it only marks it for a review: a stay moved from seven to five would
        keep the two hours after five. Written right after this, the stay goes
        through the rules again.

        :return: the record of the whole stay
        """
        self.ensure_one()
        stay, parts = self._whole_stay(), self._parts_of_the_stay()
        if len(parts) == 1 and not stay.time_rule_id:
            return stay
        vals = {
            'check_out': self._left_at(),
            'break_duration': sum(parts.mapped('break_duration')),
            'source_stale': False,
        }
        if stay.time_rule_id:
            vals.update({
                'time_rule_id': False,
                # sudo: the setting is of the personnel department only.
                'work_entry_type_id': stay.employee_id.company_id.sudo().attendance_work_entry_type_id.id,
            })
        (parts - stay).with_context(skip_time_rules=True).unlink()
        stay.with_context(skip_time_rules=True).write(vals)
        return stay

    def _marks_of_the_stay(self):
        """What a part of a stay cut by core's time rules keeps of it."""
        self.ensure_one()
        return {name: self[name] for name in ('in_mode', 'out_mode', 'forgotten_badge')}

    def _get_time_rule_output_vals(self, rule, df, dt, pp):
        """Who made the attendance is known of every part of it; hours nobody
        was there for read as core's own mark of a missed day."""
        marks = self._marks_of_the_stay()
        if rule.threshold_operator == 'less_than':
            marks = {'in_mode': 'technical', 'out_mode': 'technical'}
        return {**super()._get_time_rule_output_vals(rule, df, dt, pp), **marks}

    def _get_time_rule_remainder_vals(self, df, dt):
        return {**super()._get_time_rule_remainder_vals(df, dt), **self._marks_of_the_stay()}

    def _break_once_changed(self, employee, check_in, check_out):
        """The unpaid break of a stay that begins and ends at these moments.

        The break the person's schedule holds inside it. Odoo 19 left it out of
        the worked hours by itself; Odoo 20 takes out only what stands in the
        Break Duration of the record, so it is written there, where it can be
        seen and corrected. A break somebody entered stays as they entered it.

        :param self: the attendance as it is before the change; none for a new one
        :param check_in: naive UTC datetime
        :param check_out: naive UTC datetime, or False
        :return: hours
        """
        if not (employee and check_in and check_out) or check_out <= check_in:
            return 0.0
        if self.check_out and self.employee_id:
            as_scheduled = self.employee_id._break_hours_between(self.check_in, self.check_out)
            if float_compare(self.break_duration, as_scheduled, precision_digits=2):
                if self.env.context.get('rfid_machinery_write') or self.env.context.get('from_event'):
                    # Core refuses a break longer than the stay, and a passage
                    # through a door is never refused.
                    return min(self.break_duration, (check_out - check_in).total_seconds() / 3600.0)
                return self.break_duration
        return employee._break_hours_between(check_in, check_out)

    def _compute_break_by_schedule(self):
        for stay in self:
            # As saved: what changes in an open form is followed by the onchange.
            stay.break_by_schedule = self._schedule_break(
                stay._origin.employee_id, stay._origin.check_in, stay._origin.check_out)

    @api.model
    def _schedule_break(self, employee, check_in, check_out):
        """The break the schedule of this person holds inside a stay."""
        if not (employee and check_in and check_out) or check_out <= check_in:
            return 0.0
        return employee._break_hours_between(check_in, check_out)

    @api.onchange('employee_id', 'check_in', 'check_out')
    def _onchange_break_of_the_schedule(self):
        # The break in the form is the schedule's, or the one just typed there.
        typed = float_compare(self.break_duration, self.break_by_schedule, precision_digits=2)
        self.break_by_schedule = self._schedule_break(
            self.employee_id._origin, self.check_in, self.check_out)
        if not typed:
            self.break_duration = self.break_by_schedule

    @api.model_create_multi
    def create(self, vals_list):
        if not self.env.context.get('skip_time_rules'):
            vals_list = [self._with_the_break_of_the_schedule(vals) for vals in vals_list]
        return super().create(vals_list)

    @api.model
    def _with_the_break_of_the_schedule(self, vals):
        """The values of a new attendance, with its break where none was given."""
        if 'break_duration' in vals or not vals.get('check_out'):
            return vals
        employee_id = vals.get('employee_id') or self.default_get(['employee_id']).get('employee_id')
        break_duration = self.browse()._break_once_changed(
            self.env['hr.employee'].browse(employee_id),
            fields.Datetime.to_datetime(vals.get('check_in')),
            fields.Datetime.to_datetime(vals.get('check_out')))
        return {**vals, 'break_duration': break_duration}

    def _write_with_the_break(self, vals):
        """Write the new times and, in the same write, the break inside them."""
        if 'break_duration' in vals or not {'employee_id', 'check_in', 'check_out'} & vals.keys():
            return super().write(vals)
        by_break = defaultdict(self.browse)
        for stay in self:
            break_duration = stay._break_once_changed(
                self.env['hr.employee'].browse(vals['employee_id']) if 'employee_id' in vals else stay.employee_id,
                fields.Datetime.to_datetime(vals['check_in']) if 'check_in' in vals else stay.check_in,
                fields.Datetime.to_datetime(vals['check_out']) if 'check_out' in vals else stay.check_out)
            by_break[break_duration] |= stay
        result = True
        for break_duration, stays in by_break.items():
            result = super(HrAttendance, stays).write({**vals, 'break_duration': break_duration})
        return result

    def write(self, vals):
        if self.env.context.get('skip_time_rules'):
            # Core's time rules cut a stay: nobody came, left or typed anything.
            return super().write(vals)
        if self.env.context.get('checking_out_at_the_hour') and vals.get('check_out'):
            return self._check_out_at_the_hour(vals)
        for att in self:
            if vals.get('check_out', False) and not att.check_out and att.in_zone_id:
                if self.env.context.get('from_event', None) is None and not self.search_count([
                    ('employee_id', '=', att.employee_id.id),
                    ('check_out', '=', False),
                    ('in_zone_id', '=', att.in_zone_id.id),
                    ('id', '!=', att.id),
                ], limit=1):
                    # THIS record is being closed, by this very write: the zone
                    # only has to take the person off its list, and only when
                    # no other stay of theirs is still open there. It must not
                    # look for "the open stay" itself: that would be the newest
                    # one, closed at the current time.
                    att.in_zone_id.with_context(stay_being_closed=True).person_left(att.employee_id)
                vals['in_zone_id'] = False

        # A person editing the times of a machine-born record takes it over:
        # the operator who types the check-out a worker forgot is stating a
        # fact the door events do not hold, and a rebuild must never replay
        # that fact away. The record becomes theirs (in_mode 'manual') - the
        # one kind the rebuild's delete-domain preserves. Machinery writes
        # carry rfid_machinery_write (or the zone flow's from_event) and keep
        # the record rebuildable: an administrative close is not a human
        # statement.
        touched_times = 'check_in' in vals or 'check_out' in vals
        by_a_person = not (self.env.context.get('rfid_machinery_write')
                           or self.env.context.get('from_event'))
        taken_over = self.browse()
        if touched_times and by_a_person and 'in_mode' not in vals:
            taken_over = self.filtered(lambda a: a.in_mode in ('rfid', False))
        if touched_times and by_a_person:
            # Their hours replace the guess: the mark says the system settled
            # this stay, and the measurement caps a marked stay at that.
            vals['forgotten_badge'] = False

        # The exit carries the mark of who made it. Every machinery write of
        # a check-out that names no mode of its own is a badge at a door (the
        # zone flow, the rebuild); the administrative close names its own
        # ('auto_check_out'). A check-out a person types over a badge-out is
        # theirs, unless the channel they used names itself (kiosk, systray).
        typed_over = self.browse()
        if 'check_out' in vals and 'out_mode' not in vals:
            if not by_a_person:
                if vals['check_out']:
                    vals['out_mode'] = 'rfid'
            else:
                typed_over = self.filtered(lambda a: a.out_mode == 'rfid')

        res = self._write_with_the_break(vals)
        # With the parts core's time rules cut the stay into: a rebuild must
        # find one story, all of it theirs.
        taken_over = taken_over._parts_of_the_stays()
        if taken_over:
            super(HrAttendance, taken_over).write({'in_mode': 'manual', 'forgotten_badge': False})
        typed_over = typed_over._parts_of_the_stays()
        if typed_over:
            super(HrAttendance, typed_over).write({'out_mode': 'manual'})
        return res

    def _scheduled_day(self):
        """This person's own schedule for the day the stay belongs to.

        Core's own answer (hr.employee._get_expected_attendances), so leaves,
        public holidays and schedules that change from week to week are read
        exactly as the rest of Odoo reads them.

        :return: (hours, span) - the hours of work the day is worth, and how
                 long it lasts from its first minute to its last, unpaid break
                 included. (0.0, 0.0) on a day they were not scheduled, which
                 is not a small number but NO answer, and every caller treats
                 it as such.
        """
        self.ensure_one()
        shift, opens, day = self._night_shift()
        if shift:
            intervals = shift.work
        else:
            # Without the end of last night's shift: whoever comes in after it
            # is over is not on it.
            intervals = [row for row in self._expected_work_on(day) if row[0] >= opens]
        if not intervals:
            return 0.0, 0.0
        # Measured as time that passed: over a night the clocks change in, the
        # hands of the clock are an hour out.
        as_stored = to_timezone(None)
        hours = sum_intervals((as_stored(start), as_stored(stop)) for start, stop, _meta in intervals)
        first = as_stored(min(start for start, _stop, _meta in intervals))
        last = as_stored(last_scheduled_moment(intervals))
        return hours, (last - first).total_seconds() / 3600.0

    def _night_shift(self):
        """The shift over midnight this stay belongs to, if it belongs to one.

        Ten at night to six stands on two pages of the calendar, and neither
        is the person's day: Monday's holds two hours of it, Tuesday's the end
        of one night and the beginning of the next. Whoever came in after
        midnight, before last night's shift was over, is on that one; whoever
        came in after the day's other work was over is on tonight's.

        :return: (shift, opens, day) - hr.employee._shift_running_at_the_start_of,
                 None when the stay is judged by its day; the moment from
                 which an entry counts for the same shift or day; and that day
                 (hr.employee._day_of_a_stay).
        """
        self.ensure_one()
        employee = self.employee_id
        day = employee._day_of_a_stay(self.check_in)
        last_night = employee._shift_running_at_the_start_of(day)
        if last_night and self._is_on_last_night(last_night):
            return (
                last_night,
                self._entries_count_from(last_night, day - timedelta(days=1)),
                day,
            )
        tonight = employee._shift_running_at_the_start_of(day + timedelta(days=1))
        if tonight:
            opens = self._entries_count_from(tonight, day)
            if self._is_for_tonight(tonight, opens):
                return tonight, opens, day
        opens = (
            last_night.ends if last_night else employee._local_days_bounds(day, day)[0]
        )
        return None, opens, day

    def _is_on_last_night(self, shift):
        """Whether this stay is of the shift its day begins with.

        Whoever came in before it was over is. A module whose days tell the
        two apart by themselves answers here (hr_attendance_late).

        :param shift: hr.employee._shift_running_at_the_start_of the day
        """
        self.ensure_one()
        return localized(self.check_in) < shift.ends

    def _is_for_tonight(self, shift, opens):
        """Whether this stay is of the shift its day ends with.

        Whoever came in once the work before it was over is. A module that
        knows who came early for it, while that work went on, answers here
        (hr_attendance_late).

        :param shift: hr.employee._shift_running_at_the_start_of the next day
        :param opens: _entries_count_from
        """
        self.ensure_one()
        return localized(self.check_in) >= opens

    def _entries_count_from(self, shift, evening):
        """From when an entry is for this shift: once the work before it is over.

        :param shift: hr.employee._shift_running_at_the_start_of
        :param evening: date - the day the shift begins on
        """
        employee = self.employee_id
        night_before = employee._shift_running_at_the_start_of(evening)
        opens = night_before.ends if night_before else employee._local_days_bounds(evening, evening)[0]
        return max(
            (stop for start, stop, _meta in self._expected_work_on(evening) if start < shift.begins),
            default=opens)

    def _expected_work_on(self, day):
        """What this person was scheduled to work on one day of their calendar.

        Core's intervals, asked for in the person's own zone
        (hr.employee._local_days_bounds). Empty on a day they were not
        scheduled. For a floating schedule core answers with a stand-in: the
        hours of a day laid around noon, for as long as the week's hours last
        (resource_calendar.py, _attendance_intervals_batch). Its length is the day's; where it starts
        and ends says nothing about the person.

        Two rows that touch stay two, as core gives them to a person without a
        contract. With one, core joins them while it puts the versions
        together (hr_employee.py, _get_expected_attendances), and a night, a
        morning and an evening that follow one another come as a single row.

        :param day: date - a day of the person's own calendar
        :return: [(start, stop, records)] - zone-aware, in order
        """
        self.ensure_one()
        employee = self.employee_id
        bounds = employee._local_days_bounds(day, day)
        rows = []
        for start, stop, records in employee._get_expected_attendances(*bounds):
            edges = {start, stop}
            if len(records) > 1:
                edges.update(
                    edge
                    for calendar in records.calendar_id
                    for row in employee._schedule_rows(calendar, *bounds)
                    for edge in row[:2]
                    if start < edge < stop)
            rows += [(begins, ends, records) for begins, ends in pairwise(sorted(edges))]
        # A holiday entered as a whole day ends a second before midnight, and
        # leaves that second of a row that runs to 24:00. It is nobody's work.
        return [row for row in rows if row[1] - row[0] > A_SCHEDULE_REACHES_MIDNIGHT_WITHIN]

    def _breaks_on(self, day):
        """The breaks a shift goes on through, on one day of this person's calendar.

        :param day: date - a day of the person's own calendar
        :return: [(start, stop)] - zone-aware
        """
        self.ensure_one()
        employee = self.employee_id
        return employee._schedule_breaks(
            employee._calendar_in_force(day), *employee._local_days_bounds(day, day),
            longest=LONGEST_BREAK_OF_A_NIGHT)

    def _end_of_the_schedule_ahead(self):
        """Where the schedule the person came in under ends - if it still lay ahead.

        The last scheduled minute of the day the stay belongs to. A schedule
        that reaches midnight and goes straight on the next morning is one
        shift: ten at night to six ends at six, not at midnight. And whoever
        came in after midnight, while last evening's shift was still running,
        came in under that one - it ends at six the same morning, not with
        the shift that begins at ten that evening.

        On a schedule that never stops, the end found is a day or more ahead
        and holds nothing back: a day's credit is never longer than the day.

        :return: a naive UTC datetime; False when the person came in after
                 their schedule had ended, on a day they were not scheduled,
                 or works a floating schedule - then there is no end ahead of
                 them, and the day is counted from the moment they came in.
        """
        self.ensure_one()
        if self._calendar_of_the_day()._is_flexible():
            # A frame people may work in, not hours they are late for: what
            # core describes for such a day is a stand-in around noon
            # (_expected_work_on), and its end is the end of nothing.
            return False
        employee = self.employee_id
        as_stored = to_timezone(None)
        came_in = localized(self.check_in)
        one_day = timedelta(days=1)
        shift, opens, day = self._night_shift()
        if shift:
            # What was left of it: a holiday or the person's own leave from
            # midnight on ends the shift there. Whoever came in after that
            # stayed for the shift as it stands in the schedule.
            owed_until = employee._shift_goes_on_until(shift)
            return as_stored(owed_until if came_in < owed_until else shift.ends)
        intervals = [row for row in self._expected_work_on(day) if row[0] >= opens]
        if not intervals:
            return False
        _day_begins, next_day_begins = employee._local_days_bounds(day, day)

        end = last_scheduled_moment(intervals)
        if reaches_midnight(end, next_day_begins):
            tomorrow = day + one_day
            end = work_goes_on_until(
                self._expected_work_on(tomorrow), next_day_begins,
                self._breaks_on(tomorrow))
        return as_stored(end) if came_in < end else False

    def _scheduled_hours_of_the_day(self):
        """Just the hours of work - see _scheduled_day."""
        self.ensure_one()
        return self._scheduled_day()[0]

    def _working_day_of_the_person(self):
        """The day a stay is judged by, in hours, and how long it lasts.

        Normally the day their schedule describes. On a day they were NOT
        scheduled - a Sunday performance, a call-out - there is no such day,
        and their calendar's ordinary working day stands in for it. Without
        the stand-in a badge forgotten on a Sunday could never be settled at
        all: measured on a fixture, one open Saturday stay was lending 66
        hours to that Saturday and growing by the day.

        The stand-in is never harsher than the real thing: a five-hour evening
        performance stays well inside an ordinary day plus the tolerance and
        is not touched.

        :return: (hours, span). (0.0, 0.0) when even the calendar says
                 nothing, and then no stay is ever settled here.
        """
        self.ensure_one()
        hours, span = self._scheduled_day()
        if float_compare(hours, 0.0, precision_digits=2) > 0:
            return hours, span
        employee = self.employee_id
        ordinary = employee._ordinary_shift_hours(employee.resource_calendar_id)
        return ordinary, ordinary

    def _max_allowed_stay_hours(self):
        """The point at which this installation closes a stay by itself.

        The person's own working day plus the company's tolerance - core's
        rule, read from core's own setting. 0.0 when Automatic Check-Out is
        off or goes by a fixed hour of the day, or when not even the calendar
        can say what an ordinary working day is for this person: then no stay
        here can be called forgotten and the record is left for a person, or
        for the hour the company chose, to end.

        On a day nobody was scheduled for, the yardstick is that person's
        ordinary working day, NOT the bare tolerance: an evening performance
        on a Sunday is not a forgotten badge, and would read as one if it were.
        """
        self.ensure_one()
        company = self.employee_id.company_id
        if not company._closes_by_tolerance():
            return 0.0
        working_day, span = self._working_day_of_the_person()
        if float_compare(working_day, 0.0, precision_digits=2) <= 0:
            return 0.0
        # Not before the working day itself is over, its break included: with a
        # tolerance smaller than the break, an ordinary day would read as forgotten.
        return max(working_day + company.auto_check_out_tolerance, span)

    def _allowed_and_earlier_hours(self):
        """What an open stay is judged by.

        :return: (_max_allowed_stay_hours, _hours_earlier_that_day)
        """
        self.ensure_one()
        return self._max_allowed_stay_hours(), self._hours_earlier_that_day()

    def _hours_earlier_that_day(self):
        """What the person's earlier stays of the same day are worth already.

        Core's check-out rule counts them too (hr_attendance.py,
        _cron_auto_check_out_tolerance): back from lunch, the day is not starting over.
        """
        self.ensure_one()
        # A night is one day of work: what came before midnight counts too, and
        # the night before takes nothing from this one.
        shift, opens, day = self._night_shift()
        earlier = self._earlier_stays_of_the_day(shift, day, to_timezone(None)(opens))
        return sum(earlier.mapped("worked_hours"))

    def _earlier_stays_of_the_day(self, shift, day, since):
        """The person's closed stays of the same day or night, before this one.

        :param shift: the shift over midnight this stay is of, or None, and
        :param day: its day (_night_shift); here `since` says enough, a module
                    with days of its own needs them
        :param since: naive UTC datetime from which an entry counts for the
                      same shift or day (_night_shift)
        """
        self.ensure_one()
        earlier = self.search(
            [
                ("employee_id", "=", self.employee_id.id),
                ("check_in", ">=", since),
                ("check_in", "<", self.check_in),
                ("check_out", "!=", False),
                *self._of_a_person_domain(),
            ]
        )
        # What core's time rules cut off a stay of the night before is of that
        # night, whenever it begins.
        return earlier.filtered(lambda part: part._whole_stay().check_in >= since)

    def _settled_check_out(self):
        """When a settled stay is taken to have ended - the company's policy.

        "Credit the scheduled day" means the person is treated as having
        stayed for as long as their working day lasts, counted from the moment
        they came in - the unpaid break included, exactly as it would be on a
        day they had badged out properly. Somebody who came at eight on a
        08:00-12:00 / 13:00-17:00 schedule is credited to five, and the day
        measures the eight hours it was supposed to hold. Counting only the
        paid hours would leave every settled day an hour short of a normal
        one, and the payroll clerk would have to explain why.

        But never past the end of the schedule they came in under
        (_end_of_the_schedule_ahead): a forgotten badge-out pays no more than
        a day badged out when the schedule ended (owner's decision,
        16.11.2026). Somebody in at 09:07 on that schedule is credited to five
        as well, not to 18:07 - the hour they were late is not made up by
        forgetting, and nothing of the day lies after the schedule for the
        daily figures to read as overtime.

        The day is measured FROM THE CHECK-IN alone only where no end of the
        schedule lies ahead: somebody who came in for an evening performance -
        after their schedule had ended - is credited a working day too,
        instead of nothing.

        After an earlier stay the same day, only what is left of the day's
        hours is credited: a day is worth what a normal one is worth, however
        many stays it took. Somebody in from eight to twelve who came back at
        one and forgot is credited until five.

        A working schedule can say what a forgotten day is worth for its own
        people instead (Hours for a Forgotten Badge): a floating schedule of
        fourteen hours describes the frame people may work in, not what a day
        nobody badged out of should pay. That number stands in for the
        scheduled day and nothing else - the policy still decides whether
        anything is credited and what the penalty takes off - and it counts
        as core counts a stay, so the schedule's unpaid break inside it is
        added on rather than taken out of it.

        The penalty option takes its hours off that - off the day as it ends
        with the schedule, so being late cannot swallow it - for companies
        that treat a forgotten badge as time off site. The third credits
        nothing at all.

        A stay never ends after the moment it is judged at, nor after the
        person's next stay began: with a small tolerance the limit can pass
        before the working day, break included, is over, and a credited day
        must not run into the next entry.

        :return: a naive UTC datetime, or False when nothing is to be
                 credited: no schedule that day, the policy says count
                 nothing, or the penalty swallows the whole day.
        """
        self.ensure_one()
        company = self.employee_id.company_id
        if company.forgotten_badge_policy == 'ignore':
            return False
        hours, span = self._working_day_of_the_person()
        if float_compare(span, 0.0, precision_digits=2) <= 0:
            return False
        earlier = self._hours_earlier_that_day()
        scheduled_end = self._end_of_the_schedule_ahead()
        forgotten_badge_hours = self._calendar_of_the_day().forgotten_badge_hours
        if forgotten_badge_hours:
            # Never more than the day itself: the number can only lower what a
            # forgotten day pays, and so the credited end stays inside the
            # limit the stay was judged by, whenever the task runs.
            credit = min(forgotten_badge_hours, hours) - earlier
            if scheduled_end:
                # Nor more than the schedule still held when they came in -
                # counted as the number is, in hours core would pay.
                credit = min(credit, self._worth_as_core_counts()(scheduled_end))
        else:
            credit = hours - earlier if earlier else span
            if scheduled_end:
                credit = self._credit_within_the_schedule(credit, earlier, scheduled_end)
        if company.forgotten_badge_policy == 'penalty':
            credit -= company.forgotten_badge_penalty_hours or 0.0
        if float_compare(credit, 0.0, precision_digits=2) <= 0:
            return False
        if forgotten_badge_hours:
            end = self._end_after_worked_hours(credit)
        else:
            end = self.check_in + timedelta(hours=credit)
        return min(end, self._latest_end_of_stay())

    def _credit_within_the_schedule(self, credit, earlier, scheduled_end):
        """The hours of a forgotten day, held back by the end of its schedule.

        :param credit: what the day would give from the check-in on
        :param earlier: _hours_earlier_that_day
        :param scheduled_end: _end_of_the_schedule_ahead, never False
        """
        self.ensure_one()
        return min(credit, (scheduled_end - self.check_in).total_seconds() / 3600.0)

    def _calendar_of_the_day(self):
        """The schedule in force for this person on the day of the stay.

        Chosen exactly as core chooses the schedule _scheduled_day takes the
        day from (hr.employee._get_expected_attendances): the contract version
        in force that day, else the person's schedule, else the company's. So
        a rebuild of a past period uses the schedule the person was on then,
        not the one they have moved to since, and the number and the day
        always come from the same schedule.
        """
        self.ensure_one()
        return self.employee_id._calendar_in_force(
            self.employee_id._day_of_a_stay(self.check_in)
        )

    def _end_after_worked_hours(self, hours):
        """The first second at which this stay is worth `hours`, as it is counted.

        The schedule's unpaid break is taken out of a stay on a fixed schedule
        (_break_once_changed) and nothing out of one on a floating schedule:
        seven hours from eight on an 08-12 / 13-17 day end at four, not at
        three. The count only grows with the end, so where check-in plus the
        hours falls short, the end is found by halving the search window, to
        the second - landing inside a break
        then still ends after it, never in it.
        """
        self.ensure_one()
        worth = self._worth_as_core_counts()
        first_guess = self.check_in + timedelta(hours=hours)
        if float_compare(worth(first_guess), hours, precision_digits=4) >= 0:
            return first_guess
        short, enough = 0, int(UNPAID_TIME_A_CREDITED_DAY_MAY_SPAN.total_seconds())
        while enough - short > 1:
            middle = (short + enough) // 2
            if float_compare(worth(first_guess + timedelta(seconds=middle)), hours, precision_digits=4) >= 0:
                enough = middle
            else:
                short = middle
        return first_guess + timedelta(seconds=enough)

    def _worth_as_core_counts(self):
        """What this stay would be worth if it ended at a given moment.

        Core's own count of a stay (hr_attendance.py, _compute_worked_hours),
        with the break the record would get: the hours payroll would read.

        :return: a function of the end - a naive UTC datetime - giving hours
        """
        self.ensure_one()
        employee, came = self.employee_id, self.check_in

        def worth(end):
            return (end - came).total_seconds() / 3600.0 - employee._break_hours_between(came, end)

        return worth

    def _judged_at(self):
        """The moment an open stay is judged at.

        The same seam the day calculation uses to drive the clock, so a test -
        and a rebuild of a past period - judges the stay by the moment it is
        measuring, not by today.
        """
        return self.env.context.get('attendance_calc_time') or fields.Datetime.now()

    def _latest_end_of_stay(self):
        """The last moment this stay can be said to have ended.

        Core's absence mark counts as a next stay here too: core lets no stay
        of a person run over another record of theirs (_check_validity), so a
        stay credited past the mark could not be corrected by hand any more.
        """
        self.ensure_one()
        latest = self._left_at() or self._judged_at()
        following = self.search([
            ('employee_id', '=', self.employee_id.id),
            ('check_in', '>', self.check_in),
            ('id', 'not in', self._parts_of_the_stay().ids),
        ], order='check_in', limit=1)
        return min(latest, following.check_in) if following else latest

    def stay_is_not_credible(self):
        """Whether this record is a badge that never happened.

        One criterion for both shapes: the point at which the installation
        would have closed the stay by itself. An OPEN record that has already
        passed it, counted with the person's earlier stays of that day as core
        counts them. And a CLOSED one that spans more than it: whoever closed
        that one did so long after the person left, and until it is settled it
        lends its whole length to the day it belongs to.

        A check-out an operator entered is not that. It is their word on when
        the person left, however long the stay (in_mode 'manual', see write).

        A stay core's time rules cut into parts is judged whole, whichever of
        them is asked.
        """
        self.ensure_one()
        stay = self._whole_stay()
        if not stay.check_out:
            return stay_outlasts(stay.check_in, stay._judged_at(), *stay._allowed_and_earlier_hours())
        if stay.in_mode == 'manual':
            return False
        return stay_outlasts(stay.check_in, stay._left_at(), stay._max_allowed_stay_hours())

    def needs_autoclose(self):
        """Kept under its old name for callers outside this module."""
        self.ensure_one()
        return not self.check_out and self.stay_is_not_credible()

    def autoclose_attendance(self):
        """Settle a forgotten stay the way the company says to.

        Credit the scheduled day, that day less a penalty, or nothing at all -
        the Forgotten Badge setting. Either way the stay is MARKED as one, so
        it can be found and asked about.

        A record that was already closed - far too late - is moved back the
        same way, and the chatter keeps what it used to say: a number nobody
        can explain is worse than a number somebody changed on purpose.

        Nothing to credit (Count nothing, or a penalty larger than what is left
        of the day) still has to end an open stay: core keeps one open stay per
        person, refuses to close an open stay behind a later one, and would
        close this one itself for hours nobody credited. It ends where it
        began, worth no hours, and the operator enters the real check-out. A
        record already closed under Count nothing keeps its times and only gets
        the mark, so the day reads as unworked and the record can be found.
        """
        self.ensure_one()
        # The credited end stops at the person's next stay, so there is nothing
        # new here for the overlap check to refuse, and old data around the
        # record must not stop it being put right.
        stay = self.with_context(rfid_machinery_write=True, no_validity_check=True)._whole_stay()
        was = stay._left_at()
        if was and stay.employee_id.company_id.forgotten_badge_policy == 'ignore':
            stay._parts_of_the_stay().write({'forgotten_badge': True})
            return
        stay._as_one_record()
        settled = stay._settled_check_out()
        # Stamped with core's own "Automatic Check-Out" mode: the operator's
        # existing filter (hr_attendance_view.xml, "Automatically Checked-Out")
        # then lists these for free, and a record closed by the zone rule is
        # never mistaken for a person's real badge-out.
        stay.write({
            'check_out': settled or stay.check_in,
            'out_mode': 'auto_check_out',
            'forgotten_badge': True,
        })
        # What payroll reads: core's worked hours, the unpaid break left out.
        hours = sum(stay._parts_of_the_stay().mapped('worked_hours'))
        if was:
            # Only the already-closed case leaves a note: an open record being
            # closed is the ordinary end of a stay, while MOVING a check-out
            # that was already there changes a number somebody may have read.
            stay.message_post(body=self.env._(
                "Check-out moved back to %(new)s: the stay ran from %(start)s "
                "to %(old)s, longer than the working schedule and the "
                "tolerance allow, so the badge-out never happened. Credited "
                "%(hours).2f hours.",
                new=stay._left_at(), start=stay.check_in, old=was, hours=hours))

    def _at_new_entry(self, moment):
        """This stay, as judged and written when the person badges in again.

        from_event: this is not the person leaving, so neither the zone's list
        nor anti-passback on the doors may change because of it.
        """
        return self.with_context(attendance_calc_time=moment, from_event=True)

    def _is_left_behind_by(self, moment):
        """Whether an entry says this open stay was forgotten, inside its limit.

        Here the limit alone says it. A module that knows the shifts of a day
        answers for whoever comes in for the next one (hr_attendance_late).

        :param moment: when the person came in, naive UTC
        """
        self.ensure_one()
        return False

    def _settle_before_new_entry(self, moment):
        """The person badged in at a door while this stay still stands open.

        Inside the person's day nothing happens: they simply came back through
        the door. Past it, or for a day of work this stay cannot reach into
        (_is_left_behind_by), the badge-out never happened, and the stay is
        settled the way the company says, so that this entry can begin the new
        day. Without it the new day has no record of its own, and the next exit
        closes one stay across both days. A rebuild follows the same rule.

        A door passage is never refused because of old data, so a stay that
        cannot be settled here leaves things as they were.

        :param moment: when the person came in, naive UTC
        :return: True when the stay is out of the way
        """
        self.ensure_one()
        stay = self._at_new_entry(moment)
        if not stay.stay_is_not_credible() and not stay._is_left_behind_by(moment):
            return False
        # cr.savepoint() flushes before the savepoint exists: somebody else's
        # pending write must fail here, not inside the guard below.
        self.env.cr.flush()
        try:
            with self.env.cr.savepoint():
                stay.autoclose_attendance()
        except SETTLING_REFUSED:
            _logger.warning(
                "Could not settle attendance %s of %s (from %s) when the person "
                "came in again at %s; the passage is kept as already inside.",
                self.id, self.employee_id.display_name, self.check_in, moment,
                exc_info=True)
            return False
        return True

    @api.model
    def _cron_auto_check_out(self):
        """Core's own check-out task, with the rule this module settles by.

        Core schedules "Attendance: Automatically check-out employees"
        (hr_attendance/data/hr_attendance_data.xml) for this business need, and
        the task stays. Core's rule does not run: the owner's decision of
        05.11.2026, a deliberate departure from reuse. check_for_incomplete_attendances
        applies the same measure on a working day, and differs where core's rule
        harms the customer:

        * Core reads no schedule on a day off, so a person at work on a Sunday
          is closed after the bare tolerance while still in the building.
        * Core credits the working day plus the tolerance, whatever the company's
          Forgotten Badge setting says.
        * Core writes all its records in one unprotected loop, so one it cannot
          close stops it for every person of every company.

        A company that chose to end every open stay at a fixed hour (Odoo 20's
        second way, auto_check_out_mode) gets exactly that, from core.
        """
        by_the_system = self.with_context(rfid_machinery_write=True)
        by_the_system.check_for_incomplete_attendances()
        by_the_system.with_context(checking_out_at_the_hour=True)._cron_auto_check_out_specific_time()

    def _check_out_at_the_hour(self, vals):
        """One stay of core's check-out at a fixed hour, by itself.

        Core closes them in one loop with no guard (_cron_auto_check_out_specific_time),
        so one that cannot be closed would leave everybody else's open as well.
        """
        self.ensure_one()
        stay = self.with_context(checking_out_at_the_hour=False)
        # See _settle_before_new_entry: somebody else's pending write fails here.
        self.env.cr.flush()
        try:
            with self.env.cr.savepoint():
                # Marked by an earlier run that could not close it.
                return stay.write({**vals, 'forgotten_badge': False})
        except SETTLING_REFUSED:
            _logger.warning(
                "Could not check out attendance %s of %s (from %s) at the hour of "
                "the company; it is marked as a forgotten badge for somebody to "
                "correct by hand. More than one attendance on the same day is the "
                "usual cause.",
                self.id, self.employee_id.display_name, self.check_in,
                # Tried again at every run: the whole story once is enough.
                exc_info=not stay.forgotten_badge)
            if not stay.forgotten_badge:
                stay.write({'forgotten_badge': True})
            return False

    def message_post(self, **kwargs):
        if self.env.context.get('checking_out_at_the_hour') and not self.check_out:
            # Core says "automatically checked out" of one that is still open.
            return self.env['mail.message']
        return super().message_post(**kwargs)

    @api.model
    def check_for_incomplete_attendances(self):
        """Settle every forgotten stay - the open ones and the over-long ones.

        Run from core's check-out task (see _cron_auto_check_out above). It also
        covers records that were closed long after the person left, history
        brought over from another system included (owner's decision, 05.11.2026).

        Inside the task every settled record is committed: a long first run
        holds no row of attendance against the doors, and what it did survives
        the task's time limit. The scheduler runs the task again while work is
        left (ir.cron, _commit_progress).
        """
        # The shortest day anybody could be held to, plus the smallest
        # tolerance in use. Nothing shorter than that can be over ANY person's
        # limit, so it is what the database is asked for; each record is then
        # judged against the schedule of the person it belongs to.
        companies = self.env['res.company'].sudo().search([
            ('auto_check_out', '=', True), ('auto_check_out_mode', '=', 'tolerance')])
        if not companies:
            # Automatic Check-Out is off everywhere: there is no criterion, and
            # inventing one would put a made-up duration into people's hours.
            return
        calendars = self.env['resource.calendar'].sudo().search([
            ('hours_per_day', '>', 0.0)])
        shortest = (min(calendars.mapped('hours_per_day'), default=0.0)
                    + min(companies.mapped('auto_check_out_tolerance')))
        if float_compare(shortest, 0.0, precision_digits=2) <= 0:
            return

        # Still open.
        #
        # Records already judged are left out of both searches: a stay that
        # was settled is within its limit anyway, and one that could NOT be
        # settled must not be tried again every four hours forever: on a
        # customer database 60 of them cost the sweep minutes and the log
        # sixty tracebacks per run.
        forgotten = self.search([
            ('check_out', '=', False),
            ('forgotten_badge', '=', False),
            ('employee_id.company_id', 'in', companies.ids),
        ])
        # Closed, but only long after the person left.
        #
        # Asked of the two timestamps, NOT of worked_hours: that field is what
        # the person is PAID for, with the unpaid break already taken off, so
        # it reads under the limit for a record that really spans more than it.
        # Measured on a customer database: 1827 records ran past 24 hours and
        # worked_hours reported 0 of them - a search on it settled 122 and
        # walked past the rest without a word.
        #
        # A stay core's time rules cut is asked about once, by the record it
        # began with, for as long as all its parts last (_parts_of_the_stay).
        self.flush_model([
            'check_in', 'check_out', 'forgotten_badge', 'in_mode', 'employee_id', 'state',
            'source_attendance_id'])
        self.env.cr.execute(
            """
            WITH RECURSIVE part AS (
                SELECT source_attendance_id AS stay_id, check_out
                  FROM hr_attendance
                 WHERE source_attendance_id IS NOT NULL
                   AND in_mode IS DISTINCT FROM 'technical'
                   AND state IS DISTINCT FROM 'refused'
                UNION
                SELECT cut.source_attendance_id, part.check_out
                  FROM part
                  JOIN hr_attendance cut ON cut.id = part.stay_id
                 WHERE cut.source_attendance_id IS NOT NULL
            ), whole AS (
                SELECT stay_id, max(check_out) AS check_out FROM part GROUP BY stay_id
            )
            SELECT stay.id, stay.employee_id, stay.check_in,
                   greatest(stay.check_out, whole.check_out)
              FROM hr_attendance stay
         LEFT JOIN whole ON whole.stay_id = stay.id
             WHERE stay.source_attendance_id IS NULL
               AND stay.check_out IS NOT NULL
               AND stay.forgotten_badge IS NOT TRUE
               AND greatest(stay.check_out, whole.check_out) - stay.check_in > %s * interval '1 hour'
               -- A check-out an operator entered is their word (stay_is_not_credible).
               AND stay.in_mode IS DISTINCT FROM 'manual'
               AND stay.in_mode IS DISTINCT FROM 'technical'
               AND stay.state IS DISTINCT FROM 'refused'
            """,
            (shortest,),
        )
        # The closed ones are judged there, by kind of day; not once more here.
        closed_too_late = self._closed_too_late(self.env.cr.fetchall())
        to_settle = (
            forgotten.filtered(lambda a: a.stay_is_not_credible()) | closed_too_late
        ).sorted('check_in').ids
        in_the_task = bool(self.env.context.get('ir_cron_progress_id'))
        cron = self.env['ir.cron']
        if in_the_task:
            cron._commit_progress(remaining=len(to_settle))
        # Browsed one at a time: a commit empties the cache, and walking a
        # recordset across it reads the whole remainder again each time.
        for att_id in to_settle:
            att = self.browse(att_id)
            # One record that cannot be settled must not cost all the others.
            # Overlapping attendances of one person are what core refuses. That
            # is the customer's data to put right - and until they do, the rest
            # of the sweep still has to run.
            self.env.cr.flush()
            try:
                with self.env.cr.savepoint():
                    att.autoclose_attendance()
            except SETTLING_REFUSED:
                _logger.warning(
                    "Could not settle attendance %s of %s (%s to %s); it is "
                    "marked as a forgotten badge for somebody to correct by "
                    "hand, and the sweep carries on. More than one attendance "
                    "on the same day is the usual cause.",
                    att.id, att.employee_id.display_name, att.check_in,
                    att.check_out or "(still open)", exc_info=True)
                # Judged, even though it could not be settled - so it is
                # findable, and so the next sweep does not spend itself on it
                # again.
                att.with_context(rfid_machinery_write=True).write(
                    {'forgotten_badge': True})
            if in_the_task and cron._commit_progress(processed=1) <= 0:
                return

    @api.model
    def _closed_too_late(self, stays):
        """Which of these closed stays outlasted the day of their person.

        stay_is_not_credible for the whole history at once: with one short
        schedule in the database every ordinary day is long enough to be asked
        about, at every run of the task (limits_of_days).

        :param stays: [(id, employee id, check_in, check_out)], none of them
                      entered by a person
        """
        if not stays:
            return self.browse()
        came = [check_in for _id, _employee_id, check_in, _check_out in stays]
        limits = LimitsOfDays(self.env, min(came), max(came))
        return self.browse(
            stay_id for stay_id, employee_id, check_in, check_out in stays
            if stay_outlasts(check_in, check_out, limits.of(stay_id, employee_id, check_in)))

    # Core's check that a person's stays do not overlap, skipped where the
    # machinery writes (no_validity_check): a door passage is never refused. The
    # decorator is repeated on purpose: an override without it is no constraint
    # at all, because Odoo collects constraints from the final class member
    # (odoo/orm/models.py:519-535, _constraint_methods).
    @api.constrains('check_in', 'check_out', 'employee_id')
    def _check_validity(self):
        if self.env.context.get('no_validity_check', None) is None:
            super()._check_validity()
