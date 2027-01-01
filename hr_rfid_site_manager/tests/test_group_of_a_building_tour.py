# Copyright 2026 Polimex Holding Ltd.
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
"""A manager builds a building in the browser and its access group follows."""

from odoo.tests import HttpCase, new_test_user, tagged

from odoo.addons.hr_rfid.tests.hardware import one_door


@tagged("post_install", "-at_install", "rfid_site_groups", "rfid_site_groups_tour")
class TestGroupOfABuildingTour(HttpCase):
    _registry_readonly_enabled = False

    def test_group_of_a_building_tour(self):
        self.env["res.lang"]._activate_lang("en_US")
        new_test_user(
            self.env,
            "site_groups_tour_manager",
            "hr_rfid.hr_rfid_group_manager,hr_rfid_site_manager.group_guard",
            lang="en_US",
        )
        gate = one_door(self.env, "Tour Gate", 8391, 1)[0].with_env(self.env)
        room = one_door(self.env, "Tour Room", 8392, 2)[0].with_env(self.env)
        gate.name = "Tour Gate"
        room.name = "Tour Room"

        self.start_tour(
            "/odoo/action-hr_rfid_site_manager.hr_rfid_site_action",
            "hr_rfid_group_of_a_building_tour",
            login="site_groups_tour_manager",
        )

        building = self.env["hr.rfid.site"].search([("name", "=", "Tour Building")])
        self.assertEqual(len(building), 1)
        self.assertEqual(room.site_id.parent_id, building)
        self.assertFalse(room.site_id.active)
        group = building.access_group_ids
        self.assertEqual(group.made_by_site_id, building)
        self.assertEqual(group.door_ids.door_id, gate)
