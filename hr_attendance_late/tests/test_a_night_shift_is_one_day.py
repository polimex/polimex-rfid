# Copyright 2026 Polimex Holding Ltd.
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
"""A night shift is one row of the daily figures: eight hours of ordinary work.

Read by the page of the calendar, ten at night to six was two hours of work and
six of overtime - and paid so - while Saturday, which holds only the end of
Friday's night, showed an absence.
"""

from datetime import date, datetime, timedelta

from odoo import Command
from odoo.tests.common import TransactionCase, tagged

MONDAY = date(2026, 11, 9)


@tagged("post_install", "-at_install", "attendance_night")
class TestANightShiftIsOneDay(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.calendar = cls._calendar(
            "Weeknights",
            [(day, "afternoon", 22, 24) for day in range(5)]
            + [(day, "morning", 0, 6) for day in range(1, 6)],
        )
        cls.guard = cls.env["hr.employee"].create(
            {
                "name": "Night Guard",
                "tz": "Europe/Sofia",
                "resource_calendar_id": cls.calendar.id,
            }
        )

    @classmethod
    def _calendar(cls, name, rows, **values):
        return cls.env["resource.calendar"].create(
            {
                "name": name,
                "tz": "Europe/Sofia",
                "attendance_ids": [
                    Command.clear(),
                    *(
                        Command.create(
                            {
                                "name": "%s %s" % (day, period),
                                "dayofweek": str(day),
                                "hour_from": start,
                                "hour_to": stop,
                                "day_period": period,
                            }
                        )
                        for day, period, start, stop in rows
                    ),
                ],
                **values,
            }
        )

    def _at(self, day, hour, minute=0):
        """That hour on the wall in Sofia, in winter, counted from Monday."""
        return datetime(2026, 11, 9) + timedelta(
            days=day, hours=hour - 2, minutes=minute
        )

    def _stay(self, check_in, check_out):
        return self.env["hr.attendance"].create(
            {
                "employee_id": self.guard.id,
                "check_in": check_in,
                "check_out": check_out,
            }
        )

    def _mondays_row(self):
        """As the badging itself filed it, with nothing recomputed."""
        return self.env["hr.attendance.extra"].search(
            [("employee_id", "=", self.guard.id), ("for_date", "=", MONDAY)]
        )

    def _week(self):
        self.guard.update_extra_attendance_data(
            MONDAY, MONDAY + timedelta(days=6), overwrite_existing=True
        )
        rows = self.env["hr.attendance.extra"].search(
            [("employee_id", "=", self.guard.id)], order="for_date"
        )
        return {(row.for_date - MONDAY).days: row for row in rows}

    def test_the_night_is_a_row_of_its_evening(self):
        """A quarter to ten on Monday to ten past six on Tuesday."""
        self._stay(self._at(0, 21, 45), self._at(1, 6, 10))
        row = self._mondays_row()

        self.assertAlmostEqual(row.theoretical_work_time, 8.0, 2)
        self.assertAlmostEqual(row.actual_work_time, 8.0, 2)
        self.assertAlmostEqual(row.actual_work_time_night, 8.0, 2)
        self.assertAlmostEqual(row.early_come_time, 0.25, 2)
        self.assertAlmostEqual(row.overtime, 10 / 60, 2)
        self.assertEqual(row.late_time, 0)
        self.assertEqual(row.early_leave_time, 0)

    def test_a_week_of_nights_is_five_rows(self):
        """And Saturday morning is the end of Friday's, not a day of its own."""
        for day in range(5):
            self._stay(self._at(day, 22), self._at(day + 1, 6))

        week = self._week()

        self.assertEqual(sorted(week), [0, 1, 2, 3, 4])
        for row in week.values():
            self.assertAlmostEqual(row.actual_work_time, 8.0, 2)
            self.assertAlmostEqual(row.theoretical_work_time, 8.0, 2)
            self.assertEqual(row.overtime, 0)
            self.assertEqual(row.attendance_count, "1")

    def test_a_missed_night_is_one_absence(self):
        """NEGATIVE: Wednesday's night is missing; Thursday morning adds no second row."""
        for day in (0, 1, 3, 4):
            self._stay(self._at(day, 22), self._at(day + 1, 6))

        week = self._week()

        self.assertEqual(sorted(week), [0, 1, 2, 3, 4])
        self.assertAlmostEqual(week[2].theoretical_work_time, 8.0, 2)
        self.assertEqual(week[2].actual_work_time, 0)

    def test_late_past_midnight_is_late_for_last_evening(self):
        """In at half past midnight on Tuesday: Monday's row, two and a half hours late."""
        stay = self._stay(self._at(1, 0, 30), self._at(1, 6))
        row = self._mondays_row()

        self.assertAlmostEqual(row.late_time, 2.5, 2)
        self.assertAlmostEqual(row.actual_work_time, 5.5, 2)
        self.assertEqual(
            self.env["hr.attendance"].search(row.open_attendance_logs()["domain"]),
            stay,
        )

    def test_a_break_in_the_night_does_not_split_it(self):
        self.calendar.write(
            {
                "attendance_ids": [
                    Command.clear(),
                    *(
                        Command.create(
                            {
                                "name": "%s %s" % (day, start),
                                "dayofweek": str(day),
                                "hour_from": start,
                                "hour_to": stop,
                                "day_period": period,
                            }
                        )
                        for day in range(7)
                        for period, start, stop in (
                            ("morning", 0, 2),
                            ("lunch", 2, 2.5),
                            ("morning", 2.5, 6),
                            ("afternoon", 22, 24),
                        )
                    ),
                ]
            }
        )
        self._stay(self._at(0, 22), self._at(1, 6))

        row = self._week()[0]

        self.assertAlmostEqual(row.actual_work_time, 7.5, 2)
        self.assertEqual(row.early_leave_time, 0)
        self.assertEqual(row.overtime, 0)

    def _day_off(self, day, last_second=timedelta(seconds=1), person=None):
        begins = self._at(day, 0)
        return self.env["resource.calendar.leaves"].create(
            {
                "name": "Day off",
                "date_from": begins,
                "date_to": begins + timedelta(days=1) - last_second,
                "resource_id": person.resource_id.id if person else False,
                "calendar_id": self.calendar.id if person else False,
            }
        )

    def test_a_holiday_takes_the_night_that_begins_on_it(self):
        """Whoever stayed at home was not missing, and whoever came did extra work."""
        for last_second in (timedelta(seconds=1), timedelta(microseconds=1)):
            with self.subTest(last_second=last_second):
                holiday = self._day_off(0, last_second)
                self.assertNotIn(0, self._week())

                stay = self._stay(self._at(0, 22), self._at(1, 6))
                week = self._week()

                self.assertAlmostEqual(week[0].extra_time, 8.0, 2)
                self.assertEqual(week[0].actual_work_time, 0)
                self.assertAlmostEqual(week[1].theoretical_work_time, 8.0, 2)
                holiday.unlink()
                stay.unlink()

    def test_the_night_after_a_holiday_is_the_usual_one(self):
        self._day_off(0, timedelta(microseconds=1))
        self._stay(self._at(1, 21, 45), self._at(2, 6))

        row = self._week()[1]

        self.assertAlmostEqual(row.theoretical_work_time, 8.0, 2)
        self.assertEqual(row.late_time, 0)

    def test_the_last_night_on_a_holiday_leaves_saturday_empty(self):
        self._day_off(4)

        self.assertEqual(sorted(self._week()), [0, 1, 2, 3])

    def test_a_day_off_of_ones_own_is_not_an_absence(self):
        self._day_off(1, person=self.guard)

        self.assertEqual(sorted(self._week()), [0, 2, 3, 4])

    def test_cores_mark_of_a_missed_night_is_about_that_night(self):
        """It stands at the midnight the day begins with - inside the night before."""
        midnight = self._at(2, 0)
        self.env["hr.attendance"].create(
            {
                "employee_id": self.guard.id,
                "check_in": midnight,
                "check_out": midnight + timedelta(seconds=1),
                "in_mode": "technical",
                "out_mode": "technical",
            }
        )

        row = self.env["hr.attendance.extra"].search(
            [("employee_id", "=", self.guard.id)]
        )

        self.assertEqual(row.mapped("for_date"), [MONDAY + timedelta(days=2)])
        self.assertAlmostEqual(row.theoretical_work_time, 8.0, 2)

    def test_a_day_and_a_night_on_duty_is_all_planned(self):
        self.guard.resource_calendar_id = self._calendar(
            "Duty 08-08",
            [
                (0, "morning", 8, 12),
                (0, "afternoon", 12, 24),
                (1, "morning", 0, 8),
                (3, "morning", 8, 12),
                (3, "afternoon", 12, 24),
                (4, "morning", 0, 8),
            ],
        )
        self._stay(self._at(0, 8), self._at(0, 22))

        week = self._week()

        self.assertEqual(sorted(week), [0, 3])
        self.assertAlmostEqual(week[0].theoretical_work_time, 24.0, 2)
        self.assertAlmostEqual(week[0].early_leave_time, 10.0, 2)

    def test_work_that_does_not_stop_is_counted_day_by_day(self):
        """NEGATIVE: Monday to Saturday morning without a gap has no night to speak of."""
        self.guard.resource_calendar_id = self._calendar(
            "Without a gap",
            [
                (day, period, start, stop)
                for day in range(5)
                for period, start, stop in (("morning", 0, 12), ("afternoon", 12, 24))
            ]
            + [(5, "morning", 0, 6)],
        )

        self.assertEqual(sorted(self._week()), [0, 1, 2, 3, 4, 5])

    def test_the_office_keeps_its_day(self):
        """NEGATIVE: past midnight on an evening schedule is still overtime."""
        self.guard.resource_calendar_id = self._calendar(
            "Evenings", [(day, "afternoon", 14, 22) for day in range(5)]
        )
        self._stay(self._at(0, 14), self._at(1, 1))

        row = self._week()[0]

        self.assertAlmostEqual(row.actual_work_time, 8.0, 2)
        self.assertAlmostEqual(row.overtime, 3.0, 2)
        self.assertAlmostEqual(row.overtime_night, 3.0, 2)

    def test_rows_that_are_shifts_are_measured_as_before(self):
        """NEGATIVE: on such a calendar a shift is a row of the day."""
        self.calendar.daily_ranges_are_shifts = True

        self.assertEqual(
            self.guard._working_day(MONDAY + timedelta(days=1))[0], self._at(1, 0)
        )
