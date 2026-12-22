# Copyright 2026 Polimex Holding Ltd.
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
"""Overtime after 22:00 is counted as night overtime, inside the overtime."""

from datetime import date, datetime, timedelta

from odoo.tests.common import TransactionCase, tagged

MONDAY = date(2026, 11, 9)


@tagged("post_install", "-at_install", "attendance_night")
class TestNightOvertime(TransactionCase):
    def setUp(self):
        super().setUp()
        calendar = self.env["resource.calendar"].create(
            {
                "name": "Second shift",
                "tz": "UTC",
                "attendance_ids": [
                    (5, 0, 0),
                    (
                        0,
                        0,
                        {
                            "name": "Monday",
                            "dayofweek": "0",
                            "hour_from": 13,
                            "hour_to": 21,
                            "day_period": "afternoon",
                        },
                    ),
                ],
            }
        )
        self.department = self.env["hr.department"].create({"name": "Night"})
        self.person = self.env["hr.employee"].create(
            {
                "name": "Night Person",
                "tz": "UTC",
                "resource_calendar_id": calendar.id,
                "department_id": self.department.id,
            }
        )

    def _day(self, check_in, check_out):
        self.env["hr.attendance"].create(
            {
                "employee_id": self.person.id,
                "check_in": check_in,
                "check_out": check_out,
            }
        )
        self.person.update_extra_attendance_data(MONDAY, overwrite_existing=True)
        day = self.env["hr.attendance.extra"].search(
            [("employee_id", "=", self.person.id), ("for_date", "=", MONDAY)]
        )
        self.assertEqual(len(day), 1)
        return day

    def test_overtime_after_ten_is_night_overtime(self):
        day = self._day(datetime(2026, 11, 9, 13, 0), datetime(2026, 11, 9, 23, 30))

        self.assertAlmostEqual(day.actual_work_time, 8, 2)
        self.assertAlmostEqual(day.overtime, 2.5, 2)
        self.assertAlmostEqual(day.overtime_night, 1.5, 2)

    def test_overtime_before_ten_has_no_night_part(self):
        """NEGATIVE."""
        day = self._day(datetime(2026, 11, 9, 13, 0), datetime(2026, 11, 9, 21, 45))

        self.assertAlmostEqual(day.overtime, 0.75, 2)
        self.assertAlmostEqual(day.overtime_night, 0, 2)

    def test_overtime_that_is_not_counted_has_no_night_part(self):
        self.department.ignore_overtime = 2
        day = self._day(datetime(2026, 11, 9, 13, 0), datetime(2026, 11, 9, 22, 30))

        self.assertAlmostEqual(day.overtime, 0, 2)
        self.assertAlmostEqual(day.overtime_night, 0, 2)

    def test_extra_time_that_is_not_counted_has_no_night_part(self):
        self.person.resource_calendar_id.attendance_ids.dayofweek = "3"
        self.department.ignore_extra_time = 2
        day = self._day(datetime(2026, 11, 9, 21, 30), datetime(2026, 11, 9, 22, 30))

        self.assertAlmostEqual(day.extra_time, 0, 2)
        self.assertAlmostEqual(day.extra_night, 0, 2)

    def test_break_and_stay_past_midnight(self):
        self.env["hr.attendance"].create(
            {
                "employee_id": self.person.id,
                "check_in": datetime(2026, 11, 9, 13, 0),
                "check_out": datetime(2026, 11, 9, 17, 0),
            }
        )
        day = self._day(datetime(2026, 11, 9, 18, 0), datetime(2026, 11, 10, 7, 0))

        self.assertAlmostEqual(day.actual_work_time, 7, 2)
        self.assertAlmostEqual(day.overtime, 10, 2)
        self.assertAlmostEqual(day.overtime_night, 8, 2)

    def test_night_begins_at_ten_of_the_measured_day(self):
        """A summer day keeps its own clock whenever it is calculated."""
        calendar = self.person.resource_calendar_id
        calendar.tz = "Europe/Sofia"
        self.person.tz = "Europe/Sofia"
        for monday, utc_hour in ((date(2026, 7, 6), 11), (date(2026, 11, 9), 12)):
            with self.subTest(day=monday):
                start = datetime(monday.year, monday.month, monday.day, utc_hour - 1)
                self.env["hr.attendance"].create(
                    {
                        "employee_id": self.person.id,
                        "check_in": start,
                        "check_out": start + timedelta(hours=10),
                    }
                )
                self.person.update_extra_attendance_data(
                    monday, overwrite_existing=True
                )
                day = self.env["hr.attendance.extra"].search(
                    [("employee_id", "=", self.person.id), ("for_date", "=", monday)]
                )
                self.assertAlmostEqual(day.overtime, 2, 2)
                self.assertAlmostEqual(day.overtime_night, 1, 2)

    def test_shift_calendar_on_a_day_without_shifts(self):
        """Badging on a day off is extra time, not an error."""
        calendar = self.person.resource_calendar_id
        calendar.daily_ranges_are_shifts = True
        calendar.attendance_ids.dayofweek = "3"
        day = self._day(datetime(2026, 11, 9, 13, 0), datetime(2026, 11, 9, 23, 0))

        self.assertAlmostEqual(day.extra_time, 10, 2)
        self.assertAlmostEqual(day.extra_night, 1, 2)
