# Copyright 2026 Polimex Holding Ltd.
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
from collections import defaultdict
from datetime import timedelta

from odoo import api, fields, models

# What a time off takes out of a day; the reason written on it does not.
FIELDS_THAT_CHANGE_A_DAY = (
    "date_from",
    "date_to",
    "resource_id",
    "calendar_id",
    "company_id",
    "time_type",
)


class ResourceCalendarLeaves(models.Model):
    """Time off decided after the day has passed changes the figures of that day.

    Both kinds end up here: an approved request of a person makes one of these
    and its refusal deletes it (hr_holidays, hr.leave._create_resource_leave
    and _remove_resource_leave), and a public holiday is one with no person.
    """

    _inherit = "resource.calendar.leaves"

    @api.model_create_multi
    def create(self, vals_list):
        leaves = super().create(vals_list)
        self._measure_again(leaves._days_by_person())
        return leaves

    def write(self, vals):
        if not any(name in vals for name in FIELDS_THAT_CHANGE_A_DAY):
            return super().write(vals)
        days = self._days_by_person()
        result = super().write(vals)
        for person, after in self._days_by_person().items():
            days[person] |= after
        self._measure_again(days)
        return result

    def unlink(self):
        days = self._days_by_person()
        result = super().unlink()
        self._measure_again(days)
        return result

    def _measure_again(self, days):
        """Measure these days; whoever changed the time off learns what failed.

        The change itself stands: one day that cannot be measured is no reason
        to refuse somebody's time off.

        :param days: as _days_by_person gives them
        """
        failed = self.env["hr.attendance"]._batch_update_extra_attendance(days)
        if not failed:
            return
        self.env["hr.employee"]._warn_on_the_screen(
            self.env._(
                "The time off is saved, but the attendance figures were not "
                "calculated again for: %(days)s. Ask an attendance administrator "
                "to use Recompute Extra Attendance for them, with Overwrite "
                "Existing on.",
                days=self.env["hr.employee"]._name_days_not_measured(failed),
            )
        )

    def _days_by_person(self):
        """The days already measured that this time off is about.

        Nobody is measured from before their first daily figures, a day still
        to come has none, and whoever is archived has none after their last.
        A day whose figures a time off took away was measured as well
        (hr.employee._remember_days_off).

        :return: {hr.employee: set of dates}, with full rights: whoever approves
                 time off may see no attendance at all
        """
        days = defaultdict(set)
        now = fields.Datetime.now()
        leaves = self.sudo()
        # Core gives a holiday to the people of its company only
        # (resource.calendar._leave_intervals_batch).
        holidays = leaves.filtered(lambda leave: not leave.resource_id)
        people = (
            self.env["hr.employee"]
            .sudo()
            .with_context(active_test=False)
            .search(
                [
                    "|",
                    ("resource_id", "in", leaves.resource_id.ids),
                    ("company_id", "in", holidays.company_id.ids),
                ]
            )
            .with_env(leaves.env)
        )
        with_figures = {
            person.id: (first, last)
            for person, first, last in self.env["hr.attendance.extra"]
            .sudo()
            ._read_group(
                [("employee_id", "in", people.ids)],
                ["employee_id"],
                ["for_date:min", "for_date:max"],
            )
        }
        measured = {}
        for person in people:
            first, last = with_figures.get(person.id, (False, False))
            begins = [first, person.day_off_measured_from]
            ends = [last, person.day_off_measured_to]
            if any(begins):
                measured[person] = min(filter(None, begins)), max(filter(None, ends))
        by_resource = {person.resource_id: person for person in measured}
        for leave in leaves:
            if leave.resource_id:
                people = (
                    [by_resource[leave.resource_id]]
                    if leave.resource_id in by_resource
                    else []
                )
            else:
                people = [
                    person
                    for person in measured
                    if person.company_id == leave.company_id
                ]
            for person in people:
                first_measured, last_measured = measured[person]
                first = person._local_day(leave.date_from)
                if leave.date_from < person._working_day(first)[0]:
                    # These hours are of the shift that began the evening before.
                    first -= timedelta(days=1)
                day = max(first, first_measured)
                last = min(
                    # Up to midnight is not yet the next day.
                    person._local_day(leave.date_to - timedelta(seconds=1)),
                    person._local_day(now) if person.active else last_measured,
                )
                while day <= last:
                    if (
                        leave.resource_id
                        or not leave.calendar_id
                        or leave.calendar_id == person._calendar_in_force(day)
                    ):
                        days[person].add(day)
                    day += timedelta(days=1)
        return days
