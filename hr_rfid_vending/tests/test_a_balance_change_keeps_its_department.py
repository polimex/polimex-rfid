# Copyright 2026 Polimex Holding Ltd.
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
"""The money of a department stays with it when the person moves to another."""

from datetime import timedelta

from odoo import fields
from odoo.tests import TransactionCase, tagged

from .test_vending_event_search import vending_event, vending_machine


@tagged("post_install", "-at_install", "rfid_vending", "rfid_vending_department")
class TestABalanceChangeKeepsItsDepartment(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.lab, cls.office = cls.env["hr.department"].create(
            [{"name": "Lab"}, {"name": "Office"}]
        )
        cls.buyer = cls.env["hr.employee"].create(
            {
                "name": "Moved",
                "department_id": cls.lab.id,
                "date_version": "2020-01-01",
            }
        )

    def _forget(self):
        self.env.flush_all()
        self.env.invalidate_all()

    def test_a_move_does_not_take_the_old_changes_along(self):
        before = self.buyer.hr_rfid_vending_add_to_balance(5)
        self.assertEqual(before.department_id, self.lab)

        self.buyer.department_id = self.office
        self._forget()

        self.assertEqual(before.department_id, self.lab)
        after = self.buyer.hr_rfid_vending_add_to_balance(5)
        self.assertEqual(after.department_id, self.office)

    def test_a_purchase_reported_after_the_move(self):
        """The machine was out of touch: the purchase is of the department
        where the person was when buying, its return is of today's."""
        ctrl, reader = vending_machine(self.env, "VDEPT0001")
        today = fields.Date.today()
        self.buyer.create_version(
            {
                "date_version": today - timedelta(days=10),
                "department_id": self.office.id,
            }
        )
        self._forget()
        sale = vending_event(
            self.env,
            ctrl,
            reader,
            "50",
            employee_id=self.buyer.id,
            event_time=fields.Datetime.now() - timedelta(days=20),
        )

        bought = self.buyer.hr_rfid_vending_purchase(1, ev=sale.id)
        returned = self.buyer.hr_rfid_vending_add_to_balance(1, ev=sale.id)

        self.assertEqual(sale.department_id, self.lab)
        self.assertEqual((bought.kind, returned.kind), ("purchase", "reversal"))
        self.assertEqual(bought.department_id, self.lab)
        self.assertEqual(returned.department_id, self.office)
