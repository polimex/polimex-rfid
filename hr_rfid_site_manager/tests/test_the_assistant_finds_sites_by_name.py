# Copyright 2026 Polimex Holding Ltd.
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
"""An AI assistant finds a site by its name.

A person asks the assistant "who entered the North Building today?": the AI
connector finds the site by its name.
"""

from odoo.tests.common import TransactionCase, tagged

from odoo.addons.hr_rfid.tests.common import assert_found_by_name


@tagged("post_install", "-at_install")
class TestTheAssistantFindsSitesByName(TransactionCase):
    def test_a_site_is_found_by_its_name(self):
        site = self.env["hr.rfid.site"].create({"name": "North Building"})
        assert_found_by_name(self, [site])

    def test_a_floor_is_found_by_the_name_of_its_building(self):
        """A person who types the building's name in a site field sees the
        building and its floors; a floor of another building does not show."""
        sites = self.env["hr.rfid.site"]
        north = sites.create({"name": "North Building"})
        floor = sites.create({"name": "Floor 2", "parent_id": north.id})
        room = sites.create({"name": "Room 5", "parent_id": floor.id})
        south = sites.create({"name": "South Building"})
        sites.create({"name": "Floor 3", "parent_id": south.id})
        found = {row[0] for row in sites.name_search("North Building")}
        self.assertEqual(found, {north.id, floor.id})
        self.assertEqual(
            {row[0] for row in sites.name_search("Floor 2")}, {floor.id, room.id}
        )
