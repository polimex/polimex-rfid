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
from odoo.exceptions import AccessError
from odoo.tests.common import TransactionCase, new_test_user, tagged

from odoo.addons.hr_rfid.tests.hardware import one_door

OWN = "hr_rfid.hr_rfid_view_own_department"
OWN_PEOPLE = "hr_rfid.hr_view_own_department"
OFFICER = "hr_rfid.hr_rfid_group_officer,hr.group_hr_user"
# Every other group that gives the cards, the people, the passages or the scans.
EVERYTHING = (
    "hr_rfid.hr_rfid_group_manager,hr_rfid.hr_rfid_view_rfid_data,"
    "base.group_erp_manager,hr.group_hr_manager"
)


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
        module = reader.controller_id.webstack_id
        exchange = cls.env["hr.rfid.barcode.exchange"].create(
            {"webstack_id": module.id, "kind": "quick"}
        )
        cls.scans = cls.env["hr.rfid.barcode.scan"].create(
            [
                {
                    "employee_id": person.id,
                    "webstack_id": module.id,
                    "exchange_id": exchange.id,
                    "reader_id": reader.id,
                    "code": "T%s" % person.id,
                }
                for person in cls.people
            ]
        )

    def _head(self, departments, groups=f"{OFFICER},{OWN},{OWN_PEOPLE}"):
        user = new_test_user(
            self.env,
            login="head_of_%d" % len(departments),
            groups=groups,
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
        self.env.transaction.invalidate_ormcache()
        self.env.invalidate_all()
        records = records.with_user(user).with_context(
            allowed_company_ids=self.companies.ids
        )
        self.assertEqual(len(records.env.user.employee_ids), len(user.employee_ids))
        # Asked of the model, as every list asks. Asked of the records
        # themselves, core looks at the rights on them first, and where one is
        # forbidden it answers with the public cards of the employees.
        found = records.browse().search([("id", "in", records.ids)], order="id")
        return found.with_user(self.env.user)

    def test_both_departments_and_no_other(self):
        user = self._head(self.departments[:2])

        for records in self._all_kinds():
            with self.subTest(model=records._name):
                self.assertEqual(self._sees(user, records), records[:2])

    def test_the_head_of_one_sees_that_one(self):
        user = self._head(self.departments[:1])

        for records in self._all_kinds():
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
        self.assertFalse(self._sees(user, self.scans))

    def _all_kinds(self):
        return (
            self.cards,
            self.passages,
            self.scans,
            self.people,
            self.departments,
        )

    def test_a_scan_of_nobody_known_is_of_no_department(self):
        user = self._head(self.departments[:1])
        nobody = self.scans[0].copy({"employee_id": False})
        self.people[2].department_id = False

        self.assertEqual(self._sees(user, self.scans | nobody), self.scans[:1])

    def test_other_groups_of_the_person_do_not_open_the_rest(self):
        """The groups of a person add up. "Only own department" still holds."""
        user = self._head(self.departments[:1], f"{EVERYTHING},{OWN},{OWN_PEOPLE}")

        for records in self._all_kinds():
            with self.subTest(model=records._name):
                self.assertEqual(self._sees(user, records), records[:1])

    def test_what_is_not_seen_is_not_changed_either(self):
        user = self._head(self.departments[:1], f"{EVERYTHING},{OWN},{OWN_PEOPLE}")

        for records in self._all_kinds():
            own, foreign = records[0].with_user(user), records[2].with_user(user)
            for operation in ("read", "write", "unlink"):
                if records is self.scans and operation == "write":
                    continue  # nobody changes a scan
                with self.subTest(model=records._name, operation=operation):
                    self.assertTrue(own.has_access(operation))
                    self.assertFalse(foreign.has_access(operation))

    def test_a_card_is_given_and_changed_in_the_own_department_only(self):
        user = self._head(self.departments[:1])
        Card = self.env["hr.rfid.card"].with_user(user).with_context(lang="en_US")
        own, foreign = (
            {
                "number": "00077%05d" % person.id,
                "employee_id": person.id,
                "company_id": person.company_id.id,
            }
            for person in (self.people[0], self.people[2])
        )

        self.assertTrue(Card.create(own))
        with self.assertRaises(AccessError) as caught:
            Card.create(foreign)
        self.assertIn("doesn't have 'create' access to", str(caught.exception))

        self.cards[0].with_env(Card.env).active = False
        self.assertFalse(self.cards[0].active)
        with self.assertRaises(AccessError) as caught:
            self.cards[2].with_env(Card.env).active = False
        self.assertIn("doesn't have 'read' access to", str(caught.exception))

    def test_without_the_right_all_departments_are_seen(self):
        """And each of the two limits only its own part."""
        for number, (group, limited) in enumerate(
            (
                (False, ()),
                (OWN, (self.cards, self.passages, self.scans)),
                (OWN_PEOPLE, (self.people, self.departments)),
            )
        ):
            user = self._head(
                self.departments[:1], ",".join(filter(None, (OFFICER, group)))
            )
            user.login = f"already_asked_{number}"
            for records in self._all_kinds():
                expected = records[:1] if records in limited else records
                with self.subTest(group=group, model=records._name):
                    self.assertEqual(self._sees(user, records), expected)
