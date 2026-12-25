# Copyright 2026 Polimex Holding Ltd.
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
"""Core's mark of a missed day is never taken for the person's last stay.

The mark is an attendance of one second at the midnight of the missed day. A
zone that looked for "the last stay" found it and stretched it to this moment:
somebody who never came was at work for more than a day.
"""

from datetime import timedelta

from odoo.tests.common import tagged

from .test_why_not_counted import AZoneThatCountsAttendance


@tagged("post_install", "-at_install", "rfid_attendance_zone", "rfid_missed_day")
class TestAMissedDayIsNoStay(AZoneThatCountsAttendance):
    def _missed(self, midnight):
        return (
            self.env["hr.attendance"]
            .with_context(no_validity_check=True)
            .create(
                {
                    "employee_id": self.employee.id,
                    "check_in": midnight,
                    "check_out": midnight + timedelta(seconds=1),
                    "in_mode": "technical",
                    "out_mode": "technical",
                }
            )
        )

    def _empty_the_zone(self):
        self.zone.overwrite_check_out = True
        self.zone.employee_ids = self.employee
        self.zone.clear_employees()

    def test_a_zone_emptied_by_hand_leaves_the_mark_alone(self):
        stay = self._came_and_left(self.morning - timedelta(days=1))
        left = stay.check_out
        mark = self._missed(self.morning - timedelta(hours=6))

        self._empty_the_zone()

        self.assertEqual(mark.check_out - mark.check_in, timedelta(seconds=1))
        self.assertEqual(stay.check_out, left, "nor is the stay before it stretched")

    def test_a_zone_emptied_by_hand_still_moves_the_last_exit(self):
        """NEGATIVE: with no missed day since, the last stay ends now."""
        stay = self._came_and_left(self.morning)
        left = stay.check_out

        self._empty_the_zone()

        self.assertGreater(stay.check_out, left)

    def test_an_entry_does_not_move_the_stay_because_of_the_mark(self):
        """On the night shift since eleven; the mark is put at midnight, and at
        one o'clock the person comes back through the door."""
        self.zone.overwrite_check_in = True
        eleven = self.morning - timedelta(hours=7)
        self._passage(self.reader_in, eleven)
        stay = self._attendance_of()
        self._missed(eleven + timedelta(hours=1))

        again = self._passage(self.reader_in, eleven + timedelta(hours=2))

        self.assertEqual(stay.check_in, eleven)
        self.assertEqual(again.no_attendance_reason, "already_inside")

    def _came_and_left(self, morning):
        self._passage(self.reader_in, morning)
        self._passage(self.reader_out, morning + timedelta(hours=8))
        return self._attendance_of()
