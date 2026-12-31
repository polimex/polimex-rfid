# Copyright 2026 Polimex Holding Ltd.
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
"""The number of days events are kept, as it is written on the screen."""

from datetime import timedelta

from odoo import fields
from odoo.tests.common import TransactionCase, tagged


@tagged("post_install", "-at_install", "rfid", "rfid_events")
class TestTheDaysEventsAreKept(TransactionCase):
    def setUp(self):
        super().setUp()
        self.module = self.env["hr.rfid.webstack"].create(
            {"name": "Gate", "serial": "470461", "tz": "UTC"}
        )

    def _write_the_days(self, days):
        self.env["res.config.settings"].create({"event_lifetime": days}).execute()
        return self.env["res.config.settings"].create({}).event_lifetime

    def _events(self, days, count=1):
        when = fields.Datetime.now() - timedelta(days=days)
        return self.env["hr.rfid.event.system"].create(
            [
                {
                    "webstack_id": self.module.id,
                    "timestamp": when,
                    "error_description": str(n),
                }
                for n in range(count)
            ]
        )

    def _clean(self):
        self.env["hr.rfid.event.system"]._gc_events_life()

    def test_0_stays_on_the_screen_and_keeps_all_events(self):
        self.assertEqual(self._write_the_days(0), 0)
        # The next save of the settings, about something else, and an update.
        self.env["res.config.settings"].create({}).execute()
        self.assertEqual(
            self.env["ir.config_parameter"].get_param("hr_rfid.event_lifetime"), "0"
        )
        event = self._events(4000)
        self._clean()
        self.assertTrue(event.exists())

    def test_a_number_keeps_the_events_of_so_many_days(self):
        self.assertEqual(self._write_the_days(30), 30)
        old, new = self._events(31, count=1001), self._events(29)
        self._clean()
        self.assertFalse(old.exists())
        self.assertTrue(new.exists())

    def test_an_event_repeated_lately_stays(self):
        self._write_the_days(30)
        repeated, over = self._events(40, count=2)
        now = fields.Datetime.now()
        repeated.last_occurrence = now - timedelta(days=1)
        over.last_occurrence = now - timedelta(days=39)
        self._clean()
        self.assertTrue(repeated.exists())
        self.assertFalse(over.exists())

    def test_passages_are_kept_as_long_as_the_other_events(self):
        controller = self.env["hr.rfid.ctrl"].create(
            {
                "name": "Gate",
                "ctrl_id": 1,
                "hw_version": "11",
                "webstack_id": self.module.id,
            }
        )
        reader = self.env["hr.rfid.reader"].create(
            {
                "name": "In",
                "number": 1,
                "reader_type": "0",
                "controller_id": controller.id,
            }
        )
        now = fields.Datetime.now()
        old, new = self.env["hr.rfid.event.user"].create(
            [
                {
                    "reader_id": reader.id,
                    "ctrl_addr": 1,
                    "event_action": "1",
                    "event_time": now - timedelta(days=days),
                }
                for days in (31, 29)
            ]
        )
        self._write_the_days(0)
        self.env["hr.rfid.event.user"]._gc_user_events_life()
        self.assertTrue(old.exists())
        self._write_the_days(30)
        self.env["hr.rfid.event.user"]._gc_user_events_life()
        self.assertFalse(old.exists())
        self.assertTrue(new.exists())
