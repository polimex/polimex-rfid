# Copyright 2026 Polimex Holding Ltd.
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
"""Whoever comes ten minutes early is on the shift from the minute they came.

Round the clock one shift ends as the next begins, so ten minutes early is
inside the one before. What such a stay is worth, what is left after it and
how long the person may still be there are those of the shift they came for.
"""

from datetime import timedelta
from itertools import pairwise

from odoo.tests.common import tagged

from ..models.hr_employee import ANSWERS_SO_FAR, JUDGED_BY_THE_CLOCK, Answers
from .shifts_common import AROUND_THE_NIGHT, MONDAY, TONIGHT
from .test_a_badged_exit_is_paid_whole import RoundTheClockCase


@tagged("post_install", "-at_install", "attendance_night", "rfid_forgotten_day")
class TestAShiftBeginsBeforeItsHour(RoundTheClockCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.worker.resource_calendar_id = cls.round

    def _settled(self, *stays):
        """The last of these stays, once nobody badged out of it."""
        for came, left in stays:
            stay = self._stay(self._on(*came), left and self._on(*left))
        self._checked_at(8, 12)
        self.assertTrue(stay.forgotten_badge)
        return stay

    # What was worked of the shift before, by whoever came early for it

    def test_an_early_part_of_the_shift_is_taken_from_what_is_left(self):
        """Four hours for a forgotten badge, and four of them worked already."""
        self.round.forgotten_badge_hours = 4.0
        for came, left, back in (
            ((1, 5, 50), (1, 10), (1, 10, 30)),
            ((1, 13, 50), (1, 18), (1, 18, 30)),
            ((0, 21, 50), (1, 2), (1, 2, 30)),
        ):
            with self.subTest(came=came):
                first = self._stay(self._on(*came), self._on(*left))
                stay = self._stay(self._on(*back))
                self.assertAlmostEqual(first.worked_hours, 4.17, 2)
                self.assertEqual(stay._hours_earlier_that_day(), first.worked_hours)
                self.assertFalse(stay._settled_check_out())
                self._stays(self.worker).unlink()

    def test_what_is_left_of_the_night_is_credited(self):
        """In at 21:50 until one, back at half past and forgotten: 50 minutes left."""
        self.round.forgotten_badge_hours = 4.0
        stay = self._settled(((0, 21, 50), (1, 1)), ((1, 1, 30), None))
        self.assertAlmostEqual(
            stay.check_out, self._on(1, 2, 20), delta=timedelta(minutes=1)
        )

    def test_the_shift_before_the_night_takes_nothing_from_it(self):
        """NEGATIVE: the afternoon is the same day, and another shift."""
        self._stay(self._on(0, 14, 5), self._on(0, 21, 45))
        for came in ((0, 22, 5), (1, 1)):
            night = self._stay(self._on(*came))
            self.assertEqual(night._hours_earlier_that_day(), 0)
            night.unlink()

    def test_a_night_takes_nothing_from_the_morning_after_it(self):
        """NEGATIVE: out at 05:40 and back at 05:55, still on the night."""
        self._stay(self._on(0, 21, 50), self._on(1, 5, 40))
        self._stay(self._on(1, 5, 55), self._on(1, 6))
        morning = self._stay(self._on(1, 6, 10))
        self.assertEqual(morning._hours_earlier_that_day(), 0)

    # Early for the night, after the morning

    def test_the_night_is_whole_after_a_morning_worked(self):
        """At 21:50 as at ten sharp: until six, on top of the morning."""
        for came in ((1, 21, 50), (1, 22)):
            with self.subTest(came=came):
                self._stays(self.worker).unlink()
                stay = self._settled(((1, 6), (1, 14)), (came, None))
                self.assertEqual(stay.check_out, self._on(2, 6))
                self.assertAlmostEqual(stay.worked_hours, 8.0 + (came[1] == 21) / 6, 2)

    def test_the_hours_of_a_forgotten_night_are_its_own(self):
        """Four hours for a forgotten badge: the morning has not used them up."""
        self.round.forgotten_badge_hours = 4.0
        for came, end in (((1, 21, 50), (2, 1, 50)), ((1, 22), (2, 2))):
            with self.subTest(came=came):
                self._stays(self.worker).unlink()
                stay = self._settled(((1, 6), (1, 14)), (came, None))
                self.assertEqual(stay.check_out, self._on(*end))

    def test_the_doors_and_the_rebuild_credit_the_same_night(self):
        for moment, way in (
            ((1, 6), self._in),
            ((1, 14), self._out),
            ((1, 21, 50), self._in),
            ((2, 21, 50), self._in),
            ((3, 6), self._out),
        ):
            way(self._on(*moment), self.worker)
        told = [
            (self._on(1, 6), self._on(1, 14), False),
            (self._on(1, 21, 50), self._on(2, 6), True),
            (self._on(2, 21, 50), self._on(3, 6), False),
        ]
        self.assertEqual(self._story(self.worker), told)

        self.worker.recalc_attendance(MONDAY, MONDAY + timedelta(days=4))

        self.assertEqual(self._story(self.worker), told)

    def test_whoever_is_early_for_the_first_night_is_left_at_work(self):
        """Sunday's page holds two hours: at 21:50 as at ten they may stay for all."""
        for came in ((-1, 21, 50), (-1, 22)):
            with self.subTest(came=came):
                stay = self._stay(self._on(*came))
                for hour in range(2, 6):
                    self._checked_at(0, hour)
                    self.assertFalse(stay.check_out, hour)
                self._checked_at(8, 12)
                self.assertEqual(stay.check_out, self._on(0, 6))
                stay.unlink()

    def test_the_evening_goes_on_for_whoever_was_there(self):
        """NEGATIVE: out at 21:45, back at 21:50: still the afternoon, until ten."""
        stay = self._settled(((0, 14), (0, 21, 45)), ((0, 21, 50), None))
        self.assertEqual(stay.check_out, self._on(0, 22))

    def test_a_badge_read_twice_shortens_no_night(self):
        stay = self._settled(((0, 21, 40), (0, 21, 48)), ((0, 21, 50), None))
        self.assertEqual(stay.check_out, self._on(1, 6))

    def test_far_too_early_is_a_day_from_the_entry(self):
        """NEGATIVE: in at 15:00 for a night alone, over the limit before it ends."""
        self.worker.resource_calendar_id = self._in_shifts(
            "Nights", {"01234": (("morning", 0.0, 6.0), *TONIGHT)}
        )
        self.company.auto_check_out_tolerance = 0.5
        stay = self._stay(self._on(0, 7))
        allowed = stay._max_allowed_stay_hours()
        settled = stay._settled_check_out()
        self.assertEqual(settled, self._on(0, 15))
        self.assertLess(settled, stay.check_in + timedelta(hours=allowed))

    def test_the_doors_answer_is_not_taken_for_ours(self):
        """NEGATIVE: both are asked within one question, and by the clock the
        morning has used up the four hours."""
        self.round.forgotten_badge_hours = 4.0
        self._stay(self._on(1, 6), self._on(1, 14))
        stay = self._stay(self._on(1, 21, 50))
        stay.with_context(rfid_machinery_write=True).forgotten_badge = True
        until = self._on(4, 0)
        asked = stay.with_context(**{ANSWERS_SO_FAR: Answers()})

        doors = asked.with_context(**{JUDGED_BY_THE_CLOCK: True})
        self.assertEqual(doors._measured_until(until), (False, True))
        self.assertEqual(asked._measured_until(until), (self._on(2, 1, 50), True))

    # A schedule that changes between two days

    def test_a_long_duty_after_a_night_refuses_no_passage(self):
        """Monday 20-8 on shifts; from Tuesday a duty of 24 hours from seven."""
        nights = self._in_shifts(
            "Long nights",
            {"01234": (("morning", 0.0, 8.0), ("afternoon", 20.0, 24.0))},
        )
        duty = self._weekly_calendar(
            "A day and a night",
            {
                "1": (("morning", 7.0, 24.0),),
                "2": (("morning", 0.0, 7.0),),
            },
            hours_per_day=24.0,
        )
        self.worker.resource_calendar_id = nights
        self.worker.contract_date_start = MONDAY - timedelta(days=60)
        self.worker.version_id.date_version = MONDAY - timedelta(days=60)
        self.worker.create_version(
            {
                "date_version": MONDAY + timedelta(days=1),
                "resource_calendar_id": duty.id,
            }
        )
        tuesday = MONDAY + timedelta(days=1)
        self.assertEqual(
            self.worker._shifts_of_the_working_day(tuesday),
            [(self._on(1, 7), self._on(2, 7))],
        )

        self._in(self._on(0, 20), self.worker)
        self._in(self._on(3, 7), self.worker)

        self.assertEqual(
            self._story(self.worker),
            [
                (self._on(0, 20), self._on(1, 8), True),
                (self._on(3, 7), False, False),
            ],
        )


@tagged("post_install", "-at_install", "attendance_night", "rfid_forgotten_day")
class TestAShiftBeginsBeforeItsHourWithAContract(TestAShiftBeginsBeforeItsHour):
    """All of it once more for a person with a contract."""

    with_a_contract = True
    allow_inherited_tests_method = True

    def test_the_rows_of_the_schedule_stay_apart(self):
        """Core gives a person with a contract one row of 24 hours."""
        stay = self._stay(self._on(1, 8))
        rows = stay._expected_work_on(MONDAY + timedelta(days=1))
        self.assertEqual(
            [(start.hour, stop.hour) for start, stop, _records in rows],
            [(0, 6), (6, 14), (14, 22), (22, 23)],
        )
        self.assertEqual(stay._end_of_the_schedule_ahead(), self._on(1, 14))

    def test_a_part_of_the_day_off_stays_off(self):
        """NEGATIVE: off from ten to noon: the morning shift is two rows."""
        self.env["resource.calendar.leaves"].create(
            {
                "name": "Off",
                "resource_id": self.worker.resource_id.id,
                "calendar_id": self.round.id,
                "date_from": self._on(1, 10),
                "date_to": self._on(1, 12),
            }
        )
        rows = self._stay(self._on(1, 8))._expected_work_on(MONDAY + timedelta(days=1))
        self.assertEqual(
            [(start.hour, stop.hour) for start, stop, _records in rows],
            [(0, 6), (6, 10), (12, 14), (14, 22), (22, 23)],
        )


@tagged("post_install", "-at_install", "attendance_night", "rfid_forgotten_day")
class TestForgottenStaysInARow(RoundTheClockCase):
    """What nobody has settled yet costs as much a stay, however much of it."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.worker.resource_calendar_id = cls._in_shifts(
            "Every day", {"0123456": AROUND_THE_NIGHT}
        )

    def _asked(self, question):
        self.env.flush_all()
        self.env.invalidate_all()
        before = self.env.cr.sql_log_count
        question()
        return self.env.cr.sql_log_count - before

    def _each_by_itself(self):
        for stay in self._stays(self.worker):
            stay._measured_until(stay.check_out)

    def _the_check(self):
        self.env["hr.attendance"].check_for_incomplete_attendances()

    def _assert_in_step(self, question, apart, round_of, marked=False):
        """Three times as many stays ask no more than that many times over.

        :param apart: hours from one to the next, each open until then
        :param round_of: after so many the hours of the clock repeat
        """
        first = self._on(-14, 5, 50)
        asked = []
        for many in (round_of, 2 * round_of, 3 * round_of):
            stays = self.env["hr.attendance"]
            for n in range(many):
                start = first + timedelta(hours=apart * n)
                stays |= self._stay(start, start + timedelta(hours=apart, minutes=-1))
            stays.with_context(rfid_machinery_write=True).forgotten_badge = marked
            asked.append(self._asked(question))
            stays.unlink()
        steps = [after - before for before, after in pairwise(asked)]
        # A few apart: the questions the first and the last of a row are spared.
        self.assertLessEqual(steps[1], steps[0] * 1.05, asked)

    def test_each_early_for_its_shift(self):
        """Every eight hours, or every day at 05:50: into the next shift each time."""
        for apart in (8, 24):
            with self.subTest(apart=apart):
                self._assert_in_step(self._each_by_itself, apart, 6)

    def test_marked_and_not_counted(self):
        """Where nothing is counted they keep their times, run into the next and all."""
        self.company.forgotten_badge_policy = "ignore"
        for apart in (8, 24):
            with self.subTest(apart=apart):
                self._assert_in_step(self._each_by_itself, apart, 6, marked=True)

    def test_the_check_that_settles_them(self):
        """Over the limit, every one: 27 hours, three later by the clock each time."""
        self._assert_in_step(self._the_check, 27, 8)


@tagged("post_install", "-at_install", "attendance_night", "rfid_forgotten_day")
class TestWhoHasNoScheduleNow(RoundTheClockCase):
    """The past is measured by the schedule the person had then."""

    def test_a_forgotten_stay_of_the_shifts_is_not_counted_whole(self):
        now = self.worker.version_id
        self.worker.create_version(
            {
                "date_version": MONDAY - timedelta(days=7),
                "contract_date_start": MONDAY - timedelta(days=7),
                "contract_date_end": MONDAY + timedelta(days=14),
                "resource_calendar_id": self._in_shifts(
                    "Working days", {"01234": AROUND_THE_NIGHT}
                ).id,
            }
        )
        # A person without a schedule is on one without fixed hours since Odoo 20.
        now.resource_calendar_id = self.env["resource.calendar"].create(
            {"name": "No fixed hours", "calendar_type": "undefined", "hours_per_day": 0}
        )
        self.env.invalidate_all()
        self.assertTrue(self.worker.resource_calendar_id._is_fully_flexible())
        # Sunday evening, for the shift from midnight.
        start = self._on(6, 23, 30)
        stay = self._stay(start, start + timedelta(hours=40))
        self.assertTrue(stay.stay_is_not_credible())
