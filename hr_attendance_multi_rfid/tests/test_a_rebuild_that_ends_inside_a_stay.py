"""A rebuild that ends while somebody is inside gives the whole night back.

Somebody on the night shift comes in on Monday evening and leaves on Tuesday
morning. A rebuild of Monday removed that night - it began on Monday - and read
the passages of Monday only: the exit of Tuesday morning was never looked at.
The night came back open, with no hours, and stood open under every stay that
followed.

What is promised: whatever began on the rebuilt days ends where the doors say
it ended, also when that is after the last of them, and nothing that began
after them changes.
"""

from datetime import timedelta
from unittest.mock import patch

from odoo import Command, fields
from odoo.tests.common import tagged

from .common import one_door, passage
from .test_a_new_entry_after_a_forgotten_badge import ForgottenBadgeCase


@tagged("post_install", "-at_install", "rfid_attendance_zone", "rfid_rebuild_edges")
class TestARebuildThatEndsInsideAStay(ForgottenBadgeCase):
    def _rebuild_days(self, first, last=None):
        self.employee.recalc_attendance(
            fields.Date.to_date(first), fields.Date.to_date(last or first)
        )

    def _verdicts(self):
        passages = self.env["hr.rfid.event.user"].search(
            [("employee_id", "=", self.employee.id)], order="event_time"
        )
        return [(p.in_or_out, p.no_attendance_reason) for p in passages]

    def _read_otherwise_then(self, passage_of_then):
        """It was read under other settings; its own day was not rebuilt since."""
        passage_of_then._rewrite_no_attendance("not_tracked_here")

    def _assert_a_rebuild_changes_nothing(self, first, last=None):
        live, verdicts = self._story(), self._verdicts()
        self._rebuild_days(first, last)
        self.assertEqual(self._story(), live)
        self.assertEqual(self._verdicts(), verdicts)

    def test_the_night_that_began_on_the_last_day_keeps_its_exit(self):
        self._in(self.at(self.monday, 22))
        self._out(self.at(self.tuesday, 6))

        self._assert_a_rebuild_changes_nothing(self.monday)

        self.assertEqual(
            self._story(),
            [(self.at(self.monday, 22), self.at(self.tuesday, 6), False)],
        )

    def test_a_second_badge_after_midnight_changes_nothing(self):
        """In at eight in the evening, through the door again at one, out at five."""
        self._in(self.at(self.monday, 20))
        self._in(self.at(self.tuesday, 1))
        self._out(self.at(self.tuesday, 5))

        self._assert_a_rebuild_changes_nothing(self.monday)

    def test_a_second_badge_after_the_period_never_moves_the_check_in(self):
        """NEGATIVE: the zone takes the last entry, but only of the days rebuilt.

        Moved to one in the morning, the night would leave the day it was
        rebuilt for and lose its first five hours.
        """
        self.zone.overwrite_check_in = True
        came = self._in(self.at(self.monday, 20))
        again = self._in(self.at(self.tuesday, 1))
        self._out(self.at(self.tuesday, 5))

        self._rebuild_days(self.monday)

        self.assertEqual(
            self._story(),
            [(self.at(self.monday, 20), self.at(self.tuesday, 5), False)],
        )
        self.assertEqual((came.in_or_out, came.no_attendance_reason), ("in", False))
        self.assertEqual(again.no_attendance_reason, "already_inside")

    def test_the_exit_is_found_however_many_passages_come_before_it(self):
        """Read two at a time, the exit is the fourth passage after midnight."""
        self._in(self.at(self.monday, 22))
        for hour in (1, 2, 3):
            self._in(self.at(self.tuesday, hour))
        self._out(self.at(self.tuesday, 6))

        with patch(
            "odoo.addons.hr_attendance_multi_rfid.models.hr_employee"
            ".PASSAGES_READ_ON_AT_A_TIME",
            2,
        ):
            self._assert_a_rebuild_changes_nothing(self.monday)

        self.assertEqual(self._stays().check_out, self.at(self.tuesday, 6))

    def test_one_day_between_two_nights(self):
        """The night before ends on that day, the night after begins on it."""
        self._in(self.at(self.monday, 22))
        self._out(self.at(self.tuesday, 6))
        self._in(self.at(self.tuesday, 22))
        self._out(self.at(self.wednesday, 6))
        self._in(self.at(self.wednesday, 22))
        self._out(self.at(self.wednesday, 24 + 6))
        monday, _tuesday, wednesday = self._stays()
        untouched = [
            (s.id, s.check_in, s.check_out, s.write_date) for s in monday | wednesday
        ]

        self._assert_a_rebuild_changes_nothing(self.tuesday)

        self.assertEqual(
            [
                (s.id, s.check_in, s.check_out, s.write_date)
                for s in (monday | wednesday).exists()
            ],
            untouched,
        )

    def test_two_days_and_the_night_after_them(self):
        self._in(self.at(self.monday, 8))
        self._out(self.at(self.monday, 17))
        self._in(self.at(self.tuesday, 22))
        self._out(self.at(self.wednesday, 6))

        self._assert_a_rebuild_changes_nothing(self.monday, self.tuesday)

    def test_a_night_an_earlier_rebuild_left_open_is_closed(self):
        """What such a rebuild left behind is put right by running it again."""
        self._in(self.at(self.monday, 22))
        leaving = self._out(self.at(self.tuesday, 6))
        live, verdicts = self._story(), self._verdicts()
        self._stays().unlink()
        self._machine_stay(self.at(self.monday, 22), zone=self.zone)
        leaving._rewrite_no_attendance("nothing_to_close")

        self._rebuild_days(self.monday)

        self.assertEqual(self._story(), live)
        self.assertEqual(self._verdicts(), verdicts)

    def test_a_badge_forgotten_on_the_last_day_is_settled_as_the_doors_did(self):
        """Tuesday's entry settles Monday, and Tuesday's own stay is not touched."""
        self._in(self.at(self.monday, 8))
        self._in(self.at(self.tuesday, 8))
        self._out(self.at(self.tuesday, 17))
        tuesday = self._stays()[1]
        before = (tuesday.check_in, tuesday.check_out, tuesday.write_date)

        self._assert_a_rebuild_changes_nothing(self.monday)

        self.assertTrue(self._stays()[0].forgotten_badge)
        self.assertEqual(
            (tuesday.check_in, tuesday.check_out, tuesday.write_date), before
        )

    def test_with_no_automatic_check_out_the_next_exit_ends_it(self):
        """The company set no limit: the doors closed the stay at the next exit."""
        self.company.auto_check_out = False
        self._in(self.at(self.monday, 8))
        self._in(self.at(self.tuesday, 8))
        self._out(self.at(self.tuesday, 16.5))

        self._assert_a_rebuild_changes_nothing(self.monday)

    def test_somebody_who_never_left_stays_inside(self):
        """NEGATIVE: no exit is invented."""
        self._in(self.at(self.monday, 22))

        self._assert_a_rebuild_changes_nothing(self.monday)

        self.assertFalse(self._stays().check_out)

    def test_the_last_exit_after_midnight_still_moves_the_check_out(self):
        """The zone takes the last exit; it came half an hour after midnight."""
        self.zone.overwrite_check_out = True
        self._in(self.at(self.monday, 16))
        self._out(self.at(self.monday, 23.5))
        self._out(self.at(self.tuesday, 0.5))

        self._assert_a_rebuild_changes_nothing(self.monday)

        self.assertEqual(self._stays().check_out, self.at(self.tuesday, 0.5))

    def test_an_exit_after_midnight_that_moves_nothing_keeps_its_reason(self):
        """NEGATIVE: the zone keeps the first exit, on either side of midnight."""
        self._in(self.at(self.monday, 16))
        self._out(self.at(self.monday, 23.5))
        self._read_otherwise_then(self._out(self.at(self.tuesday, 0.5)))

        self._assert_a_rebuild_changes_nothing(self.monday)

        self.assertEqual(self._stays().check_out, self.at(self.monday, 23.5))

    def test_a_later_stay_is_not_run_over(self):
        """NEGATIVE: a stay entered by hand from three o'clock stands.

        The night cannot be closed at six over it; it stays open, as the next
        automatic check-out finds it.
        """
        for typed in (True, False):
            with self.subTest(typed=typed):
                self.env["hr.rfid.event.user"].search(
                    [("employee_id", "=", self.employee.id)]
                ).unlink()
                self._stays().unlink()
                self._in(self.at(self.monday, 22))
                self._stays().unlink()
                later = self._machine_stay(
                    self.at(self.tuesday, 3), self.at(self.tuesday, 7)
                )
                if typed:
                    later.in_mode = "manual"
                before = (later.check_in, later.check_out)
                leaving = self._out(self.at(self.tuesday, 6))
                self._read_otherwise_then(leaving)

                self._rebuild_days(self.monday)

                self.assertEqual(leaving.no_attendance_reason, "not_tracked_here")

                self.assertEqual(
                    self._story(),
                    [(self.at(self.monday, 22), False, False), (*before, False)],
                )

    def test_the_entry_that_began_the_next_stay_is_still_its_entry(self):
        """NEGATIVE: Monday's own entry was not counted then; Tuesday's was."""
        not_counted = self._in(self.at(self.monday, 22))
        self._stays().unlink()
        self._read_otherwise_then(not_counted)
        began = self._in(self.at(self.tuesday, 3))
        self._out(self.at(self.tuesday, 7))
        tuesday = self._stays()
        self.assertEqual((began.in_or_out, began.no_attendance_reason), ("in", False))

        self._rebuild_days(self.monday)

        self.assertEqual((began.in_or_out, began.no_attendance_reason), ("in", False))
        self.assertEqual(
            self._story(),
            [
                (self.at(self.monday, 22), False, False),
                (self.at(self.tuesday, 3), self.at(self.tuesday, 7), False),
            ],
        )
        self.assertEqual(self._stays()[1], tuesday)

    def test_cores_mark_of_a_missed_day_does_not_fail_the_rebuild(self):
        """NEGATIVE: core can keep no stay that runs over its mark at midnight.

        The rebuild of the person goes through; the night stays open for the
        automatic check-out, which ends it at the mark.
        """
        self._in(self.at(self.monday, 22))
        self._out(self.at(self.tuesday, 6))
        self._stays().unlink()
        mark = self._machine_stay(self.tuesday, self.tuesday + timedelta(seconds=1))
        mark.in_mode = "technical"

        self._rebuild_days(self.monday)

        self.assertEqual(
            [(s.check_in, s.check_out) for s in self._stays()],
            [
                (self.at(self.monday, 22), False),
                (self.tuesday, self.tuesday + timedelta(seconds=1)),
            ],
        )

    def test_a_person_who_was_inside_before_the_period_and_after_it(self):
        """In on Monday, badged in again on Tuesday, out on Wednesday."""
        self.company.auto_check_out = False
        self._in(self.at(self.monday, 22))
        self._in(self.at(self.tuesday, 12))
        self._out(self.at(self.wednesday, 6))

        self._assert_a_rebuild_changes_nothing(self.tuesday)

    def test_a_second_exit_on_the_last_day_does_not_end_the_reading(self):
        """Out twice at noon, and the afternoon after it is still there."""
        self._in(self.at(self.monday, 8))
        self._out(self.at(self.monday, 12))
        self._out(self.at(self.monday, 12.1))
        self._in(self.at(self.monday, 13))
        self._out(self.at(self.monday, 17))

        self._assert_a_rebuild_changes_nothing(self.monday)

        self.assertEqual(len(self._stays()), 2)

    def test_with_nobody_inside_the_next_day_is_not_read(self):
        """NEGATIVE: the passages of the next day keep what they say."""
        self._out(self.at(self.monday, 17))
        self._read_otherwise_then(self._out(self.at(self.tuesday, 17)))

        self._assert_a_rebuild_changes_nothing(self.monday)

    def test_a_door_that_does_not_count_for_the_person(self):
        """NEGATIVE: passed in the night, it neither ends the stay nor changes."""
        workshop = self.env["hr.department"].create({"name": "Workshop"})
        door, _reader_in, reader_out = one_door(
            self.env, "Workshop", 8848, 14, tz="UTC"
        )
        self.env["hr.rfid.zone"].create(
            {
                "name": "Workshop Zone",
                "company_id": self.company.id,
                "attendance": True,
                "door_ids": [Command.link(door.id)],
                "permitted_department_ids": [Command.set(workshop.ids)],
            }
        )
        self._in(self.at(self.monday, 22))
        walked_by = passage(self.employee, door, reader_out, self.at(self.tuesday, 1))
        walked_by._rewrite_no_attendance("already_inside")
        self._out(self.at(self.tuesday, 6))

        self._assert_a_rebuild_changes_nothing(self.monday)

        self.assertEqual(self._stays().check_out, self.at(self.tuesday, 6))

    def test_a_passage_with_no_direction(self):
        """A work code that ends nothing, typed twice in the night.

        On the rebuilt day it is named so; after it, it keeps what it says.
        """
        self.reader_in.mode = "03"
        ends_nothing = self.env["hr.rfid.workcode"].create(
            {"name": "End last action", "workcode": "9203", "user_action": "stop"}
        )
        self._in(self.at(self.monday, 22))
        that_day, after_it = (
            self._in(moment)
            for moment in (self.at(self.monday, 23), self.at(self.tuesday, 1))
        )
        (that_day | after_it).workcode_id = ends_nothing
        self._out(self.at(self.tuesday, 6))

        self._rebuild_days(self.monday)

        self.assertEqual(that_day.no_attendance_reason, "direction_unknown")
        self.assertEqual(after_it.no_attendance_reason, "already_inside")
        self.assertEqual(self._stays().check_out, self.at(self.tuesday, 6))

    def test_a_night_entered_by_hand_on_the_last_day_stands(self):
        """NEGATIVE: a passage inside it, after midnight, keeps what it says."""
        self._in(self.at(self.monday, 8))
        self._out(self.at(self.monday, 17))
        self._typed_stay(self.at(self.monday, 22), self.at(self.tuesday, 6))
        self._read_otherwise_then(self._out(self.at(self.tuesday, 1)))

        self._assert_a_rebuild_changes_nothing(self.monday)
