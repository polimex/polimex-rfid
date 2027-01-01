# Copyright 2026 Polimex Holding Ltd.
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
"""Whoever has the access group of a building enters every floor of it.

A building with a door of its own and two floors with a door each. The building
and the first floor keep an access group; one person holds the first, another
the second. After every change of the structure the groups open what the
structure says, and the controllers are told what changed for the cards.
"""

from odoo import Command
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.modules.module import Manifest, load_script
from odoo.tests import Form
from odoo.tests.common import TransactionCase, new_test_user, tagged
from odoo.tools import parse_version

from odoo.addons.hr_rfid.tests.hardware import one_door

MIGRATION = "hr_rfid_site_manager/migrations/19.0.1.5.9/post-migrate.py"
MIGRATION_LOGGER = "made_by_site_migration"


@tagged("post_install", "-at_install", "rfid_site_manager", "rfid_site_groups")
class TestAccessGroupsOfSites(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        # with_env: the helper hands out its doors with the commands switched off.
        cls.lobby, cls.door1, cls.door2, cls.spare = (
            one_door(cls.env, label, number, ctrl_id)[0].with_env(cls.env)
            for label, number, ctrl_id in (
                ("Lobby", 8311, 1),
                ("First", 8312, 2),
                ("Second", 8313, 3),
                ("Spare", 8314, 4),
            )
        )
        Site = cls.env["hr.rfid.site"]
        cls.building = Site.create(
            {
                "name": "Test Building",
                "make_access_group": True,
                "door_ids": [Command.link(cls.lobby.id)],
            }
        )
        cls.floor1 = Site.create(
            {
                "name": "Test Floor 1",
                "parent_id": cls.building.id,
                "make_access_group": True,
                "door_ids": [Command.link(cls.door1.id)],
            }
        )
        cls.floor2 = Site.create(
            {
                "name": "Test Floor 2",
                "parent_id": cls.building.id,
                "door_ids": [Command.link(cls.door2.id)],
            }
        )
        cls.building_card = cls._card_with(cls.building.access_group_ids, "0831100001")
        cls.floor1_card = cls._card_with(cls.floor1.access_group_ids, "0831100002")
        cls._forget_commands()

    @classmethod
    def _card_with(cls, group, number):
        person = cls.env["res.partner"].create({"name": "Holder %s" % number})
        cls.env["hr.rfid.access.group.contact.rel"].create(
            {"access_group_id": group.id, "contact_id": person.id}
        )
        return cls.env["hr.rfid.card"].create(
            {
                "number": number,
                "card_type": cls.env.ref("hr_rfid.hr_rfid_card_type_def").id,
                "contact_id": person.id,
            }
        )

    @classmethod
    def _forget_commands(cls):
        """What waits for the controllers so far is not what a test is about."""
        cls._commands().unlink()

    @classmethod
    def _commands(cls):
        doors = cls.lobby | cls.door1 | cls.door2 | cls.spare
        return cls.env["hr.rfid.command"].search(
            [("controller_id", "in", doors.controller_id.ids)], order="id"
        )

    def _told(self, card, door):
        """What the controller of the door was told last about the card."""
        commands = self._commands().filtered(
            lambda c: c.cmd == "D1"
            and c.controller_id == door.controller_id
            and c.card_number == card.internal_number
        )
        if not commands:
            return "nothing"
        return "does not open" if str(commands[-1].rights_data) == "0" else "opens"

    def _doors(self, site_or_group):
        groups = site_or_group
        if site_or_group._name == "hr.rfid.site":
            groups = site_or_group.access_group_ids
        groups.ensure_one()
        return groups.door_ids.door_id

    def _hand_made(self, site, doors, name="By hand"):
        group = self.env["hr.rfid.access.group"].create(
            {"name": name, "site_id": site.id}
        )
        group.add_doors(doors)
        return group

    def _site(self, name, **values):
        return self.env["hr.rfid.site"].create({"name": name, **values})

    # -- the building opens everything below it -----------------------------

    def test_the_building_opens_its_door_and_the_doors_of_every_floor(self):
        self.assertEqual(
            self._doors(self.building), self.lobby | self.door1 | self.door2
        )
        self.assertEqual(self._doors(self.floor1), self.door1)
        self.assertFalse(self.floor2.access_group_ids)
        self.assertEqual(
            self.building_card.door_rel_ids.door_id,
            self.lobby | self.door1 | self.door2,
        )

    def test_a_new_floor_joins_the_building_and_takes_nothing_from_it(self):
        self._site(
            "Test Floor 3",
            parent_id=self.building.id,
            door_ids=[Command.link(self.spare.id)],
        )

        self.assertEqual(
            self._doors(self.building),
            self.lobby | self.door1 | self.door2 | self.spare,
        )
        self.assertEqual(self._doors(self.floor1), self.door1)
        self.assertEqual(self._told(self.building_card, self.spare), "opens")
        for door in (self.lobby, self.door1, self.door2):
            self.assertEqual(self._told(self.building_card, door), "nothing")
        self.assertEqual(self._told(self.floor1_card, self.spare), "nothing")

    def test_a_new_floor_without_doors_takes_nothing_from_the_building(self):
        self._site("Test Floor 3", parent_id=self.building.id)

        self.assertEqual(
            self._doors(self.building), self.lobby | self.door1 | self.door2
        )
        self.assertFalse(self._commands())

    def test_several_floors_are_added_in_one_go(self):
        third, fourth = self.env["hr.rfid.site"].create(
            [
                {
                    "name": "Test Floor 3",
                    "parent_id": self.building.id,
                    "make_access_group": True,
                    "door_ids": [Command.link(self.spare.id)],
                },
                {"name": "Test Floor 4", "make_access_group": True},
            ]
        )

        self.assertEqual(self._doors(third), self.spare)
        self.assertFalse(self._doors(fourth))
        self.assertEqual(
            self._doors(self.building),
            self.lobby | self.door1 | self.door2 | self.spare,
        )

    def test_a_room_two_levels_down_reaches_the_building(self):
        room = self._site("Test Room", parent_id=self.floor2.id)

        room.door_ids = [Command.link(self.spare.id)]

        self.assertEqual(
            self._doors(self.building),
            self.lobby | self.door1 | self.door2 | self.spare,
        )
        self.assertEqual(
            self.building.child_door_ids, self.door1 | self.door2 | self.spare
        )
        self.assertEqual(self._told(self.building_card, self.spare), "opens")

    # -- the doors of a floor change -----------------------------------------

    def test_a_door_put_on_a_floor_and_taken_off_it(self):
        self.assertEqual(self.building.child_door_ids, self.door1 | self.door2)

        self.floor1.write({"door_ids": [Command.link(self.spare.id)]})

        self.assertEqual(self._doors(self.floor1), self.door1 | self.spare)
        self.assertEqual(
            self._doors(self.building),
            self.lobby | self.door1 | self.door2 | self.spare,
        )
        self.assertEqual(self._told(self.floor1_card, self.spare), "opens")
        self.assertEqual(self._told(self.building_card, self.spare), "opens")

        self._forget_commands()
        self.floor1.write({"door_ids": [Command.unlink(self.door1.id)]})

        self.assertEqual(self._doors(self.floor1), self.spare)
        self.assertEqual(
            self._doors(self.building), self.lobby | self.door2 | self.spare
        )
        self.assertEqual(self.building.child_door_ids, self.door2 | self.spare)
        self.assertEqual(self._told(self.floor1_card, self.door1), "does not open")
        self.assertEqual(self._told(self.building_card, self.door1), "does not open")
        self.assertEqual(self._told(self.building_card, self.door2), "nothing")

    def test_a_door_moved_from_its_own_form(self):
        self.door2.site_id = self.floor1

        self.assertEqual(self._doors(self.floor1), self.door1 | self.door2)
        self.assertEqual(
            self._doors(self.building), self.lobby | self.door1 | self.door2
        )
        self.assertEqual(self._told(self.floor1_card, self.door2), "opens")
        self.assertEqual(self._told(self.building_card, self.door2), "nothing")

    def test_a_door_that_is_only_renamed_changes_no_group(self):
        """A group an earlier version left without a door is not mended behind
        the back of the people: that would open the door for them."""
        self.building.access_group_ids.del_doors(self.door2)
        self._forget_commands()

        self.door2.name = "Renamed"

        self.assertEqual(self._doors(self.building), self.lobby | self.door1)
        self.assertFalse(self._commands())

    def test_a_module_that_only_reports_in_changes_no_group(self):
        """A module writes to its record with every heartbeat."""
        self.building.access_group_ids.del_doors(self.door2)
        self._forget_commands()

        self.door2.controller_id.webstack_id.last_ip = "192.0.2.10"

        self.assertEqual(self._doors(self.building), self.lobby | self.door1)
        self.assertFalse(self._commands())

    def test_a_site_that_is_only_renamed_changes_no_group(self):
        self.building.access_group_ids.del_doors(self.door2)
        self._forget_commands()

        self.building.name = "Renamed Building"

        self.assertEqual(self._doors(self.building), self.lobby | self.door1)
        self.assertFalse(self._commands())

    def test_a_door_made_on_a_floor_and_deleted_from_it(self):
        door = self.env["hr.rfid.door"].create(
            {"name": "Made here", "number": 2, "site_id": self.floor1.id}
        )
        self.assertEqual(
            self._doors(self.building), self.lobby | self.door1 | self.door2 | door
        )

        controller = self.door1.controller_id
        self.door1.unlink()

        self.assertEqual(self._doors(self.floor1), door)
        self.assertEqual(self._doors(self.building), self.lobby | self.door2 | door)
        told = self.env["hr.rfid.command"].search(
            [("controller_id", "=", controller.id), ("cmd", "=", "D1")]
        )
        self.assertEqual(
            set(told.mapped("card_number")),
            set((self.building_card | self.floor1_card).mapped("internal_number")),
        )
        self.assertEqual(set(told.mapped("rights_data")), {"0"})

    # -- a floor moves -------------------------------------------------------

    def test_a_floor_moved_to_another_building(self):
        other = self._site("Other Building", make_access_group=True)
        other_card = self._card_with(other.access_group_ids, "0831100003")
        room = self._site(
            "Test Room",
            parent_id=self.floor1.id,
            door_ids=[Command.link(self.spare.id)],
        )
        self._forget_commands()

        self.floor1.parent_id = other

        self.assertEqual(self._doors(self.building), self.lobby | self.door2)
        self.assertEqual(self._doors(other), self.door1 | self.spare)
        self.assertEqual(self._doors(self.floor1), self.door1 | self.spare)
        self.assertEqual(room.parent_id, self.floor1)
        for door in (self.door1, self.spare):
            self.assertEqual(self._told(self.building_card, door), "does not open")
            self.assertEqual(self._told(other_card, door), "opens")
            self.assertEqual(self._told(self.floor1_card, door), "nothing")

    def test_floors_of_two_buildings_moved_in_one_go(self):
        other = self._site("Other Building", make_access_group=True)
        third = self._site(
            "Test Floor 3", parent_id=other.id, door_ids=[Command.link(self.spare.id)]
        )

        (self.floor2 | third).parent_id = False

        self.assertEqual(self._doors(self.building), self.lobby | self.door1)
        self.assertFalse(self._doors(other))
        self.assertEqual(self._told(self.building_card, self.door2), "does not open")

    def test_a_floor_attached_from_the_building(self):
        third = self._site("Test Floor 3", door_ids=[Command.link(self.spare.id)])

        self.building.write({"child_ids": [Command.link(third.id)]})

        self.assertEqual(
            self._doors(self.building),
            self.lobby | self.door1 | self.door2 | self.spare,
        )

    # -- a floor is archived ---------------------------------------------------

    def test_an_archived_floor_leaves_the_building_and_comes_back(self):
        self.floor2.action_archive()

        self.assertEqual(self._doors(self.building), self.lobby | self.door1)
        self.assertEqual(self._told(self.building_card, self.door2), "does not open")

        self._forget_commands()
        self.floor2.action_unarchive()

        self.assertEqual(
            self._doors(self.building), self.lobby | self.door1 | self.door2
        )
        self.assertEqual(self._told(self.building_card, self.door2), "opens")

    def test_the_group_of_an_archived_floor_keeps_its_own_doors(self):
        self.floor1.action_archive()

        self.assertEqual(self._doors(self.floor1), self.door1)
        self.assertEqual(self._told(self.floor1_card, self.door1), "nothing")

    def test_a_room_in_use_on_an_archived_floor_is_still_in_the_building(self):
        self._site(
            "Test Room",
            parent_id=self.floor2.id,
            door_ids=[Command.link(self.spare.id)],
        )

        # Whoever archives from a list of archived sites as well.
        self.floor2.with_context(active_test=False).action_archive()

        self.assertEqual(
            self._doors(self.building), self.lobby | self.door1 | self.spare
        )
        self.assertEqual(self.building.child_door_ids, self.door1 | self.spare)

    # -- a site is deleted -----------------------------------------------------

    def test_a_deleted_floor_closes_its_doors(self):
        group = self.floor1.access_group_ids

        self.floor1.unlink()

        self.assertFalse(group.exists())
        self.assertFalse(self.floor1_card.door_rel_ids)
        self.assertEqual(self._told(self.floor1_card, self.door1), "does not open")
        self.assertEqual(self._doors(self.building), self.lobby | self.door2)
        self.assertEqual(self._told(self.building_card, self.door1), "does not open")
        self.assertEqual(self._told(self.building_card, self.door2), "nothing")

    def test_a_deleted_site_takes_the_groups_linked_to_it_and_tells_the_controllers(
        self,
    ):
        """The Site field of a group says it goes with its site."""
        group = self._hand_made(self.floor2, self.spare)
        card = self._card_with(group, "0831100004")
        self._forget_commands()

        self.floor2.unlink()

        self.assertFalse(group.exists())
        self.assertEqual(self._told(card, self.spare), "does not open")

    def test_a_floor_and_its_room_deleted_in_one_go(self):
        room = self._site(
            "Test Room",
            parent_id=self.floor1.id,
            make_access_group=True,
            door_ids=[Command.link(self.spare.id)],
        )
        groups = (self.floor1 | room).access_group_ids

        (self.floor1 | room).unlink()

        self.assertFalse(groups.exists())
        self.assertEqual(self._doors(self.building), self.lobby | self.door2)

    # -- the option Make access group ------------------------------------------

    def test_the_option_switched_off_removes_the_group_the_site_made(self):
        group = self.floor1.access_group_ids

        self.floor1.make_access_group = False

        self.assertFalse(group.exists())
        self.assertEqual(self._told(self.floor1_card, self.door1), "does not open")
        self.assertEqual(
            self._doors(self.building), self.lobby | self.door1 | self.door2
        )

    def test_the_option_switched_off_keeps_a_group_made_by_hand(self):
        by_hand = self._hand_made(self.floor1, self.spare)
        made = self.floor1.access_group_ids - by_hand

        self.floor1.make_access_group = False

        self.assertFalse(made.exists())
        self.assertEqual(self.floor1.access_group_ids, by_hand)
        self.assertEqual(self._doors(by_hand), self.spare)

    def test_the_option_switched_off_keeps_a_group_a_person_moved_elsewhere(self):
        made = self.floor1.access_group_ids
        made.site_id = self.floor2

        self.floor1.make_access_group = False
        self.assertTrue(made.exists())

        self.floor2.make_access_group = True
        self.floor2.make_access_group = False
        self.assertTrue(made.exists())

    def test_the_option_switched_off_for_several_sites(self):
        groups = (self.building | self.floor1).access_group_ids

        (self.building | self.floor1 | self.floor2).make_access_group = False

        self.assertFalse(groups.exists())

    def test_the_option_switched_on_makes_the_group_with_everything_below(self):
        self.floor2.make_access_group = True
        self.assertEqual(self._doors(self.floor2), self.door2)

        self.building.make_access_group = False
        self.building.make_access_group = True
        self.assertEqual(
            self._doors(self.building), self.lobby | self.door1 | self.door2
        )

    def test_a_copy_of_the_made_group_is_a_group_made_by_hand(self):
        copy = self.floor1.access_group_ids.copy()

        self.floor1.make_access_group = False

        self.assertTrue(copy.exists())

    # -- a group made by hand ----------------------------------------------------

    def test_a_group_made_by_hand_stays_as_it_is_on_a_site_without_the_option(self):
        by_hand = self._hand_made(self.floor2, self.lobby)
        card = self._card_with(by_hand, "0831100005")
        self._forget_commands()

        self.floor2.write({"door_ids": [Command.link(self.spare.id)]})
        self.floor2.write({"make_access_group": False})
        self.door2.site_id = False
        self._site("Test Room", parent_id=self.floor2.id)

        self.assertEqual(self.floor2.access_group_ids, by_hand)
        self.assertEqual(self._doors(by_hand), self.lobby)
        self.assertEqual(self._told(card, self.lobby), "nothing")
        self.assertEqual(self._told(card, self.spare), "nothing")

    # -- a group made by hand next to the one of the site ----------------------

    def test_a_group_made_by_hand_stays_as_it_is_on_a_site_with_the_option(self):
        made = self.floor1.access_group_ids
        by_hand = self._hand_made(self.floor1, self.lobby)
        card = self._card_with(by_hand, "0831100006")
        self._forget_commands()

        self.floor1.write({"door_ids": [Command.link(self.spare.id)]})
        self.floor2.parent_id = self.floor1

        self.assertEqual(self._doors(made), self.door1 | self.spare | self.door2)
        self.assertEqual(self._doors(by_hand), self.lobby)
        for door in (self.lobby, self.spare, self.door1, self.door2):
            self.assertEqual(self._told(card, door), "nothing")

    def test_the_option_makes_a_group_also_next_to_one_made_by_hand(self):
        by_hand = self._hand_made(self.floor2, self.lobby)

        self.floor2.make_access_group = True

        made = self.floor2.access_group_ids - by_hand
        self.assertEqual(made.made_by_site_id, self.floor2)
        self.assertEqual(self._doors(made), self.door2)
        self.assertEqual(self._doors(by_hand), self.lobby)
        self.assertFalse(by_hand.made_by_site_id)

    def test_a_group_taken_off_the_site_is_kept_by_its_people(self):
        """How a person keeps a group that belongs to a site."""
        kept = self.floor1.access_group_ids
        kept.site_id = False

        self.floor1.write({"door_ids": [Command.link(self.spare.id)]})
        self.assertEqual(self._doors(kept), self.door1)
        self.assertEqual(self._doors(self.floor1), self.door1 | self.spare)

        # Linked again it is a group a person linked, not a second own one.
        self.assertFalse(kept.made_by_site_id)
        kept.site_id = self.floor1
        self.floor1.make_access_group = False
        self.assertEqual(self.floor1.access_group_ids, kept)
        self.assertEqual(self._doors(kept), self.door1)

    def test_the_group_of_a_site_is_not_deleted_from_under_it(self):
        group = self.floor1.access_group_ids.with_context(lang="en_US")
        with self.assertRaises(UserError) as caught:
            group.unlink()
        self.assertIn("linked to a site", str(caught.exception))

    def test_the_form_of_a_group_says_which_site_made_it(self):
        form = Form(self.floor1.access_group_ids)
        self.assertEqual(form.made_by_site_id, self.floor1)

    def test_groups_that_stay_after_the_option_are_named_in_the_history(self):
        by_hand = self._hand_made(self.floor1, self.spare, name="Cleaners")
        before = self.floor1.message_ids

        self.floor1.with_context(lang="en_US").make_access_group = False

        note = (self.floor1.message_ids - before).body
        self.assertIn(by_hand.name, note)
        self.assertIn("go on opening", note)

    def test_a_group_of_another_company_is_counted_but_not_named(self):
        other = self.env["res.company"].create({"name": "Other Site Company"})
        shared = self._site("Shared", company_id=False, make_access_group=True)
        theirs = self.env["hr.rfid.access.group"].create(
            {"name": "Night Couriers", "site_id": shared.id, "company_id": other.id}
        )
        before = shared.message_ids

        shared.with_context(lang="en_US").make_access_group = False

        note = (shared.message_ids - before).body
        self.assertIn("other companies", note)
        self.assertNotIn(theirs.name, note)

    def test_no_group_stays_no_word_in_the_history(self):
        before = self.floor1.message_ids

        self.floor1.make_access_group = False

        self.assertEqual(self.floor1.message_ids, before)

    # -- a person with the groups of both sites -------------------------------

    def _two_buildings_with_one_person(self):
        """The target was made first, so its group comes first."""
        self.env["ir.config_parameter"].set_param(
            "hr_rfid.raise_if_duplicate_doors", "True"
        )
        target = self._site("Target", make_access_group=True)
        source = self._site("Source", make_access_group=True)
        self.assertLess(target.id, source.id)
        card = self._card_with(target.access_group_ids, "0831100007")
        self.env["hr.rfid.access.group.contact.rel"].create(
            {
                "access_group_id": source.access_group_ids.id,
                "contact_id": card.contact_id.id,
            }
        )
        return target, source, card

    def test_a_door_moves_between_two_groups_of_one_person(self):
        target, source, card = self._two_buildings_with_one_person()
        self.spare.site_id = source
        self.assertEqual(card.door_rel_ids.door_id, self.spare)

        self.spare.site_id = target

        self.assertFalse(self._doors(source))
        self.assertEqual(self._doors(target), self.spare)
        self.assertEqual(card.door_rel_ids.door_id, self.spare)
        self.assertEqual(self._told(card, self.spare), "opens")

    def test_a_floor_moves_between_two_groups_of_one_person(self):
        target, source, card = self._two_buildings_with_one_person()
        floor = self._site(
            "Moving Floor",
            parent_id=source.id,
            door_ids=[Command.link(self.spare.id)],
        )

        floor.parent_id = target

        self.assertFalse(self._doors(source))
        self.assertEqual(self._doors(target), self.spare)
        self.assertEqual(self._told(card, self.spare), "opens")

    def test_a_door_held_twice_does_not_keep_the_other_doors_open(self):
        """Taking doors away is not refused because of an older mistake."""
        parameters = self.env["ir.config_parameter"]
        parameters.set_param("hr_rfid.raise_if_duplicate_doors", "False")
        by_hand = self._hand_made(self.spare.site_id, self.lobby)
        self.env["hr.rfid.access.group.contact.rel"].create(
            {
                "access_group_id": by_hand.id,
                "contact_id": self.building_card.contact_id.id,
            }
        )
        parameters.set_param("hr_rfid.raise_if_duplicate_doors", "True")

        self.floor2.action_archive()

        self.assertEqual(self._doors(self.building), self.lobby | self.door1)
        self.assertEqual(self._told(self.building_card, self.door2), "does not open")

    # -- several companies-------------------------------------------------------

    def _manager_of_another_company(self):
        other = self.env["res.company"].create({"name": "Other Site Company"})
        user = self._user("site_groups_other", "hr_rfid.hr_rfid_group_manager")
        user.write({"company_ids": [Command.set(other.ids)], "company_id": other.id})
        return user

    def _groups_of(self, site):
        return (
            self.env["hr.rfid.access.group"].sudo().search([("site_id", "=", site.id)])
        )

    def test_the_group_of_another_company_is_changed_by_who_may_or_not_at_all(self):
        """A building the companies share has one group. Whoever does not see
        it is told so; no second group is made and none is left as it was."""
        shared = self._site("Shared", company_id=False, make_access_group=True)
        floor = self._site(
            "Shared Floor",
            company_id=False,
            parent_id=shared.id,
            door_ids=[Command.link(self.spare.id)],
        )
        outside = self._site(
            "Shared Outside", company_id=False, door_ids=[Command.link(self.door2.id)]
        )
        group = self._groups_of(shared)
        user = self._manager_of_another_company()
        for what, change in (
            ("archive", lambda: floor.with_user(user).write({"active": False})),
            ("move away", lambda: floor.with_user(user).write({"parent_id": False})),
            (
                "move in",
                lambda: outside.with_user(user).write({"parent_id": shared.id}),
            ),
            (
                "option off",
                lambda: shared.with_user(user).write({"make_access_group": False}),
            ),
        ):
            with self.subTest(what=what):
                with self.assertRaises(AccessError) as caught:
                    change()
                self.assertIn("Ask someone who manages", str(caught.exception))
        self.assertEqual(self._groups_of(shared), group)
        self.assertEqual(self._doors(group), self.spare)

    def test_a_group_gets_only_the_doors_its_company_may_hold(self):
        shared = self._site("Shared", company_id=False, make_access_group=True)
        group = self._groups_of(shared)
        user = self._manager_of_another_company()
        door = one_door(
            self.env.user.with_company(user.company_id).env,
            "Foreign",
            8315,
            5,
        )[0].with_env(self.env)
        self.assertEqual(door.company_id, user.company_id)

        door.with_user(user).site_id = shared
        self.spare.site_id = shared

        self.assertEqual(self._groups_of(shared), group)
        self.assertEqual(self._doors(group), self.spare)

        module = door.controller_id.webstack_id
        user.company_ids |= self.env.company
        module.with_user(user).with_context(
            allowed_company_ids=user.company_ids.ids
        ).shared_company_ids = self.env.company
        self.assertEqual(self._doors(group), self.spare | door)

        module.shared_company_ids = False
        self.assertEqual(self._doors(group), self.spare)

    def test_a_door_without_a_module_is_in_the_group_of_its_company(self):
        """The barrier behind a camera belongs to no module, only to a company."""
        other = self.env["res.company"].create({"name": "Other Company"})
        barrier, foreign = self.env["hr.rfid.door"].create(
            [{"name": name, "number": 1} for name in ("Barrier", "Foreign")]
        )
        self.env.flush_all()
        # As the module of the cameras fills it in.
        barrier.company_id, foreign.company_id = self.env.company, other

        self.floor1.door_ids = [Command.link(barrier.id), Command.link(foreign.id)]
        self.assertEqual(self._doors(self.floor1), self.door1 | barrier)
        self.assertEqual(
            self._doors(self.building),
            self.lobby | self.door1 | self.door2 | barrier,
        )

        # Any other change of the structure leaves it there.
        self.floor1.door_ids = [Command.link(self.spare.id)]
        self.assertIn(barrier, self._doors(self.building))

    def test_the_doors_of_a_module_given_to_another_company_leave_the_group(self):
        other = self.env["res.company"].create({"name": "Other Site Company"})
        self.env.user.company_ids |= other
        module = self.door2.controller_id.webstack_id
        moved = self._doors(self.building) & module.controllers.door_ids
        self.assertIn(self.door2, moved)
        stay = self._doors(self.building) - moved

        module.company_id = other

        self.assertEqual(self._doors(self.building), stay)
        self.assertEqual(self._told(self.building_card, self.door2), "does not open")

        module.company_id = self.env.company
        self.assertEqual(self._doors(self.building), stay | moved)

    def test_sharing_a_module_is_not_refused_for_a_person_with_a_door_twice(self):
        other = self.env["res.company"].create({"name": "Other Site Company"})
        self.env.user.company_ids |= other
        shared = self._site("Shared", company_id=False, make_access_group=True)
        group = self._groups_of(shared)
        door = one_door(self.env.user.with_company(other).env, "Foreign", 8316, 5)[0]
        door = door.with_env(self.env)
        door.site_id = shared
        self.spare.site_id = shared
        person = self._card_with(group, "0831100099").contact_id
        self.env["ir.config_parameter"].set_param(
            "hr_rfid.raise_if_duplicate_doors", "False"
        )
        self.env["hr.rfid.access.group.contact.rel"].create(
            {
                "access_group_id": self._hand_made(shared, self.spare).id,
                "contact_id": person.id,
            }
        )
        self.env["ir.config_parameter"].set_param(
            "hr_rfid.raise_if_duplicate_doors", "True"
        )
        before = group.message_ids

        module = door.controller_id.webstack_id
        module.with_context(lang="en_US").shared_company_ids = self.env.company

        self.assertEqual(module.shared_company_ids, self.env.company)
        self.assertEqual(self._doors(group), self.spare)
        note = "".join((group.message_ids - before).mapped("body"))
        self.assertIn("were not added to the group: Foreign", note)

    def test_a_door_put_on_a_site_is_refused_for_a_person_with_a_door_twice(self):
        """Whoever arranges the sites sees the person and may correct it."""
        group = self.floor1.access_group_ids
        self.env["ir.config_parameter"].set_param(
            "hr_rfid.raise_if_duplicate_doors", "False"
        )
        self.env["hr.rfid.access.group.contact.rel"].create(
            {
                "access_group_id": self._hand_made(self.floor1, self.door1).id,
                "contact_id": self.floor1_card.contact_id.id,
            }
        )
        self.env["ir.config_parameter"].set_param(
            "hr_rfid.raise_if_duplicate_doors", "True"
        )

        with self.assertRaises(ValidationError):
            self.spare.site_id = self.floor1

        self.assertEqual(self._doors(group), self.door1)

    def test_a_new_module_that_is_shared_brings_its_doors_into_the_group(self):
        other = self.env["res.company"].create({"name": "Other Site Company"})
        self.env.user.company_ids |= other
        shared = self._site("Shared", company_id=False, make_access_group=True)
        env = self.env.user.with_company(other).env
        door = one_door(env, "Foreign", 8317, 5)[0].with_env(self.env)
        new_one = one_door(env, "Other Door", 8318, 5)[0].with_env(self.env)
        new_module = new_one.controller_id.webstack_id
        new_module.shared_company_ids = self.env.company
        door.site_id = shared
        self.assertFalse(self._doors(self._groups_of(shared)))

        self.env["hr.rfid.webstack.replace.wiz"].create(
            {
                "source_webstack_id": door.controller_id.webstack_id.id,
                "destination_webstack_id": new_module.id,
                "source_controller_ids": [Command.set(door.controller_id.ids)],
            }
        ).confirm_transfer()

        self.assertEqual(self._doors(self._groups_of(shared)), door)

    def test_the_group_of_a_site_does_not_change_its_company(self):
        other = self.env["res.company"].create({"name": "Other Site Company"})
        self.env.user.company_ids |= other
        group = self.floor1.access_group_ids.with_context(lang="en_US")

        with self.assertRaises(UserError) as caught:
            group.company_id = other
        self.assertIn("belongs to its site", str(caught.exception))

        group.company_id = self.env.company
        group.write({"site_id": False})
        group.company_id = other
        self.assertEqual(group.company_id, other)

    def test_a_site_with_its_own_group_does_not_change_its_company(self):
        other = self.env["res.company"].create({"name": "Other Site Company"})
        self.env.user.company_ids |= other
        floor = self.floor1.with_context(lang="en_US")

        with self.assertRaises(UserError) as caught:
            floor.company_id = other
        self.assertIn("Switch off Make access group", str(caught.exception))

        floor.make_access_group = False
        floor.company_id = other
        floor.make_access_group = True
        self.assertEqual(self._groups_of(floor).company_id, other)

    def test_whoever_has_not_ticked_the_company_is_told_to_tick_it(self):
        other = self.env["res.company"].create({"name": "Other Site Company"})
        shared = self._site("Shared", company_id=False, make_access_group=True)
        floor = self._site(
            "Floor",
            company_id=False,
            parent_id=shared.id,
            door_ids=[Command.link(self.spare.id)],
        )
        user = self._user("site_groups_both", "hr_rfid.hr_rfid_group_manager")
        user.company_ids |= other
        floor = floor.with_user(user).with_context(
            lang="en_US", allowed_company_ids=other.ids
        )

        with self.assertRaises(AccessError) as caught:
            floor.active = False
        self.assertIn(f"Tick {self.env.company.name}", str(caught.exception))

        floor.with_context(allowed_company_ids=self.env.company.ids).active = False
        self.assertFalse(self._doors(self._groups_of(shared)))

    def test_the_group_belongs_to_the_company_of_the_site(self):
        other = self.env["res.company"].create({"name": "Other Site Company"})
        self.env.user.company_ids |= other

        site = self._site("Theirs", company_id=other.id, make_access_group=True)

        self.assertEqual(self._groups_of(site).company_id, other)

    def test_a_site_of_another_company_gets_no_group_from_who_may_not(self):
        """The building is of one company, its floor is shared, and the group
        of the building was taken off it."""
        ours = self._site("Ours", make_access_group=True)
        floor = self._site("Shared Floor", company_id=False, parent_id=ours.id)
        self._groups_of(ours).site_id = False
        user = self._manager_of_another_company()
        self.assertFalse(ours.with_user(user).has_access("read"))

        with self.assertRaises(AccessError) as caught:
            floor.with_user(user).write({"active": False})
        self.assertIn("may not change that group", str(caught.exception))
        self.assertFalse(self._groups_of(ours))

    def test_a_door_the_user_does_not_see_stays_in_the_group(self):
        other = self.env["res.company"].create({"name": "Other Site Company"})
        self.env.flush_all()
        self.env.cr.execute(
            "UPDATE hr_rfid_door SET company_id = %s WHERE id = %s",
            (other.id, self.door2.id),
        )
        self.env.invalidate_all()
        user = self._user("site_groups_one", "hr_rfid.hr_rfid_group_manager")
        self.assertFalse(self.door2.with_user(user).has_access("read"))

        self.floor1.with_user(user).write({"door_ids": [Command.link(self.spare.id)]})

        self.assertEqual(
            self._doors(self.building),
            self.lobby | self.door1 | self.door2 | self.spare,
        )

    def test_a_card_the_user_does_not_see_stops_opening_as_well(self):
        other = self.env["res.company"].create({"name": "Other Site Company"})
        self.building_card.contact_id.company_id = other
        self.building_card.company_id = other
        user = self._user("site_groups_one", "hr_rfid.hr_rfid_group_manager")
        self.assertFalse(self.building_card.with_user(user).has_access("read"))

        self.floor2.with_user(user).parent_id = False

        self.assertEqual(self._told(self.building_card, self.door2), "does not open")

    # -- the update of a database from before the note ---------------------------

    def _update_from_before_the_note(self):
        """As on a database from before the module noted who made a group."""
        self.env["hr.rfid.access.group"].search([]).made_by_site_id = False
        self.env.flush_all()
        load_script(MIGRATION, "made_by_site_migration").migrate(
            self.env.cr, "19.0.1.5.8"
        )
        self.env.invalidate_all()

    def test_a_group_made_before_the_update_still_goes_with_the_option(self):
        group = self.floor1.access_group_ids
        self._update_from_before_the_note()

        self.floor1.make_access_group = False

        self.assertFalse(group.exists())
        self.assertEqual(self._told(self.floor1_card, self.door1), "does not open")

    def test_the_groups_of_a_site_with_the_option_belong_to_it_after_the_update(self):
        """Until now every group linked to a site with the option followed its
        doors and went with the option: after the update as well."""
        by_hand = self._hand_made(self.floor2, self.lobby)
        first = self.floor1.access_group_ids
        second = self._hand_made(self.floor1, self.door1)
        with self.assertLogs(MIGRATION_LOGGER, "INFO") as logs:
            self._update_from_before_the_note()

        self.assertEqual((first | second).made_by_site_id, self.floor1)
        self.assertFalse(by_hand.made_by_site_id)
        for group in first | second:
            self.assertIn(
                "%s (site %s)" % (group.id, self.floor1.id), "".join(logs.output)
            )

        self.floor1.write({"door_ids": [Command.link(self.spare.id)]})
        for group in first | second:
            self.assertEqual(self._doors(group), self.door1 | self.spare)

        self.floor1.make_access_group = False
        self.assertFalse((first | second).exists())
        self.assertTrue(by_hand.exists())

    def test_the_update_opens_no_door_and_names_the_groups_that_differ(self):
        group = self.building.access_group_ids
        group.del_doors(self.door1)
        group.add_doors(self.spare)
        self._forget_commands()

        with self.assertLogs(MIGRATION_LOGGER, "WARNING") as logs:
            self._update_from_before_the_note()

        self.assertEqual(self._doors(group), self.lobby | self.door2 | self.spare)
        self.assertFalse(self._commands())
        warning = [
            line for line in logs.output if "access group %s " % group.id in line
        ]
        self.assertEqual(len(warning), 1)
        self.assertIn("Site %s:" % self.building.id, warning[0])
        self.assertIn("lacks doors %s" % self.door1.ids, warning[0])
        self.assertIn("has extra doors %s" % self.spare.ids, warning[0])
        self.assertNotIn(
            "access group %s " % self.floor1.access_group_ids.id, "".join(logs.output)
        )

        # What README tells the administrator: an empty site below brings the
        # group up to date, and may be deleted again.
        empty = self._site("Empty", parent_id=self.building.id)
        everything = self.lobby | self.door1 | self.door2
        self.assertEqual(self._doors(group), everything)
        empty.unlink()
        self.assertEqual(self._doors(group), everything)

    def test_the_update_runs_with_the_version_of_the_module(self):
        """Odoo runs a migration only up to the version in the manifest."""
        manifest = Manifest.for_addon("hr_rfid_site_manager")
        self.assertGreaterEqual(
            parse_version(manifest["version"]), parse_version(MIGRATION.split("/")[2])
        )

    # -- the tree has no loops ----------------------------------------------------

    def test_a_building_cannot_be_put_under_its_own_floor(self):
        room = self._site("Test Room", parent_id=self.floor1.id)
        for below in (self.floor1, room):
            with self.subTest(below=below.name):
                with self.assertRaises(UserError) as caught:
                    self.building.with_context(lang="en_US").write(
                        {"parent_id": below.id}
                    )
                self.assertIn("Recursion Detected", str(caught.exception))

    # -- who may do it --------------------------------------------------------------

    def _user(self, login, *groups):
        return new_test_user(
            self.env,
            login=login,
            groups=",".join(
                ("base.group_user", "hr_rfid_site_manager.group_guard", *groups)
            ),
        )

    def test_a_manager_of_the_access_control_changes_the_structure(self):
        user = self._user("site_groups_manager", "hr_rfid.hr_rfid_group_manager")
        site = (
            self.env["hr.rfid.site"]
            .with_user(user)
            .create(
                {
                    "name": "Test Floor 3",
                    "parent_id": self.building.id,
                    "make_access_group": True,
                    "door_ids": [Command.link(self.spare.id)],
                }
            )
        )
        self.assertEqual(self._doors(site.sudo()), self.spare)
        self.assertIn(self.spare, self._doors(self.building))

        site.unlink()

        self.assertNotIn(self.spare, self._doors(self.building))
        self.assertEqual(self._told(self.building_card, self.spare), "does not open")

    def test_who_may_not_change_access_groups_opens_no_door_through_the_sites(self):
        """Guards may arrange the sites; what that would open or close for
        people is decided by who manages the access groups."""
        user = self._user("site_groups_guard")
        outside = self._site("Outside", door_ids=[Command.link(self.spare.id)])
        hand_site = self._site("With a group made by hand")
        self._hand_made(hand_site, self.lobby)
        for what, change in (
            (
                "move",
                lambda: outside.with_user(user).write({"parent_id": self.building.id}),
            ),
            (
                "option off",
                lambda: self.floor1.with_user(user).write({"make_access_group": False}),
            ),
            ("delete", lambda: self.floor1.with_user(user).unlink()),
            ("delete by hand", lambda: hand_site.with_user(user).unlink()),
        ):
            with self.subTest(what=what), self.assertRaises(AccessError) as caught:
                change()
            self.assertIn("may not change that group", str(caught.exception))

    def test_an_officer_who_gives_groups_to_people_adds_no_doors_to_them(self):
        """An officer may edit an access group, but not which doors it opens."""
        user = self._user("site_groups_officer", "hr_rfid.hr_rfid_group_officer")
        self.assertTrue(
            self.building.access_group_ids.with_user(user).has_access("write")
        )
        outside = self._site("Outside", door_ids=[Command.link(self.spare.id)])

        with self.assertRaises(AccessError) as caught:
            outside.with_user(user).with_context(lang="en_US").write(
                {"parent_id": self.building.id}
            )
        self.assertIn("may not change that group", str(caught.exception))

    def test_a_guard_arranges_sites_that_keep_no_access_group(self):
        user = self._user("site_groups_guard")
        outside = self._site("Outside")
        inside = (
            self.env["hr.rfid.site"]
            .with_user(user)
            .create({"name": "Inside", "parent_id": outside.id})
        )
        inside.parent_id = False
        inside.unlink()
        self.assertFalse(inside.exists())

    def test_a_floor_of_another_company_stays_in_the_building(self):
        """Whoever changes one floor may not see the others: their doors are
        not gone."""
        other = self.env["res.company"].create({"name": "Other Site Company"})
        self.floor2.company_id = other
        user = self._user("site_groups_one", "hr_rfid.hr_rfid_group_manager")

        self.floor1.with_user(user).write({"door_ids": [Command.link(self.spare.id)]})

        self.assertEqual(
            self._doors(self.building),
            self.lobby | self.door1 | self.door2 | self.spare,
        )

    def test_a_group_of_another_company_is_not_dropped_in_silence(self):
        """A shared site may carry a group of a company the user does not see:
        deleting the site would close its doors without telling anybody."""
        shared = self._site("Shared", company_id=False)
        group = self._hand_made(shared, self.spare)
        other = self.env["res.company"].create({"name": "Other Site Company"})
        user = self._user("site_groups_other", "hr_rfid.hr_rfid_group_manager")
        user.write({"company_ids": [Command.set(other.ids)], "company_id": other.id})

        with self.assertRaises(AccessError) as caught:
            shared.with_user(user).unlink()
        self.assertIn("may not change that group", str(caught.exception))

        self.assertTrue(group.exists())
