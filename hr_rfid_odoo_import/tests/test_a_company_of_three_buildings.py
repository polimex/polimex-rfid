"""A whole company with three buildings, moved twice by the person who runs it.

Floors under the buildings, barriers with cameras, staff and visitors. After
either transfer everybody opens with their card exactly the doors they open in
the other system - this is asked about every person, not about the counts.
"""

from odoo.tests.common import tagged

from .sites import (
    CAMERA,
    DOOR,
    DOORS_LINE,
    EQUIPMENT_LINE,
    GROUP,
    OWN_GROUP_LINE,
    SITE,
    SiteTransferCase,
)

NORTH, NORTH_1, NORTH_2 = 1, 11, 12
SOUTH, SOUTH_1, SOUTH_2 = 2, 21, 22
WEST, WEST_1 = 3, 31


@tagged("post_install", "-at_install", "rfid_odoo_import", "rfid_import_sites")
class TestACompanyOfThreeBuildings(SiteTransferCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        if CAMERA not in cls.env:
            cls.skipTest(cls, "cameras are not part of this installation")

    def setUp(self):
        super().setUp()
        self.needs_cameras()
        # North: the building and both floors have a group, all in line.
        self.site(NORTH, "North")
        self.site(NORTH_1, "Floor 1", NORTH)
        self.site(NORTH_2, "Floor 2", NORTH)
        # South: only the building and its second floor have a group.
        self.site(SOUTH, "South")
        self.site(SOUTH_1, "Floor 1", SOUTH, option=False)
        self.site(SOUTH_2, "Floor 2", SOUTH)
        # West: an older version there left its group without the floor.
        self.site(WEST, "West")
        self.site(WEST_1, "Floor 1", WEST)

        for number, name, site in (
            (101, "North entrance", NORTH),
            (111, "North 1 office", NORTH_1),
            (121, "North 2 office", NORTH_2),
            (201, "South entrance", SOUTH),
            (211, "South 1 office", SOUTH_1),
            (221, "South 2 office", SOUTH_2),
            (231, "West entrance", WEST),
            (241, "West 1 office", WEST_1),
        ):
            self.door(number, name, site)
        self.camera_door(151, "North barrier", NORTH)
        self.camera_door(152, "West barrier", WEST)

        self.group(61, "North group", NORTH, [101, 111, 121, 151], [501, 502])
        self.group(62, "North 1 group", NORTH_1, [111], [503])
        self.group(63, "North 2 group", NORTH_2, [121], [504])
        self.group(64, "South group", SOUTH, [201, 211, 221], [505])
        self.group(65, "South 2 group", SOUTH_2, [221], [506])
        self.group(66, "West group", WEST, [231, 152], [507])
        self.group(67, "West 1 group", WEST_1, [241], [508])
        self.group(68, "Cleaners", False, [101, 201, 231], [509])
        self.group(69, "Night guards", SOUTH, [101, 201, 151], [510], own=False)
        self.visits(601, 68)
        self.visits(602, 62)

    def assertAsOverThere(self):
        self.assertEqual(self.doors_here(), self.doors_there())
        for door in self.data[DOOR]:
            self.assertEqual(
                self.here(DOOR, door["id"]).site_id,
                self.site_here(door["site_id"]),
                door["name"],
            )
        for group in self.data[GROUP]:
            here = self.here(GROUP, group["id"])
            self.assertEqual(len(here), 1, group["name"])
            self.assertEqual(
                here.site_id,
                self.site_here(group["site_id"]) if group["site_id"] else here.site_id,
                group["name"],
            )

    def test_two_transfers_open_to_everybody_what_they_open_there(self):
        same = {NORTH: 61, NORTH_1: 62, NORTH_2: 63, SOUTH: 64, SOUTH_2: 65, WEST_1: 67}
        for run in range(2):
            lines = self.bring()

            self.assertAsOverThere()
            for site, group in same.items():
                self.assertEqual(self.own_group(site), self.here(GROUP, group))
                self.assertTrue(self.site_here(site).make_access_group)
            for site in (SOUTH_1, WEST):
                self.assertFalse(self.site_here(site).make_access_group)
                self.assertFalse(self.own_group(site))
            self.assertEqual(
                self.env[SITE].search_count([("company_id", "=", self.company.id)]), 8
            )
            self.assertEqual(
                self.env[GROUP].search_count([("company_id", "=", self.company.id)]), 9
            )
            line = lines[OWN_GROUP_LINE]
            self.assertEqual(line["status"], "partial")
            self.assertIn("West", line["error"])
            self.assertNotIn("North", line["error"])
            self.assertNotIn("South", line["error"])
            self.assertEqual(
                (line["source_count"], line["imported_count"], line["linked_count"]),
                (7, 0, 6) if run else (7, 6, 0),
            )
            self.assertEqual(lines[EQUIPMENT_LINE]["status"], "done")
            self.assertEqual(DOORS_LINE in lines, not run, "the barriers come later")
            failed = {
                name: row for name, row in lines.items() if row["status"] == "error"
            }
            self.assertFalse(failed)

    def test_a_transfer_in_many_passes_does_the_same(self):
        from .sites import EVERYTHING

        self.transfer(self.data, one_by_one=True, **EVERYTHING)

        self.assertGreater(self.passes, 20)
        self.assertAsOverThere()
        self.assertEqual(self.own_group(NORTH), self.here(GROUP, 61))
        self.assertFalse(self.site_here(WEST).make_access_group)

    def test_the_buildings_go_on_living_here(self):
        """Afterwards a door moves and a floor is added, as on any day."""
        self.bring()
        self.new_door(NORTH_1)
        for group in (61, 62):
            self.assertIn("New", self.doors_of(group))
        self.assertNotIn("New", self.doors_of(63))
        self.here(DOOR, 221).site_id = self.site_here(SOUTH_1)
        self.assertEqual(self.doors_of(65), set())
        self.assertIn("South 2 office", self.doors_of(64))
        before = self.doors_here_with_the_new_ones()

        self.bring()

        self.assertEqual(self.doors_here_with_the_new_ones(), before)

    def doors_here_with_the_new_ones(self):
        rels = (
            self.env["hr.rfid.card.door.rel"]
            .sudo()
            .search([("card_id.company_id", "=", self.company.id)])
        )
        return {(rel.card_id, rel.door_id) for rel in rels}
