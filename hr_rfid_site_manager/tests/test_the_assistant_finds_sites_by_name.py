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
        building and everything in it; a floor of another building does not
        show."""
        sites = self.env["hr.rfid.site"]
        north = sites.create({"name": "North Building"})
        floor = sites.create({"name": "Floor 2", "parent_id": north.id})
        room = sites.create({"name": "Room 5", "parent_id": floor.id})
        south = sites.create({"name": "South Building"})
        sites.create({"name": "Floor 3", "parent_id": south.id})
        found = {row[0] for row in sites.name_search("North Building")}
        self.assertEqual(found, {north.id, floor.id, room.id})
        self.assertEqual(
            {row[0] for row in sites.name_search("Floor 2")}, {floor.id, room.id}
        )

    def test_a_room_is_found_by_its_whole_path(self):
        """The person asks for "North Building / Floor 2": the assistant finds
        that floor and the rooms on it, not floor 2 of another building."""
        sites = self.env["hr.rfid.site"]
        north = sites.create({"name": "North Building"})
        floor = sites.create({"name": "Floor 2", "parent_id": north.id})
        room = sites.create({"name": "Room 5", "parent_id": floor.id})
        south = sites.create({"name": "South Building"})
        sites.create({"name": "Floor 2", "parent_id": south.id})
        found = {row[0] for row in sites.name_search("North Building / Floor 2")}
        self.assertEqual(found, {floor.id, room.id})

    def test_the_path_follows_a_renamed_building(self):
        """A building renamed is found under its new name, with everything in
        it, and no longer under the old one."""
        sites = self.env["hr.rfid.site"]
        north = sites.create({"name": "North Building"})
        floor = sites.create({"name": "Floor 2", "parent_id": north.id})
        room = sites.create({"name": "Room 5", "parent_id": floor.id})
        north.name = "Main Building"
        self.assertEqual(room.display_name, "Main Building / Floor 2 / Room 5")
        self.assertEqual(
            {row[0] for row in sites.name_search("Main Building / Floor 2")},
            {floor.id, room.id},
        )
        self.assertFalse(sites.name_search("North Building"))

    def test_an_exact_lookup_by_its_own_name_finds_a_floor(self):
        """An import that names the site of a door by the floor's own name
        ("Floor 2") still finds that floor."""
        sites = self.env["hr.rfid.site"]
        north = sites.create({"name": "North Building"})
        floor = sites.create({"name": "Floor 2", "parent_id": north.id})
        found = sites.name_search("Floor 2", operator="=")
        self.assertEqual([row[0] for row in found], [floor.id])

    def test_the_path_follows_a_move_to_another_building(self):
        """A floor moved to another building is found under the new building's
        name, with its rooms, and no longer under the old one."""
        sites = self.env["hr.rfid.site"]
        north = sites.create({"name": "North Building"})
        south = sites.create({"name": "South Building"})
        floor = sites.create({"name": "Floor 2", "parent_id": north.id})
        room = sites.create({"name": "Room 5", "parent_id": floor.id})
        floor.parent_id = south
        self.assertEqual(room.complete_name, "South Building / Floor 2 / Room 5")
        self.assertEqual(
            {row[0] for row in sites.name_search("North Building")}, {north.id}
        )
        self.assertEqual(
            {row[0] for row in sites.name_search("South Building / Floor 2 / Room")},
            {room.id},
        )
