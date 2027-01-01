# Copyright 2026 Polimex Holding Ltd.
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
"""Coming late and leaving early are measured against what was owed that day.

A person with approved time off until eleven who comes at eleven is not three
hours late. Overtime still begins where the schedule ends.
"""

from datetime import date, datetime, timedelta

from odoo.tests.common import tagged

from .common import TestAttendanceLateCommon

# A schedule of 8-12 and 13-17, in UTC.
MONDAY = date(2026, 11, 9)


@tagged("post_install", "-at_install", "attendance_part_day_off")
class TestAPartOfTheDayOffIsNotLateness(TestAttendanceLateCommon):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.employee.tz = "UTC"
        # The Public Holidays form takes the hours in the zone of its user.
        cls.env.user.tz = "UTC"

    def _at(self, hour):
        return datetime(2026, 11, 9) + timedelta(hours=hour)

    def _off(self, start, stop, person=True):
        """What an approved time off leaves behind (hr.leave._create_resource_leave)."""
        return self.env["resource.calendar.leaves"].create(
            {
                "name": "Off",
                "date_from": self._at(start),
                "date_to": self._at(stop),
                "resource_id": self.employee.resource_id.id if person else False,
                "calendar_id": self.calendar.id,
            }
        )

    def _row(self, *stays):
        for start, stop in stays:
            self.create_attendance(self.employee, self._at(start), self._at(stop))
        return self.env["hr.attendance.extra"].search(
            [("employee_id", "=", self.employee.id), ("for_date", "=", MONDAY)]
        )

    def _assert(self, row, **hours):
        """Named figures as given; the other deviations are zero."""
        expected = dict.fromkeys(
            (
                "late_time",
                "early_come_time",
                "early_leave_time",
                "overtime",
                "extra_time",
            ),
            0.0,
        )
        expected.update(hours)
        for name, value in expected.items():
            self.assertAlmostEqual(row[name], value, 2, name)

    def test_off_until_eleven_and_in_at_eleven_is_on_time(self):
        self._off(8, 11)
        self._assert(self._row((11, 17)), theoretical_work_time=5, actual_work_time=5)

    def test_off_until_eleven_and_in_at_noon_is_an_hour_late(self):
        """NEGATIVE: the time off forgives its own hours only."""
        self._off(8, 11)
        self._assert(self._row((12, 17)), late_time=1, actual_work_time=4)

    def test_the_tolerance_of_the_department_counts_from_the_end_of_the_time_off(self):
        self._off(8, 11)
        self._assert(self._row((11.05, 17)), actual_work_time=5)

    def test_in_during_the_time_off_is_counted_once(self):
        """The hours inside the schedule are Actual Work Time already; added as
        early arrival too, they would be summed twice."""
        self._off(8, 11)
        self._assert(self._row((10, 17)), actual_work_time=6)

    def test_in_before_the_schedule_on_a_morning_off_is_early_by_that_much(self):
        self._off(8, 11)
        self._assert(self._row((7, 17)), early_come_time=1, actual_work_time=8)

    def test_off_from_three_and_out_at_three_is_not_early(self):
        self._off(15, 17)
        self._assert(self._row((8, 15)), actual_work_time=6, theoretical_work_time=6)

    def test_off_from_three_and_out_at_two_is_an_hour_early(self):
        self._off(15, 17)
        self._assert(self._row((8, 14)), early_leave_time=1)

    def test_overtime_begins_where_the_schedule_ends_not_the_time_off(self):
        self._off(15, 17)
        self._assert(self._row((8, 18)), overtime=1, actual_work_time=8)

    def test_off_in_the_middle_of_the_day(self):
        self._off(10, 12)
        self._assert(self._row((8, 10), (13, 17)), actual_work_time=6)

    def test_missing_until_after_a_time_off_in_the_middle(self):
        """Owed 8-10 and 13-17, in at two: the approved two hours are not lateness."""
        self._off(10, 12)
        self._assert(self._row((14, 17)), late_time=4)

    def test_gone_before_a_time_off_in_the_middle(self):
        self._off(10, 12)
        self._assert(self._row((8, 9)), early_leave_time=6)

    def test_the_lunch_break_inside_the_time_off_is_off_too(self):
        """Off 11-14: owed the morning until eleven and then from two."""
        self._off(11, 14)
        self._assert(self._row((14, 17)), late_time=3, actual_work_time=3)

    def test_a_day_with_nothing_to_say_of_it_makes_no_row(self):
        """Off all day and in only over the lunch break."""
        self._off(0, 23.9)
        self.assertFalse(self._row((12.25, 12.75)))

    def test_the_lunch_break_inside_the_time_off_is_not_an_early_leave(self):
        self._off(10, 14)
        self._assert(self._row((8, 10)), early_leave_time=3, actual_work_time=2)

    def test_only_there_while_off(self):
        """Owed 11-17 and gone before it began: six hours, not eight."""
        self._off(8, 11)
        self._assert(self._row((8, 9)), early_leave_time=6)

    def test_in_only_after_all_that_was_owed(self):
        """Owed the morning only, in for the afternoon: late by the morning."""
        self._off(13, 17)
        self._assert(self._row((14, 16)), late_time=4, actual_work_time=2)

    def test_a_whole_day_off_with_presence_owes_nothing(self):
        """An ordinary working day still: no premium, and nothing to be late for."""
        self._off(0, 24)
        self._assert(self._row((9, 11)), theoretical_work_time=0, actual_work_time=2)

    def test_an_hour_before_the_schedule_on_a_whole_day_off_is_not_lost(self):
        self._off(0, 24)
        self._assert(
            self._row((7, 11)),
            theoretical_work_time=0,
            actual_work_time=3,
            early_come_time=1,
        )

    def test_a_morning_off_from_a_shift_that_follows_another(self):
        """Shifts 0-8, 8-16 and 16-24; off until eleven from the second one."""
        self.employee.resource_calendar_id = self.calendar = self.env[
            "resource.calendar"
        ].create(
            {
                "name": "Three shifts",
                "company_id": self.company.id,
                "tz": "UTC",
                "daily_ranges_are_shifts": True,
                "attendance_ids": [(5, 0, 0)]
                + [
                    (
                        0,
                        0,
                        {
                            "name": "Shift",
                            "dayofweek": "0",
                            "hour_from": start,
                            "hour_to": start + 8,
                        },
                    )
                    for start in (0, 8, 16)
                ],
            }
        )
        self._off(8, 11)
        self._assert(self._row((11, 16)), theoretical_work_time=5, actual_work_time=5)

    def test_in_only_after_the_schedule_is_late_by_the_schedule(self):
        """In at six in the evening: missing from eight to five, not to six."""
        self._assert(self._row((18, 19)), late_time=9, overtime=1, actual_work_time=0)

    def test_a_day_with_no_time_off_is_measured_from_the_schedule(self):
        """NEGATIVE: in at nine and out at four, with nothing approved."""
        self._assert(
            self._row((9, 16)), late_time=1, early_leave_time=1, actual_work_time=6
        )

    def test_day_and_night_far_from_the_clock_of_the_server(self):
        """Night is ten to six on the wall of the person, wherever they work."""
        for zone, offset in (("America/New_York", 5), ("Asia/Tokyo", -9)):
            with self.subTest(zone=zone):
                self.env["hr.attendance"].search(
                    [("employee_id", "=", self.employee.id)]
                ).unlink()
                self.employee.tz = zone
                row = self._row((8 + offset, 17 + offset), (21 + offset, 23 + offset))
                self._assert(row, actual_work_time=8, overtime=2)
                self.assertAlmostEqual(row.actual_work_time_day, 8, 2)
                self.assertAlmostEqual(row.actual_work_time_night, 0, 2)
                self.assertAlmostEqual(row.overtime_night, 1, 2)

    def test_a_public_holiday_is_still_extra_work(self):
        self._off(0, 24, person=False)
        self._assert(self._row((9, 16)), extra_time=7, actual_work_time=0)
