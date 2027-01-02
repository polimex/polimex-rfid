# Part of Polimex Modules. See LICENSE file for full copyright and licensing details.
"""An event is written down for the moment it happened, and is never lost.

A controller reports by the clock on the wall. An event kept in a module over
the night the clocks change is reported by the clock of its own day, not by
that of the day it arrives.

What is promised:

- a passage of last week keeps its hour whatever the clocks did since;
- an hour that comes twice in autumn is read by one rule;
- an alarm line switched by a card nobody knows is in the log of the controller.
"""

from datetime import datetime

from freezegun import freeze_time

from odoo.tests.common import TransactionCase, tagged

SOFIA = "Europe/Sofia"


@tagged("post_install", "-at_install", "rfid", "rfid_event_time")
class TestAnEventIsKeptWithItsOwnTime(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env = cls.env(context=dict(cls.env.context, lang="en_US"))
        cls.module = cls.env["hr.rfid.webstack"].create(
            {
                "name": "Clock WS",
                "serial": "234814",
                "key": "A1B2",
                "version": "1.50",
                "tz": SOFIA,
            }
        )

    def _happened(self, date, time, received, tz=SOFIA):
        self.module.tz = tz
        with freeze_time(received):
            written = datetime.strptime(date, "%Y-%m-%d").strftime(
                self.module.time_format.split(" ")[0]
            )
            return self.module.get_ws_time_str({"date": written, "time": time})

    def test_a_passage_from_before_the_clocks_changed_keeps_its_hour(self):
        """25.10.2026: back at 04:00. 28.03.2027: forward at 03:00."""
        for date, received, kept in (
            ("2026-10-24", "2026-10-26 07:00:00", "2026-10-24 06:00:00"),
            ("2026-10-26", "2026-10-26 07:00:00", "2026-10-26 07:00:00"),
            ("2027-03-27", "2027-03-29 07:00:00", "2027-03-27 07:00:00"),
            ("2027-03-29", "2027-03-29 07:00:00", "2027-03-29 06:00:00"),
        ):
            with self.subTest(date=date):
                self.assertEqual(self._happened(date, "09:00:00", received), kept)

    def test_an_hour_that_comes_twice(self):
        """03:30 on 25.10.2026 is 00:30 and again 01:30 UTC. Reported at once,
        the moment of the report tells which. Reported later it is the first:
        a controller out of touch was not told to go back. Its clock may run a
        little ahead: up to 5 minutes from the future it is still the second."""
        for received, kept in (
            ("2026-10-25 00:30:02", "2026-10-25 00:30:00"),
            ("2026-10-25 01:24:59", "2026-10-25 00:30:00"),
            ("2026-10-25 01:25:00", "2026-10-25 01:30:00"),
            ("2026-10-25 01:29:59", "2026-10-25 01:30:00"),
            ("2026-10-25 01:30:00", "2026-10-25 01:30:00"),
            ("2026-10-25 01:30:02", "2026-10-25 01:30:00"),
            ("2026-10-25 02:29:59", "2026-10-25 01:30:00"),
            ("2026-10-25 02:30:01", "2026-10-25 00:30:00"),
            ("2026-10-27 08:00:00", "2026-10-25 00:30:00"),
        ):
            with self.subTest(received=received):
                self.assertEqual(
                    self._happened("2026-10-25", "03:30:00", received), kept
                )

    def test_an_hour_skipped_in_spring_is_the_clock_not_yet_moved(self):
        """03:30 on 28.03.2027 is on no clock but the one still to be set. It is
        so as well when that clock runs a little ahead of ours."""
        for received in ("2027-03-28 01:30:05", "2027-03-28 01:29:30"):
            with self.subTest(received=received):
                self.assertEqual(
                    self._happened("2027-03-28", "03:30:00", received),
                    "2027-03-28 01:30:00",
                )

    def test_a_module_with_a_clock_that_never_changes_is_read_as_before(self):
        for tz, kept in (
            ("Etc/GMT-2", "07:00:00"),
            ("UTC", "09:00:00"),
            (False, "09:00:00"),
            ("Asia/Kolkata", "03:30:00"),
        ):
            for received in ("2026-10-26 09:30:00", "2026-07-26 09:30:00"):
                with self.subTest(tz=tz, received=received):
                    self.assertEqual(
                        self._happened("2026-07-01", "09:00:00", received, tz),
                        "2026-07-01 " + kept,
                    )

    # ------------------------------------------------------------------
    # Event 35: an alarm line armed or disarmed by a card
    # ------------------------------------------------------------------
    def _ctrl_with_a_line(self, line_number=1):
        ctrl = self.env["hr.rfid.ctrl"].create(
            {
                "name": "Alarm controller",
                "ctrl_id": 14,
                "webstack_id": self.module.id,
                "hw_version": "11",
                "sw_version": "746",
                "mode": 1,
                "readers": 2,
                "alarm_lines": 1,
                "alarm_line_states": "44000000",
            }
        )
        door = self.env["hr.rfid.door"].create(
            {"name": "Alarm Door", "number": 1, "controller_id": ctrl.id}
        )
        self.env["hr.rfid.reader"].create(
            {
                "name": "Alarm Reader",
                "number": 1,
                "reader_type": "0",
                "controller_id": ctrl.id,
                "door_ids": [(6, 0, door.ids)],
            }
        )
        self.env["hr.rfid.ctrl.alarm"].create(
            {
                "name": "Alarm Line",
                "line_number": line_number,
                "controller_id": ctrl.id,
                "door_id": door.id,
                "enableAC": True,
                "control_output": 5,
            }
        )
        return ctrl

    def _known_card(self):
        employee = self.env["hr.employee"].create({"name": "Line Employee"})
        return self.env["hr.rfid.card"].create(
            {
                "number": "0012348888",
                "card_input_type": "w34",
                "employee_id": employee.id,
            }
        )

    def test_a_passage_in_the_hour_that_comes_twice_and_the_next_one(self):
        """As the controller reports them, one after the other."""
        ctrl = self._ctrl_with_a_line()
        card = self._known_card()
        for received, clock, event_n in (
            ("2026-10-25 01:30:03", "2026-10-25 03:30:00", 3),
            ("2026-10-25 02:10:03", "2026-10-25 04:10:00", 3),
        ):
            with freeze_time(received):
                self._switched_by(
                    ctrl, card.number, event_n, at=datetime.fromisoformat(clock)
                )

        kept = self.env["hr.rfid.event.user"].search(
            [("card_id", "=", card.id)], order="event_time"
        )
        self.assertEqual(
            [str(moment) for moment in kept.mapped("event_time")],
            ["2026-10-25 01:30:00", "2026-10-25 02:10:00"],
        )

    def test_a_card_nobody_knows_does_not_stop_the_next_event(self):
        ctrl = self._ctrl_with_a_line()
        card = self._known_card()

        self._switched_by(ctrl, "0012349999")
        self._switched_by(ctrl, card.number)

        event = self.env["hr.rfid.event.user"].search([("card_id", "=", card.id)])
        self.assertEqual(event.event_action, "11")

    def _switched_by(self, ctrl, card_number, event_n=35, at=None):
        now = at or self.module._local_now()
        date_format, time_format = self.module.time_format.split(" ")
        self.module._hw_parse_event(
            {
                "convertor": self.module.serial,
                "event": {
                    "bos": 1,
                    "tos": 1,
                    "card": card_number,
                    "cmd": "FA",
                    "err": 0,
                    "date": now.strftime(date_format),
                    "day": 1,
                    "time": now.strftime(time_format),
                    "dt": "0004",
                    "event_n": event_n,
                    "id": ctrl.ctrl_id,
                    "reader": 1,
                },
                "key": self.module.key,
            }
        )
        return self.env["hr.rfid.event.system"].search(
            [("controller_id", "=", ctrl.id)]
        )

    def test_a_line_switched_by_a_card_nobody_knows_is_kept(self):
        ctrl = self._ctrl_with_a_line()

        kept = self._switched_by(ctrl, "0012349999")

        self.assertEqual(kept.event_action, "35")
        self.assertEqual(kept.card_number, "0012349999")
        self.assertEqual(kept.alarm_line_id, ctrl.alarm_line_ids)
        self.assertEqual(kept.door_id, ctrl.door_ids)
        self.assertIn("Could not find the card", kept.error_description)

    def test_a_line_not_set_up_here_is_kept_as_well(self):
        ctrl = self._ctrl_with_a_line(line_number=2)

        kept = self._switched_by(ctrl, "0012349999")

        self.assertEqual((kept.event_action, kept.card_number), ("35", "0012349999"))
        self.assertFalse(kept.alarm_line_id)

    def test_an_alarm_with_no_card_stays_an_event_of_the_system(self):
        ctrl = self._ctrl_with_a_line()

        kept = self._switched_by(ctrl, "0000000000", event_n=34)

        self.assertEqual(
            (kept.event_action, kept.alarm_line_id), ("34", ctrl.alarm_line_ids)
        )
        self.assertNotIn("Could not find the card", kept.error_description)

    def test_a_known_card_is_kept_to_its_owner(self):
        ctrl = self._ctrl_with_a_line(line_number=2)
        card = self._known_card()

        self.assertFalse(self._switched_by(ctrl, card.number))

        event = self.env["hr.rfid.event.user"].search([("card_id", "=", card.id)])
        self.assertEqual(
            (event.employee_id, event.event_action), (card.employee_id, "11")
        )
