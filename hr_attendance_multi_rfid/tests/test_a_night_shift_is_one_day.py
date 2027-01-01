"""A night shift badged properly is a day of work, not a forgotten badge.

Ten at night to six in the morning, Monday to Friday. Monday's page of that
schedule holds two hours, and a stay judged by the page alone is over its limit
at four in the morning, with the person still at work: every Monday night was
settled at midnight, two hours instead of eight. In the middle of the week the
page holds both the end of one night and the beginning of the next, and a badge
forgotten there kept the following evening's entry from counting.
"""

from datetime import timedelta

from odoo import Command, fields
from odoo.tests import tagged

from .test_a_new_entry_after_a_forgotten_badge import ForgottenBadgeCase


@tagged("post_install", "-at_install", "rfid_attendance_zone", "rfid_night_shift")
class TestANightShiftIsOneDay(ForgottenBadgeCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        # A real Monday: the schedule here knows the days of the week.
        today = fields.Datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
        cls.monday = today - timedelta(days=today.weekday() + 14)
        cls.tuesday = cls.monday + timedelta(days=1)
        cls.wednesday = cls.monday + timedelta(days=2)
        cls.saturday = cls.monday + timedelta(days=5)
        cls.guard = cls._person("Night Guard")
        cls.guard.resource_calendar_id = cls._weeknights("Weeknights 22-06")

    @classmethod
    def _weeknights(cls, name, evening=22.0, morning=6.0):
        """Five nights: from Monday evening to Saturday morning."""

        def row(day, period, start, stop):
            return Command.create(
                {
                    "name": "%s %s" % (day, period),
                    "dayofweek": str(day),
                    "hour_from": start,
                    "hour_to": stop,
                    "day_period": period,
                }
            )

        return cls.env["resource.calendar"].create(
            {
                "name": name,
                "company_id": cls.company.id,
                "tz": "UTC",
                "hours_per_day": 24.0 - evening + morning,
                "attendance_ids": [row(d, "afternoon", evening, 24.0) for d in range(5)]
                + [row(d, "morning", 0.0, morning) for d in range(1, 6)],
            }
        )

    def _sweep(self, moment):
        self.env["hr.attendance"].with_context(
            attendance_calc_time=moment
        ).check_for_incomplete_attendances()

    def test_the_first_night_of_the_week_is_a_whole_night(self):
        """In at a quarter to ten on Monday, out just after six: eight hours and a bit."""
        self._in(self.at(self.monday, 21.75), self.guard)
        self._sweep(self.at(self.tuesday, 5))
        self._out(self.at(self.tuesday, 6.1), self.guard)
        self._sweep(self.at(self.tuesday, 12))

        self.assertEqual(
            self._story(self.guard),
            [(self.at(self.monday, 21.75), self.at(self.tuesday, 6.1), False)],
        )
        self._assert_the_doors_tell_one_story(self.guard)

    def test_every_night_of_the_week_is_a_whole_night(self):
        nights = [
            (
                self.at(self.monday, 24 * day + 21.75),
                self.at(self.monday, 24 * day + 30.1),
            )
            for day in range(5)
        ]
        for came, left in nights:
            self._in(came, self.guard)
            self._sweep(left - timedelta(hours=1))
            self._out(left, self.guard)
        self._sweep(self.at(self.saturday, 12))

        self.assertEqual(
            self._story(self.guard), [(came, left, False) for came, left in nights]
        )

    def test_a_forgotten_night_does_not_cost_the_next_one(self):
        """No badge-out on Wednesday morning: that evening's entry begins a night of its own."""
        self._in(self.at(self.tuesday, 21.75), self.guard)
        self._in(self.at(self.wednesday, 21.75), self.guard)
        self._out(self.at(self.wednesday, 30.1), self.guard)

        self.assertEqual(
            self._story(self.guard),
            [
                (self.at(self.tuesday, 21.75), self.at(self.wednesday, 5.75), True),
                (self.at(self.wednesday, 21.75), self.at(self.wednesday, 30.1), False),
            ],
        )
        self._assert_the_doors_tell_one_story(self.guard)

    def test_a_forgotten_night_is_settled_the_next_morning(self):
        """The night and the tolerance, ten hours in all, and not a whole day later."""
        self._in(self.at(self.tuesday, 22), self.guard)

        self._sweep(self.at(self.wednesday, 7.9))
        self.assertFalse(self._stays(self.guard).check_out)

        self._sweep(self.at(self.wednesday, 8.1))
        self.assertEqual(
            self._story(self.guard),
            [(self.at(self.tuesday, 22), self.at(self.wednesday, 6), True)],
        )

    def test_out_for_a_while_during_the_night(self):
        """Both parts are the same night: before and after midnight."""
        self._in(self.at(self.monday, 22), self.guard)
        self._out(self.at(self.tuesday, 1), self.guard)
        self._in(self.at(self.tuesday, 2), self.guard)
        self._sweep(self.at(self.tuesday, 8.9))
        self.assertFalse(self._stays(self.guard)[-1].check_out)

        self._sweep(self.at(self.tuesday, 9.1))
        self.assertEqual(
            self._story(self.guard)[-1],
            (self.at(self.tuesday, 2), self.at(self.tuesday, 6), True),
        )

    def test_last_night_takes_nothing_from_tonight(self):
        """Back after midnight on Tuesday, and on shift again the same evening."""
        self._in(self.at(self.tuesday, 0.5), self.guard)
        self._out(self.at(self.tuesday, 6), self.guard)
        self._in(self.at(self.tuesday, 21.75), self.guard)
        self._sweep(self.at(self.wednesday, 6))

        self.assertFalse(self._stays(self.guard)[-1].check_out)

    def test_the_morning_after_a_night_is_a_day_of_its_own(self):
        """22-6 and then 8-12: the end of the night is no part of the morning."""
        self.guard.resource_calendar_id.attendance_ids = [
            Command.create(
                {
                    "name": "Morning",
                    "dayofweek": "5",
                    "hour_from": 8.0,
                    "hour_to": 12.0,
                    "day_period": "morning",
                }
            )
        ]
        self._in(self.at(self.saturday, 5), self.guard)
        self._out(self.at(self.saturday, 5.75), self.guard)
        self._in(self.at(self.saturday, 8), self.guard)
        morning = self._stays(self.guard)[-1]

        self.assertEqual(morning._hours_earlier_that_day(), 0)
        self.assertAlmostEqual(morning._scheduled_day()[0], 4)

    def test_the_night_after_the_last_one_is_a_day_off(self):
        """NEGATIVE: Saturday evening is nobody's shift - an ordinary day and the tolerance."""
        self._in(self.at(self.saturday, 22), self.guard)
        self._sweep(self.at(self.saturday, 22 + 24))

        self.assertTrue(self._stays(self.guard).forgotten_badge)

    def test_a_forgotten_badge_on_a_day_off_is_worth_a_whole_night(self):
        """Core's average of five nights is 6.67 hours: they stand on six pages."""
        calendar = self.guard.resource_calendar_id
        calendar.hours_per_day = calendar._get_hours_per_day()
        self.assertAlmostEqual(calendar.hours_per_day, 6.67, 2, "the starting point")
        came = self.at(self.monday, 24 * 6 + 10)
        self._in(came, self.guard)

        self._sweep(came + timedelta(days=2))

        self.assertEqual(
            self._story(self.guard), [(came, came + timedelta(hours=8), True)]
        )

    def _day_off(self, day, last_second=None, person=None):
        """A day off as it is entered: from the first minute to the last second."""
        return self.env["resource.calendar.leaves"].create(
            {
                "name": "Day off",
                "company_id": self.company.id,
                "date_from": day,
                "date_to": last_second
                or day + timedelta(hours=23, minutes=59, seconds=59),
                "resource_id": person.resource_id.id if person else False,
                "calendar_id": person.resource_calendar_id.id if person else False,
            }
        )

    def _assert_the_night_is_whole(self, day=0):
        came, left = (
            self.at(self.monday, 24 * day + 21.75),
            self.at(self.monday, 24 * day + 30.1),
        )
        self._in(came, self.guard)
        self._out(left, self.guard)
        self._sweep(left + timedelta(hours=6))

        self.assertEqual(self._story(self.guard), [(came, left, False)])

    def test_a_holiday_does_not_cut_the_night_before_it(self):
        self._day_off(self.tuesday)
        self._assert_the_night_is_whole()

    def test_a_night_worked_on_a_holiday_is_whole(self):
        self._day_off(self.monday)
        self._assert_the_night_is_whole()

    def test_a_night_before_a_day_off_of_ones_own_is_whole(self):
        self._day_off(self.tuesday, person=self.guard)
        self._assert_the_night_is_whole()

    def test_an_extra_night_after_the_last_one_is_whole(self):
        """Saturday evening is nobody's shift, and Friday's says nothing about it."""
        self._assert_the_night_is_whole(day=5)

    def test_a_forgotten_badge_before_a_holiday_ends_where_the_holiday_begins(self):
        self._day_off(self.tuesday)
        self._in(self.at(self.monday, 22), self.guard)
        self._sweep(self.at(self.tuesday, 12))

        self.assertEqual(
            self._story(self.guard),
            [
                (
                    self.at(self.monday, 22),
                    # Core's 24:00.
                    self.at(self.monday, 24) - timedelta(microseconds=1),
                    True,
                )
            ],
        )

    def test_a_forgotten_badge_in_a_long_holiday_is_a_whole_night(self):
        """Called in on a night that is all holiday, a little before it begins."""
        self._day_off(self.monday, self.at(self.wednesday, 0) - timedelta(seconds=1))
        self._in(self.at(self.monday, 21.75), self.guard)
        self._sweep(self.at(self.tuesday, 12))

        self.assertEqual(
            self._story(self.guard),
            [(self.at(self.monday, 21.75), self.at(self.tuesday, 5.75), True)],
        )

    def test_moving_to_the_day_shift_does_not_cut_the_last_night(self):
        """From Tuesday on eight to five: Monday's night is still a whole night."""
        self.guard.contract_date_start = self.monday.date() - timedelta(days=60)
        self.guard.version_id.date_version = self.monday.date() - timedelta(days=60)
        self.guard.create_version(
            {
                "date_version": self.tuesday.date(),
                "resource_calendar_id": self.calendar.id,
            }
        )
        self._in(self.at(self.monday, 22), self.guard)
        self._sweep(self.at(self.tuesday, 12))

        self.assertEqual(
            self._story(self.guard),
            [(self.at(self.monday, 22), self.at(self.tuesday, 6), True)],
        )

    def test_a_break_around_midnight_does_not_split_the_night(self):
        rows = [
            ("afternoon", 22.0, 23.5),
            ("lunch", 23.5, 24.0),
            ("lunch", 0.0, 0.5),
            ("morning", 0.5, 6.0),
        ]
        self.guard.resource_calendar_id = self.env["resource.calendar"].create(
            {
                "name": "Break at midnight",
                "company_id": self.company.id,
                "tz": "UTC",
                "attendance_ids": [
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
                    for period, start, stop in rows
                ],
            }
        )
        self._assert_the_night_is_whole()

        late = self._machine_stay(self.at(self.wednesday, 0.2), employee=self.guard)
        self.assertAlmostEqual(late._scheduled_hours_of_the_day(), 7.0, 2)

    def test_a_day_and_a_night_on_duty(self):
        """Eight in the morning to eight the next: twenty-four hours, not sixteen."""
        self.guard.resource_calendar_id = self.env["resource.calendar"].create(
            {
                "name": "Duty 08-08",
                "company_id": self.company.id,
                "tz": "UTC",
                "attendance_ids": [
                    Command.create(
                        {
                            "name": "%s %s" % (day, start),
                            "dayofweek": str(day),
                            "hour_from": start,
                            "hour_to": stop,
                            "day_period": period,
                        }
                    )
                    for day, period, start, stop in (
                        (0, "morning", 8.0, 12.0),
                        (0, "afternoon", 12.0, 24.0),
                        (1, "morning", 0.0, 8.0),
                    )
                ],
            }
        )
        self._in(self.at(self.monday, 8), self.guard)
        self._sweep(self.at(self.tuesday, 7.9))
        self._out(self.at(self.tuesday, 8.1), self.guard)
        self._sweep(self.at(self.tuesday, 20))

        self.assertEqual(
            self._story(self.guard),
            [(self.at(self.monday, 8), self.at(self.tuesday, 8.1), False)],
        )

    def test_the_office_keeps_its_day(self):
        """NEGATIVE: a schedule that ends the same day is judged as before."""
        self._in(self.at(self.monday, 8))
        self._sweep(self.at(self.monday, 17.9))
        self.assertFalse(self._stays().check_out)

        self._sweep(self.at(self.monday, 18.1))
        self.assertEqual(
            self._story(), [(self.at(self.monday, 8), self.at(self.monday, 17), True)]
        )

    def test_a_schedule_that_never_stops_keeps_its_day(self):
        """NEGATIVE: day and night without a gap is no night shift."""
        porter = self._person("Porter")
        porter.resource_calendar_id = self._every_day_calendar(
            "Round The Clock",
            (("morning", 0.0, 12.0), ("afternoon", 12.0, 24.0)),
            hours_per_day=24.0,
        )
        stay = self._machine_stay(self.at(self.monday, 22), employee=porter)

        self.assertAlmostEqual(stay._scheduled_hours_of_the_day(), 24.0, 2)
