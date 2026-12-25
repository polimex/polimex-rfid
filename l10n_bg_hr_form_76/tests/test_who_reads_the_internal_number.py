"""Who reads the internal number of an employee.

A field of the employee that is neither on the public profile nor limited to
the people of HR makes core refuse the WHOLE employee to everybody else: with
this module installed a viewer of the access control could not open a passage.
"""

from odoo.exceptions import AccessError
from odoo.tests.common import TransactionCase, new_test_user, tagged


@tagged("post_install", "-at_install", "form76_internal_number")
class TestWhoReadsTheInternalNumber(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.employee = cls.env["hr.employee"].create(
            {"name": "Ivan Petrov", "corporate_internal_number": "0042"}
        )
        cls.colleague = new_test_user(cls.env, "f76_colleague", "base.group_user")
        cls.hr_officer = new_test_user(cls.env, "f76_hr_officer", "hr.group_hr_user")
        cls.env.flush_all()
        cls.env.invalidate_all()

    def test_a_colleague_still_reads_whose_record_it_is(self):
        employee = self.employee.with_user(self.colleague)
        self.assertEqual(employee.name, "Ivan Petrov")

    def test_a_colleague_does_not_read_the_number(self):
        with self.assertRaises(AccessError):
            self.employee.with_user(self.colleague).read(["corporate_internal_number"])

    def test_the_people_of_hr_read_and_write_the_number(self):
        employee = self.employee.with_user(self.hr_officer)
        self.assertEqual(employee.corporate_internal_number, "0042")
        employee.corporate_internal_number = "0043"
        self.assertEqual(self.employee.corporate_internal_number, "0043")
