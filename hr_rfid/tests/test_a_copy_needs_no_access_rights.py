# Copyright 2027 Polimex Holding Ltd.
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
"""Whoever keeps the contacts or the departments duplicates them, also without
any right in the access control. A PIN code is of one person: no copy has it."""

from odoo.tests.common import TransactionCase, new_test_user, tagged


@tagged("post_install", "-at_install", "rfid", "rfid_security")
class TestACopyNeedsNoAccessRights(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        keeper = "base.group_user,base.group_partner_manager,hr.group_hr_user"
        cls.keeper = new_test_user(cls.env, login="copies_only", groups=keeper)
        cls.operator = new_test_user(
            cls.env,
            login="copies_and_gives_access",
            groups=keeper + ",hr_rfid.hr_rfid_group_officer",
        )
        cls.contact = cls.env["res.partner"].create(
            {"name": "Guest", "phone": "+359888000000", "hr_rfid_pin_code": "1234"}
        )
        cls.group = cls.env["hr.rfid.access.group"].create({"name": "Office doors"})
        cls.department = cls.env["hr.department"].create(
            {
                "name": "Office",
                "hr_rfid_allowed_access_groups": [(6, 0, cls.group.ids)],
                "hr_rfid_default_access_group": cls.group.id,
            }
        )

    def _copy(self, record, user, default=None):
        # What was read with other rights must not answer for the person.
        self.env["base"].flush()
        self.env["base"].invalidate_cache()
        return record.with_user(user).copy(default).sudo()

    def test_a_contact_is_duplicated_without_its_pin_code(self):
        for user in (self.keeper, self.operator):
            with self.subTest(user.login):
                made = self._copy(self.contact, user)
                self.assertEqual(made.phone, self.contact.phone)
                self.assertEqual(made.hr_rfid_pin_code, "0000")
        self.assertEqual(self.contact.hr_rfid_pin_code, "1234")

    def test_an_employee_is_copied_without_the_pin_code(self):
        person = self.env["hr.employee"].create(
            {"name": "Person", "hr_rfid_pin_code": "1234"}
        )
        self.assertNotIn("hr_rfid_pin_code", person.copy_data()[0])

    def test_a_department_is_duplicated_without_what_is_not_seen(self):
        made = self._copy(self.department, self.keeper)
        self.assertTrue(made)
        self.assertFalse(made.hr_rfid_allowed_access_groups)
        self.assertFalse(made.hr_rfid_default_access_group)
        self.assertEqual(self.department.hr_rfid_default_access_group, self.group)

    def test_whoever_gives_access_duplicates_the_department_whole(self):
        made = self._copy(self.department, self.operator)
        self.assertEqual(made.hr_rfid_allowed_access_groups, self.group)
        self.assertEqual(made.hr_rfid_default_access_group, self.group)

    def test_what_is_chosen_for_the_copy_stays(self):
        other = self.env["hr.rfid.access.group"].create({"name": "Store doors"})
        made = self._copy(
            self.department,
            self.operator,
            {
                "hr_rfid_allowed_access_groups": [(6, 0, other.ids)],
                "hr_rfid_default_access_group": other.id,
            },
        )
        self.assertEqual(made.hr_rfid_default_access_group, other)

    def _keeper_of_groups(self, login, groups="", **values):
        return new_test_user(
            self.env,
            login=login,
            groups="base.group_user,hr_rfid.hr_rfid_group_manager" + groups,
            **values,
        )

    def test_an_emergency_group_is_duplicated_where_companies_are_not_shown(self):
        group = self.env["hr.rfid.ctrl.emergency.group"].create({"name": "Floor 1"})
        made = self._copy(group, self._keeper_of_groups("one_company"))
        self.assertIn("Floor 1", made.name)
        self.assertEqual(made.company_id, self.env.company)

    def test_an_emergency_group_is_duplicated_in_its_own_company(self):
        other = self.env["res.company"].create({"name": "Other company"})
        group = self.env["hr.rfid.ctrl.emergency.group"].create(
            {"name": "Floor 1", "company_id": other.id}
        )
        keeper = self._keeper_of_groups(
            "two_companies",
            ",base.group_multi_company",
            company_id=self.env.company.id,
            company_ids=[(6, 0, (self.env.company | other).ids)],
        )
        self.assertEqual(self._copy(group, keeper).company_id, other)
