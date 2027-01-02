# Copyright 2026 Polimex Holding Ltd.
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
"""The limit of a stay, asked once for all the days that are alike.

What the scheduled check asks of every stay is how long that person's day may
last (hr.attendance._max_allowed_stay_hours): three or four questions to the
database each. As soon as one short schedule exists, every ordinary day of the
whole history is long enough to be asked about, every few hours. But a Monday
is a Monday: people on the same schedule, with no leave and no holiday near,
have one and the same limit.

Nothing is worked out here. A day is only given a name, and the first stay of
that name is asked; where a name cannot promise the same answer - a leave of
the person, a shift over midnight, a floating schedule, no schedule at all, a
schedule that changes around the day - the stay is asked by itself.
"""

from bisect import bisect_right
from collections import defaultdict
from datetime import timedelta
from zoneinfo import ZoneInfo

from odoo.tools.date_utils import localized

ONE_DAY = timedelta(days=1)

# How far around a day its answer may look: the shift running when it begins
# and the one running when it ends, in any time zone.
DAYS_AROUND = 2 * ONE_DAY


class LimitsOfDays:
    def __init__(self, env, first, last):
        """
        :param first: the earliest check-in that will be asked about
        :param last: the latest one
        """
        self.env = env
        self.known = {}
        self.days_after = {}
        self.people = {}
        self.fixed = {}
        self.leave_days = defaultdict(set)
        for leave in (
            env["resource.calendar.leaves"]
            .sudo()
            .search(
                [
                    ("count_as", "=", "absence"),
                    ("date_from", "<=", last + DAYS_AROUND),
                    ("date_to", ">=", first - DAYS_AROUND),
                ]
            )
        ):
            day = max(leave.date_from, first - DAYS_AROUND).date() - DAYS_AROUND
            until = min(leave.date_to, last + DAYS_AROUND).date() + DAYS_AROUND
            while day <= until:
                # No resource: a holiday, of everybody.
                self.leave_days[leave.resource_id.id].add(day)
                day += ONE_DAY

    def of(self, stay_id, employee_id, check_in):
        """hr.attendance._max_allowed_stay_hours of this stay."""
        name = self._name_of_the_day(employee_id, check_in)
        if name is None:
            return self._ask(stay_id)
        if name not in self.known:
            self.known[name] = self._ask(stay_id)
        return self.known[name]

    def _ask(self, stay_id):
        return self.env["hr.attendance"].browse(stay_id)._max_allowed_stay_hours()

    def _name_of_the_day(self, employee_id, check_in):
        """Everything the limit depends on; None when it has to be asked."""
        if employee_id not in self.people:
            self.people[employee_id] = self._person(employee_id)
        employee, resource_id, changes, schedules = self.people[employee_id]
        came = localized(check_in).astimezone(ZoneInfo(employee._local_tz()))
        day = came.date()
        if day in self.leave_days[resource_id]:
            return None
        spell = bisect_right(changes, day - DAYS_AROUND)
        if spell != bisect_right(changes, day + DAYS_AROUND):
            return None
        if spell not in schedules:
            schedules[spell] = self._certain_schedule(employee, day)
        calendar = schedules[spell]
        # The ordinary day of a day off is the one of the present schedule.
        present = employee.resource_calendar_id
        if not self._is_fixed(calendar) or not self._is_fixed(present):
            return None
        # Which day the stay is of (hr.employee._day_of_a_stay): on such a
        # schedule the weekday and the clock say it, for everybody alike.
        entry = calendar.id, self._page(calendar, day), came.hour, came.minute
        if entry not in self.days_after:
            self.days_after[entry] = employee._day_of_a_stay(check_in) - day
        day += self.days_after[entry]
        begins, ends = employee._local_days_bounds(came.date(), day)
        if begins.utcoffset() != ends.utcoffset():
            return None
        return (
            employee.company_id.id,
            employee.tz,
            calendar.id,
            present.id,
            self._page(calendar, day),
            # Of the day before it by the clock: that one may allow more.
            self.days_after[entry],
            # A holiday is one date of its own.
            day if day in self.leave_days[False] else None,
        )

    def _page(self, calendar, day):
        """Which of the days of a schedule this one is.

        The weekday where every week is the same. Otherwise the date: two weeks
        in turn, or hours entered for one day only.
        """
        return day.weekday() if calendar.calendar_type == "fixed" else day

    def _person(self, employee_id):
        """What is the same on every day of theirs."""
        employee = self.env["hr.employee"].browse(employee_id)
        versions = employee.sudo().version_ids
        changes = sorted(
            {
                moment
                for version in versions
                for moment in (
                    version.date_version,
                    version.date_end,
                    version.contract_date_start,
                    version.contract_date_end,
                )
                if moment
            }
        )
        return employee, employee.resource_id.id, changes, {}

    def _certain_schedule(self, employee, day):
        """The schedule of that day; none when core may count another one.

        Core takes the hours from one schedule and asks the person's resource
        for theirs: with none of their own that day is all its hours, whatever
        schedule stands in for it (resource.calendar._attendance_intervals_batch).
        """
        calendar = employee._calendar_in_force(day)
        begins, _ends = employee._local_days_bounds(day, day)
        resource = employee.resource_id
        nothing = calendar.browse()
        at_the_time = resource._get_calendar_data_at(begins, begins.tzinfo)[resource]
        if at_the_time["resource_calendar_id"] != calendar:
            return nothing
        # In contract, but before the first schedule entered for it: core
        # already counts by that one (hr.employee._get_expected_attendances).
        versions = employee.sudo()._get_versions_with_contract_overlap_with_period(
            day, day
        )
        if versions and not any(version._is_in_contract(day) for version in versions):
            return nothing
        return calendar

    def _is_fixed(self, calendar):
        """Hours of the clock, none of them over midnight."""
        if calendar.id not in self.fixed:
            self.fixed[calendar.id] = (
                bool(calendar)
                and not calendar._is_flexible()
                and not calendar._works_until_midnight()
            )
        return self.fixed[calendar.id]
