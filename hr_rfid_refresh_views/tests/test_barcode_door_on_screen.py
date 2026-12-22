# Copyright 2026 Polimex Holding Ltd.
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
"""The screens follow a door with barcode readers like any other door.

It has no controller, so the company to be told is found through its readers."""

from unittest.mock import patch

from odoo.tests.common import TransactionCase, tagged


@tagged("post_install", "-at_install", "rfid_refresh_views", "rfid_barcode")
class TestTheBarcodeDoorOnTheScreens(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        Company = cls.env["res.company"]
        cls.owner = Company.create({"name": "Screens A", "realtime_refresh": True})
        cls.guest = Company.create({"name": "Screens B", "realtime_refresh": True})
        cls.module = cls.env["hr.rfid.webstack"].create(
            {
                "name": "Barcode",
                "serial": "481601",
                "key": "1A2B",
                "company_id": cls.owner.id,
                "available": "a",
                "active": True,
            }
        )
        cls.door = cls.module._bc_reader(1).door_ids

    def _told(self, model, action):
        """The companies whose screens of this model are refreshed by the action."""
        with patch.object(type(self.env["bus.bus"]), "_sendone") as send:
            action()
        return {
            company
            for call in send.call_args_list
            if call.args and call.args[0] == "polimex.%s" % model
            for company in call.args[2]["company_ids"]
        }

    def _rename(self):
        self.door.name = "Gate %s" % self.door.name

    def _unknown_code(self):
        self.env["hr.rfid.event.system"].create(
            {
                "webstack_id": self.module.id,
                "door_id": self.door.id,
                "timestamp": "2026-11-11 10:00:00",
                "error_description": "Unknown code",
            }
        )

    def _event_with_the_door_only(self):
        self.env["hr.rfid.event.system"].create(
            {
                "door_id": self.door.id,
                "timestamp": "2026-11-11 10:05:00",
                "error_description": "Unknown code",
            }
        )

    def test_the_company_of_the_module_is_told(self):
        self.assertEqual(self._told("hr.rfid.door", self._rename), {self.owner.id})
        for action in (self._unknown_code, self._event_with_the_door_only):
            self.assertEqual(
                self._told("hr.rfid.event.system", action), {self.owner.id}
            )

    def test_so_is_the_company_it_is_shared_with(self):
        self.module.shared_company_ids = [(4, self.guest.id)]
        both = {self.owner.id, self.guest.id}

        self.assertEqual(self._told("hr.rfid.door", self._rename), both)
        for action in (self._unknown_code, self._event_with_the_door_only):
            self.assertEqual(self._told("hr.rfid.event.system", action), both)
