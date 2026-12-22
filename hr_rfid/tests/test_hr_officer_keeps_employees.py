# Copyright 2026 Polimex Holding Ltd..
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
"""An HR officer with no rights in the access control keeps the employees.

The cards and access groups follow the employee by themselves; what they are
stays hidden from the HR officer.
"""

from datetime import timedelta
from unittest.mock import patch

from odoo import fields
from odoo.exceptions import AccessError
from odoo.tests.common import TransactionCase, new_test_user, tagged


@tagged("standard", "post_install", "-at_install", "rfid", "rfid_security")
class TestHrOfficerKeepsEmployees(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.officer = new_test_user(
            cls.env,
            login="hr_only_officer",
            groups="base.group_user,hr.group_hr_user,base.group_partner_manager",
        )
        groups = cls.env["hr.rfid.access.group"].create(
            [{"name": "Office doors"}, {"name": "Store doors"}]
        )
        cls.office, cls.store = cls.env["hr.department"].create(
            [
                {
                    "name": group.name,
                    "hr_rfid_allowed_access_groups": [(6, 0, group.ids)],
                    "hr_rfid_default_access_group": group.id,
                }
                for group in groups
            ]
        )

    def _new(self):
        employee = (
            self.env["hr.employee"]
            .with_user(self.officer)
            .create({"name": "New Person", "department_id": self.office.id})
        )
        self._forget()
        return employee

    def _forget(self):
        """What was read with other rights must not answer for the officer."""
        if hasattr(self.env, "invalidate_all"):
            self.env.flush_all()
            self.env.invalidate_all()
        else:
            self.env["hr.employee"].flush()
            self.env["hr.employee"].invalidate_cache()

    def _groups(self, employee):
        return employee.sudo().hr_rfid_access_group_ids.access_group_id

    def test_a_new_employee_gets_the_access_of_the_department(self):
        self.assertFalse(self.officer.has_group("hr_rfid.hr_rfid_group_officer"))
        self.assertEqual(
            self._groups(self._new()), self.office.hr_rfid_default_access_group
        )

    def test_the_name_is_changed_and_the_access_stays(self):
        employee = self._new()
        employee.write({"name": "Renamed Person"})
        self.assertEqual(employee.name, "Renamed Person")
        self.assertEqual(
            self._groups(employee), self.office.hr_rfid_default_access_group
        )

    def test_the_access_follows_the_department(self):
        employee = self._new()
        employee.write({"department_id": self.store.id})
        self.assertEqual(
            self._groups(employee), self.store.hr_rfid_default_access_group
        )

    def test_the_cards_stop_with_the_employee(self):
        employee = self._new()
        card = self.env["hr.rfid.card"].create(
            {"number": "0012345678", "employee_id": employee.id}
        )
        self._forget()
        employee.write({"active": False})
        self.assertFalse(card.active)
        self._forget()
        employee.write({"active": True})
        self.assertTrue(card.active)

    def test_a_card_stopped_by_hand_does_not_come_back_with_the_person(self):
        contact = self.env["res.partner"].create({"name": "Guest Person"})
        for owner, field, kind in (
            (self._new(), "employee_id", 1),
            (contact, "contact_id", 2),
        ):
            working, lost = self.env["hr.rfid.card"].create(
                [
                    {"number": "00123456%s%s" % (number, kind), field: owner.id}
                    for number in (7, 8)
                ]
            )
            lost.active = False
            self._forget()
            owner.with_user(self.officer).write({"active": False})
            self.assertFalse(working.active)
            self._forget()
            owner.with_user(self.officer).write({"active": True})
            self.assertTrue(working.active)
            self.assertFalse(lost.active)
            contact = owner
        self._forget()
        contact.with_user(self.officer).unlink()
        self.assertFalse(working.exists())

    def test_the_cards_of_an_archived_person_wait_for_the_person(self):
        """Also a card with an end date, which is otherwise switched on by time."""
        employee = self._new()
        now = fields.Datetime.now()
        card = self.env["hr.rfid.card"].create(
            {
                "number": "0012345670",
                "employee_id": employee.id,
                "activate_on": now - timedelta(days=1),
                "deactivate_on": now + timedelta(days=30),
            }
        )
        self._forget()
        employee.write({"active": False})
        self.env["hr.rfid.card"]._update_cards()
        self.assertFalse(card.active)
        self._forget()
        employee.write({"active": True})
        self.assertTrue(card.active)

    def test_a_lost_card_with_an_end_date_is_not_switched_on_by_time(self):
        """New dates mean it is to be used again; a later start is no stop."""
        now = fields.Datetime.now()
        card = self.env["hr.rfid.card"].create(
            {
                "number": "0012345671",
                "employee_id": self._new().id,
                "activate_on": now - timedelta(days=1),
                "deactivate_on": now + timedelta(days=30),
            }
        )
        card.active = False
        self.env["hr.rfid.card"]._update_cards()
        self.assertFalse(card.active)
        self.assertEqual(card.stopped_by, "hand")

        card.deactivate_on = now + timedelta(days=60)
        self.env["hr.rfid.card"]._update_cards()
        self.assertTrue(card.active)

        card.write({"active": False, "activate_on": now + timedelta(days=1)})
        self.assertFalse(card.stopped_by)
        card.activate_on = now - timedelta(days=1)
        self.env["hr.rfid.card"]._update_cards()
        self.assertTrue(card.active)

        card.deactivate_on = now - timedelta(hours=1)
        self.env["hr.rfid.card"]._update_cards()
        self.assertFalse(card.active)
        self.assertFalse(card.stopped_by)

    def test_a_card_lost_before_its_start_stays_stopped(self):
        now = fields.Datetime.now()
        card = self.env["hr.rfid.card"].create(
            {
                "number": "0012345672",
                "employee_id": self._new().id,
                "activate_on": now + timedelta(days=1),
                "deactivate_on": now + timedelta(days=30),
            }
        )
        card.active = False
        self.assertEqual(card.stopped_by, "hand")

    def test_a_card_given_to_another_person_does_not_follow_the_first(self):
        first, second = self._new(), self._new()
        card = self.env["hr.rfid.card"].create(
            {"number": "0012345673", "employee_id": first.id}
        )
        first.write({"active": False})
        self.assertEqual(card.stopped_by, "owner")
        card.employee_id = second
        second.write({"active": False})
        second.write({"active": True})
        self.assertFalse(card.active)

    def test_the_pin_code_of_a_contact_is_of_the_access_control(self):
        contact = (
            self.env["res.partner"]
            .with_user(self.officer)
            .create({"name": "Guest With A Card"})
        )
        card = self.env["hr.rfid.card"].create(
            {"number": "0012345674", "contact_id": contact.id}
        )
        self._forget()
        with self.assertRaises(AccessError):
            contact.write({"hr_rfid_pin_code": "1234"})
        with self.assertRaises(AccessError):
            contact.read(["hr_rfid_pin_code"])
        contact.write({"name": "Guest Renamed"})
        viewer = new_test_user(
            self.env,
            login="cards_viewer",
            groups="base.group_user,hr_rfid.hr_rfid_group_viewer",
        )
        self._forget()
        seen = card.with_user(viewer).read(["number"])[0]
        self.assertEqual(seen["number"], "0012345674")
        fields_seen = self.env["hr.rfid.card"].with_user(viewer).fields_get()
        self.assertNotIn("pin_code", fields_seen)

    def test_the_doors_of_another_company_are_not_given(self):
        """The department is of no company, its default group is of another."""
        self.store.hr_rfid_default_access_group.company_id = self.env[
            "res.company"
        ].create({"name": "Doors Of Another"})
        self.store.company_id = False
        employee = self._new()
        employee.write({"department_id": self.store.id})
        self.assertEqual(employee.department_id, self.store)
        self.assertFalse(self._groups(employee))

    def test_a_department_of_another_time_changes_no_doors_today(self):
        """The officer edits a future version of the employee."""
        employee = self._new()
        later = employee.sudo().create_version(
            {"date_version": fields.Date.today() + timedelta(days=30)}
        )
        self._forget()
        employee.with_context(version_id=later.id).write(
            {"department_id": self.store.id}
        )
        self.assertEqual(later.department_id, self.store)
        self.assertEqual(employee.sudo().department_id, self.office)
        self.assertEqual(
            self._groups(employee), self.office.hr_rfid_default_access_group
        )

    def test_an_employee_is_deleted_with_the_cards_only_by_who_may(self):
        employee = self._new()
        card = self.env["hr.rfid.card"].create(
            {"number": "0012345679", "employee_id": employee.id}
        )
        self._forget()
        anyone = new_test_user(self.env, login="no_hr", groups="base.group_user")
        cards = type(self.env["hr.rfid.card"])
        with patch.object(cards, "unlink") as deleted:
            with self.assertRaises(AccessError):
                employee.with_user(anyone).unlink()
        deleted.assert_not_called()
        employee.unlink()
        self.assertFalse(card.exists())

    def test_the_pin_code_stays_hidden(self):
        employee = self._new()
        with self.assertRaises(AccessError):
            employee.read(["hr_rfid_pin_code"])
        with self.assertRaises(AccessError):
            employee.write({"hr_rfid_pin_code": "1234"})
