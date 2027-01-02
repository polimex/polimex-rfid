# Copyright 2026 Polimex Holding Ltd.
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
"""Where the rows are shifts, a stay the person badged out of is paid whole.

People work two shifts in a row and badge out properly. What ends a stay nobody
badged out of is their next entry for another day of work, never a limit
shorter than the one the attendance of the doors has.
"""

from datetime import timedelta
from itertools import pairwise

from freezegun import freeze_time

from odoo.tests.common import tagged

from ..models.hr_employee import JUDGED_BY_THE_CLOCK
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


class RoundTheClockCase(ShiftsCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        # The week begins with the night of Sunday.
        cls.round = cls._in_shifts(
            "Round the clock",
            {"6": TONIGHT, "01234": AROUND_THE_NIGHT, "5": END_OF_THE_NIGHT},
        )


@tagged("post_install", "-at_install", "attendance_night", "rfid_forgotten_day")
class TestABadgedExitIsPaidWhole(RoundTheClockCase):
    def _worked(self):
        """(calendar, the stays of one person), every one of them badged out of."""
        return (
            # The first night of the week: only 22-24 stands on Sunday.
            (self.round, [((0, 0, 10), (0, 6))]),
            (self.round, [((-1, 22), (0, 0, 15)), ((0, 0, 30), (0, 6))]),
            (self.round, [((0, 0, 10), (0, 14))]),
            (self.round, [((-1, 22), (0, 14))]),
            # Any other night, one shift and two.
            (self.round, [((1, 0, 10), (1, 6))]),
            (self.round, [((0, 22), (1, 14))]),
            (self.round, [((0, 22), (1, 0, 15)), ((1, 0, 30), (1, 14))]),
            (self.round, [((4, 22), (5, 6))]),
            (self.shifts, [((0, 23, 50), (1, 16))]),
            (self.shifts, [((1, 0, 2), (1, 16))]),
            (self.shifts, [((1, 8), (2, 0))]),
            (self.shifts, [((1, 16), (2, 8))]),
        )

    def test_the_hours_between_two_shifts_are_no_break(self):
        """Only where the rows are shifts; elsewhere the same gap is the break."""
        two = (("morning", 6.0, 12.0), ("afternoon", 14.0, 20.0))
        self.worker.resource_calendar_id = self._in_shifts("Two shifts", {"01234": two})
        stay = self._stay(self._on(1, 6), self._on(1, 20))
        self.assertEqual((stay.break_duration, stay.worked_hours), (0.0, 14.0))

        self.worker.resource_calendar_id = self._weekly_calendar(
            "A day with a long break", {"01234": two}, hours_per_day=12.0
        )
        stay = self._stay(self._on(2, 6), self._on(2, 20))
        self.assertEqual((stay.break_duration, stay.worked_hours), (2.0, 12.0))

    def test_one_shift_and_two_in_a_row_are_paid_whole(self):
        for calendar, stays in self._worked():
            with self.subTest(calendar=calendar.name, stays=stays):
                self.worker.resource_calendar_id = calendar
                made = self.env["hr.attendance"]
                for came, left in stays:
                    made |= self._stay(self._on(*came), self._on(*left))
                told = self._story(self.worker)

                self._checked_at(8, 12)

                self.assertEqual(self._story(self.worker), told)
                self.assertFalse(any(made.mapped("forgotten_badge")))
                counted = self.env["hr.attendance.extra"].search(
                    [("employee_id", "=", self.worker.id)]
                )
                hours = sum((s.check_out - s.check_in).seconds for s in made) / 3600
                early = sum(counted.mapped("early_come_time"))
                self.assertAlmostEqual(
                    sum(counted.mapped("actual_work_time"))
                    + sum(counted.mapped("overtime"))
                    + early,
                    hours,
                    1,
                )
                made.unlink()

    def test_nobody_is_checked_out_while_at_work(self):
        """The task passes while the person is on the first shift or the second."""
        for calendar, stays in self._worked():
            with self.subTest(calendar=calendar.name, stays=stays):
                self.worker.resource_calendar_id = calendar
                *before, (came, left) = stays
                for start, stop in before:
                    self._stay(self._on(*start), self._on(*stop))
                stay = self._stay(self._on(*came))
                hours = (self._on(*left) - stay.check_in) // timedelta(hours=1)
                for hour in range(1, hours + 1):
                    with freeze_time(stay.check_in + timedelta(hours=hour)):
                        self.env["hr.attendance"].check_for_incomplete_attendances()
                    self.assertFalse(stay.check_out, "after %s hours" % hour)
                self._stays(self.worker).unlink()

    def test_the_limit_is_never_below_the_one_of_the_doors(self):
        """Any hour of the week, on any schedule of shifts, open and closed."""
        two_shifts = self._in_shifts(
            "Two shifts", {"01234": (*FROM_MIDNIGHT, *EVENING)}
        )
        nights = self._in_shifts(
            "Nights", {"0123": (*END_OF_THE_NIGHT, *TONIGHT), "4": END_OF_THE_NIGHT}
        )
        moments = [
            self._on(day, hour, minute)
            for day in range(-1, 7)
            for hour, minute in ((0, 10), (5, 50), (7, 0), (12, 0), (22, 5), (23, 50))
        ]
        for calendar in (self.shifts, self.round, two_shifts, nights):
            self.worker.resource_calendar_id = calendar
            earlier = self._stay(self._on(0, 22, 1), self._on(1, 0, 5))
            for came in moments:
                stay = self.env["hr.attendance"].new(
                    {"employee_id": self.worker.id, "check_in": came}
                )
                allowed = stay._max_allowed_stay_hours()
                left = self._time_left(stay)
                with self._judged_by_the_clock():
                    doors = stay._max_allowed_stay_hours()
                    doors_left = self._time_left(stay)
                with self.subTest(calendar=calendar.name, came=came):
                    self.assertGreaterEqual(allowed, doors)
                    self.assertGreaterEqual(left, doors_left - 0.001)
            earlier.unlink()

    def _time_left(self, stay):
        allowed, earlier = stay._allowed_and_earlier_hours()
        return allowed - earlier

    def test_the_doors_alone_know_who_came_late_for_the_night(self):
        """With no daily figures, in at 00:10 on a night 22-6 is of that night."""
        self.worker.resource_calendar_id = self._weekly_calendar(
            "Night on two rows",
            {"0123": (*END_OF_THE_NIGHT, *TONIGHT), "4": END_OF_THE_NIGHT},
            hours_per_day=8.0,
        )
        stay = self._stay(self._on(1, 0, 10))
        with self._judged_by_the_clock():
            self.assertEqual(stay._end_of_the_schedule_ahead(), self._on(1, 6))
            self.assertAlmostEqual(stay._scheduled_day()[0], 8.0, 6)

    def test_the_judgement_of_the_doors_is_asked_for_whole(self):
        """What no limit goes below is what the doors say with no daily figures."""
        nights = {"0123": (*END_OF_THE_NIGHT, *TONIGHT), "4": END_OF_THE_NIGHT}
        for calendar in (
            self.shifts,
            self.round,
            self._in_shifts("Nights in shifts", nights),
            self._weekly_calendar("Nights", nights, hours_per_day=8.0),
            # At 21:20 nearer the night than the afternoon still going on.
            self._in_shifts(
                "Half an hour between",
                {
                    "01234": (
                        *END_OF_THE_NIGHT,
                        ("morning", 6.0, 14.0),
                        ("afternoon", 14.5, 21.5),
                        *TONIGHT,
                    )
                },
            ),
        ):
            self.worker.resource_calendar_id = calendar
            earlier = self._stay(self._on(0, 23, 50), self._on(1, 0, 5))
            for came in (
                (1, 0, 10),
                (1, 5, 50),
                (1, 12),
                (1, 21, 20),
                (1, 22, 5),
                (1, 23, 50),
            ):
                stay = self.env["hr.attendance"].new(
                    {"employee_id": self.worker.id, "check_in": self._on(*came)}
                )
                asked = stay.with_context(**{JUDGED_BY_THE_CLOCK: True})
                told = asked._allowed_and_earlier_hours()
                with self._judged_by_the_clock():
                    doors = stay._allowed_and_earlier_hours()
                with self.subTest(calendar=calendar.name, came=came):
                    self.assertEqual(told, doors)
            earlier.unlink()

    def test_a_night_of_going_out_and_in_is_one_night(self):
        """Back at 03:15, nearer the morning shift: still on the night they are on."""
        self.worker.resource_calendar_id = self.round
        for came, left in (
            ((0, 22), (1, 0, 15)),
            ((1, 0, 30), (1, 3)),
            ((1, 3, 15), (1, 4)),
            ((1, 4, 15), (1, 6)),
        ):
            stay = self._stay(self._on(*came), self._on(*left))
            self.assertEqual(self.worker._working_day_of(stay.check_in), MONDAY)
        self.assertAlmostEqual(self._row(0).actual_work_time, 7.25, 2)

    def test_the_closed_ones_are_judged_alike_together_and_alone(self):
        """In at 23:50 on a short Monday for a long Tuesday, and the other way round."""
        long, short = (*FROM_MIDNIGHT, ("afternoon", 8.0, 16.0)), FROM_MIDNIGHT
        self.worker.resource_calendar_id = self._in_shifts(
            "Long and short", {"02": short, "134": long}
        )
        self._weekly_calendar(
            "Short", {"01234": (("morning", 8.0, 10.0),)}, hours_per_day=2.0
        )
        stays = self.env["hr.attendance"]
        # 17 hours each: over the limit of the short day (10), not of the long (18).
        for came in ((0, 23, 50), (1, 23, 50), (6, 23, 50), (9, 0, 5)):
            start = self._on(*came)
            stays |= self._stay(start, start + timedelta(hours=17))
        too_long = stays.filtered(lambda stay: stay.stay_is_not_credible())
        self.assertEqual(
            too_long.mapped("check_in"), [self._on(6, 23, 50), self._on(9, 0, 5)]
        )
        for order in (stays, stays.sorted("check_in", reverse=True)):
            closed = [(s.id, s.employee_id.id, s.check_in, s.check_out) for s in order]
            self.assertEqual(
                self.env["hr.attendance"]._closed_too_late(closed), too_long
            )

    def test_an_exit_long_after_is_credited_as_before(self):
        """Out 28 hours after they came, at a door: a day of 24 hours, not a shift."""
        for calendar, came in (
            (self.shifts, (1, 0, 2)),
            (self.shifts, (1, 8)),
            (self.round, (0, 22)),
        ):
            with self.subTest(calendar=calendar.name, came=came):
                self.worker.resource_calendar_id = calendar
                start = self._on(*came)
                stay = self._stay(start, start + timedelta(hours=28))
                self._checked_at(8, 12)
                self.assertTrue(stay.forgotten_badge)
                # Core's rows end a microsecond before midnight.
                self.assertAlmostEqual(
                    stay.check_out,
                    start + timedelta(hours=24),
                    delta=timedelta(seconds=1),
                )
                stay.unlink()

    def test_a_forgotten_exit_is_worth_the_shift_they_came_for(self):
        """Nobody comes again: the task credits one shift, never the next one too."""
        for calendar, stays, end in (
            (self.shifts, [((1, 0, 2), None)], (1, 8)),
            (self.shifts, [((1, 7, 50), None)], (1, 16)),
            (self.shifts, [((1, 8), None)], (1, 16)),
            (self.shifts, [((1, 16), None)], (2, 0)),
            (self.round, [((0, 14), None)], (0, 22)),
            (self.round, [((0, 21, 50), None)], (1, 6)),
            (self.round, [((0, 22), None)], (1, 6)),
            (self.round, [((-1, 22), None)], (0, 6)),
            (self.round, [((1, 0, 10), None)], (1, 6)),
            # Nearer six in the morning than ten in the evening.
            (self.round, [((1, 2, 30), None)], (1, 14)),
            # One shift is over, and they are back for the next.
            (self.shifts, [((1, 8), (1, 16)), ((1, 16, 30), None)], (2, 0)),
            # Out for a while and back: still the shift they are on.
            (self.shifts, [((0, 23, 50), (1, 4)), ((1, 4, 30), None)], (1, 8)),
            (self.shifts, [((1, 0, 2), (1, 4)), ((1, 4, 30), None)], (1, 8)),
        ):
            with self.subTest(calendar=calendar.name, stays=stays):
                self.worker.resource_calendar_id = calendar
                for came, left in stays:
                    stay = self._stay(self._on(*came), left and self._on(*left))
                self._checked_at(8, 12)
                self.assertEqual(stay.check_out, self._on(*end))
                self.assertTrue(stay.forgotten_badge)
                self._stays(self.worker).unlink()

    def test_whoever_comes_after_the_last_shift_is_credited_as_before(self):
        """NEGATIVE: no shift lies ahead - a working day from the entry."""
        self.worker.resource_calendar_id = self._in_shifts(
            "One shift", {"01234": FROM_MIDNIGHT}
        )
        stay = self._stay(self._on(1, 10))
        self._checked_at(1, 21)
        self.assertEqual(stay.check_out, self._on(1, 18))

    def test_early_for_the_morning_is_not_of_the_night_before(self):
        """22-6 and a morning from 06:15: in at 05:50 and forgotten, until 14:15."""
        self.worker.resource_calendar_id = self._in_shifts(
            "A quarter between",
            {"01234": (*END_OF_THE_NIGHT, ("morning", 6.25, 14.25), *TONIGHT)},
        )
        stay = self._stay(self._on(1, 5, 50))
        self._checked_at(2, 12)
        self.assertEqual(stay.check_out, self._on(1, 14, 15))
        self.assertAlmostEqual(self._row(1).actual_work_time, 8.0, 2)

    # What it costs

    def _asked(self, question):
        self.env.flush_all()
        self.env.invalidate_all()
        before = self.env.cr.sql_log_count
        question()
        return self.env.cr.sql_log_count - before

    def test_a_night_of_many_stays_asks_in_step_with_them(self):
        """Out and in again all night: each five more stays ask about as many more."""
        self.worker.resource_calendar_id = self.round
        starts = [self._on(0, 22) + timedelta(minutes=20 * n) for n in range(22)]
        asked = []
        # From 01:20 on, so that every one added is after midnight.
        for first, last in ((0, 11), (11, 16), (16, 21)):
            for start in starts[first:last]:
                self._stay(start, start + timedelta(minutes=15))

            def question(back=starts[last]):
                # Back once more, and still inside.
                again = self.env["hr.attendance"].new(
                    {"employee_id": self.worker.id, "check_in": back}
                )
                again._allowed_and_earlier_hours()

            self._asked(question)
            asked.append(self._asked(question))
        eleven, sixteen, twenty_one = asked
        self.assertLessEqual(twenty_one - sixteen, sixteen - eleven, asked)

    def test_days_of_long_stays_ask_in_step_with_them(self):
        """Twenty stays of over an hour, five a night."""
        self.worker.resource_calendar_id = self.round
        asked = []
        for night in range(4):
            for n in range(5):
                start = self._on(night, 22) + timedelta(minutes=90 * n)
                self._stay(start, start + timedelta(minutes=70))

            def question():
                for stay in self._stays(self.worker):
                    stay.stay_is_not_credible()

            self._asked(question)
            asked.append(self._asked(question))
        steps = [after - before for before, after in pairwise(asked)]
        self.assertLessEqual(max(steps), min(steps), asked)


@tagged("post_install", "-at_install", "attendance_night", "rfid_forgotten_day")
class TestTheNextEntryEndsAForgottenShift(RoundTheClockCase):
    def _assert_the_doors_say(self, passages, told):
        """Read as they happen, and by the rebuild afterwards.

        :param passages: (way, moment) in order
        :param told: (came, left, forgotten) of each stay
        """
        self.env["hr.rfid.event.user"].search(
            [("employee_id", "=", self.worker.id)]
        ).unlink()
        self._stays(self.worker).unlink()
        for way, moment in passages:
            {"in": self._in, "out": self._out}[way](self._on(*moment), self.worker)
        told = [
            (self._on(*came), self._on(*left), forgotten)
            for came, left, forgotten in told
        ]
        self.assertEqual(self._story(self.worker), told)

        self.worker.recalc_attendance(
            MONDAY - timedelta(days=1), MONDAY + timedelta(days=4)
        )

        self.assertEqual(self._story(self.worker), told, "after the rebuild")

    def test_the_next_evening_begins_another_shift(self):
        """Forgotten on Tuesday morning, in again at 23:50 for Wednesday."""
        settled = ((0, 23, 50), (1, 8), True)
        wednesday = ((1, 23, 50), (2, 8), False)
        again = [("in", (0, 23, 50)), ("in", (1, 23, 50)), ("out", (2, 8))]
        for before in (
            [],
            [((0, 0, 2), (0, 8))],
            [((-1, 23, 50), (0, 8))],
            [((0, 8), (0, 16))],
        ):
            with self.subTest(before=before):
                passages = [
                    passage
                    for came, left in before
                    for passage in (("in", came), ("out", left))
                ]
                self._assert_the_doors_say(
                    [*passages, *again],
                    [
                        *((came, left, False) for came, left in before),
                        settled,
                        wednesday,
                    ],
                )
        self.assertAlmostEqual(self._row(1).actual_work_time, 8.0, 2)
        self.assertAlmostEqual(self._row(2).actual_work_time, 8.0, 2)
        self.assertEqual(self._row(1).overtime, 0)

    def test_whoever_came_on_time_and_forgot(self):
        self._assert_the_doors_say(
            [("in", (1, 0, 2)), ("in", (1, 23, 50)), ("out", (2, 8))],
            [((1, 0, 2), (1, 8), True), ((1, 23, 50), (2, 8), False)],
        )

    def test_a_forgotten_night(self):
        """On 22-6: ten to ten the next evening is another night."""
        self.worker.resource_calendar_id = self.round
        self._assert_the_doors_say(
            [("in", (0, 22)), ("in", (1, 21, 50)), ("out", (2, 6))],
            [((0, 22), (1, 6), True), ((1, 21, 50), (2, 6), False)],
        )

    def test_two_shifts_with_a_pause_between(self):
        """0-8 and 16-24: at 23:50 nobody has been there since midnight."""
        self.worker.resource_calendar_id = self._in_shifts(
            "Two shifts", {"01234": (*FROM_MIDNIGHT, *EVENING)}
        )
        self._assert_the_doors_say(
            [("in", (1, 0, 2)), ("in", (1, 23, 50)), ("out", (2, 8))],
            [((1, 0, 2), (1, 8), True), ((1, 23, 50), (2, 8), False)],
        )

    def test_an_inner_door_ends_nothing(self):
        """NEGATIVE: on one shift or two in a row, whoever passes a door stays in."""
        for calendar, came, inner, left in (
            (self.shifts, (1, 16), (1, 23, 50), (2, 0, 5)),
            (self.shifts, (1, 8), (1, 23, 50), (2, 0)),
            (self.shifts, (1, 0, 2), (1, 8, 30), (1, 16)),
            (self.shifts, (0, 23, 50), (1, 15, 30), (1, 16)),
            (self.shifts, (1, 16), (2, 7, 30), (2, 8)),
            (self.shifts, (1, 8), (2, 0, 10), (2, 0, 20)),
            (self.round, (0, 22), (1, 13, 30), (1, 14)),
            (self.round, (0, 14), (1, 5, 50), (1, 6)),
            (self.round, (-1, 22), (0, 13, 50), (0, 14)),
        ):
            with self.subTest(calendar=calendar.name, came=came, inner=inner):
                self.worker.resource_calendar_id = calendar
                self._assert_the_doors_say(
                    [("in", came), ("in", inner), ("out", left)],
                    [(came, left, False)],
                )

    def test_a_day_off_has_no_shift_to_be_over(self):
        """NEGATIVE: on Saturday evening until Sunday."""
        self._assert_the_doors_say(
            [("in", (5, 20)), ("in", (6, 0, 10)), ("out", (6, 1))],
            [((5, 20), (6, 1), False)],
        )

    def test_only_where_the_rows_are_shifts(self):
        """NEGATIVE: the same hours as one long day - still inside, as before."""
        self.worker.resource_calendar_id = self._weekly_calendar(
            "One long day", {"01234": THREE_SHIFTS}, hours_per_day=24.0
        )
        self._assert_the_doors_say(
            [("in", (1, 0, 2)), ("in", (2, 0, 10)), ("out", (2, 0, 30))],
            [((1, 0, 2), (2, 0, 30), False)],
        )

    def test_nothing_is_settled_with_automatic_check_out_off(self):
        """NEGATIVE: without it no stay is called forgotten."""
        self.company.auto_check_out = False
        self._assert_the_doors_say(
            [("in", (0, 23, 50)), ("in", (1, 23, 50)), ("out", (2, 8))],
            [((0, 23, 50), (2, 8), False)],
        )

    def test_the_tolerance_is_given_after_the_second_shift(self):
        """Two shifts until midnight: with an hour, 00:50 is in time and 01:10 is not."""
        self.company.auto_check_out_tolerance = 1.0
        stay = self._stay(self._on(1, 8))
        self.assertFalse(stay._is_left_behind_by(self._on(2, 0, 50)))
        self.assertTrue(stay._is_left_behind_by(self._on(2, 1, 10)))

    def test_a_schedule_that_changes_at_the_midnight(self):
        """The second shift is read from the schedule of its own day, also one
        whose rows are no shifts."""
        self.worker.contract_date_start = MONDAY - timedelta(days=60)
        self.worker.version_id.date_version = MONDAY - timedelta(days=60)
        office = self._weekly_calendar(
            "Office", {"01234": (("morning", 9.0, 17.0),)}, hours_per_day=8.0
        )
        early = self._weekly_calendar(
            "Early", {"01234": FROM_MIDNIGHT}, hours_per_day=8.0
        )
        version = self.worker.create_version(
            {
                "date_version": MONDAY + timedelta(days=2),
                "resource_calendar_id": office.id,
            }
        )
        stay = self._stay(self._on(1, 16))
        self.assertFalse(stay._is_left_behind_by(self._on(2, 1, 50)))
        self.assertTrue(stay._is_left_behind_by(self._on(2, 2, 10)))
        version.resource_calendar_id = early
        self.assertFalse(stay._is_left_behind_by(self._on(2, 7, 50)))
        self.assertTrue(stay._is_left_behind_by(self._on(2, 10, 10)))

    def test_a_day_of_one_shift_has_no_shifts_to_come_for(self):
        """NEGATIVE: the hours before and after the break are one day's."""
        self.worker.resource_calendar_id = self._weekly_calendar(
            "Split day",
            {"01234": (("morning", 8.0, 12.0), ("afternoon", 13.0, 17.0))},
            hours_per_day=8.0,
        )
        self.assertIsNone(self.worker._there_at_the_latest(self._on(1, 8)))


@tagged("post_install", "-at_install", "attendance_night", "rfid_forgotten_day")
class TestABadgedExitWithAContract(TestABadgedExitIsPaidWhole):
    """All of it once more for a person with a contract."""

    with_a_contract = True
    allow_inherited_tests_method = True


@tagged("post_install", "-at_install", "attendance_night", "rfid_forgotten_day")
class TestTheNextEntryWithAContract(TestTheNextEntryEndsAForgottenShift):
    """All of it once more for a person with a contract."""

    with_a_contract = True
    allow_inherited_tests_method = True
