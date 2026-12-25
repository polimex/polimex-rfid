"""The access group a site made for itself goes on following the site here.

What the person who guards the building finds after the transfer: the group of
the building opens the same doors as before for the same people, a door added
to the building joins it, and nobody can open a door they could not open in
the other system. What was decided here afterwards stays as decided, and where
something needs a person, the protocol names the site and says what to do.
"""

from unittest.mock import patch

from odoo.exceptions import UserError
from odoo.tests.common import tagged

from ..models.importers.access_importer import AccessImporter
from .sites import (
    CONTACT_REL,
    DOOR,
    DOOR_REL,
    DOORS_LINE,
    EMPLOYEE_REL,
    EQUIPMENT_LINE,
    GROUP,
    OWN_GROUP_LINE,
    SITE,
    SiteTransferCase,
)

BUILDING, FLOOR, ANNEX = 1, 2, 3
ENTRANCE, ARCHIVE = 41, 42
WHOLE, OF_FLOOR, GUARDS = 61, 62, 63
ANNA, BORIS = 501, 502


class BuildingCase(SiteTransferCase):
    """A building with one door and a group of its own, held by one person."""

    def setUp(self):
        super().setUp()
        self.site(BUILDING, "Building")
        self.door(ENTRANCE, "Entrance", BUILDING)
        self.door(ARCHIVE, "Archive")
        self.group(WHOLE, "Building group", BUILDING, [ENTRANCE], [ANNA])

    def assertNobodyGainsOrLosesADoor(self):
        self.assertEqual(self.doors_here(), self.doors_there())

    def assertItsOwn(self, site, group):
        """The site has one group of its own: the one with the people."""
        self.assertTrue(self.site_here(site).make_access_group)
        self.assertEqual(self.own_group(site), self.here(GROUP, group))
        self.assertEqual(self.site_here(site).access_group_ids, self.here(GROUP, group))

    def assertNamed(self, line, *words):
        self.assertEqual(line["status"], "partial")
        for word in words:
            self.assertIn(word, line["error"])


@tagged("post_install", "-at_install", "rfid_odoo_import", "rfid_import_sites")
class TestTheGroupOfASiteStaysItsOwn(BuildingCase):
    """The first transfer, into a system that holds nothing."""

    def test_the_group_with_the_people_goes_on_following_the_site(self):
        line = self.bring()[OWN_GROUP_LINE]

        self.assertNobodyGainsOrLosesADoor()
        self.assertItsOwn(BUILDING, WHOLE)
        self.assertEqual((line["status"], line["imported_count"]), ("done", 1))
        self.assertFalse(line["error"], "Nothing for a person to look at")

        self.new_door(BUILDING)
        self.assertEqual(self.doors_of(WHOLE), {"Entrance", "New"})
        self.assertEqual(
            self.here("hr.rfid.card", ANNA).door_rel_ids.door_id,
            self.here(GROUP, WHOLE).door_ids.door_id,
            "The new door opens for the people of the group",
        )

    def test_a_system_that_does_not_say_which_group_the_site_made(self):
        """Every group linked to a site with the option on followed its doors."""
        del self.there_is(GROUP, WHOLE)["made_by_site_id"]

        self.bring()

        self.assertNobodyGainsOrLosesADoor()
        self.assertItsOwn(BUILDING, WHOLE)

    def test_nobody_gets_a_door_they_did_not_have(self):
        self.there_is(DOOR, ARCHIVE)["site_id"] = BUILDING

        for _run in range(2):
            lines = self.bring()

            self.assertNobodyGainsOrLosesADoor()
            self.assertFalse(self.site_here(BUILDING).make_access_group)
            group = self.here(GROUP, WHOLE)
            self.assertEqual(self.site_here(BUILDING).access_group_ids, group)
            self.assertFalse(group.made_by_site_id, "A person decides about it now")
            self.assertNamed(lines[OWN_GROUP_LINE], "Building", "run the transfer")
            self.assertEqual(lines[OWN_GROUP_LINE]["imported_count"], 0)

    def _differ_and_follow_the_advice(self, make_the_same):
        self.assertNamed(self.bring()[OWN_GROUP_LINE], "Building")
        make_the_same()

        line = self.bring()[OWN_GROUP_LINE]

        self.assertEqual((line["status"], line["error"]), ("done", ""))
        self.assertItsOwn(BUILDING, WHOLE)
        before = self.doors_here()[ANNA]
        self.new_door(BUILDING)
        self.assertIn("New", self.doors_of(WHOLE))
        return before

    def test_the_advice_works_with_a_door_added_to_the_group(self):
        self.there_is(DOOR, ARCHIVE)["site_id"] = BUILDING

        doors = self._differ_and_follow_the_advice(
            lambda: self.here(GROUP, WHOLE).add_doors(self.here(DOOR, ARCHIVE))
        )

        self.assertEqual(doors, {ENTRANCE, ARCHIVE})

    def test_the_advice_works_with_a_door_taken_off_the_site(self):
        self.there_is(DOOR, ARCHIVE)["site_id"] = BUILDING

        doors = self._differ_and_follow_the_advice(
            lambda: self.here(DOOR, ARCHIVE).write({"site_id": False})
        )

        self.assertEqual(doors, {ENTRANCE})

    def test_the_advice_works_with_a_door_taken_out_of_the_group(self):
        """The other system goes on having it in the group; it stays out here."""
        self.opens(WHOLE, ARCHIVE)

        doors = self._differ_and_follow_the_advice(
            lambda: self.here(GROUP, WHOLE).del_doors(self.here(DOOR, ARCHIVE))
        )

        self.assertEqual(doors, {ENTRANCE})

    def test_a_floor_does_not_open_its_doors_through_the_building(self):
        """The group of the building lacks the door of the floor."""
        self.site(FLOOR, "Floor", BUILDING)
        self.there_is(DOOR, ARCHIVE)["site_id"] = FLOOR
        self.group(OF_FLOOR, "Floor group", FLOOR, [ARCHIVE], [BORIS])

        for _run in range(2):
            line = self.bring()[OWN_GROUP_LINE]

            self.assertNobodyGainsOrLosesADoor()
            self.assertItsOwn(FLOOR, OF_FLOOR)
            self.assertFalse(self.site_here(BUILDING).make_access_group)
            self.assertNamed(line, "Building")
            self.assertNotIn("Building / Floor", line["error"])

    def test_a_group_linked_by_a_person_stays_theirs(self):
        self.group(
            GUARDS, "Night guards", BUILDING, [ENTRANCE, ARCHIVE], [BORIS], own=False
        )

        self.bring()

        self.assertNobodyGainsOrLosesADoor()
        self.assertEqual(self.own_group(BUILDING), self.here(GROUP, WHOLE))
        guards = self.here(GROUP, GUARDS)
        self.assertEqual(guards.site_id, self.site_here(BUILDING))
        self.assertFalse(guards.made_by_site_id)

    def test_a_site_without_a_group_there_makes_one(self):
        self.site(ANNEX, "Annex")
        self.there_is(DOOR, ARCHIVE)["site_id"] = ANNEX

        line = self.bring()[OWN_GROUP_LINE]

        self.assertNobodyGainsOrLosesADoor()
        self.assertEqual(self.doors_of(self.own_group(ANNEX)), {"Archive"})
        self.assertEqual(line["imported_count"], 2)

    def test_a_site_without_the_option_keeps_the_groups_of_people(self):
        self.there_is(SITE, BUILDING)["make_access_group"] = False
        self.there_is(GROUP, WHOLE)["made_by_site_id"] = False

        self.bring()

        self.assertNobodyGainsOrLosesADoor()
        self.assertFalse(self.site_here(BUILDING).make_access_group)
        self.assertEqual(
            self.here(GROUP, WHOLE).site_id, self.site_here(BUILDING), "Linked to it"
        )

    def test_the_door_of_a_camera_is_a_door_of_its_site(self):
        """The camera and its rights come after the groups and the sites."""
        self.needs_cameras()
        self.camera_door(71, "Barrier", BUILDING)
        self.opens(WHOLE, 71)

        for run in range(2):
            lines = self.bring()

            self.assertNobodyGainsOrLosesADoor()
            self.assertItsOwn(BUILDING, WHOLE)
            self.assertEqual(self.here(DOOR, 71).site_id, self.site_here(BUILDING))
            self.assertEqual(lines[OWN_GROUP_LINE]["status"], "done")
            self.assertEqual(lines[EQUIPMENT_LINE]["status"], "done")
            if not run:
                self.assertEqual(lines[DOORS_LINE]["status"], "done")

    def test_the_door_of_a_camera_is_not_lost_with_the_sites_as_they_are(self):
        """However the site treats it: the people keep it, or it is said."""
        self.camera_door(71, "Barrier", BUILDING)
        self.opens(WHOLE, 71)

        for _run in range(2):
            lines = self.bring()

            self.assertNobodyGainsOrLosesADoor()
            self.assertEqual(self.here(DOOR, 71).site_id, self.site_here(BUILDING))
            if not self.site_here(BUILDING).make_access_group:
                self.assertNamed(lines[OWN_GROUP_LINE], "Building")

    def test_a_group_that_lacks_the_door_of_the_camera_is_named(self):
        self.needs_cameras()
        self.camera_door(71, "Barrier", BUILDING)

        lines = self.bring()

        self.assertNobodyGainsOrLosesADoor()
        self.assertNamed(lines[OWN_GROUP_LINE], "Building")

    def test_a_refused_site_does_not_take_the_others_down(self):
        self.site(ANNEX, "Annex")
        self.there_is(DOOR, ARCHIVE)["site_id"] = ANNEX
        self.group(OF_FLOOR, "Annex group", ANNEX, [ARCHIVE], [BORIS])
        Site = self.env.registry[SITE]
        update = Site._update_access_groups

        def refuse_the_building(sites, *args, **kwargs):
            if sites.filtered(lambda s: s.make_access_group and s.name == "Building"):
                # pylint: disable=translation-required
                raise UserError("Invented reason")
            return update(sites, *args, **kwargs)

        with patch.object(Site, "_update_access_groups", refuse_the_building):
            line = self.bring()[OWN_GROUP_LINE]

        self.assertNobodyGainsOrLosesADoor()
        self.assertItsOwn(ANNEX, OF_FLOOR)
        self.assertFalse(self.site_here(BUILDING).make_access_group)
        self.assertFalse(self.here(GROUP, WHOLE).made_by_site_id)
        self.assertNamed(line, "Building", "Invented reason")
        self.assertEqual(line["imported_count"], 1)

        self.bring()
        self.assertItsOwn(BUILDING, WHOLE)

    def test_sites_without_the_access_groups(self):
        """Nothing is switched on, and it is said what to do."""
        line = self.bring(import_access=False)[OWN_GROUP_LINE]

        self.assertFalse(self.site_here(BUILDING).make_access_group)
        self.assertFalse(self.site_here(BUILDING).access_group_ids)
        self.assertNamed(line, "Building", "Import Access Control")

        self.bring()

        self.assertNobodyGainsOrLosesADoor()
        self.assertItsOwn(BUILDING, WHOLE)

    def test_the_access_groups_without_the_sites(self):
        """The group gets its site from the transfer that brings the sites."""
        self.bring(import_sites=False)
        self.assertFalse(self.here(GROUP, WHOLE).site_id)

        self.bring()

        self.assertNobodyGainsOrLosesADoor()
        self.assertItsOwn(BUILDING, WHOLE)

    def test_a_group_whose_site_is_not_here_is_said(self):
        self.there_is(GROUP, WHOLE)["site_id"] = 99

        line = self.bring()[GROUP]

        self.assertNamed(line, "99")
        self.assertNobodyGainsOrLosesADoor()

    def test_a_group_that_did_not_come_is_said(self):
        """The step of the groups fell over: the site must not make another one
        in the place of the group that comes with the next transfer."""

        def fall_over(_importer):
            # pylint: disable=translation-required
            raise UserError("Invented reason")

        with patch.object(AccessImporter, "_import_access_groups", fall_over):
            line = self.bring()[OWN_GROUP_LINE]

        self.assertNamed(line, "Building", "did not come across")
        self.assertFalse(self.site_here(BUILDING).make_access_group)
        self.assertFalse(self.site_here(BUILDING).access_group_ids)

        self.bring()
        self.assertItsOwn(BUILDING, WHOLE)
        self.assertNobodyGainsOrLosesADoor()


@tagged("post_install", "-at_install", "rfid_odoo_import", "rfid_import_sites")
class TestALaterTransferKeepsTheSitesAsTheyAreHere(BuildingCase):
    """What was decided here between two transfers."""

    def setUp(self):
        super().setUp()
        self.site(ANNEX, "Annex", option=False)
        self.bring()
        self.assertItsOwn(BUILDING, WHOLE)

    def assertNothingFailed(self, lines):
        failed = {
            name: line["error"]
            for name, line in lines.items()
            if line["status"] == "error"
        }
        self.assertFalse(failed)

    def test_the_next_transfer_changes_nothing(self):
        lines = self.bring()

        self.assertNobodyGainsOrLosesADoor()
        self.assertItsOwn(BUILDING, WHOLE)
        for name in (OWN_GROUP_LINE, EQUIPMENT_LINE):
            line = lines[name]
            self.assertEqual(
                (line["status"], line["imported_count"], line["error"]), ("done", 0, "")
            )
            self.assertEqual(line["linked_count"], line["source_count"])
        self.assertNotIn(DOORS_LINE, lines, "Every door has its site already")

    def test_the_option_switched_off_here_stays_off(self):
        """Its group went with it, and nobody gets its doors back."""
        self.visits(601, WHOLE)
        self.bring()
        self.there_is(SITE, ANNEX)["make_access_group"] = True
        self.site_here(BUILDING).make_access_group = False
        self.assertFalse(self.here(GROUP, WHOLE), "the option takes its group along")

        for _run in range(2):
            lines = self.bring()

            self.assertFalse(self.site_here(BUILDING).make_access_group)
            self.assertFalse(self.site_here(BUILDING).access_group_ids)
            self.assertFalse(self.here(GROUP, WHOLE))
            self.assertEqual(self.doors_here(), {ANNA: set(), 601: set()})
            self.assertIn("Building", lines[OWN_GROUP_LINE]["error"])
            self.assertIn("stays off", lines[OWN_GROUP_LINE]["error"])
            self.assertEqual(lines[OWN_GROUP_LINE]["status"], "done")
            self.assertIn("Building group", lines[GROUP]["error"])
            self.assertNothingFailed(lines)
            for relation in (DOOR_REL, EMPLOYEE_REL, CONTACT_REL):
                self.assertEqual(lines[relation]["skipped_count"], 1, relation)

    def test_a_department_does_not_ask_for_the_group_that_was_taken_away(self):
        self.data["hr.department"] = [
            self.department(
                10,
                "Guards",
                hr_rfid_default_access_group=WHOLE,
                hr_rfid_allowed_access_groups=[WHOLE],
            )
        ]
        self.site_here(BUILDING).make_access_group = False

        self.assertNothingFailed(self.bring())

    def test_the_option_switched_on_again_makes_a_new_group(self):
        """Off and on: the site has a group of its own, without the people."""
        self.site_here(BUILDING).make_access_group = False
        self.site_here(BUILDING).make_access_group = True
        own = self.own_group(BUILDING)

        line = self.bring()[OWN_GROUP_LINE]

        self.assertEqual(self.own_group(BUILDING), own)
        self.assertEqual(line["linked_count"], 1)

    def test_a_group_moved_off_the_site_here_does_not_go_back(self):
        group = self.here(GROUP, WHOLE)
        group.site_id = False

        for _run in range(2):
            line = self.bring()[EQUIPMENT_LINE]

            self.assertFalse(group.site_id)
            self.assertFalse(group.made_by_site_id)
            self.assertIn("by a decision made in this system", line["error"])
            self.assertEqual(line["status"], "done")
            self.assertNobodyGainsOrLosesADoor()

    def test_a_group_moved_off_a_site_without_the_option_stays_off(self):
        """The site differs, so the option was never on: the person who takes
        the group off it decides, and the site does not make another one."""
        self.site(FLOOR, "Yard")
        self.there_is(DOOR, ARCHIVE)["site_id"] = FLOOR
        self.group(OF_FLOOR, "Yard group", FLOOR, [], [BORIS])
        self.assertNamed(self.bring()[OWN_GROUP_LINE], "Yard")
        self.here(GROUP, OF_FLOOR).site_id = False

        line = self.bring()[OWN_GROUP_LINE]

        self.assertFalse(self.site_here(FLOOR).make_access_group)
        self.assertFalse(self.site_here(FLOOR).access_group_ids)
        self.assertIn("Yard", line["error"])
        self.assertIn("stays off", line["error"])

    def test_equipment_put_elsewhere_here_stays_there(self):
        door, module = self.here(DOOR, ENTRANCE), self.here("hr.rfid.webstack", 30)
        controller = self.here("hr.rfid.ctrl", ENTRANCE)
        self.there_is("hr.rfid.webstack", 30)["site_id"] = BUILDING
        self.bring()
        self.assertEqual(module.site_id, self.site_here(BUILDING), "empty is filled")
        module.site_id = False
        controller.site_id = self.site_here(ANNEX)
        door.site_id = self.site_here(ANNEX)

        for _run in range(2):
            line = self.bring()[EQUIPMENT_LINE]

            self.assertFalse(module.site_id)
            self.assertEqual(door.site_id, self.site_here(ANNEX))
            self.assertEqual(controller.site_id, self.site_here(ANNEX))
            self.assertIn("3 ", line["error"])
            self.assertEqual((line["status"], line["skipped_count"]), ("done", 3))

    def test_a_record_deleted_and_brought_again_gets_its_site_again(self):
        self.group(GUARDS, "Night guards", BUILDING, [ARCHIVE], own=False)
        self.bring()
        guards = self.here(GROUP, GUARDS)
        guards.site_id = False  # one on a site cannot be deleted
        guards.unlink()

        self.bring()

        self.assertEqual(self.here(GROUP, GUARDS).site_id, self.site_here(BUILDING))

    # ── the doors of a group ──────────────────────────────────

    def test_a_door_taken_out_of_a_group_here_stays_out(self):
        self.group(GUARDS, "Night guards", False, [ENTRANCE, ARCHIVE], [BORIS])
        self.bring()
        self.here(GROUP, GUARDS).del_doors(self.here(DOOR, ARCHIVE))

        for _run in range(2):
            lines = self.bring()

            self.assertEqual(self.doors_here()[BORIS], {ENTRANCE})
            self.assertIn("Night guards", lines[DOOR_REL]["error"])
            self.assertIn("Archive", lines[DOOR_REL]["error"])
            self.assertEqual(lines[DOOR_REL]["skipped_count"], 1)
            self.assertNothingFailed(lines)

    def test_a_door_put_in_the_group_here_too_is_the_same_door(self):
        """The other system gets the door as well: recognised, not refused."""
        self.group(GUARDS, "Night guards", False, [ENTRANCE], [BORIS])
        self.bring()
        guards = self.here(GROUP, GUARDS)
        guards.add_doors(self.here(DOOR, ARCHIVE))
        self.opens(GUARDS, ARCHIVE)

        line = self.bring()[DOOR_REL]

        self.assertEqual((line["status"], line["linked_count"]), ("done", 3))
        self.assertEqual(self.doors_of(GUARDS), {"Entrance", "Archive"})
        self.assertNobodyGainsOrLosesADoor()

    # ── what is new there ─────────────────────────────────────

    def test_a_new_door_there_that_the_group_opens(self):
        self.door(43, "Side door", BUILDING)
        self.opens(WHOLE, 43)

        lines = self.bring()

        self.assertNobodyGainsOrLosesADoor()
        self.assertEqual(self.here(DOOR, 43).site_id, self.site_here(BUILDING))
        self.assertItsOwn(BUILDING, WHOLE)
        self.assertEqual(
            (lines[DOORS_LINE]["status"], lines[DOORS_LINE]["imported_count"]),
            ("done", 1),
        )
        self.assertEqual(lines[EQUIPMENT_LINE]["status"], "done")

    def test_a_new_door_there_that_the_group_does_not_open(self):
        """On its site it would open for Anna; it waits for a person."""
        self.door(43, "Side door", BUILDING)

        for _run in range(2):
            lines = self.bring()

            self.assertNobodyGainsOrLosesADoor()
            self.assertFalse(self.here(DOOR, 43).site_id)
            self.assertNamed(lines[DOORS_LINE], "Side door", "Building")

        self.here(DOOR, 43).site_id = self.site_here(BUILDING)
        self.assertIn(43, self.doors_here()[ANNA])

    def test_a_new_floor_there_with_a_group_of_its_own(self):
        self.site(FLOOR, "Floor", BUILDING)
        self.there_is(DOOR, ARCHIVE)["site_id"] = FLOOR
        self.opens(WHOLE, ARCHIVE)
        self.group(OF_FLOOR, "Floor group", FLOOR, [ARCHIVE], [BORIS])

        self.bring()

        self.assertNobodyGainsOrLosesADoor()
        self.assertItsOwn(BUILDING, WHOLE)
        self.assertItsOwn(FLOOR, OF_FLOOR)

    # ── the group of a site above that differs already ────────

    def _the_group_of_the_building_loses_a_door(self):
        """A person took a door out of it past the site: nothing puts it back
        until something on the site changes."""
        self.here(GROUP, WHOLE).del_doors(self.here(DOOR, ENTRANCE))
        self.assertEqual(self.doors_here()[ANNA], set())

    def test_the_option_of_a_floor_does_not_open_the_doors_above(self):
        self.site(FLOOR, "Floor", BUILDING, option=False)
        self.bring()
        self._the_group_of_the_building_loses_a_door()
        self.there_is(SITE, FLOOR)["make_access_group"] = True

        line = self.bring()[OWN_GROUP_LINE]

        self.assertEqual(self.doors_here()[ANNA], set())
        self.assertFalse(self.site_here(FLOOR).make_access_group)
        self.assertNamed(line, "Building / Floor", "Building group")

        self.here(GROUP, WHOLE).add_doors(self.here(DOOR, ENTRANCE))
        self.assertEqual(self.bring()[OWN_GROUP_LINE]["status"], "done")
        self.assertTrue(self.site_here(FLOOR).make_access_group)

    def test_a_new_floor_does_not_open_the_doors_above(self):
        self._the_group_of_the_building_loses_a_door()
        self.site(FLOOR, "Floor", BUILDING, option=False)
        self.site(4, "Room", FLOOR, option=False)

        line = self.bring()[SITE]

        self.assertEqual(self.doors_here()[ANNA], set())
        self.assertFalse(self.site_here(FLOOR))
        self.assertFalse(self.site_here(4), "a room does not come without its floor")
        self.assertNamed(line, "Floor", "Room", "Building group")

        self.here(GROUP, WHOLE).add_doors(self.here(DOOR, ENTRANCE))
        self.bring()
        self.assertEqual(self.site_here(4).parent_id, self.site_here(FLOOR))
        self.assertEqual(self.site_here(FLOOR).parent_id, self.site_here(BUILDING))

    # ── a site that has another group of its own ──────────────

    def test_a_site_with_another_group_of_its_own_is_named(self):
        """Switched on here before the access groups were brought."""
        self.site(FLOOR, "Yard")
        self.there_is(DOOR, ARCHIVE)["site_id"] = FLOOR
        self.group(OF_FLOOR, "Yard group", FLOOR, [ARCHIVE], [BORIS])
        self.bring(import_access=False)
        yard = self.site_here(FLOOR)
        yard.make_access_group = True
        made_here = self.own_group(FLOOR)

        for _run in range(2):
            line = self.bring()[OWN_GROUP_LINE]

            self.assertNobodyGainsOrLosesADoor()
            self.assertEqual(self.own_group(FLOOR), made_here)
            self.assertEqual(self.here(GROUP, OF_FLOOR).site_id, yard)
            self.assertNamed(line, "Yard", "switch the option off")

        yard.make_access_group = False
        self.assertEqual(self.bring()[OWN_GROUP_LINE]["status"], "done")
        self.assertItsOwn(FLOOR, OF_FLOOR)
        self.assertNobodyGainsOrLosesADoor()


@tagged("post_install", "-at_install", "rfid_odoo_import", "rfid_import_sites")
class TestAfterTransfersThatRememberedNothing(BuildingCase):
    """A database brought by the version of the module before this one."""

    def setUp(self):
        super().setUp()
        self.bring()

    def _as_the_older_version_left_it(self):
        """The group came after the sites, so nobody linked it to its site,
        and the site made itself a second one, without people."""
        self.here(GROUP, WHOLE).site_id = False
        self.site_here(BUILDING)._update_access_groups()
        self.second = self.own_group(BUILDING)
        self.assertTrue(self.second - self.here(GROUP, WHOLE))
        self.forget()

    def test_the_group_with_the_people_becomes_the_group_of_the_site(self):
        self._as_the_older_version_left_it()

        line = self.bring()[OWN_GROUP_LINE]

        self.assertNobodyGainsOrLosesADoor()
        self.assertEqual(self.here(GROUP, WHOLE).site_id, self.site_here(BUILDING))
        self.assertEqual(self.own_group(BUILDING), self.second)
        self.assertNamed(line, "Building")

        self.site_here(BUILDING).make_access_group = False
        self.bring()

        self.assertNobodyGainsOrLosesADoor()
        self.assertItsOwn(BUILDING, WHOLE)

    def test_the_option_switched_off_here_stays_off(self):
        self._as_the_older_version_left_it()
        self.site_here(BUILDING).make_access_group = False

        line = self.bring()[OWN_GROUP_LINE]

        self.assertFalse(self.site_here(BUILDING).make_access_group)
        self.assertIn("Building", line["error"])
        self.assertNobodyGainsOrLosesADoor()

    def test_equipment_taken_off_its_site_stays_off(self):
        self._as_the_older_version_left_it()
        self.here(DOOR, ENTRANCE).site_id = False

        line = self.bring()[EQUIPMENT_LINE]

        self.assertFalse(self.here(DOOR, ENTRANCE).site_id)
        self.assertIn("by a decision made in this system", line["error"])
