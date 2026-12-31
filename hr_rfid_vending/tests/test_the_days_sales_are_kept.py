# Copyright 2026 Polimex Holding Ltd.
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
"""Sales are kept as many days as the other events."""

from datetime import timedelta

from odoo import fields
from odoo.tests.common import TransactionCase, tagged


@tagged("post_install", "-at_install", "rfid", "rfid_vending")
class TestTheDaysSalesAreKept(TransactionCase):
    def test_old_sales_go_and_0_keeps_them_all(self):
        module = self.env["hr.rfid.webstack"].create(
            {"name": "Canteen", "serial": "470462", "tz": "UTC"}
        )
        machine = self.env["hr.rfid.ctrl"].create(
            {
                "name": "Machine",
                "ctrl_id": 1,
                "hw_version": "16",
                "webstack_id": module.id,
            }
        )
        reader = self.env["hr.rfid.reader"].create(
            {
                "name": "Card",
                "number": 1,
                "reader_type": "0",
                "controller_id": machine.id,
            }
        )
        now = fields.Datetime.now()
        Event = self.env["hr.rfid.vending.event"]
        old, new = Event.create(
            [
                {
                    "controller_id": machine.id,
                    "reader_id": reader.id,
                    "ctrl_addr": 1,
                    "event_action": "47",
                    "event_time": now - timedelta(days=days),
                }
                for days in (31, 29)
            ]
        )
        Settings = self.env["res.config.settings"]
        Settings.create({"event_lifetime": 0}).execute()
        Event._gc_delete_old_vending_events()
        self.assertTrue(old.exists())
        Settings.create({"event_lifetime": 30}).execute()
        Event._gc_delete_old_vending_events()
        self.assertFalse(old.exists())
        self.assertTrue(new.exists())
