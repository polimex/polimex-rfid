# Copyright 2026 Polimex Holding Ltd.
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
"""The manager gives a department its default access group with one button.

- the button "Set Default Access group" on a department without one adds the
  chosen group to those the department may use, makes it the default, and gives
  it to its people who have no access yet; who has access keeps it as it is;
- the windows that change the access of a whole department are offered to those
  who may use them. An officer was shown them and got a refusal.
"""

from lxml import etree

from odoo import Command
from odoo.exceptions import AccessError
from odoo.tests import Form, HttpCase, new_test_user, tagged

DEPARTMENT_WINDOWS = (
    "hr.department.acc.grs",
    "hr.department.def.acc.gr",
    "hr.department.mass.wiz",
)


@tagged("post_install", "-at_install", "rfid", "rfid_department_group")
class TestADepartmentGivesItsGroup(HttpCase):
    _registry_readonly_enabled = False

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env["res.lang"]._activate_lang("en_US")
        cls.manager = new_test_user(
            cls.env, "dep_group_manager", "hr_rfid.hr_rfid_group_manager", lang="en_US"
        )
        cls.officer = new_test_user(
            cls.env, "dep_group_officer", "hr_rfid.hr_rfid_group_officer", lang="en_US"
        )
        cls.hall, cls.store = cls.env["hr.rfid.access.group"].create(
            [{"name": "DepTour Hall"}, {"name": "DepTour Store"}]
        )
        cls.department = cls.env["hr.department"].create({"name": "DepTour Office"})
        cls.newcomer, cls.colleague = cls.env["hr.employee"].create(
            [
                {"name": name, "department_id": cls.department.id}
                for name in ("DepTour Newcomer", "DepTour Colleague")
            ]
        )

    def _set_default(self, group):
        window = (
            self.env["hr.department.add.def.acc.grs"]
            .with_user(self.manager)
            .with_context(active_ids=self.department.ids)
        )
        with Form(window) as form:
            form.acc_gr = group
        form.record.add_and_set_default_access_group()
        self.env.invalidate_all()

    def _groups(self, employee):
        return employee.hr_rfid_access_group_ids.access_group_id

    def test_the_button_sets_the_default_group(self):
        self.start_tour(
            f"/odoo/action-hr.hr_department_kanban_action/{self.department.id}",
            "hr_rfid_department_default_group_tour",
            login="dep_group_manager",
        )
        self.assertEqual(self.department.hr_rfid_default_access_group, self.hall)
        self.assertEqual(self.department.hr_rfid_allowed_access_groups, self.hall)
        self.assertEqual(self._groups(self.newcomer), self.hall)
        self.assertEqual(self._groups(self.colleague), self.hall)

    def test_who_has_access_keeps_it_and_the_other_groups_stay(self):
        self.department.with_context(no_hardware_commands=True).write(
            {"hr_rfid_allowed_access_groups": [Command.set(self.store.ids)]}
        )
        self.colleague.add_acc_gr(self.store)
        self.assertFalse(self.department.hr_rfid_default_access_group)

        self._set_default(self.hall)

        self.assertEqual(self.department.hr_rfid_default_access_group, self.hall)
        self.assertEqual(
            self.department.hr_rfid_allowed_access_groups, self.hall | self.store
        )
        self.assertEqual(self._groups(self.colleague), self.store)
        self.assertEqual(self._groups(self.newcomer), self.hall)

    def test_a_group_the_department_already_uses_becomes_the_default(self):
        self.department.hr_rfid_allowed_access_groups = self.store | self.hall
        self.department.hr_rfid_default_access_group = self.store
        self._set_default(self.hall)
        self.assertEqual(self.department.hr_rfid_default_access_group, self.hall)
        self.assertEqual(
            self.department.hr_rfid_allowed_access_groups, self.hall | self.store
        )

    def _allow(self, groups, **context):
        window = self.env["hr.department.acc.grs"].with_context(
            active_ids=self.department.ids, **context
        )
        window.create({"acc_grs": [Command.set(groups.ids)]}).add_acc_grs()
        self.env.invalidate_all()

    def test_the_groups_a_department_may_use_give_it_a_default(self):
        self._allow(self.hall | self.store)
        first = self.department.hr_rfid_allowed_access_groups[0]
        self.assertEqual(self.department.hr_rfid_default_access_group, first)
        self.assertEqual(self._groups(self.newcomer), first)

        self._allow(self.store)
        self.assertEqual(self.department.hr_rfid_default_access_group, self.store)

    def test_data_carried_in_decides_nothing_for_the_people(self):
        self._allow(self.hall, no_hardware_commands=True)
        self.assertEqual(self.department.hr_rfid_allowed_access_groups, self.hall)
        self.assertFalse(self.department.hr_rfid_default_access_group)
        self.assertFalse(self._groups(self.newcomer))

    def test_an_officer_is_not_offered_what_would_refuse(self):
        def offered(user):
            department = self.env["hr.department"].with_user(user)
            view = department.get_view(view_type="form", options={"toolbar": True})
            windows = {
                action["id"]
                for action in department.get_views(
                    [(False, "form")], {"toolbar": True}
                )["views"]["form"]["toolbar"].get("action", [])
            }
            bound = (
                self.env["ir.actions.act_window"]
                .search([("res_model", "in", DEPARTMENT_WINDOWS)])
                .ids
            )
            buttons = etree.fromstring(view["arch"]).xpath(
                "//button[@string='Set Default Access group']"
            )
            return len(windows.intersection(bound)), len(buttons)

        self.assertEqual(offered(self.manager), (3, 1))
        self.assertEqual(offered(self.officer), (0, 0))
        for model in (*DEPARTMENT_WINDOWS, "hr.department.add.def.acc.grs"):
            with self.subTest(model=model), self.assertRaises(AccessError):
                self.env[model].with_user(self.officer).check_access("create")
