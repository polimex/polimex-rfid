"""Another module can tell the person what their passage did to the attendance."""

from datetime import timedelta

from odoo.tests.common import tagged

from .test_why_not_counted import AZoneThatCountsAttendance


@tagged("post_install", "-at_install", "rfid_attendance_reason")
class TestWhatAPassageDidToTheAttendance(AZoneThatCountsAttendance):
    def test_an_entry_an_exit_and_what_was_not_recorded(self):
        for reader, minutes, fact in (
            (self.reader_out, 0, {"recorded": False, "why_not": "nothing_to_close"}),
            (self.reader_in, 10, {"recorded": "in", "why_not": False}),
            (self.reader_in, 20, {"recorded": False, "why_not": "already_inside"}),
            (self.reader_out, 30, {"recorded": "out", "why_not": False}),
        ):
            with self.subTest(minutes=minutes):
                event = self._passage(reader, self.morning + timedelta(minutes=minutes))
                self.assertEqual(event._attendance_fact(), fact)

    def test_nothing_is_said_where_attendance_is_not_counted(self):
        """Also when the direction could not be told."""
        self.zone.attendance = False
        event = self._passage(self.reader_in, self.morning)
        self.assertIsNone(event._attendance_fact())
        event._no_direction()
        self.assertEqual(event.no_attendance_reason, "direction_unknown")
        self.assertIsNone(event._attendance_fact())

    def test_nothing_is_said_of_a_contact_or_of_a_refused_card(self):
        event = self._passage(self.reader_in, self.morning)
        refused = self.env["hr.rfid.event.user"].create(
            {
                "employee_id": self.employee.id,
                "door_id": self.door.id,
                "reader_id": self.reader_in.id,
                "event_time": self.morning + timedelta(minutes=5),
                "event_action": "2",
            }
        )
        self.assertIsNone(refused._attendance_fact())
        event.write(
            {
                "employee_id": False,
                "contact_id": self.env["res.partner"].create({"name": "Visitor"}).id,
            }
        )
        self.assertIsNone(event._attendance_fact())
