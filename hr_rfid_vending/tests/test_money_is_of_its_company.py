# Copyright 2026 Polimex Holding Ltd..
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
"""Sales, balances and refills are seen and changed by their own company."""

from odoo import fields
from odoo.exceptions import AccessError
from odoo.tests.common import TransactionCase, new_test_user, tagged
from odoo.tools import mute_logger


@tagged("standard", "post_install", "-at_install", "rfid", "rfid_vending")
class TestMoneyIsOfItsCompany(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.ours = cls.env["res.company"].create({"name": "Vending Ours"})
        cls.theirs = cls.env["res.company"].create({"name": "Vending Theirs"})
        cls.operator = new_test_user(
            cls.env,
            login="vending_company_operator",
            groups="base.group_user,hr.group_hr_user,"
            "hr_rfid.hr_rfid_group_officer,hr_rfid_vending.group_operator",
            company_id=cls.ours.id,
            company_ids=[(6, 0, cls.ours.ids)],
        )
        cls.our_sale = cls._sale(cls.ours, "771201")
        cls.their_sale = cls._sale(cls.theirs, "771202")

    @classmethod
    def _sale(cls, company, serial):
        """A sale of a product of NO company, the usual case."""
        module = cls.env["hr.rfid.webstack"].create(
            {"name": serial, "serial": serial, "company_id": company.id}
        )
        ctrl = cls.env["hr.rfid.ctrl"].create(
            {
                "name": serial,
                "ctrl_id": 1,
                "hw_version": "16",
                "webstack_id": module.id,
            }
        )
        reader = cls.env["hr.rfid.reader"].create(
            {"name": serial, "number": 1, "reader_type": "0", "controller_id": ctrl.id}
        )
        product = cls.env["product.template"].create(
            {"name": "Coffee %s" % serial, "company_id": False}
        )
        person = cls.env["hr.employee"].create(
            {"name": "Buyer %s" % serial, "company_id": company.id}
        )
        return cls.env["hr.rfid.vending.event"].create(
            {
                "event_action": "47",
                "event_time": fields.Datetime.now(),
                "controller_id": ctrl.id,
                "ctrl_addr": 1,
                "reader_id": reader.id,
                "employee_id": person.id,
                "item_sold_id": product.id,
                "transaction_price": 1,
            }
        )

    def _history(self, sale, env=None):
        return (env or self.env)["hr.rfid.vending.balance.history"].create(
            {
                "employee_id": sale.employee_id.id,
                "balance_change": -1,
                "balance_result": 9,
                "vending_event_id": sale.id,
            }
        )

    def _refill(self, company, env=None):
        return (env or self.env)["hr.rfid.vending.auto.refill"].create(
            {"name": "Refill", "company_id": company.id, "auto_refill_total": 5}
        )

    def _refused(self, action):
        with mute_logger("odoo.addons.base.models.ir_access"):
            with self.assertRaises(AccessError), self.env.cr.savepoint():
                action()

    def test_the_operator_works_with_the_money_of_the_company(self):
        mine = self.env(user=self.operator.id)
        history = self._history(self.our_sale, env=mine)
        self.assertTrue(history.search([("id", "=", history.id)]))
        history.write({"balance_change": 0})
        self._refill(self.ours, env=mine).write({"auto_refill_total": 6})
        self.our_sale.with_user(self.operator).write({"transaction_price": 2})
        self.assertEqual(self.our_sale.transaction_price, 2)

    def test_the_operator_tops_up_an_employee_of_the_company(self):
        person = self.our_sale.employee_id.with_user(self.operator)
        history = person.hr_rfid_vending_add_to_balance(5)
        self.assertEqual(history.balance_change, 5)

    def test_the_money_of_another_company_is_not_changed(self):
        mine = self.env(user=self.operator.id)
        for record, vals in (
            (self.their_sale, {"transaction_price": 2}),
            (self._history(self.their_sale), {"balance_change": 0}),
            (self._refill(self.theirs), {"auto_refill_total": 6}),
        ):
            record = record.with_user(self.operator)
            self._refused(lambda r=record, v=vals: r.write(v))
            self._refused(record.unlink)
        self._refused(lambda: self._history(self.their_sale, env=mine))
        self._refused(lambda: self._refill(self.theirs, env=mine))

    def test_a_product_of_no_company_does_not_show_the_sale_to_all(self):
        seen = self.env["hr.rfid.vending.balance.history"].with_user(self.operator)
        theirs, ours = self._history(self.their_sale), self._history(self.our_sale)
        theirs.item_id = self.their_sale.item_sold_id
        self.assertFalse(theirs.item_id.company_id)
        self.assertEqual(seen.search([("id", "in", (theirs + ours).ids)]), ours)

    def test_a_sale_of_our_product_to_a_guest_is_seen_not_changed(self):
        history = self._history(self.their_sale)
        history.item_id = self.our_sale.item_sold_id
        history.item_id.company_id = self.ours
        mine = history.with_user(self.operator)
        self.assertTrue(mine.search([("id", "=", history.id)]))
        self._refused(lambda: mine.write({"balance_change": 0}))

    def test_the_history_keeps_the_product_sold(self):
        """Also after the sale itself is deleted."""
        history = self._history(self.our_sale)
        product = self.our_sale.item_sold_id
        self.assertEqual(history.item_id, product)

        self.our_sale.unlink()

        history = history.search(
            [("id", "=", history.id), ("item_id", "=", product.id)]
        )
        self.assertTrue(history)
        self.assertFalse(history.vending_event_id)

    def test_a_balance_changed_by_hand_has_no_product(self):
        history = self.our_sale.employee_id.hr_rfid_vending_add_to_balance(5)
        self.assertFalse(history.item_id)
