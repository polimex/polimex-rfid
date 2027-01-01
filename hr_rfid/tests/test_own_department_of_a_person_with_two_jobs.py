# Part of Polimex Modules. See LICENSE file for full copyright and licensing details.
"""The head of department who works for two companies of the group.

One user, an employee record in each company, each in its own department, and
the right "Only show data from own department". With both companies switched on
and the employees of the user already read for the page (a value core keeps for
the whole request), every list of cards, passages, employees and departments
stopped with "Expected singleton".

What is promised: the data of both departments, and of no other one.
"""

from odoo import fields
from odoo.tests.common import TransactionCase, new_test_user, tagged

from odoo.addons.hr_rfid.tests.hardware import one_door

OWN = "hr_rfid.hr_rfid_view_own_department"
OWN_PEOPLE = "hr_rfid.hr_view_own_department"


@tagged("post_install", "-at_install", "rfid", "rfid_security")
class TestOwnDepartmentOfAPersonWithTwoJobs(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.companies = cls.env.company | cls.env["res.company"].create(
            {"name": "The Second Employer"}
        )
        cls.departments = cls.env["hr.department"].create(
            [
                {"name": name, "company_id": company.id}
                for name, company in (
                    ("Office", cls.companies[0]),
                    ("Stores", cls.companies[1]),
                    ("Somebody Else's", cls.companies[0]),
                )
            ]
        )
        cls.people = cls.env["hr.employee"].create(
            [
                {
                    "name": "Works in %s" % department.name,
                    "department_id": department.id,
                    "company_id": department.company_id.id,
                }
                for department in cls.departments
            ]
        )
        cls.cards = cls.env["hr.rfid.card"].create(
            [
                {
                    "number": "00012%05d" % number,
                    "employee_id": person.id,
                    "company_id": person.company_id.id,
                }
                for number, person in enumerate(cls.people, 1)
            ]
        )
        door, reader, _reader_out = one_door(cls.env, "Gate", 8871, 31)
        cls.passages = cls.env["hr.rfid.event.user"].create(
            [
                {
                    "employee_id": person.id,
                    "event_action": "1",
                    "door_id": door.id,
                    "reader_id": reader.id,
                    "ctrl_addr": reader.controller_id.ctrl_id,
                    "event_time": fields.Datetime.now(),
                }
                for person in cls.people
            ]
        )

    def _head(self, departments):
        user = new_test_user(
            self.env,
            login="head_of_%d" % len(departments),
            groups="hr_rfid.hr_rfid_group_officer,hr.group_hr_user,%s,%s"
            % (OWN, OWN_PEOPLE),
            company_id=self.companies[0].id,
            company_ids=[(6, 0, self.companies.ids)],
        )
        self.env["hr.employee"].create(
            [
                {
                    "name": "The Head",
                    "user_id": user.id,
                    "company_id": department.company_id.id,
                    "department_id": department.id,
                }
                for department in departments
            ]
        )
        return user

    def _sees(self, user, records):
        self.env.registry.clear_cache()
        self.env.invalidate_all()
        records = records.with_user(user).with_context(
            allowed_company_ids=self.companies.ids
        )
        self.assertEqual(len(records.env.user.employee_ids), len(user.employee_ids))
        found = records.search([("id", "in", records.ids)], order="id")
        return found.with_user(self.env.user)

    def test_both_departments_and_no_other(self):
        user = self._head(self.departments[:2])

        for records in (self.cards, self.passages, self.people, self.departments):
            with self.subTest(model=records._name):
                self.assertEqual(self._sees(user, records), records[:2])

    def test_the_head_of_one_sees_that_one(self):
        user = self._head(self.departments[:1])

        for records in (self.cards, self.passages, self.people, self.departments):
            with self.subTest(model=records._name):
                self.assertEqual(self._sees(user, records), records[:1])

    def test_somebody_with_no_employee_record_sees_nobody(self):
        """As before: people in no department are not theirs either."""
        user = self._head(self.departments[:0])
        self.people[2].department_id = False

        self.assertFalse(self._sees(user, self.cards))
        self.assertFalse(self._sees(user, self.passages))
        self.assertFalse(self._sees(user, self.people))
        self.assertFalse(self._sees(user, self.departments))
