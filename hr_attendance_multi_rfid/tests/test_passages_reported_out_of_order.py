"""Passages reported out of order tell the same day as passages in order.

A module sends what it has gathered in one batch, and the batch does not
always come in the order things happened; a module that was off line sends
it minutes or hours later. Somebody who badged in at one door and, seconds
later, at the next one had the second entry recorded first - and the first
one, coming after it, found no stay that began before it and opened a
second. Two stays of the same person, overlapping to the second, each closed
by the automatic check-out: the day counted twice (hundreds of such pairs on
one installation).

What is promised:

- the attendance of a person is what their passages say read in the order
  they HAPPENED, whichever order they were reported in;
- so two entries of one visit are one stay, beginning at the earlier one,
  and the passage that turned out to be the second says "already inside";
- a morning reported after the afternoon has begun is a morning and an
  afternoon, not one long stay and not a lost afternoon;
- an entry of the day before, reported late, is that day's and does not
  stretch today's stay back over the night;
- what a person entered by hand is not touched by any of it;
- passages reported in order are read one by one, as they always were.
"""

from datetime import timedelta
from unittest.mock import patch

from odoo import fields
from odoo.exceptions import AccessError, UserError
from odoo.tests.common import tagged
from odoo.tools import mute_logger

from .test_a_new_entry_after_a_forgotten_badge import ForgottenBadgeCase


@tagged("post_install", "-at_install", "rfid_attendance", "rfid_out_of_order")
class TestPassagesReportedOutOfOrder(ForgottenBadgeCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        # Late news is worked out as it arrives only for the last few days,
        # so these days are recent ones.
        cls.monday = (fields.Datetime.now() - timedelta(days=3)).replace(
            hour=0, minute=0, second=0, microsecond=0
        )
        cls.tuesday = cls.monday + timedelta(days=1)
        cls.wednesday = cls.monday + timedelta(days=2)

    def _spans(self, employee=None):
        return [(s.check_in, s.check_out) for s in self._stays(employee)]

    def _replays(self):
        """Every replay of a person's days from here on, counted."""
        Employee = type(self.env["hr.employee"])
        return patch.object(
            Employee,
            "_recalc_attendance_one",
            autospec=True,
            side_effect=Employee._recalc_attendance_one,
        )

    def test_two_entries_seconds_apart_reported_backwards_are_one_stay(self):
        first = self.at(self.monday, 8)
        second = self.at(self.monday, 8.001)

        late = self._in(second)
        early = self._in(first)

        self.assertEqual(self._spans(), [(first, False)], self._story())
        self.assertEqual(early.in_or_out, "in")
        self.assertEqual(late.no_attendance_reason, "already_inside")
        self._assert_the_doors_tell_one_story()

    def test_an_entry_hours_earlier_that_day_becomes_the_start(self):
        self._in(self.at(self.monday, 11))
        self._in(self.at(self.monday, 8))

        self.assertEqual(self._spans(), [(self.at(self.monday, 8), False)])
        self._assert_the_doors_tell_one_story()

    def test_the_exit_then_closes_that_one_stay(self):
        self._in(self.at(self.monday, 8.001))
        self._in(self.at(self.monday, 8))
        self._out(self.at(self.monday, 17))

        self.assertEqual(
            self._spans(), [(self.at(self.monday, 8), self.at(self.monday, 17))]
        )
        self._assert_the_doors_tell_one_story()

    def test_a_morning_reported_after_the_afternoon_began(self):
        """The module at the morning door was off line until after lunch."""
        afternoon = self._in(self.at(self.monday, 13))
        self._in(self.at(self.monday, 8))
        self._out(self.at(self.monday, 12))

        self.assertEqual(
            self._spans(),
            [
                (self.at(self.monday, 8), self.at(self.monday, 12)),
                (self.at(self.monday, 13), False),
            ],
            self._story(),
        )
        self.assertEqual(afternoon.in_or_out, "in")
        self._assert_the_doors_tell_one_story()

    def test_an_exit_reported_after_the_next_entry(self):
        """Only the exit is late: the afternoon entry read 'already inside'."""
        self._in(self.at(self.monday, 8))
        afternoon = self._in(self.at(self.monday, 13))
        self.assertEqual(afternoon.no_attendance_reason, "already_inside")

        self._out(self.at(self.monday, 12))

        self.assertEqual(
            self._spans(),
            [
                (self.at(self.monday, 8), self.at(self.monday, 12)),
                (self.at(self.monday, 13), False),
            ],
            self._story(),
        )
        self.assertEqual(afternoon.in_or_out, "in")
        self._assert_the_doors_tell_one_story()

    def test_an_entry_of_the_day_before_does_not_stretch_today(self):
        """NEGATIVE: late news of yesterday is yesterday's, not today's start."""
        self._in(self.at(self.tuesday, 8))
        self._in(self.at(self.monday, 8))

        stays = self._stays()
        self.assertEqual(len(stays), 2, self._story())
        self.assertEqual(stays[1].check_in, self.at(self.tuesday, 8))
        self.assertFalse(stays[1].check_out, "today's stay was closed")
        self.assertTrue(stays[0].check_out, "yesterday's stay was left open")
        self.assertLessEqual(
            stays[0].check_out, stays[1].check_in, "the two stays overlap"
        )
        self._assert_the_doors_tell_one_story()

    def test_what_a_person_entered_by_hand_is_not_touched(self):
        typed = self._typed_stay(self.at(self.monday, 8), self.at(self.monday, 17))
        self._in(self.at(self.tuesday, 8))

        late = self._in(self.at(self.monday, 9))

        self.assertTrue(typed.exists())
        self.assertEqual(
            self._spans(),
            [
                (self.at(self.monday, 8), self.at(self.monday, 17)),
                (self.at(self.tuesday, 8), False),
            ],
            self._story(),
        )
        self.assertEqual(late.no_attendance_reason, "manual_record")

    def test_somebody_else_is_left_alone(self):
        other = self._person("Punctual Worker")
        self._in(self.at(self.monday, 8), other)
        self._out(self.at(self.monday, 17), other)
        theirs = self._stays(other)

        self._in(self.at(self.monday, 11))
        self._in(self.at(self.monday, 8))

        self.assertEqual(self._stays(other), theirs)
        self.assertTrue(theirs.exists())

    def test_passages_in_order_are_read_one_by_one(self):
        """NEGATIVE: the ordinary day replays nothing."""
        with self._replays() as replayed:
            self._in(self.at(self.monday, 8))
            again = self._in(self.at(self.monday, 8.001))
            self._out(self.at(self.monday, 17))
            self._in(self.at(self.tuesday, 8))

        replayed.assert_not_called()
        self.assertEqual(again.no_attendance_reason, "already_inside")
        self.assertEqual(
            self._spans(),
            [
                (self.at(self.monday, 8), self.at(self.monday, 17)),
                (self.at(self.tuesday, 8), False),
            ],
        )

    def test_news_older_than_the_limit_is_read_on_its_own(self):
        """NEGATIVE: weeks are not worked out again for one old passage."""
        self._in(self.at(self.tuesday, 8))
        Zone = type(self.env["hr.rfid.zone"])
        with patch.object(Zone, "_late_passage_replay_days", 1), self._replays() as replayed:
            late = self._in(self.at(self.monday, 8))

        replayed.assert_not_called()
        self.assertEqual(late.in_or_out, "in")
        self.assertEqual(len(self._stays()), 2, self._story())

    def test_days_that_may_not_be_rebuilt_are_not_replayed(self):
        """NEGATIVE: an add-on that forbids the rebuild is obeyed here too."""
        self._in(self.at(self.tuesday, 8))
        today = self._stays()
        Employee = type(self.env["hr.employee"])
        with patch.object(
            Employee,
            "_check_recalc_allowed",
            autospec=True,
            side_effect=UserError("brought over from another system"),
        ), self._replays() as replayed:
            late = self._in(self.at(self.monday, 8))

        replayed.assert_not_called()
        self.assertEqual(late.in_or_out, "in")
        self.assertTrue(today.exists())
        self.assertEqual(today.check_in, self.at(self.tuesday, 8))

    def test_a_break_in_a_night_shift_reported_late_splits_it(self):
        """The stay began the evening before: the replay begins there too."""
        self._in(self.at(self.monday, 22))
        self._out(self.at(self.tuesday, 6))

        self._out(self.at(self.tuesday, 2))
        self._in(self.at(self.tuesday, 2.5))

        self.assertEqual(
            self._spans(),
            [
                (self.at(self.monday, 22), self.at(self.tuesday, 2)),
                (self.at(self.tuesday, 2.5), self.at(self.tuesday, 6)),
            ],
            self._story(),
        )
        self._assert_the_doors_tell_one_story()

    def test_the_person_stays_in_the_zone_through_a_replay(self):
        """Closing a stay of the past is not the person leaving now."""
        self._in(self.at(self.monday, 22))
        self._in(self.at(self.tuesday, 6))
        self.assertIn(self.employee, self.zone.employee_ids)

        self._out(self.at(self.tuesday, 5))

        self.assertEqual(
            self._spans(),
            [
                (self.at(self.monday, 22), self.at(self.tuesday, 5)),
                (self.at(self.tuesday, 6), False),
            ],
            self._story(),
        )
        self.assertIn(self.employee, self.zone.employee_ids)

    def test_a_replay_that_fails_does_not_refuse_the_passage(self):
        """NEGATIVE: old data never costs the door its passage."""
        self._in(self.at(self.tuesday, 8))
        before = self._story()
        Employee = type(self.env["hr.employee"])
        with patch.object(
            Employee,
            "_recalc_attendance_one",
            autospec=True,
            side_effect=ValueError("Expected singleton"),
        ), mute_logger("odoo.addons.hr_attendance_multi_rfid.models.hr_rfid_zone"):
            late = self._in(self.at(self.monday, 8))

        self.assertTrue(late.exists())
        self.assertEqual(late.in_or_out, "in")
        self.assertEqual(self._story()[1:], before)

    def test_a_refusal_for_another_reason_is_not_taken_for_this_one(self):
        """NEGATIVE: only the add-on's own refusal sends the passage on."""
        self._in(self.at(self.tuesday, 8))
        Employee = type(self.env["hr.employee"])
        with patch.object(
            Employee,
            "_check_recalc_allowed",
            autospec=True,
            side_effect=AccessError("not yours"),
        ), self.assertRaises(AccessError):
            self._in(self.at(self.monday, 8))

    def test_a_passage_stamped_in_the_future_makes_nothing_late(self):
        """NEGATIVE: one clock set ahead does not replay everybody's day."""
        self._in(fields.Datetime.now() + timedelta(days=1))
        with self._replays() as replayed:
            self._in(self.at(self.monday, 8))

        replayed.assert_not_called()

    def test_a_zone_that_moves_the_check_in_is_read_one_by_one(self):
        """NEGATIVE: there a late passage must not move a start that was right."""
        self.zone.overwrite_check_in = True
        self._in(self.at(self.monday, 8))
        self._in(self.at(self.monday, 10))
        with self._replays() as replayed:
            self._out(self.at(self.monday, 9))

        replayed.assert_not_called()
        self.assertEqual(self._stays()[0].check_in, self.at(self.monday, 8))
