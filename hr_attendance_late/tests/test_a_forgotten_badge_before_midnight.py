# Copyright 2026 Polimex Holding Ltd.
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
"""Whoever came at 23:50 for the shift from midnight is not a forgotten badge.

Judged by the day the clock showed, the shift worked that same morning was
taken from the one just beginning: two hours after they came the stay was
closed with almost nothing, while the person was still at work.
"""

from datetime import timedelta

from freezegun import freeze_time

from odoo.tests.common import tagged

from .shifts_common import (
    AROUND_THE_NIGHT,
    END_OF_THE_NIGHT,
    EVENING,
    FROM_MIDNIGHT,
    MONDAY,
    THREE_SHIFTS,
    TONIGHT,
    ShiftsCase,
)

TEN_MINUTES = 10 / 60


@tagged("post_install", "-at_install", "attendance_night", "rfid_forgotten_day")
class TestAForgottenBadgeBeforeMidnight(ShiftsCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.plain = cls._weekly_calendar(
            "From midnight", {"01234": FROM_MIDNIGHT}, hours_per_day=8.0
        )
        cls.worker.resource_calendar_id = cls.plain

    def _assert_a_whole_shift(self, day, early=TEN_MINUTES):
        row = self._row(day)
        self.assertAlmostEqual(row.theoretical_work_time, 8.0, 2)
        self.assertAlmostEqual(row.actual_work_time, 8.0, 2)
        self.assertAlmostEqual(row.early_come_time, early, 2)
        self.assertEqual(
            (row.overtime, row.extra_time, row.late_time, row.early_leave_time),
            (0, 0, 0, 0),
        )

    def _on_either_calendar(self):
        for calendar in (self.plain, self.shifts):
            self.worker.resource_calendar_id = calendar
            yield calendar
            self._stays(self.worker).unlink()

    # At work

    def test_whoever_is_at_work_is_not_checked_out(self):
        """Monday's shift, and at 23:50 back for Tuesday's: eight hours each."""
        for _calendar in self._on_either_calendar():
            self._stay(self._on(0, 0, 2), self._on(0, 8))
            stay = self._stay(self._on(0, 23, 50))

            for moment in ((1, 1, 52), (1, 3), (1, 7, 59)):
                self._checked_at(*moment)
                self.assertFalse(stay.check_out, moment)
                self.assertFalse(stay.forgotten_badge)

            with freeze_time(self._on(1, 8)):
                stay.check_out = self._on(1, 8)
            self._assert_a_whole_shift(1)
            self.assertAlmostEqual(self._row(0).actual_work_time, 8 - 2 / 60, 2)

    def test_the_doors_and_the_rebuild_say_the_same(self):
        for _calendar in self._on_either_calendar():
            self._in(self._on(0, 0, 2), self.worker)
            self._out(self._on(0, 8), self.worker)
            self._in(self._on(0, 23, 50), self.worker)
            self._checked_at(1, 3)
            # Out for a smoke and in again: the same shift, twice.
            self._in(self._on(1, 4), self.worker)
            self._out(self._on(1, 8), self.worker)
            told = [
                (self._on(0, 0, 2), self._on(0, 8), False),
                (self._on(0, 23, 50), self._on(1, 8), False),
            ]
            self.assertEqual(self._story(self.worker), told)

            self.worker.recalc_attendance(MONDAY, MONDAY + timedelta(days=1))

            self.assertEqual(self._story(self.worker), told)
            self.env["hr.rfid.event.user"].search(
                [("employee_id", "=", self.worker.id)]
            ).unlink()

    def test_the_shift_before_takes_nothing_from_this_one(self):
        """On 8-16 until five past four, back at 23:50: a whole day is still ahead."""
        self.worker.resource_calendar_id = self.shifts
        self._stay(self._on(0, 8), self._on(0, 16, 5))
        stay = self._stay(self._on(0, 23, 50))

        self.assertEqual(stay._hours_earlier_that_day(), 0)
        self._checked_at(1, 18)
        self.assertFalse(stay.check_out)

    # Forgotten

    def test_a_forgotten_exit_is_credited_the_shift(self):
        """Nobody badged out on Tuesday: the shift is paid, and nothing after it.

        A working day from the entry, as for anybody who came early and forgot;
        where every row is a shift, until the end of the one they came for.
        """
        # Closed after the day and the tolerance: 8 + 2 hours, or all three
        # shifts of the day + 2.
        for calendar, last, over, end in (
            (self.plain, (1, 9, 49), (1, 9, 51), (1, 7, 50)),
            (self.shifts, (2, 1, 49), (2, 1, 51), (1, 8)),
        ):
            with self.subTest(calendar=calendar.name):
                self.worker.resource_calendar_id = calendar
                self._stay(self._on(0, 0, 2), self._on(0, 8))
                stay = self._stay(self._on(0, 23, 50))
                self._checked_at(*last)
                self.assertFalse(stay.check_out)

                self._checked_at(*over)

                self.assertEqual(stay.check_out, self._on(*end))
                self.assertTrue(stay.forgotten_badge)
                row = self._row(1)
                self.assertEqual(row.attendance_count, 1)
                self.assertAlmostEqual(
                    row.actual_work_time,
                    (stay.check_out - self._on(1, 0)).seconds / 3600,
                    2,
                )
                self.assertEqual((row.overtime, row.extra_time), (0, 0))
                self._stays(self.worker).unlink()

    def test_a_shift_that_is_a_holiday_ends_with_nothing(self):
        """NEGATIVE: no end of a schedule lies ahead on a holiday - a day from the entry."""
        self.env["resource.calendar.leaves"].create(
            {
                "name": "Holiday",
                "date_from": self._on(1, 0),
                "date_to": self._on(2, 0) - timedelta(seconds=1),
            }
        )
        for calendar in self._on_either_calendar():
            stay = self._stay(self._on(0, 23, 50))

            self.assertFalse(stay._end_of_the_schedule_ahead())
            # On shifts the Monday they came on allows all three of its own.
            self._checked_at(*((2, 1, 51) if calendar == self.shifts else (1, 9, 51)))
            self.assertEqual(stay.check_out, self._on(1, 7, 50))

    def test_whoever_comes_for_the_day_is_credited_as_before(self):
        """NEGATIVE: the three rows are one long day here, and it has one end."""
        self.worker.resource_calendar_id = self._weekly_calendar(
            "One long day", {"01234": THREE_SHIFTS}, hours_per_day=24.0
        )
        for hour in (0, 8, 16):
            with self.subTest(hour=hour):
                stay = self._stay(self._on(1, hour))
                with self._judged_by_the_clock():
                    end = stay._end_of_the_schedule_ahead()
                self.assertEqual(stay._end_of_the_schedule_ahead(), end)
                stay.unlink()

    def test_two_rows_of_a_plain_day_are_one_schedule(self):
        """NEGATIVE: 0-4 and 5-8 with no shifts of their own end at eight."""
        self.worker.resource_calendar_id = self._weekly_calendar(
            "With a pause",
            {"01234": (("morning", 0.0, 4.0), ("afternoon", 5.0, 8.0))},
            hours_per_day=7.0,
        )
        stay = self._stay(self._on(0, 23, 50))
        self.assertEqual(stay._end_of_the_schedule_ahead(), self._on(1, 8))

    def test_an_earlier_part_of_the_same_shift_counts(self):
        """In 23:50, out at four, back at half past and forgotten: one shift."""
        self._stay(self._on(0, 0, 2), self._on(0, 8))
        first = self._stay(self._on(0, 23, 50), self._on(1, 4))
        stay = self._stay(self._on(1, 4, 30))
        self.assertEqual(stay._hours_earlier_that_day(), first.worked_hours)

        self._checked_at(1, 10, 15)
        self.assertFalse(stay.check_out)
        self._checked_at(1, 10, 25)

        self.assertEqual(stay.check_out, self._on(1, 8))
        self.assertAlmostEqual(self._row(1).actual_work_time, 7.5, 2)
        self.assertEqual(self._row(1).overtime, 0)

    def test_a_badge_read_twice_before_midnight_counts_once(self):
        first = self._stay(self._on(0, 23, 5), self._on(0, 23, 35))
        stay = self._stay(self._on(0, 23, 50))
        self.assertEqual(stay._hours_earlier_that_day(), first.worked_hours)

    def test_a_stay_of_last_night_takes_nothing_from_the_morning(self):
        """22-6 and 6-14 as shifts: badged again at 01:15, in for the morning at six."""
        self.worker.resource_calendar_id = self._in_shifts(
            "Night in two rows", {"01234": AROUND_THE_NIGHT}
        )
        self._stay(self._on(0, 22), self._on(1, 1))
        again = self._stay(self._on(1, 1, 15), self._on(1, 1, 45))
        morning = self._stay(self._on(1, 6))

        self.assertEqual(again._hours_earlier_that_day(), 3)
        self.assertEqual(morning._hours_earlier_that_day(), 0)

    def test_the_work_before_a_night_shift_takes_nothing_from_it(self):
        """NEGATIVE: 8-12 and 22-6: in at 11:30 is the morning's, not the night's."""
        self.worker.resource_calendar_id = self._weekly_calendar(
            "Morning and night",
            {
                "01234": (
                    ("morning", 0.0, 6.0),
                    ("morning", 8.0, 12.0),
                    ("afternoon", 22.0, 24.0),
                )
            },
            hours_per_day=12.0,
        )
        self._stay(self._on(1, 11, 30), self._on(1, 11, 50))
        night = self._stay(self._on(1, 22))
        self.assertEqual(night._hours_earlier_that_day(), 0)

    def test_the_schedule_that_begins_that_midnight_says_what_it_is_worth(self):
        """Moved to another schedule from Tuesday: five hours for a forgotten badge there."""
        self.plain.forgotten_badge_hours = 7.0
        from_tuesday = self._weekly_calendar(
            "From Tuesday",
            {"01234": FROM_MIDNIGHT},
            hours_per_day=8.0,
            forgotten_badge_hours=5.0,
        )
        self.worker.contract_date_start = MONDAY - timedelta(days=60)
        self.worker.version_id.date_version = MONDAY - timedelta(days=60)
        self.worker.create_version(
            {
                "date_version": MONDAY + timedelta(days=1),
                "resource_calendar_id": from_tuesday.id,
            }
        )
        for came, end in (((-1, 23, 50), (0, 6, 50)), ((0, 23, 50), (1, 4, 50))):
            with self.subTest(came=came):
                stay = self._stay(self._on(*came))
                self._checked_at(3, 12)
                self.assertEqual(stay.check_out, self._on(*end))

    # The closed ones, judged by kind of day

    def test_a_closed_stay_is_judged_by_the_day_of_its_shift(self):
        """Mondays are four hours here: neither Tuesday's shift nor Sunday evening is one."""
        self.worker.resource_calendar_id = self._weekly_calendar(
            "Short Monday",
            {"0": (("morning", 0.0, 4.0),), "1234": FROM_MIDNIGHT},
            hours_per_day=4.0,
        )
        short = self._stay(self._on(-1, 23, 50), self._on(0, 7))
        monday = self._stay(self._on(0, 12), self._on(0, 17, 30))
        whole = self._stay(self._on(0, 23, 50), self._on(1, 8))
        stays = short | monday | whole

        self.assertEqual(stays.filtered(lambda s: s.stay_is_not_credible()), short)
        for order in (stays, stays.sorted("check_in", reverse=True)):
            closed = [(s.id, s.employee_id.id, s.check_in, s.check_out) for s in order]
            self.assertEqual(self.env["hr.attendance"]._closed_too_late(closed), short)

        self._checked_at(2, 12)
        self.assertEqual(short.check_out, self._on(0, 3, 50), "four hours of Monday")
        self.assertEqual(whole.check_out, self._on(1, 8))
        self.assertFalse(whole.forgotten_badge)

    def test_a_longer_history_of_early_comers_asks_no_more(self):
        """At 23:50 every evening: two weeks of it, then nine, the same questions.

        In summer: the entry of the Sunday the clocks change on is asked about
        by itself, once, and would be counted here as growth. So would those
        around the day this test runs, when the person's contract begins.
        """
        self._weekly_calendar(
            "Short", {"01234": (("morning", 8.0, 10.0),)}, hours_per_day=2.0
        )

        def weeks(first, last):
            for day in (7 * -week + n for week in range(first, last) for n in range(5)):
                self._stay(self._on(day - 1, 23, 50), self._on(day, 8))

        with freeze_time(self._on(7, 12)):
            weeks(12, 14)
            self._asked()
            two_weeks = self._asked()
            weeks(14, 21)
            self.assertLessEqual(self._asked(), two_weeks)

    # What the evening before says about an entry at 23:50

    def test_an_exit_that_never_happened_is_no_evening_at_work(self):
        """In at five, or since Sunday, closed at 23:49 on Monday: 23:50 is Tuesday's."""
        self.worker.resource_calendar_id = self._in_shifts(
            "Two shifts", {"01234": (*FROM_MIDNIGHT, *EVENING)}
        )
        for policy, marked, came in (
            ("ignore", True, (0, 5)),
            ("ignore", False, (-1, 20)),
            ("credit_schedule", False, (-1, 20)),
        ):
            with self.subTest(policy=policy, marked=marked):
                self.company.forgotten_badge_policy = policy
                forgotten = self._stay(self._on(*came), self._on(0, 23, 49))
                forgotten.with_context(
                    rfid_machinery_write=True
                ).forgotten_badge = marked
                self._stay(self._on(0, 23, 50), self._on(1, 8))

                self.assertEqual(self._row(1).attendance_count, 1)
                self._assert_a_whole_shift(1)
                self._stays(self.worker).unlink()

    def test_an_old_stay_left_open_is_no_evening_at_work(self):
        """Left open on Friday by an older system: it says nothing about Monday."""
        self.worker.resource_calendar_id = self.shifts
        self._stay(self._on(-3, 8))
        with freeze_time(self._on(0, 23, 55)):
            self.assertEqual(
                self.worker._working_day_of(self._on(0, 23, 50)),
                MONDAY + timedelta(days=1),
            )

    def test_a_forgotten_evening_counts_until_its_shift_ended(self):
        """NEGATIVE: marked and closed at 23:45 of a real evening - still that evening's."""
        self.worker.resource_calendar_id = self._in_shifts(
            "Two shifts", {"01234": (*FROM_MIDNIGHT, *EVENING)}
        )
        evening = self._stay(self._on(0, 16), self._on(0, 23, 45))
        evening.with_context(rfid_machinery_write=True).forgotten_badge = True

        self.assertEqual(self.worker._working_day_of(self._on(0, 23, 50)), MONDAY)

    def test_a_night_with_no_exit_says_nothing_about_the_morning(self):
        """NEGATIVE: in at 22 and never out by an older system; at 05:50 the morning's."""
        self.worker.resource_calendar_id = self._in_shifts(
            "Night in two rows",
            {"01234": (*END_OF_THE_NIGHT, ("morning", 6.0, 14.0), *TONIGHT)},
        )
        self._stay(self._on(0, 22))
        with freeze_time(self._on(1, 5, 50)):
            self.assertEqual(
                self.worker._working_day_of(self._on(1, 5, 50)),
                MONDAY + timedelta(days=1),
            )

    # By default, and what it costs

    def test_without_the_daily_figures_a_stay_is_of_the_day_it_began(self):
        self._stay(self._on(0, 0, 2), self._on(0, 8))
        stay = self._stay(self._on(0, 23, 50))
        with self._judged_by_the_clock():
            self.assertEqual(self.worker._day_of_a_stay(stay.check_in), MONDAY)
            self.assertAlmostEqual(stay._hours_earlier_that_day(), 8 - 2 / 60, 2)
        self.assertEqual(
            self.worker._day_of_a_stay(stay.check_in), MONDAY + timedelta(days=1)
        )

    def _asked(self):
        self.env.flush_all()
        self.env.invalidate_all()
        before = self.env.cr.sql_log_count
        self.env["hr.attendance"].check_for_incomplete_attendances()
        return self.env.cr.sql_log_count - before

    def test_an_evening_of_short_stays_asks_no_more(self):
        """In and out all evening: each of them within the hour, none asked about."""
        self.worker.resource_calendar_id = self.shifts

        def asked():
            self.env.flush_all()
            self.env.invalidate_all()
            before = self.env.cr.sql_log_count
            self.worker._working_day_of(self._on(0, 23, 50))
            return self.env.cr.sql_log_count - before

        # Two to begin with: the last stay is read by itself, the rest together.
        for hour in (16, 17):
            self._stay(self._on(0, hour), self._on(0, hour, 40))
        asked()
        two = asked()
        for hour in range(18, 23):
            self._stay(self._on(0, hour), self._on(0, hour, 40))
        self.assertEqual(asked(), two)

    def test_the_check_asks_no_more_about_an_ordinary_stay(self):
        """Open and closed, at the office and from midnight: the same questions."""
        office = self._weekly_calendar(
            "Office", {"01234": (("morning", 8.0, 16.0),)}, hours_per_day=8.0
        )
        # With a day of two hours in the database every stay is asked about.
        self._weekly_calendar(
            "Short", {"01234": (("morning", 8.0, 10.0),)}, hours_per_day=2.0
        )
        for calendar, came in ((office, 8), (self.plain, 0)):
            with self.subTest(calendar=calendar.name):
                for n in range(3):
                    person = self._person("Ordinary %s" % n, calendar)
                    for day in range(3):
                        self._machine_stay(
                            self._on(day, came), self._on(day, came + 8), person
                        )
                    self._machine_stay(self._on(3, came), self._on(3, came + 3), person)
                    self._machine_stay(self._on(3, came + 4), False, person)
                with freeze_time(self._on(3, came + 7)):
                    self._asked()
                    with self._judged_by_the_clock():
                        by_the_clock = self._asked()
                    self.assertEqual(self._asked(), by_the_clock)
                self.assertFalse(
                    self.env["hr.attendance"].search_count(
                        [("forgotten_badge", "=", True)]
                    )
                )
                self.env["hr.attendance"].search([]).unlink()


@tagged("post_install", "-at_install", "attendance_night", "rfid_forgotten_day")
class TestBeforeMidnightWithAContract(TestAForgottenBadgeBeforeMidnight):
    """All of it once more for a person with a contract."""

    with_a_contract = True
    allow_inherited_tests_method = True
