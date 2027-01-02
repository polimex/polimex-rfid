# Copyright 2026 Polimex Holding Ltd.
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
"""Whoever badges at 23:50 for the shift from midnight is early for tomorrow.

Counted on the day the clock showed, an ordinary shift of eight hours was
overtime of the day before, and the day it was worked on was an absence.
"""

from datetime import UTC, date, datetime, timedelta
from itertools import product
from unittest.mock import patch
from zoneinfo import ZoneInfo

from odoo import Command
from odoo.tests.common import TransactionCase, tagged

from odoo.addons.hr_attendance_multi_rfid.tests.common import set_core_extra_hours_aside

MONDAY = date(2026, 11, 9)
SOFIA = ZoneInfo("Europe/Sofia")
WEEKDAYS = range(5)
EVERY_DAY = range(7)
THREE_SHIFTS = ((0, 8), (8, 16), (16, 24))
TEN_MINUTES = 10 / 60


@tagged("post_install", "-at_install", "attendance_night")
class TestEarlyForAShiftFromMidnight(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        set_core_extra_hours_aside(cls.env)
        cls.worker = cls.env["hr.employee"].create(
            {
                "name": "Early Worker",
                "tz": "Europe/Sofia",
                "date_version": date(2026, 1, 1),
            }
        )
        cls._works((0, 8))

    @classmethod
    def _calendar(cls, *rows, days=WEEKDAYS, **values):
        return cls.env["resource.calendar"].create(
            {
                "name": "From midnight",
                "attendance_ids": [
                    Command.clear(),
                    *(
                        Command.create(
                            {
                                "dayofweek": str(day),
                                "hour_from": start,
                                "hour_to": stop,
                            }
                        )
                        for day in days
                        for start, stop in rows
                    ),
                ],
                **values,
            }
        )

    @classmethod
    def _undefined(cls, **values):
        return cls.env["resource.calendar"].create(
            {"name": "No fixed hours", "calendar_type": "undefined", **values}
        )

    @classmethod
    def _works(cls, *rows, **values):
        cls.worker.resource_calendar_id = cls._calendar(*rows, **values)

    def _works_in_shifts(self, *rows, **values):
        self._works(*(rows or THREE_SHIFTS), daily_ranges_are_shifts=True, **values)

    def _at(self, day, hour, minute=0, second=0):
        """That hour on the wall in Sofia, the day counted from Monday."""
        on_the_wall = datetime(2026, 11, 9, hour, minute, second) + timedelta(days=day)
        return on_the_wall.replace(tzinfo=SOFIA).astimezone(UTC).replace(tzinfo=None)

    def _stay(self, check_in, check_out):
        return self.env["hr.attendance"].create(
            {
                "employee_id": self.worker.id,
                "check_in": check_in,
                "check_out": check_out,
            }
        )

    def _rows(self):
        """As the badging itself filed them, by the day counted from Monday."""
        rows = self.env["hr.attendance.extra"].search(
            [("employee_id", "=", self.worker.id)], order="for_date"
        )
        return {(row.for_date - MONDAY).days: row for row in rows}

    def _measured(self, first=0, last=6):
        self.worker.update_extra_attendance_data(
            MONDAY + timedelta(days=first),
            MONDAY + timedelta(days=last),
            overwrite_existing=True,
        )
        return self._rows()

    def _worked_days(self, rows):
        return [day for day, row in rows.items() if row.attendance_count]

    def _assert_ordinary(self, row, hours=8.0, early=TEN_MINUTES):
        """A whole shift, nothing of it overtime, late or missing."""
        self.assertAlmostEqual(row.theoretical_work_time, hours, 2)
        self.assertAlmostEqual(row.actual_work_time, hours, 2)
        self.assertAlmostEqual(row.early_come_time, early, 2)
        self.assertEqual(
            (row.overtime, row.extra_time, row.late_time, row.early_leave_time),
            (0, 0, 0, 0),
        )
        self.assertEqual(row.attendance_count, 1)

    def _day_of(self, *moment):
        return (self.worker._working_day_of(self._at(*moment)) - MONDAY).days

    # The shift is of the day it is worked on

    def test_ten_to_midnight_is_early_for_the_shift_from_midnight(self):
        """In at 23:50 on Monday, out at eight: Tuesday's shift, Monday has nothing of it."""
        for shifts in (False, True):
            with self.subTest(shifts=shifts):
                if shifts:
                    self._works_in_shifts()
                stay = self._stay(self._at(0, 23, 50), self._at(1, 8))
                self._assert_ordinary(self._rows()[1])

                rows = self._measured(0, 1)

                self._assert_ordinary(rows[1])
                self.assertEqual(self._worked_days(rows), [1])
                self.assertEqual(rows[0].actual_work_time, 0)
                self.assertEqual(rows[0].overtime, 0)
                self.assertEqual(rows[1].shift_number, 1 if shifts else 0)
                self.assertEqual(
                    self.env["hr.attendance"].search(
                        rows[1].open_attendance_logs()["domain"]
                    ),
                    stay,
                )
                self.assertFalse(
                    self.env["hr.attendance"].search(
                        rows[0].open_attendance_logs()["domain"]
                    )
                )
                stay.unlink()

    def test_an_hour_before_midnight_is_early_and_a_minute_more_is_not(self):
        self.assertEqual(self._day_of(0, 23, 0), 1)
        self.assertEqual(self._day_of(0, 22, 59, 59), 0)
        self.assertEqual(self._day_of(0, 22, 59), 0)
        self.assertEqual(self._day_of(0, 23, 59, 59), 1)

        self._stay(self._at(0, 23), self._at(1, 8))
        self._stay(self._at(1, 22, 59), self._at(2, 8))

        rows = self._measured(0, 2)
        self.assertAlmostEqual(rows[1].early_come_time, 1.0, 2)
        self.assertAlmostEqual(rows[1].actual_work_time, 8.0, 2)
        self.assertEqual(rows[1].attendance_count, 2)
        self.assertEqual(rows[2].actual_work_time, 0)

    def test_a_week_of_shifts_from_midnight_is_five_ordinary_rows(self):
        """Entered at 23:50 each: eight hours of work a day and no row besides."""
        for shifts in (False, True):
            with self.subTest(shifts=shifts):
                if shifts:
                    self._works_in_shifts()
                stays = self.env["hr.attendance"]
                for day in WEEKDAYS:
                    stays |= self._stay(self._at(day - 1, 23, 50), self._at(day, 8))

                rows = self._measured(-1, 6)

                self.assertEqual(sorted(rows), [0, 1, 2, 3, 4])
                for row in rows.values():
                    self._assert_ordinary(row)
                stays.unlink()

    def test_worked_from_midnight_and_back_for_the_next_one(self):
        """Monday's shift, and at 23:50 the same evening already for Tuesday's."""
        for shifts in (False, True):
            with self.subTest(shifts=shifts):
                if shifts:
                    self._works_in_shifts()
                stays = self._stay(self._at(0, 0), self._at(0, 8))
                stays |= self._stay(self._at(0, 23, 50), self._at(1, 8))

                rows = self._measured(0, 1)

                self._assert_ordinary(rows[0], early=0)
                self._assert_ordinary(rows[1])
                stays.unlink()

    def test_the_first_shift_after_a_free_day_or_a_holiday(self):
        """The free day has no row: nobody did extra work on it."""
        self._stay(self._at(-1, 23, 50), self._at(0, 8))
        self.env["resource.calendar.leaves"].create(
            {
                "name": "Holiday",
                "date_from": self._at(2, 0),
                "date_to": self._at(3, 0) - timedelta(seconds=1),
            }
        )
        self._stay(self._at(2, 23, 50), self._at(3, 8))

        rows = self._measured(-1, 3)

        self.assertEqual(sorted(rows), [0, 1, 3])
        self._assert_ordinary(rows[0])
        self._assert_ordinary(rows[3])

    def test_the_shift_of_a_holiday_is_of_the_holiday(self):
        """Tuesday is a holiday: whoever came for its shift worked on the holiday."""
        self.env["resource.calendar.leaves"].create(
            {
                "name": "Holiday",
                "date_from": self._at(1, 0),
                "date_to": self._at(2, 0) - timedelta(seconds=1),
            }
        )
        self._stay(self._at(0, 23, 50), self._at(1, 8))

        rows = self._measured(0, 1)

        self.assertEqual(rows[0].attendance_count, 0)
        self.assertAlmostEqual(rows[1].extra_time, 8 + TEN_MINUTES, 2)

    def test_the_night_the_clocks_change(self):
        """The last Sunday of October has nine hours from midnight to eight."""
        self._works((0, 8), days=EVERY_DAY)
        sunday = (date(2026, 10, 25) - MONDAY).days
        for day in (sunday - 1, sunday, sunday + 1):
            self._stay(self._at(day - 1, 23, 50), self._at(day, 8))

        rows = self._measured(sunday - 1, sunday + 1)

        self.assertEqual(sorted(rows), [sunday - 1, sunday, sunday + 1])
        self._assert_ordinary(rows[sunday - 1])
        self._assert_ordinary(rows[sunday], hours=9.0)
        self._assert_ordinary(rows[sunday + 1])
        self.assertEqual(self._day_of(sunday - 1, 23, 0), sunday)
        self.assertEqual(self._day_of(sunday - 1, 22, 59), sunday - 1)
        self.assertEqual(self._day_of(sunday, 23, 0), sunday + 1)
        self.assertEqual(self._day_of(sunday, 22, 59), sunday)

    def test_the_schedule_is_the_one_of_the_day_of_the_shift(self):
        """Moved to the shift from midnight as of Tuesday, from an office, an evening or none."""
        for before in ((8, 16), (16, 24), None):
            with self.subTest(before=before):
                worker = self.env["hr.employee"].create(
                    {
                        "name": "Moved Worker",
                        "tz": "Europe/Sofia",
                        "date_version": date(2026, 1, 1),
                        "contract_date_start": date(2026, 1, 1),
                        "resource_calendar_id": (
                            self._calendar(before)
                            if before
                            else self._undefined(hours_per_week=0.0)
                        ).id,
                    }
                )
                worker.create_version(
                    {
                        "date_version": MONDAY + timedelta(days=1),
                        "resource_calendar_id": self._calendar((0, 8)).id,
                    }
                )
                for evening, day in ((-1, -1), (0, 1), (1, 2)):
                    self.assertEqual(
                        worker._working_day_of(self._at(evening, 23, 50)),
                        MONDAY + timedelta(days=day),
                    )

    # Nobody else's day moves

    def test_badging_again_at_the_end_of_the_evening_shift(self):
        """NEGATIVE: on 16-24, out and in again at 23:50 - still Monday's shift."""
        self._works_in_shifts()
        self._stay(self._at(0, 16), self._at(0, 23, 45))
        again = self._stay(self._at(0, 23, 50), self._at(1, 0, 5))

        row = self._measured(0, 1)[0]

        self.assertEqual(row.attendance_count, 2)
        self.assertAlmostEqual(row.actual_work_time, 7 + 55 / 60, 2)
        self.assertAlmostEqual(row.overtime, 5 / 60, 2)
        self.assertIn(
            again,
            self.env["hr.attendance"].search(row.open_attendance_logs()["domain"]),
        )
        self.assertEqual(self._worked_days(self._rows()), [0])

    def test_back_after_the_evening_shift_stays_on_monday(self):
        """NEGATIVE: 16:00-23:40 and again 23:50-02:00 is overtime of the evening."""
        self._works_in_shifts()
        self._stay(self._at(0, 16), self._at(0, 23, 40))
        self._stay(self._at(0, 23, 50), self._at(1, 2))

        rows = self._measured(0, 1)

        self.assertEqual(self._worked_days(rows), [0])
        self.assertEqual(rows[0].attendance_count, 2)
        self.assertAlmostEqual(rows[0].actual_work_time, 7 + 50 / 60, 2)
        self.assertAlmostEqual(rows[0].overtime, 2.0, 2)

    def test_a_break_in_the_evening_shift_does_not_end_it(self):
        """NEGATIVE: neither half is most of the evening, the two together are."""
        self._works_in_shifts()
        self._stay(self._at(0, 16), self._at(0, 19, 40))
        self._stay(self._at(0, 20, 10), self._at(0, 23, 40))

        self.assertEqual(self._day_of(0, 23, 50), 0)

    def test_only_most_of_the_time_since_they_came_keeps_the_stay(self):
        """Of 16:00-23:50 half is until 19:55; a minute more is most of it."""
        self._works_in_shifts()
        stay = self._stay(self._at(0, 16), self._at(0, 19, 55))
        self.assertEqual(self._day_of(0, 23, 50), 1)
        stay.check_out = self._at(0, 19, 56)
        self.assertEqual(self._day_of(0, 23, 50), 0)

    def test_late_for_the_evening_shift_and_badging_again(self):
        """NEGATIVE: in at 22:00, out and in at 23:50 - Monday's shift, six hours late."""
        self._works_in_shifts()
        self._stay(self._at(0, 22), self._at(0, 23, 40))
        self._stay(self._at(0, 23, 50), self._at(1, 0, 30))

        rows = self._measured(0, 1)

        self.assertEqual(self._worked_days(rows), [0])
        self.assertAlmostEqual(rows[0].late_time, 6.0, 2)
        self.assertAlmostEqual(rows[0].overtime, 0.5, 2)

    def test_a_badge_read_twice_before_midnight_is_early_both_times(self):
        """In at 23:50 or already at 23:05, out 23:52, in 23:53: all of it Tuesday's shift."""
        for rows, came in product(
            (THREE_SHIFTS, ((0, 12), (12, 23), (23, 24))), (5, 50)
        ):
            with self.subTest(rows=rows, came=came):
                self._works_in_shifts(*rows)
                stays = self._stay(self._at(0, 23, came), self._at(0, 23, 52))
                stays |= self._stay(self._at(0, 23, 53), self._at(1, 8))

                measured = self._measured(0, 1)

                self.assertEqual(self._worked_days(measured), [1])
                self.assertEqual(measured[0].overtime, 0)
                self.assertEqual(measured[1].attendance_count, 2)
                self.assertAlmostEqual(measured[1].actual_work_time, 8.0, 2)
                self.assertEqual(measured[1].overtime, 0)
                stays.unlink()

    def test_five_minutes_of_the_evening_shift_are_not_being_on_it(self):
        """Out of 8-16 at 16:05 and back at 23:50: Tuesday; Monday keeps the five minutes."""
        self._works_in_shifts()
        self._stay(self._at(0, 8), self._at(0, 16, 5))
        self._stay(self._at(0, 23, 50), self._at(1, 8))

        rows = self._measured(0, 1)

        self.assertAlmostEqual(rows[0].actual_work_time, 8.0, 2)
        self.assertAlmostEqual(rows[0].overtime, 5 / 60, 2)
        self.assertEqual(rows[0].attendance_count, 1)
        self._assert_ordinary(rows[1])

    def test_an_evening_shift_with_no_exit_yet_lasts_until_the_new_entry(self):
        self._works_in_shifts()
        stays = self.env["hr.attendance"].with_context(no_validity_check=True)
        stays.create({"employee_id": self.worker.id, "check_in": self._at(0, 16)})

        self.assertEqual(self._day_of(0, 23, 50), 0)

        # No shift ends at midnight here: nobody can still be on one.
        self._works((0, 8))
        self.assertEqual(self._day_of(0, 23, 50), 1)

    def test_nights_over_midnight_stay_on_their_evening(self):
        """NEGATIVE: ten at night to six, entered an hour and fifty late."""
        for shifts in (False, True):
            with self.subTest(shifts=shifts):
                self._works(
                    (0, 6), (22, 24), days=EVERY_DAY, daily_ranges_are_shifts=shifts
                )
                stay = self._stay(self._at(0, 23, 50), self._at(1, 6))

                row = self._rows()[0]

                self.assertAlmostEqual(row.actual_work_time, 6 + TEN_MINUTES, 2)
                self.assertAlmostEqual(row.late_time, 2 - TEN_MINUTES, 2)
                stay.unlink()

    def test_work_that_never_stops_has_no_shift_from_midnight(self):
        """NEGATIVE: round the clock, 23:50 is the day the clock shows."""
        for rows, shifts in (
            (((0, 24),), False),
            (((0, 24),), True),
            (((0, 12), (12, 24)), False),
        ):
            with self.subTest(rows=rows, shifts=shifts):
                self._works(*rows, days=EVERY_DAY, daily_ranges_are_shifts=shifts)
                stay = self._stay(self._at(0, 23, 50), self._at(1, 8))

                row = self._measured(0, 1)[0]

                self.assertEqual(row.attendance_count, 1)
                self.assertAlmostEqual(row.actual_work_time, TEN_MINUTES, 2)
                self.assertAlmostEqual(row.overtime, 8.0, 2)
                stay.unlink()

    def test_no_shift_from_midnight_tomorrow(self):
        """NEGATIVE: an office, the eve of a free day, the other week of two."""
        self.assertEqual(self._day_of(4, 23, 50), 4, "Saturday is free")
        self._works((8, 16))
        self.assertEqual(self._day_of(0, 23, 50), 0, "office")
        self._works((0.5, 8))
        self.assertEqual(self._day_of(0, 23, 50), 0, "from half past midnight")

        self.worker.resource_calendar_id = self.env["resource.calendar"].create(
            {
                "name": "Every other Tuesday",
                "calendar_type": "variable",
                "attendance_ids": [
                    Command.create(
                        {
                            "date": MONDAY + timedelta(days=1),
                            "hour_from": 0,
                            "hour_to": 8,
                            "recurrency": True,
                            "recurrency_type": "weeks",
                            "recurrency_interval": 2,
                            "recurrency_end_type": "forever",
                        }
                    )
                ],
            }
        )
        self.assertEqual(self._day_of(0, 23, 50), 1, "this week")
        self.assertEqual(self._day_of(7, 23, 50), 7, "the other week")

    def test_without_fixed_hours_a_stay_is_of_the_day_the_clock_shows(self):
        """NEGATIVE: flexible hours, and a person on no schedule at all."""
        self.worker.company_id.resource_calendar_id = self._calendar((0, 8))
        self.worker.resource_calendar_id = self._undefined(hours_per_week=40.0)
        self.assertEqual(self._day_of(0, 23, 50), 0, "flexible hours")

        # A person always has a schedule in Odoo 20: this one says nothing.
        self.worker.resource_calendar_id = self._undefined(hours_per_week=0.0)
        self.assertEqual(self._day_of(0, 23, 50), 0, "no schedule")

    def test_most_stays_cost_no_query(self):
        """A long recalculation asks this of every stay it reads."""
        for rows, moment in (((8, 16), (0, 23, 50)), ((0, 8), (0, 12, 0))):
            with self.subTest(rows=rows):
                self._works(rows)
                self._day_of(*moment)
                with self.assertQueryCount(0):
                    self.worker._is_early_for_midnight(self._at(*moment), MONDAY)

        # Where no shift ends at midnight, no earlier stay is looked for.
        self._works((0, 8))
        stays = type(self.env["hr.attendance"])
        with patch.object(stays, "search", autospec=True) as search:
            self.assertEqual(self._day_of(0, 23, 50), 1)
        search.assert_not_called()

    # A correction measures every day it touches

    def test_correcting_the_entry_measures_both_days(self):
        """In at 22:00 after all, or not at all: Tuesday lets go of the shift."""
        stay = self._stay(self._at(0, 23, 50), self._at(1, 8))
        self.assertEqual(self._worked_days(self._rows()), [1])

        stay.check_in = self._at(0, 22)

        rows = self._rows()
        self.assertEqual(self._worked_days(rows), [0])
        self.assertAlmostEqual(rows[0].overtime, 10.0, 2)
        self.assertEqual(rows[1].actual_work_time, 0)
        self.assertAlmostEqual(rows[1].theoretical_work_time, 8.0, 2)

        stay.check_in = self._at(0, 23, 50)

        rows = self._rows()
        self.assertEqual(self._worked_days(rows), [1])
        self._assert_ordinary(rows[1])
        self.assertEqual((rows[0].actual_work_time, rows[0].overtime), (0, 0))

    def test_deleting_the_stay_leaves_the_day_an_absence(self):
        """Also Monday's row, when an earlier version had put the shift there."""
        stay = self._stay(self._at(0, 23, 50), self._at(1, 8))
        monday = self._measured(0, 1)[0]
        monday.write({"overtime": 8.0, "actual_work_time": 0.17})

        stay.unlink()

        rows = self._rows()
        self.assertEqual((rows[0].actual_work_time, rows[0].overtime), (0, 0))
        self.assertAlmostEqual(rows[1].theoretical_work_time, 8.0, 2)
        self.assertEqual(rows[1].actual_work_time, 0)

    def test_the_evening_shift_entered_afterwards_takes_the_stay_back(self):
        """Whether they were on 16-24 says whose the entry at 23:50 is."""
        self._works_in_shifts()
        self._stay(self._at(0, 23, 50), self._at(1, 0, 5))
        self.assertEqual(self._worked_days(self._rows()), [1])

        evening = self._stay(self._at(0, 16), self._at(0, 23, 45))

        rows = self._rows()
        self.assertEqual(self._worked_days(rows), [0])
        self.assertEqual(rows[0].attendance_count, 2)
        self.assertEqual(rows[1].actual_work_time, 0)

        evening.unlink()

        rows = self._rows()
        self.assertEqual(self._worked_days(rows), [1])
        self.assertEqual(rows[0].actual_work_time, 0)

    def test_an_evening_shift_measures_its_own_day_only(self):
        """NEGATIVE: with nobody back at 23:50, tomorrow is not measured by it."""
        self._works_in_shifts()
        self._stay(self._at(0, 16), self._at(0, 23, 55))
        self.assertEqual(sorted(self._rows()), [0])

        self._works((0, 8))
        self._stay(self._at(1, 14), self._at(1, 23, 30))
        self.assertEqual(sorted(self._rows()), [0, 1])
