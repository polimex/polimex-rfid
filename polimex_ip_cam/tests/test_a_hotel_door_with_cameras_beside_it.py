# Copyright 2026 Polimex Holding Ltd.
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
"""This module hides anti-passback on the doors of cameras. A hotel door stays
without it too, as hr_rfid says."""

from odoo.tests import Form
from odoo.tests.common import TransactionCase, tagged

from odoo.addons.hr_rfid.tests.hardware import one_door


@tagged("post_install", "-at_install", "polimex_ip_cam", "ipcam_hotel")
class TestAHotelDoorWithCamerasBesideIt(TransactionCase):
    def test_anti_passback_is_offered_only_where_it_works(self):
        door = one_door(self.env, "Room", 8477, 7)[0]

        def hidden():
            with Form(door) as form:
                return bool(form._get_modifier("apb_mode", "invisible"))

        self.assertFalse(hidden())
        door.controller_id.with_context(from_controller=True).hw_version = "13"
        self.assertTrue(hidden())
