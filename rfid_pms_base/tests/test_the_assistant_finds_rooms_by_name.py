# Copyright 2026 Polimex Holding Ltd.
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
"""An AI assistant finds a room by its name.

A receptionist asks the assistant "which cards open the Sea View Suite?": the
AI connector finds the room by its name.
"""

from odoo.tests.common import TransactionCase, tagged

from odoo.addons.hr_rfid.tests.common import assert_found_by_name, create_door


@tagged("post_install", "-at_install")
class TestTheAssistantFindsRoomsByName(TransactionCase):
    def test_a_room_is_found_by_its_name(self):
        door = create_door(self.env, "Sea View Suite Door", "ROOM00001", 95, 9501)
        room = self.env["rfid_pms_base.room"].create(
            {
                "name": "Sea View Suite",
                "number": 905,
                "door_id": door.id,
                "access_group_id": self.env["hr.rfid.access.group"]
                .create({"name": "Sea View Suite Guests"})
                .id,
            }
        )
        assert_found_by_name(self, [room])
