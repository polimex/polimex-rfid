# Copyright 2026 Polimex Holding Ltd.
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
"""A site is filled from its own form, and its numbers are those of its lists.

- the buttons of a site open what is at the site and at every site below it;
  the number on them used to count the site alone, and a building with all its
  doors on the floors offered no button at all;
- the pages of a new site are there, so a door or a module can be put on it;
- a contact who may enter chosen sites is offered the access groups of those
  sites and the groups that belong to no site; a contact without sites is
  offered every group, as before.
"""

from odoo import Command
from odoo.exceptions import UserError
from odoo.tests import Form, HttpCase, new_test_user, tagged

from odoo.addons.hr_rfid.tests.hardware import one_door

COUNTED = {
    "door_count": "open_door_list_action",
    "controller_count": "open_controller_list_action",
    "webstack_count": "open_webstack_list_action",
    "access_group_count": "open_access_group_list_action",
    "alarm_line_group_count": "open_alarm_line_group_list_action",
    "child_count": "open_child_site_list_action",
}


@tagged("post_install", "-at_install", "rfid_site_manager", "rfid_site_form")
class TestANewSiteIsSetUpOnItsForm(HttpCase):
    _registry_readonly_enabled = False

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env["res.lang"]._activate_lang("en_US")
        cls.manager = new_test_user(
            cls.env,
            "site_form_manager",
            "hr_rfid.hr_rfid_group_manager,hr_rfid_site_manager.group_guard,"
            "base.group_partner_manager",
            lang="en_US",
        )
        cls.building = cls.env["hr.rfid.site"].create({"name": "FormTour Building"})
        cls.floor, cls.other = cls.env["hr.rfid.site"].create(
            [
                {"name": "FormTour Floor", "parent_id": cls.building.id},
                {"name": "FormTour Elsewhere"},
            ]
        )
        cls.door = one_door(cls.env, "FormTour", 8491, 9)[0]
        cls.module = cls.door.controller_id.webstack_id

    def _on_the_floor(self):
        self.door.site_id = self.floor
        self.door.controller_id.site_id = self.floor
        self.module.site_id = self.floor
        self.env["hr.rfid.access.group"].create(
            {"name": "FormTour Floor Group", "site_id": self.floor.id}
        )
        self.env["hr.rfid.ctrl.alarm.group"].create(
            {"name": "FormTour Alarm", "site_id": self.floor.id}
        )

    def _check_numbers(self, site):
        for count, open_list in COUNTED.items():
            with self.subTest(site=site.name, count=count):
                action = getattr(site, open_list)()
                listed = self.env[action["res_model"]].search_count(action["domain"])
                self.assertEqual(site[count], listed)

    def test_a_building_counts_what_is_on_its_floors(self):
        self.assertEqual(self.building.door_count, 0)
        self._on_the_floor()
        for count in COUNTED:
            with self.subTest(count=count):
                self.assertEqual(self.building[count], 1)
        for site in self.building | self.floor | self.other:
            self._check_numbers(site)
        self.assertEqual(self.other.door_count, 0)

    def test_a_site_that_is_not_saved_yet_has_nothing(self):
        self._on_the_floor()
        with Form(self.env["hr.rfid.site"].with_user(self.manager)) as form:
            form.name = "FormTour New"
            for count in COUNTED:
                self.assertEqual(form[count], 0)

    def test_a_site_is_filled_on_its_form(self):
        group = self.env["hr.rfid.access.group"].create({"name": "FormTour Free"})
        self.start_tour(
            "/odoo/action-hr_rfid_site_manager.hr_rfid_site_action/new",
            "hr_rfid_new_site_is_filled_tour",
            login="site_form_manager",
        )
        site = self.env["hr.rfid.site"].search([("name", "=", "FormTour New Site")])
        self.assertEqual(self.door.site_id, site)
        self.assertEqual(self.module.site_id, site)
        self.assertEqual(group.site_id, site)

    def _held_groups(self, *names):
        """Groups at the floor, with a person who has them all."""
        groups = self.env["hr.rfid.access.group"].create(
            [{"name": name, "site_id": self.floor.id} for name in names]
        )
        self.env["res.partner"].create(
            {
                "name": "FormTour Holder",
                "hr_rfid_access_group_ids": [
                    Command.create({"access_group_id": group.id}) for group in groups
                ],
            }
        )
        return groups

    def _holds(self, groups):
        holder = self.env["res.partner"].search([("name", "=", "FormTour Holder")])
        return holder.hr_rfid_access_group_ids.access_group_id == groups

    def test_a_group_is_taken_off_a_site_on_its_form(self):
        group = self._held_groups("FormTour Taken Off")
        self.start_tour(
            f"/odoo/action-hr_rfid_site_manager.hr_rfid_site_action/{self.floor.id}",
            "hr_rfid_group_taken_off_a_site_tour",
            login="site_form_manager",
        )
        self.env.invalidate_all()
        self.assertTrue(group.exists())
        self.assertFalse(group.site_id)
        self.assertTrue(self._holds(group))

    def test_the_own_group_is_kept_on_the_form_and_the_ways_out_are_named(self):
        self.floor.make_access_group = True
        own = self.floor.access_group_ids
        own.name = "FormTour Own"
        self.start_tour(
            f"/odoo/action-hr_rfid_site_manager.hr_rfid_site_action/{self.floor.id}",
            "hr_rfid_own_group_stays_on_its_site_tour",
            login="site_form_manager",
        )
        self.env.invalidate_all()
        self.assertEqual(self.floor.access_group_ids, own)

    def test_the_groups_are_replaced_and_nobody_loses_one(self):
        """However the list is written, who falls out leaves the site only."""
        stays, leaves = groups = self._held_groups("FormTour Stays", "FormTour Leaves")
        joins = self.env["hr.rfid.access.group"].create({"name": "FormTour Joins"})
        new = stays | joins
        floor = self.floor.with_user(self.manager)
        for value, left in (
            ([Command.set(new.ids)], new),
            ([[6, 0, new.ids]], new),
            (new.ids, new),
            (tuple(new.ids), new),
            (new, new),
            ([Command.unlink(leaves.id), Command.link(joins.id)], new),
            ([Command.link(joins.id), Command.unlink(leaves.id)], new),
            ([Command.clear(), *(Command.link(group.id) for group in new)], new),
            ([Command.link(joins.id), Command.unlink(joins.id)], groups),
            ([Command.unlink(joins.id)], groups),
            ([], groups),
            ([Command.clear()], joins.browse()),
            ([Command.set([])], joins.browse()),
            (False, joins.browse()),
        ):
            with self.subTest(value=value):
                joins.site_id = False
                groups.site_id = self.floor
                self.env.flush_all()
                floor.write({"access_group_ids": value})
                self.env.invalidate_all()
                self.assertEqual((groups | joins).exists(), groups | joins)
                self.assertEqual(self.floor.access_group_ids, left)
                self.assertTrue(self._holds(groups))

    def test_a_group_of_another_site_moves_by_being_added(self):
        group = self._held_groups("FormTour Moves")
        self.other.with_user(self.manager).access_group_ids = [Command.link(group.id)]
        self.assertEqual(group.site_id, self.other)
        self.assertFalse(self.floor.access_group_ids)

    def test_a_group_can_be_renamed_and_made_in_the_same_save(self):
        group, gone = self._held_groups("FormTour Old", "FormTour Gone")
        self.floor.with_user(self.manager).write(
            {
                "access_group_ids": [
                    Command.update(group.id, {"name": "FormTour New Name"}),
                    Command.create({"name": "FormTour Made"}),
                    Command.unlink(gone.id),
                    Command.update(gone.id, {"name": "FormTour Gone Now"}),
                ]
            }
        )
        self.assertEqual(
            self.floor.access_group_ids.mapped("name"),
            ["FormTour New Name", "FormTour Made"],
        )
        self.assertFalse(gone.site_id)
        self.assertEqual(gone.name, "FormTour Gone Now")

    def test_the_own_group_of_a_site_does_not_leave_it_without_a_word(self):
        """Off its site it would stop following the doors, and the site would
        make itself another one."""
        self.floor.make_access_group = True
        own = self.floor.access_group_ids
        by_hand = self._held_groups("FormTour By Hand")
        floor = self.floor.with_user(self.manager)
        for value in (
            [Command.unlink(own.id)],
            [Command.clear()],
            [Command.set(by_hand.ids)],
        ):
            with self.subTest(value=value):
                with self.assertRaises(UserError) as caught:
                    floor.write({"access_group_ids": value})
                self.assertIn(own.name, str(caught.exception))
                self.assertIn("Make access group", str(caught.exception))

        floor.write({"access_group_ids": [Command.set((own | by_hand).ids)]})
        self.assertEqual(own.made_by_site_id, self.floor)
        # Switched off in the same save, the group goes with the option.
        floor.write(
            {"make_access_group": False, "access_group_ids": [Command.unlink(own.id)]}
        )
        self.assertFalse(own.exists())
        self.assertEqual(self.floor.access_group_ids, by_hand)

    def test_a_group_taken_off_a_site_is_not_the_same_as_a_deleted_one(self):
        stays, goes = self._held_groups("FormTour Stays", "FormTour Goes")
        self.floor.with_user(self.manager).write(
            {"access_group_ids": [Command.unlink(stays.id), Command.delete(goes.id)]}
        )
        self.assertFalse(stays.site_id)
        self.assertTrue(self._holds(stays))
        self.assertFalse(goes.exists())

    def test_which_groups_a_contact_is_offered(self):
        self.env["hr.rfid.access.group"].create(
            [
                {"name": "FormTour Any Site"},
                {"name": "FormTour Floor Group", "site_id": self.floor.id},
                {"name": "FormTour Elsewhere Group", "site_id": self.other.id},
            ]
        )
        with_site, without = self.env["res.partner"].create(
            [
                {"name": "FormTour Guest", "site_ids": [(4, self.building.id)]},
                {"name": "FormTour Anybody", "site_ids": False},
            ]
        )
        for contact, tour in (
            (with_site, "hr_rfid_groups_for_a_contact_of_a_site_tour"),
            (without, "hr_rfid_groups_for_a_contact_without_sites_tour"),
        ):
            with self.subTest(tour=tour):
                self.start_tour(
                    f"/odoo/res.partner/{contact.id}", tour, login="site_form_manager"
                )

    def test_who_sees_no_sites_is_offered_every_group(self):
        """The rule reads the sites of the contact, which not everybody sees."""
        officer = new_test_user(
            self.env,
            "site_form_officer",
            "hr_rfid.hr_rfid_group_officer,base.group_partner_manager",
            lang="en_US",
        )
        for user, domains in ((officer, 0), (self.manager, 1)):
            arch = (
                self.env["res.partner"]
                .with_user(user)
                .get_view(self.env.ref("base.view_partner_form").id, "form")["arch"]
            )
            with self.subTest(user=user.login):
                self.assertEqual(arch.count('name="access_group_id"'), 1)
                self.assertEqual(arch.count("parent.site_ids"), 2 * domains)
