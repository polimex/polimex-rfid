# Copyright 2026 Polimex Holding Ltd.
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
"""From a module and from a door the officer opens what has happened there."""

from odoo import fields
from odoo.tests import HttpCase, new_test_user, tagged

from .hardware import one_door


@tagged("post_install", "-at_install", "rfid_tour")
class TestListsOpenFromHardware(HttpCase):
    _registry_readonly_enabled = False

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env["res.lang"]._activate_lang("en_US")
        new_test_user(
            cls.env, "lists_tour_officer", "hr_rfid.hr_rfid_group_officer", lang="en_US"
        )
        new_test_user(
            cls.env, "lists_tour_manager", "hr_rfid.hr_rfid_group_manager", lang="en_US"
        )
        cls.door, cls.reader, _out = one_door(cls.env, "ListTour", 8461, 6)
        cls.module = cls.door.controller_id.webstack_id

    def _something_happened(self):
        self.env["hr.rfid.command"].create(
            {
                "webstack_id": self.module.id,
                "controller_id": self.door.controller_id.id,
                "cmd": "D7",
            }
        )
        now = fields.Datetime.now()
        self.env["hr.rfid.event.system"].create(
            {
                "webstack_id": self.module.id,
                "controller_id": self.door.controller_id.id,
                "door_id": self.door.id,
                "timestamp": now,
                "event_action": "30",
            }
        )
        self.env["hr.rfid.event.user"].create(
            {
                "ctrl_addr": 6,
                "door_id": self.door.id,
                "reader_id": self.reader.id,
                "event_time": now,
                "event_action": "2",
            }
        )

    def test_the_commands_of_a_module_open(self):
        self._something_happened()
        self.start_tour(
            f"/odoo/action-hr_rfid.hr_rfid_webstack_action/{self.module.id}",
            "hr_rfid_module_opens_its_lists_tour",
            login="lists_tour_officer",
        )

    def test_the_events_of_a_door_open(self):
        self._something_happened()
        self.start_tour(
            f"/odoo/action-hr_rfid.hr_rfid_door_action/{self.door.id}",
            "hr_rfid_door_opens_its_events_tour",
            login="lists_tour_officer",
        )

    def test_nothing_is_offered_where_nothing_happened(self):
        self.env["hr.rfid.command"].search(
            [("webstack_id", "=", self.module.id)]
        ).unlink()
        self.start_tour(
            f"/odoo/action-hr_rfid.hr_rfid_webstack_action/{self.module.id}",
            "hr_rfid_new_module_offers_no_lists_tour",
            login="lists_tour_officer",
        )

    def test_the_io_table_opens_from_the_card_of_a_controller(self):
        self.door.controller_id.name = "ListTour Controller"
        self.start_tour(
            "/odoo/action-hr_rfid.hr_rfid_ctrl_action",
            "hr_rfid_io_table_from_the_card_tour",
            login="lists_tour_manager",
        )
