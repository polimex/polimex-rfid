# Copyright 2026 Polimex Holding Ltd..
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
"""A passage is changed by its own company only.

The RFID manager may write passages. The company rule covered reading only, so
the manager of one company could change or add passages of another by number.
"""

from odoo import fields
from odoo.exceptions import AccessError
from odoo.tests.common import TransactionCase, new_test_user, tagged
from odoo.tools import mute_logger


@tagged("standard", "post_install", "-at_install", "rfid", "rfid_security")
class TestPassagesAreChangedByTheirCompany(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.ours = cls.env["res.company"].create({"name": "Passages Ours"})
        cls.theirs = cls.env["res.company"].create({"name": "Passages Theirs"})
        cls.manager = new_test_user(
            cls.env,
            login="passages_manager",
            groups="base.group_user,hr_rfid.hr_rfid_group_manager",
            company_id=cls.ours.id,
            company_ids=[(6, 0, cls.ours.ids)],
        )
        cls.our_reader = cls._reader(cls.ours, "771101")
        cls.their_reader = cls._reader(cls.theirs, "771102")
        cls.our_person = cls._person(cls.ours)
        cls.their_person = cls._person(cls.theirs)

    @classmethod
    def _person(cls, company):
        return cls.env["hr.employee"].create(
            {"name": "Person of %s" % company.name, "company_id": company.id}
        )

    @classmethod
    def _reader(cls, company, serial):
        module = cls.env["hr.rfid.webstack"].create(
            {"name": serial, "serial": serial, "company_id": company.id}
        )
        ctrl = cls.env["hr.rfid.ctrl"].create(
            {"name": serial, "ctrl_id": 1, "webstack_id": module.id}
        )
        return cls.env["hr.rfid.reader"].create(
            {
                "name": serial,
                "number": 1,
                "reader_type": "0",
                "controller_id": ctrl.id,
            }
        )

    def _passage(self, reader, person=None, env=None, contact=None):
        return (env or self.env)["hr.rfid.event.user"].create(
            {
                "event_time": fields.Datetime.now(),
                "event_action": "1",
                "reader_id": reader.id,
                "ctrl_addr": 1,
                "employee_id": person.id if person else False,
                "contact_id": contact.id if contact else False,
            }
        )

    def _changes(self, passage):
        passage.with_user(self.manager).write({"event_action": "2"})
        passage.flush_model() if hasattr(passage, "flush_model") else passage.flush()

    def test_the_manager_changes_the_passages_of_the_company(self):
        passage = self._passage(self.our_reader, self.our_person)
        self._changes(passage)
        self.assertEqual(passage.event_action, "2")
        as_manager = self.env(user=self.manager.id)
        self.assertTrue(self._passage(self.our_reader, self.our_person, env=as_manager))

    def test_a_passage_of_another_company_stays_as_it_is(self):
        passage = self._passage(self.their_reader, self.their_person)
        with mute_logger("odoo.addons.base.models.ir_access"):
            with self.assertRaises(AccessError):
                self._changes(passage)
        self.env.invalidate_all() if hasattr(
            self.env, "invalidate_all"
        ) else passage.invalidate_cache()
        self.assertEqual(passage.event_action, "1")

    def test_a_passage_is_not_added_for_another_company(self):
        as_manager = self.env(user=self.manager.id)
        with mute_logger("odoo.addons.base.models.ir_access"):
            with self.assertRaises(AccessError):
                self._passage(self.their_reader, self.their_person, env=as_manager)

    def test_a_module_shared_with_us_does_not_give_us_its_unknown_cards(self):
        """The sharing company sees them; the owner of the module changes them."""
        self.their_reader.controller_id.webstack_id.shared_company_ids = self.ours
        passage = self._passage(self.their_reader)
        seen = self.env["hr.rfid.event.user"].with_user(self.manager)
        self.assertTrue(seen.search([("id", "=", passage.id)]))
        with mute_logger("odoo.addons.base.models.ir_access"):
            with self.assertRaises(AccessError):
                self._changes(passage)

    def test_a_guest_of_no_company_is_of_the_company_of_the_door(self):
        guest = self.env["res.partner"].create({"name": "Guest", "company_id": False})
        self.assertFalse(guest.company_id)
        ours = self._passage(self.our_reader, contact=guest)
        self._changes(ours)
        self.assertEqual(ours.event_action, "2")
        theirs = self._passage(self.their_reader, contact=guest)
        with mute_logger("odoo.addons.base.models.ir_access"):
            with self.assertRaises(AccessError):
                self._changes(theirs)

    def test_an_unknown_card_is_of_the_company_of_the_door(self):
        ours = self._passage(self.our_reader)
        self._changes(ours)
        self.assertEqual(ours.event_action, "2")
        theirs = self._passage(self.their_reader)
        with mute_logger("odoo.addons.base.models.ir_access"):
            with self.assertRaises(AccessError):
                self._changes(theirs)
