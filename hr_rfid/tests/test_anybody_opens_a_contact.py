"""Whoever works with contacts opens them, also without the rights of HR.

The form of a contact asks whether the contact is an employee, to hide what is
kept with the employee. How many employees a contact has is a field of HR, so
the form was refused to everybody else.
"""

from odoo.tests import Form, new_test_user
from odoo.tests.common import TransactionCase, tagged


@tagged("post_install", "-at_install", "rfid_contact_form")
class TestAnybodyOpensAContact(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.seller = new_test_user(
            cls.env,
            login="no_hr_rights",
            groups="base.group_user,base.group_partner_manager",
        )
        cls.visitor = cls.env["res.partner"].create({"name": "Visitor"})
        cls.worker = (
            cls.env["hr.employee"]
            .create(
                {"name": "Worker", "company_id": cls.env.company.id},
            )
            .work_contact_id
        )

    def _as_the_seller(self, contact):
        # What was read before with more rights would hide the refusal.
        self.env.flush_all()
        self.env.invalidate_all()
        return contact.with_user(self.seller)

    def test_the_form_of_a_contact_opens(self):
        self.assertFalse(self.seller.has_group("hr.group_hr_user"))
        for contact, is_employee in ((self.visitor, False), (self.worker, True)):
            with Form(self._as_the_seller(contact)) as form:
                self.assertEqual(form.is_employee, is_employee, contact.name)
                form.comment = "Called back"

    def test_a_new_contact_is_entered(self):
        with Form(self._as_the_seller(self.env["res.partner"])) as form:
            form.name = "New Customer"

        self.assertFalse(form.record.is_employee)

    def test_an_employee_of_a_company_the_person_does_not_work_in_is_not_told(self):
        """As HR sees it: by the companies the person works in."""
        neighbours = self.env["res.company"].create({"name": "Neighbours"})
        stranger = (
            self.env["hr.employee"]
            .create(
                {"name": "Stranger", "company_id": neighbours.id},
            )
            .work_contact_id
        )

        self.assertFalse(self._as_the_seller(stranger).is_employee)
