# Copyright 2026 Polimex Holding Ltd.
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
"""A stay is counted once, on the local day it began; a night shift is one day.

Counted on both days it touched, an evening until two in the morning was paid
twice. And read by the page of the calendar, ten at night to six was two hours
of work and six of overtime.
"""

from datetime import date, datetime, timedelta

from freezegun import freeze_time
from pytz import UTC, timezone

from odoo.tests.common import TransactionCase, new_test_user, tagged

WINTER = date(2026, 11, 9)
SUMMER = date(2026, 7, 6)
SHIFTS = ((0, 6), (6, 14), (14, 22), (22, 24))


@tagged("post_install", "-at_install", "attendance_night")
class TestAStayIsOfTheDayItBegan(TransactionCase):
    def setUp(self):
        super().setUp()
        self.monday = WINTER
        self.person = self.env["hr.employee"].create(
            {"name": "Night Guard", "tz": "Europe/Sofia"}
        )

    def _schedule(self, *rows, **values):
        """The person's calendar: (day, from, to), Monday is 0."""
        self.person.resource_calendar_id = self.env["resource.calendar"].create(
            {
                "name": "Schedule",
                "tz": "Europe/Sofia",
                "attendance_ids": [(5, 0, 0)]
                + [
                    (
                        0,
                        0,
                        {
                            "name": "%s %s" % (day, start),
                            "dayofweek": str(day),
                            "hour_from": start,
                            "hour_to": stop,
                            "day_period": "morning",
                        },
                    )
                    for day, start, stop in rows
                ],
                **values,
            }
        )

    def _weeknights(self, midnight=24, **values):
        self._schedule(
            *[(day, 22, midnight) for day in range(5)],
            *[(day, 0, 6) for day in range(1, 6)],
            **values,
        )

    def _shifts(self, *shifts):
        self._schedule(
            *[(day, *shift) for day in range(5) for shift in shifts],
            daily_ranges_are_shifts=True,
        )

    def _three_shifts(self, evening_until=24):
        self._shifts((0, 8), (8, 16), (16, evening_until))

    def _from_midnight(self):
        self._schedule(*[(day, 0, 8) for day in range(5)])

    def _at(self, day, hour, minute=0):
        """That hour on the wall in Sofia, days counted from Monday."""
        wall = datetime.combine(self.monday, datetime.min.time()) + timedelta(
            days=day, hours=hour, minutes=minute
        )
        return (
            timezone("Europe/Sofia").localize(wall).astimezone(UTC).replace(tzinfo=None)
        )

    def _stay(self, check_in, check_out):
        return self.env["hr.attendance"].create(
            {
                "employee_id": self.person.id,
                "check_in": check_in,
                "check_out": check_out,
            }
        )

    def _rows(self):
        """As the badging itself filed them: {day counted from Monday: row}."""
        rows = self.env["hr.attendance.extra"].search(
            [("employee_id", "=", self.person.id)]
        )
        return {(row.for_date - self.monday).days: row for row in rows}

    def _assert_row(self, row, **hours):
        """These figures, and nothing in the rest of them."""
        for name in (
            "theoretical_work_time",
            "actual_work_time",
            "actual_work_time_night",
            "early_come_time",
            "late_time",
            "early_leave_time",
            "overtime",
            "overtime_night",
            "extra_time",
            "extra_night",
        ):
            self.assertAlmostEqual(row[name], hours.get(name, 0), 2, name)
        if "worked_hours" in row._fields and "worked_hours" in hours:
            self.assertAlmostEqual(row.worked_hours, hours["worked_hours"], 2)

    def _listed(self, row):
        return self.env["hr.attendance"].search(row.open_attendance_logs()["domain"])

    # A stay past midnight

    def test_an_evening_past_midnight_is_counted_once(self):
        """Monday 18:00 to Tuesday 02:00, Tuesday free: one row with all the hours."""
        self._schedule((0, 9, 18))
        stay = self._stay(self._at(0, 18), self._at(1, 2))

        rows = self._rows()

        self.assertEqual(list(rows), [0])
        self._assert_row(
            rows[0],
            theoretical_work_time=9,
            late_time=9,
            overtime=8,
            overtime_night=4,
            worked_hours=8,
        )
        self.assertEqual(rows[0].attendance_count, "1")
        self.assertEqual(self._listed(rows[0]), stay)

    def test_an_evening_on_a_free_day_is_counted_once(self):
        self._schedule((3, 9, 18))
        self._stay(self._at(0, 18), self._at(1, 2))

        rows = self._rows()

        self.assertEqual(list(rows), [0])
        self._assert_row(rows[0], extra_time=8, extra_night=4, worked_hours=8)

    def test_the_next_day_holds_only_its_own_stay(self):
        """Tuesday is worked nine to six after an evening until two."""
        self._schedule((0, 9, 18), (1, 9, 18))
        self._stay(self._at(0, 18), self._at(1, 2))
        own = self._stay(self._at(1, 9), self._at(1, 18))

        tuesday = self._rows()[1]

        self._assert_row(
            tuesday, theoretical_work_time=9, actual_work_time=9, worked_hours=9
        )
        self.assertEqual(tuesday.attendance_count, "1")
        self.assertEqual(self._listed(tuesday), own)

    def test_an_open_stay_adds_nothing_to_the_later_days(self):
        """A badge out forgotten on Monday gives no hours to Tuesday or Wednesday."""
        self._schedule(*[(day, 9, 18) for day in range(5)])
        with freeze_time(self._at(2, 12)):
            self._stay(self._at(0, 9), False)
            self.person.update_extra_attendance_data(
                self.monday, self.monday + timedelta(days=2), overwrite_existing=True
            )

            self.assertEqual(list(self._rows()), [0])

    # The day is the one on the wall

    def test_half_past_midnight_is_of_the_new_day(self):
        """In winter and in summer, where UTC still says yesterday."""
        self._schedule((0, 9, 18), (1, 9, 18))
        for monday in (WINTER, SUMMER):
            with self.subTest(monday=monday):
                self.monday = monday
                stay = self._stay(self._at(1, 0, 30), self._at(1, 1, 30))

                row = self.env["hr.attendance.extra"].search(
                    [
                        ("employee_id", "=", self.person.id),
                        ("for_date", ">=", monday),
                        ("for_date", "<", monday + timedelta(days=7)),
                    ]
                )

                self.assertEqual(row.for_date, monday + timedelta(days=1))
                self.assertAlmostEqual(row.early_come_time, 8.5, 2)
                self.assertEqual(row.attendance_count, "1")
                self.assertEqual(self._listed(row), stay)

    def test_the_day_begins_at_midnight_and_ends_before_the_next(self):
        self._schedule((3, 9, 18))
        first = self._stay(self._at(1, 0), self._at(1, 1))
        last = self._stay(self._at(1, 23, 59), self._at(2, 1))

        rows = self._rows()

        self.assertEqual(list(rows), [1])
        self.assertEqual(rows[1].attendance_count, "2")
        self.assertEqual(self._listed(rows[1]), first | last)

    def test_counts_of_several_people_and_days_together(self):
        """Each by their own schedule: half past midnight is Monday for the guard only."""
        guard = self.person
        self._weeknights()
        self.person = guard.copy({"name": "Office Clerk"})
        self._schedule((0, 9, 18), (1, 9, 18))
        for person in (guard, self.person):
            self.person = person
            self._stay(self._at(1, 0, 30), self._at(1, 2))
            self._stay(self._at(1, 22), self._at(2, 6))

        rows = self.env["hr.attendance.extra"].search(
            [("employee_id", "in", (guard | self.person).ids)]
        )

        self.assertEqual(
            {(row.employee_id, row.for_date): row.attendance_count for row in rows},
            {
                (guard, WINTER): "1",
                (guard, WINTER + timedelta(days=1)): "1",
                (self.person, WINTER + timedelta(days=1)): "2",
            },
        )

    def test_a_person_without_a_schedule(self):
        """Their own zone: half past midnight on Tuesday, where UTC says Monday."""
        self.person.resource_calendar_id = False
        self._stay(self._at(1, 0, 30), self._at(1, 7))

        rows = self._rows()

        self.assertEqual(list(rows), [1])
        self._assert_row(rows[1], extra_time=6.5, extra_night=5.5)

    def test_the_day_is_the_one_of_the_schedule(self):
        """A person in another zone than the place they work at."""
        self._schedule((1, 0, 8))
        self.person.tz = "America/New_York"
        self._stay(self._at(1, 0, 30), self._at(1, 8))

        self.assertEqual(list(self._rows()), [1])

    def test_a_two_week_schedule_is_read_by_its_week(self):
        """Nights in one week do not take the mornings of the other."""
        self._schedule((0, 9, 18))
        calendar = self.person.resource_calendar_id
        calendar.switch_calendar_type()
        calendar.attendance_ids.filtered(lambda row: not row.display_type).unlink()
        week = calendar.attendance_ids.get_week_type(self.monday)
        calendar.attendance_ids = [
            (
                0,
                0,
                {
                    "name": "Row",
                    "dayofweek": str(day),
                    "hour_from": start,
                    "hour_to": stop,
                    "day_period": "morning",
                    "week_type": str(of_week),
                    "sequence": 50,
                },
            )
            for of_week, day, start, stop in (
                (week, 0, 6, 14),
                (week, 1, 6, 14),
                (1 - week, 0, 22, 24),
                (1 - week, 1, 0, 6),
            )
        ]
        self.assertEqual(
            len(calendar.attendance_ids.filtered("display_type")), 2, "the headings"
        )
        for shifts in (False, True):
            with self.subTest(shifts=shifts):
                calendar.daily_ranges_are_shifts = shifts
                stays = self._stay(self._at(0, 6), self._at(0, 14))
                stays |= self._stay(self._at(1, 5, 50), self._at(1, 14))
                stays |= self._stay(self._at(7, 22), self._at(8, 6))

                rows = self._rows()

                self.assertEqual(sorted(rows), [0, 1, 7])
                for row in rows.values():
                    self.assertAlmostEqual(row.theoretical_work_time, 8, 2)
                    self.assertAlmostEqual(row.actual_work_time, 8, 2)
                    self.assertEqual(row.late_time, 0)
                    self.assertEqual(row.shift_number, 1 if shifts else 0)
                stays.unlink()

    def test_a_morning_shift_that_begins_before_the_night_ends(self):
        """A quarter of an hour to hand over: 05:35 is early for 05:45.

        Odoo takes rows that cross only when they carry dates."""
        self._schedule(
            *[(day, *row) for day in range(5) for row in ((0, 6), (22, 24))],
            daily_ranges_are_shifts=True,
        )
        self.person.resource_calendar_id.attendance_ids = [
            (
                0,
                0,
                {
                    "name": "Morning %s" % day,
                    "dayofweek": str(day),
                    "hour_from": 5.75,
                    "hour_to": 13.75,
                    "day_period": "morning",
                    "date_from": self.monday,
                },
            )
            for day in range(5)
        ]
        self._stay(self._at(1, 5, 35), self._at(1, 13, 45))

        rows = self._rows()

        self.assertEqual(list(rows), [1])
        self.assertAlmostEqual(rows[1].theoretical_work_time, 8, 2)
        self.assertAlmostEqual(rows[1].actual_work_time, 8, 2)

    def test_the_day_far_from_greenwich_is_a_day(self):
        """Nine to five is no night work, west or east, with a schedule or without."""
        for zone in ("America/New_York", "Asia/Tokyo"):
            for schedule in (True, False):
                with self.subTest(zone=zone, schedule=schedule):
                    self._schedule((1, 9, 17), tz=zone)
                    self.person.tz = zone
                    if not schedule:
                        self.person.resource_calendar_id = False
                    begins, ends, night = (
                        timezone(zone)
                        .localize(datetime(2026, 11, 10) + timedelta(hours=hour))
                        .astimezone(UTC)
                        .replace(tzinfo=None)
                        for hour in (9, 17, 23)
                    )
                    stays = self._stay(begins, ends)
                    row = self._rows()[1]
                    self.assertEqual(row.extra_night + row.actual_work_time_night, 0)

                    stays |= self._stay(night, night + timedelta(hours=2))
                    row = self._rows()[1]
                    self.assertAlmostEqual(row.extra_night + row.overtime_night, 2, 2)
                    stays.unlink()

    def test_a_row_forgets_the_shift_its_schedule_lost(self):
        """And a day that never had one has no number to count."""
        self._three_shifts()
        self._stay(self._at(0, 8), self._at(0, 16))
        self.assertEqual(self._rows()[0].shift_number, 2)

        self._schedule((3, 9, 18))
        self.person.update_extra_attendance_data(
            self.monday, self.monday, overwrite_existing=True
        )
        self.assertEqual(self._rows()[0].shift_number, 0)

        self._stay(self._at(2, 8), self._at(2, 16))
        self.env["hr.attendance.extra"].flush_model()
        self.env.cr.execute(
            "SELECT shift_number FROM hr_attendance_extra WHERE id = %s",
            [self._rows()[2].id],
        )
        self.assertIsNone(self.env.cr.fetchone()[0])

    def test_a_shift_until_a_minute_to_midnight_is_planned_to_the_minute(self):
        self._schedule((0, 16, 23 + 59 / 60))
        self._stay(self._at(0, 16), self._at(0, 23, 59))

        row = self._rows()[0]

        self.assertAlmostEqual(row.theoretical_work_time, 7 + 59 / 60, 2)
        self.assertEqual(row.overtime, 0)

    def test_a_night_entered_twice_is_no_longer_than_itself(self):
        self._schedule((0, 8, 24), (1, 0, 8))
        calendar = self.person.resource_calendar_id
        evening = calendar.attendance_ids.filtered(lambda row: row.dayofweek == "0")
        evening.date_to = self.monday + timedelta(days=30)
        evening.copy({"date_from": self.monday + timedelta(days=31), "date_to": False})
        self._stay(self._at(0, 8), self._at(1, 8))

        self.assertAlmostEqual(self._rows()[0].theoretical_work_time, 24, 2)

    def test_late_for_a_night_whose_morning_is_entered_twice(self):
        """The same night until one date and from another: no shift of Tuesday."""
        self._schedule((0, 22, 24), (1, 0, 6), daily_ranges_are_shifts=True)
        calendar = self.person.resource_calendar_id
        morning = calendar.attendance_ids.filtered(lambda row: row.dayofweek == "1")
        morning.date_to = self.monday + timedelta(days=30)
        morning.copy({"date_from": self.monday + timedelta(days=31), "date_to": False})
        self._stay(self._at(1, 0, 30), self._at(1, 6))

        rows = self._rows()

        self.assertEqual(list(rows), [0])
        self.assertAlmostEqual(rows[0].late_time, 2.5, 2)

    def test_the_night_the_clocks_change_in_far_from_greenwich(self):
        """Sydney, the night to 4 October: seven in the morning is day."""
        self._schedule((5, 22, 24), (6, 0, 6), tz="Australia/Sydney")
        self.person.tz = "Australia/Sydney"
        begins, ends = (
            timezone("Australia/Sydney")
            .localize(moment)
            .astimezone(UTC)
            .replace(tzinfo=None)
            for moment in (datetime(2026, 10, 3, 22), datetime(2026, 10, 4, 7))
        )
        self._stay(begins, ends)

        row = self.env["hr.attendance.extra"].search(
            [("employee_id", "=", self.person.id)]
        )

        self.assertAlmostEqual(row.overtime, 1, 2)
        self.assertEqual(row.overtime_night, 0)

    def test_two_rows_of_one_day_do_not_stop_the_attendance(self):
        """Nothing in the database forbids them."""
        self._schedule((3, 9, 18))
        Extra = self.env["hr.attendance.extra"]
        values = {"employee_id": self.person.id, "for_date": self.monday}
        rows = Extra.create([{**values, "shift_number": 2}, values])

        self._stay(self._at(0, 8), self._at(0, 16))

        self.assertEqual(set(rows.mapped("shift_number")), {0})

    def test_very_late_where_nothing_but_the_night_is_planned(self):
        """In at ten past two: late for last evening, also before a free day."""
        self._weeknights(daily_ranges_are_shifts=True)
        self._stay(self._at(1, 2, 10), self._at(1, 6))
        self._stay(self._at(5, 2, 10), self._at(5, 6))

        rows = self._rows()

        self.assertEqual(sorted(rows), [0, 4])
        for row in rows.values():
            self.assertAlmostEqual(row.late_time, 4 + 10 / 60, 2)
            self.assertAlmostEqual(row.actual_work_time, 3 + 50 / 60, 2)
            self.assertEqual(row.extra_time, 0)

    def test_a_night_and_a_day_on_one_schedule_that_has_no_shifts(self):
        """Half past five is still last evening's night, not early for nine."""
        self._schedule((0, 22, 24), (1, 0, 6), (1, 9, 17))
        self._stay(self._at(1, 5, 30), self._at(1, 6))

        self.assertEqual(list(self._rows()), [0])

    def test_a_stay_of_no_length_makes_no_row(self):
        self._weeknights()
        self._stay(self._at(5, 10), self._at(5, 10))

        self.assertFalse(self._rows())

    def test_a_stay_cut_to_nothing_leaves_no_hours(self):
        """Saturday after the last night: eight hours, then found to be none."""
        self._weeknights()
        stay = self._stay(self._at(5, 10), self._at(5, 18))
        self.assertAlmostEqual(self._rows()[5].extra_time, 8, 2)

        stay.check_out = stay.check_in

        self.assertEqual(self._rows()[5].extra_time, 0)

    def test_the_wizard_puts_old_rows_right(self):
        """What README tells for the days before the update."""
        self._weeknights(daily_ranges_are_shifts=True)
        self._stay(self._at(0, 22), self._at(1, 6))
        Extra = self.env["hr.attendance.extra"]
        self._rows()[0].write({"actual_work_time": 2, "overtime": 6})
        Extra.create(
            {
                "employee_id": self.person.id,
                "for_date": self.monday + timedelta(days=1),
                "actual_work_time": 6,
            }
        )
        wizard = self.env["hr.attendance.extra.wizard"].create(
            {
                "employee_ids": [(6, 0, self.person.ids)],
                "start_date": self.monday,
                "end_date": self.monday + timedelta(days=1),
                "overwrite_existing": False,
            }
        )

        wizard.execute()
        self.assertEqual(sorted(self._rows()), [0, 1])

        wizard.overwrite_existing = True
        wizard.execute()
        rows = self._rows()
        self.assertEqual(list(rows), [0])
        self.assertAlmostEqual(rows[0].actual_work_time, 8, 2)
        self.assertEqual(rows[0].overtime, 0)

    # What is calculated again when an attendance changes

    def test_moving_a_stay_takes_it_off_the_day_it_was_on(self):
        self._schedule((0, 9, 18), (1, 9, 18), (3, 9, 18))
        stay = self._stay(self._at(1, 0, 30), self._at(1, 1, 30))

        stay.write({"check_in": self._at(3, 9), "check_out": self._at(3, 18)})
        self.assertEqual(list(self._rows()), [3])

        stay.unlink()
        self.assertFalse(self._rows())

    def test_a_row_of_a_day_without_a_stay_goes_when_the_day_is_calculated(self):
        """The second half an older version counted; other days stay as they are."""
        self._schedule((0, 9, 18))
        stay = self._stay(self._at(0, 18), self._at(1, 2))
        for day in (1, 2):
            self.env["hr.attendance.extra"].create(
                {
                    "employee_id": self.person.id,
                    "for_date": self.monday + timedelta(days=day),
                    "extra_time": 8,
                }
            )

        stay.check_out = self._at(1, 1)

        rows = self._rows()
        self.assertEqual(sorted(rows), [0, 2])
        self.assertAlmostEqual(rows[0].overtime, 7, 2)
        self.assertEqual(rows[2].extra_time, 8)

    def test_a_day_nobody_calculates_keeps_its_row(self):
        """NEGATIVE: an ordinary Monday changes nothing on Tuesday."""
        self._schedule((0, 9, 18))
        self.env["hr.attendance.extra"].create(
            {
                "employee_id": self.person.id,
                "for_date": self.monday + timedelta(days=1),
                "extra_time": 8,
            }
        )

        self._stay(self._at(0, 9), self._at(0, 18))

        self.assertEqual(sorted(self._rows()), [0, 1])

    def test_a_day_no_shift_of_the_evening_decides_keeps_its_row(self):
        """NEGATIVE: neither the first shift nor an evening before a free day."""
        self._shifts((0, 8), (8, 16), (16, 24))
        for day, come, leave in ((0, 8, 16), (4, 16, 23)):
            with self.subTest(day=day):
                self.env["hr.attendance.extra"].create(
                    {
                        "employee_id": self.person.id,
                        "for_date": self.monday + timedelta(days=day + 1),
                        "extra_time": 8,
                    }
                )

                self._stay(self._at(day, come), self._at(day, leave))

                self.assertIn(day + 1, self._rows())

    # A night shift is one day

    def test_a_week_of_nights_is_five_rows_of_eight_hours(self):
        """And Saturday morning is the end of Friday's night, not a day of its own."""
        for midnight in (24, 23 + 59 / 60):
            for monday in (WINTER, SUMMER):
                with self.subTest(midnight=midnight, monday=monday):
                    self.monday = monday
                    self._weeknights(midnight)
                    stays = [
                        self._stay(self._at(day, 22), self._at(day + 1, 6))
                        for day in range(5)
                    ]

                    rows = self._rows()

                    self.assertEqual(sorted(rows), [0, 1, 2, 3, 4])
                    for day, row in rows.items():
                        self._assert_row(
                            row,
                            theoretical_work_time=8,
                            actual_work_time=8,
                            actual_work_time_night=8,
                            worked_hours=8,
                        )
                        self.assertEqual(row.attendance_count, "1")
                        self.assertEqual(self._listed(row), stays[day])
                    for stay in stays:
                        stay.unlink()

    def test_late_past_midnight_is_late_for_last_evening(self):
        self._weeknights()
        stay = self._stay(self._at(1, 0, 30), self._at(1, 6))

        rows = self._rows()

        self.assertEqual(list(rows), [0])
        self._assert_row(
            rows[0],
            theoretical_work_time=8,
            actual_work_time=5.5,
            actual_work_time_night=5.5,
            late_time=2.5,
        )
        self.assertEqual(rows[0].attendance_count, "1")
        self.assertEqual(self._listed(rows[0]), stay)

    def test_half_an_hour_before_the_end_is_still_last_evenings_night(self):
        """Nothing else is planned that morning, so there is nothing to be early for."""
        self._weeknights()
        self._stay(self._at(1, 5, 30), self._at(1, 6))

        rows = self._rows()

        self.assertEqual(list(rows), [0])
        self._assert_row(
            rows[0],
            theoretical_work_time=8,
            actual_work_time=0.5,
            actual_work_time_night=0.5,
            late_time=7.5,
        )

    def test_out_at_five_is_an_hour_early(self):
        self._weeknights()
        self._stay(self._at(0, 22), self._at(1, 5))

        rows = self._rows()

        self.assertEqual(list(rows), [0])
        self._assert_row(
            rows[0],
            theoretical_work_time=8,
            actual_work_time=7,
            actual_work_time_night=7,
            early_leave_time=1,
        )

    def test_staying_after_the_night_is_overtime_of_the_night(self):
        self._weeknights()
        self._stay(self._at(0, 21, 45), self._at(1, 7))

        self._assert_row(
            self._rows()[0],
            theoretical_work_time=8,
            actual_work_time=8,
            actual_work_time_night=8,
            early_come_time=0.25,
            overtime=1,
        )

    def test_a_stay_from_the_end_of_the_night_is_of_the_new_day(self):
        """Six o'clock sharp is no more of the night; Saturday has no work of its own."""
        self._weeknights()
        self._stay(self._at(5, 6), self._at(5, 10))

        rows = self._rows()

        self.assertEqual(list(rows), [5])
        self._assert_row(rows[5], extra_time=4)

    def test_the_night_the_clocks_change_in(self):
        """Nine hours pass from ten to six at the end of October, all of them night."""
        self.monday = date(2026, 10, 19)
        self._schedule((5, 22, 24), (6, 0, 6))
        self._stay(self._at(5, 22), self._at(6, 6))

        self._assert_row(
            self._rows()[5],
            theoretical_work_time=9,
            actual_work_time=9,
            actual_work_time_night=9,
        )

    def test_a_day_planned_too_long_is_still_cut(self):
        """NEGATIVE: over twenty hours in one day are a mistake in the calendar."""
        self._schedule((0, 0, 21), hours_per_day=8)
        self._stay(self._at(0, 8), self._at(0, 16))

        self.assertAlmostEqual(self._rows()[0].theoretical_work_time, 8, 2)

    def test_a_day_and_a_night_on_duty_is_all_planned(self):
        self._schedule((0, 8, 12), (0, 12, 24), (1, 0, 8), hours_per_day=12)
        self._stay(self._at(0, 8), self._at(1, 8))

        rows = self._rows()

        self.assertEqual(list(rows), [0])
        self._assert_row(
            rows[0],
            theoretical_work_time=24,
            actual_work_time=24,
            actual_work_time_night=8,
        )

    def test_the_break_of_the_night_ends_nothing_before_it(self):
        """The morning goes on row after row; what follows a gap is another work."""
        self._schedule((0, 20, 22), (0, 22, 24), (1, 0, 2), (1, 2, 6), (1, 9, 12))
        self._stay(self._at(0, 20), self._at(1, 6))
        self._stay(self._at(1, 9), self._at(1, 12))

        rows = self._rows()

        self.assertEqual(sorted(rows), [0, 1])
        self._assert_row(
            rows[0],
            theoretical_work_time=10,
            actual_work_time=10,
            actual_work_time_night=8,
        )
        self._assert_row(rows[1], theoretical_work_time=3, actual_work_time=3)

    def test_an_afternoon_before_the_night_is_work_of_the_same_day(self):
        self._schedule((0, 14, 18), (0, 22, 24), (1, 0, 6))
        self._stay(self._at(0, 14), self._at(0, 18))
        self._stay(self._at(0, 22), self._at(1, 6))

        rows = self._rows()

        self.assertEqual(list(rows), [0])
        self._assert_row(
            rows[0],
            theoretical_work_time=12,
            actual_work_time=12,
            actual_work_time_night=8,
        )

    def test_an_evening_schedule_keeps_its_overtime(self):
        """NEGATIVE: nothing is scheduled after midnight, so nothing is joined."""
        self._schedule(*[(day, 16, 24) for day in range(5)])
        self._stay(self._at(0, 16), self._at(1, 1))

        self._assert_row(
            self._rows()[0],
            theoretical_work_time=8,
            actual_work_time=8,
            actual_work_time_night=2,
            overtime=1,
            overtime_night=1,
        )

    def test_a_morning_from_midnight_without_an_evening_before_it(self):
        """NEGATIVE: Monday from midnight follows a free Sunday; it is Monday's."""
        self._schedule((0, 0, 6))
        self._stay(self._at(0, 0), self._at(0, 6))

        rows = self._rows()

        self.assertEqual(list(rows), [0])
        self._assert_row(
            rows[0],
            theoretical_work_time=6,
            actual_work_time=6,
            actual_work_time_night=6,
        )

    def test_work_that_does_not_stop_is_counted_day_by_day(self):
        """NEGATIVE: from midnight to midnight there is no night to speak of."""
        self._schedule(*[(day, 0, 24) for day in range(3)], (3, 0, 6))
        self._stay(self._at(1, 0, 30), self._at(1, 8))
        self._stay(self._at(3, 0, 30), self._at(3, 6))

        rows = self._rows()

        self.assertEqual(sorted(rows), [1, 3])
        self.assertAlmostEqual(rows[1].actual_work_time, 7.5, 2)
        self.assertAlmostEqual(rows[3].theoretical_work_time, 6, 2)

    def test_work_until_the_next_midnight_is_no_night(self):
        """NEGATIVE: Monday evening goes on through the whole of Tuesday."""
        self._schedule((0, 20, 24), (1, 0, 24))
        self._stay(self._at(1, 0, 30), self._at(1, 8))

        self.assertEqual(list(self._rows()), [1])

    # A calendar whose rows are shifts

    def test_the_third_shift_is_eight_hours(self):
        self._shifts(*SHIFTS)
        self._stay(self._at(0, 21, 50), self._at(1, 6))

        rows = self._rows()

        self.assertEqual(list(rows), [0])
        self._assert_row(
            rows[0],
            theoretical_work_time=8,
            actual_work_time=8,
            actual_work_time_night=8,
            early_come_time=10 / 60,
        )
        self.assertEqual(rows[0].shift_number, 4)

    def test_the_third_shift_late_past_midnight(self):
        self._shifts(*SHIFTS)
        self._stay(self._at(1, 0, 30), self._at(1, 6))

        rows = self._rows()

        self.assertEqual(list(rows), [0])
        self._assert_row(
            rows[0],
            theoretical_work_time=8,
            actual_work_time=5.5,
            actual_work_time_night=5.5,
            late_time=2.5,
        )
        self.assertEqual(rows[0].shift_number, 4)

    def test_the_first_and_the_second_shift_are_what_they_were(self):
        """NEGATIVE: also in the number of the shift, the day after a night."""
        self._shifts(*SHIFTS)
        self._stay(self._at(1, 5, 50), self._at(1, 14))
        self._stay(self._at(2, 14), self._at(2, 23))

        rows = self._rows()

        self.assertEqual(sorted(rows), [1, 2])
        self._assert_row(
            rows[1],
            theoretical_work_time=8,
            actual_work_time=8,
            early_come_time=10 / 60,
        )
        self.assertEqual(rows[1].shift_number, 2)
        self._assert_row(
            rows[2],
            theoretical_work_time=8,
            actual_work_time=8,
            overtime=1,
            overtime_night=1,
        )
        self.assertEqual(rows[2].shift_number, 3)

    def test_two_shifts_that_meet_at_midnight_stay_two(self):
        """NEGATIVE: four to midnight is a whole shift, not half of a longer one."""
        self._shifts((0, 8), (8, 16), (16, 24))
        self._stay(self._at(0, 16), self._at(1, 1))
        self._stay(self._at(2, 0, 10), self._at(2, 8))

        rows = self._rows()

        self.assertEqual(sorted(rows), [0, 2])
        self._assert_row(
            rows[0],
            theoretical_work_time=8,
            actual_work_time=8,
            actual_work_time_night=2,
            overtime=1,
            overtime_night=1,
        )
        self.assertAlmostEqual(rows[2].late_time, 10 / 60, 2)
        self.assertEqual(rows[2].shift_number, 1)

    def test_two_halves_of_twelve_hours_are_one_night(self):
        self._shifts((0, 6), (6, 18), (18, 24))
        self._stay(self._at(0, 18), self._at(1, 6))

        self._assert_row(
            self._rows()[0],
            theoretical_work_time=12,
            actual_work_time=12,
            actual_work_time_night=8,
        )

    def test_a_night_with_a_break_outside_is_one_night(self):
        """Whoever was there most of the night is still on it when they come back."""
        self._shifts(*SHIFTS)
        self._stay(self._at(0, 22), self._at(1, 5))
        self._stay(self._at(1, 5, 10), self._at(1, 7))

        rows = self._rows()

        self.assertEqual(list(rows), [0])
        self.assertEqual(rows[0].attendance_count, "2")
        self.assertAlmostEqual(rows[0].overtime, 1, 2)

    def test_whoever_went_home_before_midnight_is_early_for_the_morning(self):
        """The same return at ten past five, once the first stay is corrected."""
        self._shifts(*SHIFTS)
        night = self._stay(self._at(0, 22), self._at(1, 5))
        self._stay(self._at(1, 5, 10), self._at(1, 14))

        night.check_out = self._at(0, 23)

        rows = self._rows()
        self.assertEqual(sorted(rows), [0, 1])
        self.assertAlmostEqual(rows[1].actual_work_time, 8, 2)

        night.check_out = self._at(0, 23, 30)
        night.unlink()
        self.assertEqual(list(self._rows()), [1])

    def test_a_stay_entered_later_moves_the_return_to_the_night(self):
        """The night half is entered by hand after the return is already filed."""
        self._shifts(*SHIFTS)
        self._stay(self._at(1, 3), self._at(1, 6))
        self.assertEqual(list(self._rows()), [1])

        self._stay(self._at(0, 22), self._at(0, 23, 59))

        # Two of the first five hours: less than half, still the morning's.
        self.assertEqual(sorted(self._rows()), [0, 1])

        self._stay(self._at(1, 0), self._at(1, 1))

        rows = self._rows()
        self.assertEqual(list(rows), [0])
        self.assertEqual(rows[0].attendance_count, "3")

    def test_an_evening_entered_later_takes_the_return_after_midnight(self):
        """The evening half ends before midnight and still decides about the morning one."""
        self._shifts((0, 6), (6, 18), (18, 24))
        self._stay(self._at(1, 3), self._at(1, 6))
        self.assertEqual(list(self._rows()), [1])

        self._stay(self._at(0, 18), self._at(0, 23, 59))

        rows = self._rows()
        self.assertEqual(list(rows), [0])
        self.assertEqual(rows[0].attendance_count, "2")

    def test_badging_twice_before_the_morning_shift(self):
        self._shifts(*SHIFTS)
        self._stay(self._at(1, 5, 30), self._at(1, 5, 45))
        self._stay(self._at(1, 5, 50), self._at(1, 14))

        rows = self._rows()

        self.assertEqual(list(rows), [1])
        self.assertEqual(rows[1].attendance_count, "2")
        self.assertAlmostEqual(rows[1].actual_work_time, 8, 2)

    def test_the_last_night_of_the_week_leaves_saturday_free(self):
        """A calendar of shifts with only the night in it; called in on Saturday."""
        self._weeknights(daily_ranges_are_shifts=True)
        self._stay(self._at(4, 22), self._at(5, 6))
        self._stay(self._at(5, 14), self._at(5, 18))

        rows = self._rows()

        self.assertEqual(sorted(rows), [4, 5])
        self.assertAlmostEqual(rows[4].actual_work_time, 8, 2)
        self._assert_row(rows[5], extra_time=4)

    # A shift that begins at midnight

    def test_ten_to_midnight_is_early_for_the_shift_from_midnight(self):
        """Eight hours of work on Tuesday, not eight of overtime on Monday."""
        for schedule in (self._three_shifts, self._from_midnight):
            for minutes in (10, 60):
                with self.subTest(schedule=schedule.__name__, minutes=minutes):
                    schedule()
                    stay = self._stay(self._at(1, 0, -minutes), self._at(1, 8))

                    rows = self._rows()

                    self.assertEqual(list(rows), [1])
                    self._assert_row(
                        rows[1],
                        theoretical_work_time=8,
                        actual_work_time=8,
                        actual_work_time_night=6,
                        early_come_time=minutes / 60,
                        worked_hours=8 + minutes / 60,
                    )
                    self.assertEqual(rows[1].attendance_count, "1")
                    self.assertEqual(self._listed(rows[1]), stay)

                    stay.unlink()
                    self.assertFalse(self._rows())

    def test_more_than_an_hour_before_midnight_is_of_its_own_day(self):
        """NEGATIVE: 22:59."""
        for schedule in (self._three_shifts, self._from_midnight):
            with self.subTest(schedule=schedule.__name__):
                schedule()
                stay = self._stay(self._at(0, 22, 59), self._at(1, 8))

                self.assertEqual(list(self._rows()), [0])
                stay.unlink()

    def test_the_evening_shift_badging_again_before_midnight(self):
        """NEGATIVE: out for a cigarette at 23:40, back at 23:50, still on 16-24."""
        self._three_shifts()
        self._stay(self._at(0, 16), self._at(0, 23, 40))
        self._stay(self._at(0, 23, 50), self._at(1, 0, 5))

        rows = self._rows()

        self.assertEqual(list(rows), [0])
        self.assertEqual(rows[0].attendance_count, "2")
        self.assertEqual(rows[0].shift_number, 3)
        self.assertAlmostEqual(rows[0].actual_work_time, 7 + 50 / 60, 2)
        self.assertAlmostEqual(rows[0].overtime, 5 / 60, 2)

    def test_a_badge_read_twice_before_midnight(self):
        """In, out and in again within minutes: they came for the night both times."""
        self._three_shifts()
        self._stay(self._at(0, 23, 50), self._at(0, 23, 52))
        self._stay(self._at(0, 23, 53), self._at(1, 8))

        rows = self._rows()

        self.assertEqual(list(rows), [1])
        self.assertEqual(rows[1].attendance_count, "2")
        self._assert_row(
            rows[1],
            theoretical_work_time=8,
            actual_work_time=8,
            actual_work_time_night=6,
            early_come_time=10 / 60,
            worked_hours=8 + 9 / 60,
        )

    def test_the_day_shift_leaving_late_and_back_for_the_night(self):
        """Five minutes into the evening shift do not put them on it."""
        self._three_shifts()
        self._stay(self._at(0, 8), self._at(0, 16, 5))
        self._stay(self._at(0, 23, 50), self._at(1, 8))

        rows = self._rows()

        self.assertEqual(list(rows), [0, 1])
        self.assertEqual(rows[0].attendance_count, "1")
        self.assertAlmostEqual(rows[0].actual_work_time, 8, 2)
        self.assertAlmostEqual(rows[0].overtime, 5 / 60, 2)
        self.assertEqual(rows[1].attendance_count, "1")
        self._assert_row(
            rows[1],
            theoretical_work_time=8,
            actual_work_time=8,
            actual_work_time_night=6,
            early_come_time=10 / 60,
            worked_hours=8 + 10 / 60,
        )

    def test_late_for_the_evening_shift_and_badging_again(self):
        """NEGATIVE: there since ten in the evening, out for ten minutes."""
        self._three_shifts()
        self._stay(self._at(0, 22), self._at(0, 23, 40))
        self._stay(self._at(0, 23, 50), self._at(1, 0, 30))

        rows = self._rows()

        self.assertEqual(list(rows), [0])
        self.assertEqual(rows[0].attendance_count, "2")

    def test_the_evening_shift_until_a_minute_to_midnight(self):
        """NEGATIVE: 23:59 on the calendar is midnight here too."""
        self._three_shifts(evening_until=23 + 59 / 60)
        self._stay(self._at(0, 16), self._at(0, 23, 40))
        self._stay(self._at(0, 23, 50), self._at(1, 0, 5))

        self.assertEqual(list(self._rows()), [0])

    def test_an_evening_stay_entered_or_removed_later_moves_the_next_one(self):
        """Both days follow: whose shift 23:50 is depends on the evening before it."""
        self._three_shifts()
        self._stay(self._at(0, 23, 50), self._at(1, 8))
        self.assertEqual(list(self._rows()), [1])

        evening = self._stay(self._at(0, 16), self._at(0, 23, 40))
        self.assertEqual(list(self._rows()), [0])

        evening.write({"check_in": self._at(0, 8), "check_out": self._at(0, 15)})
        self.assertEqual(sorted(self._rows()), [0, 1])

        evening.unlink()
        rows = self._rows()
        self.assertEqual(list(rows), [1])
        self.assertAlmostEqual(rows[1].actual_work_time, 8, 2)

    def test_a_long_stay_from_the_day_before_reaches_the_evening_shift(self):
        """Began on Monday, ended on Tuesday evening: Wednesday follows its change."""
        self._three_shifts()
        self._stay(self._at(1, 23, 50), self._at(2, 8))
        long_stay = self._stay(self._at(0, 16), self._at(1, 23))
        self.assertEqual(sorted(self._rows()), [0, 1])

        long_stay.check_out = self._at(0, 23)

        self.assertEqual(sorted(self._rows()), [0, 2])

    def test_an_evening_stay_still_open_is_still_the_evening_shift(self):
        """And when it turns out to have ended at three, 23:50 is of the next day."""
        self._three_shifts()
        attendances = self.env["hr.attendance"].with_context(no_validity_check=True)
        with freeze_time(self._at(1, 9)):
            evening = attendances.create(
                {"employee_id": self.person.id, "check_in": self._at(0, 14)}
            )
            attendances.create(
                {
                    "employee_id": self.person.id,
                    "check_in": self._at(0, 23, 50),
                    "check_out": self._at(1, 8),
                }
            )
            self.assertEqual(list(self._rows()), [0])

            evening.check_out = self._at(0, 15)

            self.assertEqual(sorted(self._rows()), [0, 1])

    def test_monday_from_midnight_and_back_for_tuesday(self):
        """Two shifts in one calendar day, each on a row of its own."""
        for schedule in (self._three_shifts, self._from_midnight):
            with self.subTest(schedule=schedule.__name__):
                schedule()
                stays = self._stay(self._at(0, 0), self._at(0, 8))
                stays |= self._stay(self._at(0, 23, 50), self._at(1, 8))

                rows = self._rows()

                self.assertEqual(sorted(rows), [0, 1])
                for row in rows.values():
                    self.assertAlmostEqual(row.actual_work_time, 8, 2)
                    self.assertEqual(row.overtime, 0)
                    self.assertEqual(row.attendance_count, "1")
                stays.unlink()

    def test_five_nights_from_midnight_are_five_rows(self):
        """Monday's begins on a free Sunday; winter and summer."""
        for schedule in (self._three_shifts, self._from_midnight):
            for monday in (WINTER, SUMMER):
                with self.subTest(schedule=schedule.__name__, monday=monday):
                    self.monday = monday
                    schedule()
                    stays = self.env["hr.attendance"]
                    for day in range(5):
                        stays |= self._stay(self._at(day, 0, -10), self._at(day, 8))

                    rows = self._rows()

                    self.assertEqual(sorted(rows), [0, 1, 2, 3, 4])
                    for day, row in rows.items():
                        self._assert_row(
                            row,
                            theoretical_work_time=8,
                            actual_work_time=8,
                            actual_work_time_night=6,
                            early_come_time=10 / 60,
                        )
                        self.assertEqual(self._listed(row), stays[day])
                    stays.unlink()

    def test_before_a_day_without_a_shift_from_midnight(self):
        """NEGATIVE: Saturday is free and Tuesday begins at nine."""
        self._schedule((0, 0, 8), (1, 9, 18), (4, 0, 8))
        self._stay(self._at(0, 23, 50), self._at(1, 1))
        self._stay(self._at(4, 23, 50), self._at(5, 1))

        self.assertEqual(sorted(self._rows()), [0, 4])

    def test_ten_to_midnight_on_a_night_shift_is_of_that_night(self):
        """NEGATIVE: late for 22-06, not early for anything; on both kinds of calendar."""
        for shifts in (False, True):
            with self.subTest(shifts=shifts):
                self._weeknights(daily_ranges_are_shifts=shifts)
                stay = self._stay(self._at(0, 23, 50), self._at(1, 6))

                rows = self._rows()

                self.assertEqual(list(rows), [0])
                self.assertAlmostEqual(rows[0].late_time, 1 + 50 / 60, 2)
                stay.unlink()

    def test_round_the_clock_keeps_the_day_of_the_badge(self):
        """NEGATIVE: from midnight to midnight every day nobody is early."""
        for shifts in (False, True):
            with self.subTest(shifts=shifts):
                self._schedule(
                    *[(day, 0, 24) for day in range(7)], daily_ranges_are_shifts=shifts
                )
                stay = self._stay(self._at(0, 23, 50), self._at(1, 8))

                rows = self._rows()

                self.assertEqual(list(rows), [0])
                self.assertAlmostEqual(rows[0].actual_work_time, 10 / 60, 2)
                self.assertAlmostEqual(rows[0].overtime, 8, 2)
                stay.unlink()

    def test_the_overtime_an_older_version_left_on_the_evening_goes(self):
        self._from_midnight()
        stay = self._stay(self._at(0, 23, 50), self._at(1, 8))
        self.env["hr.attendance.extra"].create(
            {"employee_id": self.person.id, "for_date": self.monday, "overtime": 8}
        )

        stay.check_out = self._at(1, 8, 5)

        self.assertEqual(list(self._rows()), [1])

    # Who looks at the figures

    def test_the_attendance_administrator_sees_the_same(self):
        """The count and the list open without any other right."""
        self._weeknights()
        stay = self._stay(self._at(1, 0, 30), self._at(1, 6))
        user = new_test_user(
            self.env,
            login="attendance_administrator",
            groups="hr_attendance.group_hr_attendance_manager",
        )

        row = self._rows()[0].with_user(user)

        self.assertEqual(row.attendance_count, "1")
        self.assertEqual(self._listed(row), stay)
