# Copyright 2026 Polimex Holding Ltd.
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
"""Every company has its own set of work codes.

The help of the company field promises it, and a common uniqueness refused the
second company its own "0001". Now that two companies may use one number, a
reader takes the code of the company of the person who typed it.
"""

from psycopg2.errors import UniqueViolation

from odoo import fields
from odoo.tests import TransactionCase, tagged
from odoo.tools import mute_logger

from odoo.addons.hr_rfid.tests.hardware import one_door


@tagged("post_install", "-at_install", "rfid", "rfid_workcode_company")
class TestAWorkCodeBelongsToItsCompany(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.ours, cls.theirs = cls.env["res.company"].create(
            [{"name": "Work codes A"}, {"name": "Work codes B"}]
        )
        cls.door, cls.reader, _out = one_door(cls.env, "Codes", 7304, 8)
        cls.module = cls.door.controller_id.webstack_id
        cls.module.company_id = cls.ours

    def _code(self, company, number="4821", action="start"):
        return self.env["hr.rfid.workcode"].create(
            {
                "name": f"Code of {company.name or 'everybody'}",
                "workcode": number,
                "user_action": action,
                "company_id": company.id,
            }
        )

    def _refused(self, company):
        with (
            mute_logger("odoo.sql_db"),
            self.assertRaises(UniqueViolation),
            self.env.cr.savepoint(),
        ):
            self._code(company)

    def _card(self, company, number):
        person = self.env["res.partner"].create(
            {"name": "Typed a code", "company_id": company.id}
        )
        return self.env["hr.rfid.card"].create(
            {"number": number, "contact_id": person.id, "company_id": company.id}
        )

    def _typed(self, card):
        event = {}
        self.module._hw_resolve_workcode(event, "4821", card)
        return event

    def test_two_companies_use_the_same_number(self):
        self.assertNotEqual(self._code(self.ours), self._code(self.theirs))

    def test_one_company_uses_a_number_once(self):
        self._code(self.ours)
        self._refused(self.ours)

    def test_the_codes_without_a_company_are_one_set_too(self):
        nobody = self.env["res.company"]
        self._code(self.ours)
        self._code(nobody)
        self._refused(nobody)

    def test_the_code_of_the_persons_company_is_taken(self):
        ours, theirs = self._code(self.ours), self._code(self.theirs, action="break")

        for card, code in (
            (self._card(self.ours, "0730400001"), ours),
            (self._card(self.theirs, "0730400002"), theirs),
            (self.env["hr.rfid.card"], ours),
        ):
            self.assertEqual(self._typed(card), {"workcode_id": code.id})

    def test_whichever_company_made_its_code_first(self):
        theirs, ours = self._code(self.theirs), self._code(self.ours)

        self.assertEqual(
            self._typed(self._card(self.theirs, "0730400003")),
            {"workcode_id": theirs.id},
        )
        self.assertEqual(
            self._typed(self._card(self.ours, "0730400004")),
            {"workcode_id": ours.id},
        )

    def test_a_code_of_another_company_is_not_taken(self):
        self._code(self.theirs)

        self.assertEqual(
            self._typed(self._card(self.ours, "0730400005")), {"workcode": "4821"}
        )

    def test_a_guest_company_without_the_code_uses_that_of_the_module(self):
        ours = self._code(self.ours)

        self.assertEqual(
            self._typed(self._card(self.theirs, "0730400006")),
            {"workcode_id": ours.id},
        )

    def test_a_code_for_every_company_is_taken_last(self):
        everybodys = self._code(self.env["res.company"])
        card = self._card(self.theirs, "0730400007")
        nobodys_card = self._card(self.env["res.company"], "0730400008")
        self.assertEqual(self._typed(card), {"workcode_id": everybodys.id})

        ours = self._code(self.ours)
        self.assertEqual(self._typed(card), {"workcode_id": ours.id})
        self.assertEqual(self._typed(nobodys_card), {"workcode_id": ours.id})

        theirs = self._code(self.theirs)
        self.assertEqual(self._typed(card), {"workcode_id": theirs.id})

    def test_a_code_for_every_company_typed_at_a_reader(self):
        everybodys = self._code(self.env["res.company"])
        card = self._card(self.ours, "0730400009")
        self.reader.mode = "03"
        now = fields.Datetime.now()

        self.module._hw_parse_event(
            {
                "convertor": self.module.serial,
                "key": self.module.key,
                "event": {
                    "bos": 1,
                    "tos": 1,
                    "card": card.number,
                    "cmd": "FA",
                    "date": now.strftime("%m.%d.%y"),
                    "time": now.strftime("%H:%M:%S"),
                    "day": now.isoweekday(),
                    "dt": "4821",
                    "err": 0,
                    "event_n": 3,
                    "id": self.door.controller_id.ctrl_id,
                    "reader": 1,
                },
            }
        )

        event = self.env["hr.rfid.event.user"].search([("card_id", "=", card.id)])
        self.assertEqual(event.workcode_id, everybodys)

    def test_the_common_uniqueness_is_gone_from_the_database(self):
        self.env.cr.execute(
            "SELECT conname FROM pg_constraint"
            " WHERE conrelid = 'hr_rfid_workcode'::regclass AND contype = 'u'"
        )
        self.assertFalse(self.env.cr.fetchall())
