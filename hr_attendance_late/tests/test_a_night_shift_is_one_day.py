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
            self.assertEqual(row.attendance_count, 1)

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

    def test_cores_mark_of_a_missed_day_is_no_record_of_the_person(self):
        """Neither counted on the missed day nor listed behind it."""
        self.guard.resource_calendar_id = self._calendar(
            "Days", [(0, "morning", 8, 12)]
        )
        midnight = self._at(0, 0)
        self.env["hr.attendance"].create(
            {
                "employee_id": self.guard.id,
                "check_in": midnight,
                "check_out": midnight + timedelta(seconds=1),
                "in_mode": "technical",
                "out_mode": "technical",
            }
        )

        row = self._mondays_row()

        self.assertAlmostEqual(row.theoretical_work_time, 4.0, 2)
        self.assertEqual(row.attendance_count, 0)
        self.assertFalse(
            self.env["hr.attendance"].search(row.open_attendance_logs()["domain"])
        )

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

    def _three_shifts(self, *shifts):
        self.guard.resource_calendar_id = self._calendar(
            "Shifts",
            [(day, "morning", *rows) for day in range(5) for rows in shifts],
            daily_ranges_are_shifts=True,
        )

    def test_the_third_shift_is_a_shift_of_eight_hours(self):
        """On a calendar whose rows are shifts the night stands on two of them."""
        self._three_shifts((0, 6), (6, 14), (14, 22), (22, 24))
        self._stay(self._at(0, 21, 50), self._at(1, 6))

        row = self._week()[0]

        self.assertAlmostEqual(row.theoretical_work_time, 8.0, 2)
        self.assertAlmostEqual(row.actual_work_time, 8.0, 2)
        self.assertAlmostEqual(row.actual_work_time_night, 8.0, 2)
        self.assertEqual(row.overtime, 0)
        self.assertEqual(row.shift_number, 4)

    def test_the_first_and_the_second_shift_are_what_they_were(self):
        """NEGATIVE: also for whoever comes ten minutes before the night is over."""
        self._three_shifts((0, 6), (6, 14), (14, 22), (22, 24))
        self._stay(self._at(0, 5, 50), self._at(0, 14))
        self._stay(self._at(1, 14), self._at(1, 23))

        week = self._week()

        self.assertAlmostEqual(week[0].theoretical_work_time, 8.0, 2)
        self.assertAlmostEqual(week[0].actual_work_time, 8.0, 2)
        self.assertEqual(week[0].shift_number, 2)
        self.assertAlmostEqual(week[1].actual_work_time, 8.0, 2)
        self.assertAlmostEqual(week[1].overtime, 1.0, 2)
        self.assertEqual(week[1].shift_number, 3)

    def test_two_shifts_that_meet_at_midnight_stay_two(self):
        """NEGATIVE: four to midnight is a whole shift, not half of a longer one."""
        self._three_shifts((0, 8), (8, 16), (16, 24))
        self._stay(self._at(0, 16), self._at(1, 1))

        row = self._week()[0]

        self.assertAlmostEqual(row.theoretical_work_time, 8.0, 2)
        self.assertAlmostEqual(row.actual_work_time, 8.0, 2)
        self.assertEqual(row.early_leave_time, 0)
        self.assertAlmostEqual(row.overtime, 1.0, 2)

    def test_the_morning_after_the_last_night_is_no_absence(self):
        """Saturday holds only the end of Friday's night."""
        self.calendar.daily_ranges_are_shifts = True
        for day in range(5):
            self._stay(self._at(day, 22), self._at(day + 1, 6))

        week = self._week()

        self.assertEqual(sorted(week), [0, 1, 2, 3, 4])
        self.assertEqual({row.actual_work_time for row in week.values()}, {8.0})

    def test_a_missed_night_in_the_middle_of_the_week_is_eight_hours(self):
        self.calendar.daily_ranges_are_shifts = True
        for day in (0, 2):
            self._stay(self._at(day, 22), self._at(day + 1, 6))

        week = self._week()

        self.assertAlmostEqual(week[1].theoretical_work_time, 8.0, 2)
        self.assertEqual(week[1].actual_work_time, 0)
        self.assertAlmostEqual(week[2].actual_work_time, 8.0, 2)

    def test_very_late_where_nothing_but_the_night_is_planned(self):
        """In at ten past two: late for last evening, also before a free day."""
        self.calendar.daily_ranges_are_shifts = True
        for day in (1, 5):
            self._stay(self._at(day, 2, 10), self._at(day, 6))

        week = self._week()

        self.assertEqual(sorted(week), [0, 1, 2, 3, 4])
        for day in (0, 4):
            self.assertAlmostEqual(week[day].late_time, 4 + 10 / 60, 2)
            self.assertAlmostEqual(week[day].actual_work_time, 3 + 50 / 60, 2)
            self.assertEqual(week[day].extra_time, 0)

    def test_a_row_an_earlier_version_left_goes_with_the_correction(self):
        """Saturday held the end of Friday's night as extra work."""
        self.calendar.daily_ranges_are_shifts = True
        stay = self._stay(self._at(5, 2, 10), self._at(5, 6))
        self.env["hr.attendance.extra"].create(
            {
                "employee_id": self.guard.id,
                "for_date": MONDAY + timedelta(days=5),
                "extra_time": 3.83,
            }
        )

        stay.check_out = self._at(5, 5, 50)

        rows = self.env["hr.attendance.extra"].search(
            [("employee_id", "=", self.guard.id)]
        )
        self.assertEqual(rows.mapped("for_date"), [MONDAY + timedelta(days=4)])

    def test_between_the_night_and_a_later_shift_the_nearer_one_counts(self):
        """The night until six, the day from eight: at 02:30 the night, at 03:30 the day."""
        self._three_shifts((0, 6), (8, 16), (22, 24))
        for minute, day in (((2, 30), 0), ((3, 30), 1)):
            self.assertEqual(
                self.guard._working_day_of(self._at(1, *minute)),
                MONDAY + timedelta(days=day),
            )

    def test_called_in_on_the_day_the_last_night_ends(self):
        self.calendar.daily_ranges_are_shifts = True
        self._stay(self._at(4, 22), self._at(5, 6))
        self._stay(self._at(5, 14), self._at(5, 18))

        saturday = self._week()[5]

        self.assertAlmostEqual(saturday.extra_time, 4.0, 2)
        self.assertEqual(saturday.late_time, 0)
        self.assertEqual(saturday.theoretical_work_time, 0)

    def test_a_night_with_a_break_outside_is_one_night(self):
        """And the entry after midnight takes nothing from the next one."""
        self._three_shifts((0, 6), (6, 14), (14, 22), (22, 24))
        self._stay(self._at(0, 22), self._at(1, 2))
        self._stay(self._at(1, 2, 30), self._at(1, 6))
        self._stay(self._at(1, 22), self._at(2, 6))

        week = self._week()

        self.assertAlmostEqual(week[0].actual_work_time, 7.5, 2)
        self.assertEqual(week[0].overtime, 0)
        self.assertEqual(week[0].attendance_count, 2)
        self.assertAlmostEqual(week[1].actual_work_time, 8.0, 2)
        self.assertEqual(week[1].early_come_time, 0)

    def test_whoever_comes_early_for_the_morning_is_not_on_the_night(self):
        """Also while still at work, and with the badge read twice."""
        self._three_shifts((0, 6), (6, 14), (14, 22), (22, 24))
        self._stay(self._at(0, 14), self._at(0, 22, 30))
        tuesday = MONDAY + timedelta(days=1)

        stay = self._stay(self._at(1, 5, 50), False)

        self.assertEqual(self.guard._working_day_of(stay.check_in), tuesday)
        stay.check_out = self._at(1, 5, 58)
        self._stay(self._at(1, 6, 5), self._at(1, 14))
        monday, tuesday = (self._week()[day] for day in (0, 1))
        self.assertEqual(monday.attendance_count, 1)
        self.assertAlmostEqual(monday.actual_work_time, 8.0, 2)
        self.assertEqual(tuesday.attendance_count, 2)
        self.assertAlmostEqual(tuesday.early_come_time, 10 / 60, 2)
        self.assertAlmostEqual(tuesday.actual_work_time, 7 + 55 / 60, 2)

    def test_badging_twice_before_the_morning_shift(self):
        self._three_shifts((0, 6), (6, 14), (14, 22), (22, 24))
        self._stay(self._at(1, 5, 30), self._at(1, 5, 45))
        self._stay(self._at(1, 5, 50), self._at(1, 14))

        week = self._week()

        self.assertEqual(week[1].attendance_count, 2)
        self.assertAlmostEqual(week[1].actual_work_time, 8.0, 2)
        self.assertNotIn(0, [day for day, row in week.items() if row.actual_work_time])

    def test_whoever_was_there_all_night_is_still_on_it(self):
        self._three_shifts((0, 6), (6, 14), (14, 22), (22, 24))
        night = self._stay(self._at(0, 22), self._at(1, 5))
        self._stay(self._at(1, 5, 10), self._at(1, 7))

        week = self._week()

        self.assertEqual(week[0].attendance_count, 2)
        self.assertAlmostEqual(week[0].overtime, 1.0, 2)
        self.assertNotIn(1, [day for day, row in week.items() if row.actual_work_time])

        # They had gone home before midnight: this is an early morning.
        night.check_out = self._at(0, 23)

        rows = self.env["hr.attendance.extra"].search(
            [("employee_id", "=", self.guard.id), ("actual_work_time", ">", 0)],
            order="for_date",
        )
        self.assertEqual(rows.mapped("for_date"), [MONDAY, MONDAY + timedelta(days=1)])

    def test_a_holiday_on_the_day_the_night_begins_takes_all_of_it(self):
        self.calendar.daily_ranges_are_shifts = True
        self.env["resource.calendar.leaves"].create(
            {
                "name": "Holiday",
                "date_from": self._at(4, 0),
                "date_to": self._at(4, 23, 59),
            }
        )

        self.assertEqual(sorted(self._week()), [0, 1, 2, 3])

    # Minutes the department forgives are day or night by the clock.

    def _forgiving(self, *rows):
        """A department that forgives a quarter of an hour, and a schedule."""
        self.guard.department_id = self.env["hr.department"].create(
            {
                "name": "Guards",
                "ignore_late_time": 0.25,
                "ignore_early_leave_time": 0.25,
            }
        )
        self.guard.resource_calendar_id = self._calendar("Forgiving", rows)

    def _assert_forgiven(self, work, day, night):
        row = self._mondays_row()
        self.assertEqual((row.late_time, row.early_leave_time), (0, 0), "forgiven")
        self.assertAlmostEqual(row.actual_work_time, work, 2)
        self.assertAlmostEqual(row.actual_work_time_day, day, 2)
        self.assertAlmostEqual(row.actual_work_time_night, night, 2)

    def test_five_forgiven_minutes_of_a_night_are_night_minutes(self):
        for came, left in (((22, 5), (6, 0)), ((22, 0), (5, 55))):
            with self.subTest(came=came, left=left):
                self._forgiving((0, "afternoon", 22, 24), (1, "morning", 0, 6))
                self.env["hr.attendance"].search(
                    [("employee_id", "=", self.guard.id)]
                ).unlink()
                self._stay(self._at(0, *came), self._at(1, *left))
                self._assert_forgiven(8, 0, 8)

    def test_only_the_day_part_of_the_forgiven_minutes_is_day(self):
        """A shift from 21:54: twelve minutes late are six of the day and six of the night."""
        self._forgiving((0, "afternoon", 21.9, 24), (1, "morning", 0, 6))
        self._stay(self._at(0, 22, 6), self._at(1, 6))
        self._assert_forgiven(8.1, 0.1, 8)

    def test_forgiven_minutes_of_a_day_shift_stay_day_minutes(self):
        """NEGATIVE: late in the morning and out early at noon, all in the day."""
        self._forgiving((0, "morning", 8, 12))
        self._stay(self._at(0, 8, 6), self._at(0, 11, 54))
        self._assert_forgiven(4, 4, 0)
