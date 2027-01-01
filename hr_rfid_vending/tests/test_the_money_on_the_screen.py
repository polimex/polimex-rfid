# Copyright 2026 Polimex Holding Ltd.
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
"""What the operator clicks and reads when they work with the money.

Each tour is run as the vending operator, on a computer and on a phone.
"""

from odoo.exceptions import AccessError
from odoo.fields import Command
from odoo.tests.common import HttpCase, new_test_user, tagged

from .vending_common import VendingMoneyCase


@tagged("post_install", "-at_install", "rfid_vending", "rfid_vending_money")
class TestTheMoneyOnTheScreen(VendingMoneyCase, HttpCase):
    _registry_readonly_enabled = False

    def _on_a_phone(self):
        self.browser_size = "375x667"
        self.touch_enabled = True

    def _open(self, action, record, tour, user=None):
        self.start_tour(
            "/odoo/action-%s/%d" % (action, record.id),
            tour,
            login=(user or self.operator).login,
        )
        self.env.invalidate_all()

    def _a_price_is_refused(self):
        self._slots(self._a_product("MoneyTour Coffee", 1.12))
        self._open(
            "hr_rfid.hr_rfid_ctrl_action",
            self.machine,
            "hr_rfid_vending_price_refused_tour",
        )
        self.assertEqual(self.machine.scale_factor, 1)
        # 112 units: 0x70, the last pair of the first row.
        self.assertEqual(self.machine.io_table[:16], "0F0F0F0F0F0F0700")

    def test_a_refused_price_is_read_and_put_right(self):
        self._a_price_is_refused()

    def test_a_refused_price_is_read_and_put_right_on_a_phone(self):
        self._on_a_phone()
        self._a_price_is_refused()

    def _a_refused_window_is_closed(self):
        coffee = self._a_product("MoneyTour Coffee", 1)
        self._on_sale(coffee)
        self._a_product("MoneyTour Tea", 1.12)
        table = self.machine.io_table
        self._open(
            "hr_rfid.hr_rfid_ctrl_action",
            self.machine,
            "hr_rfid_vending_price_refused_and_closed_tour",
        )
        self.assertEqual(self._slots()[0].item1, coffee)
        self.assertEqual(self.machine.io_table, table)

    def test_a_refused_window_that_is_closed_changes_nothing(self):
        self._a_refused_window_is_closed()

    def test_a_refused_window_that_is_closed_changes_nothing_on_a_phone(self):
        self._on_a_phone()
        self._a_refused_window_is_closed()

    def _a_price_list_is_chosen(self):
        self._on_sale(self._a_product("MoneyTour Coffee", 1.20))
        prices = self.env["product.pricelist"].create(
            {
                "name": "MoneyTour Staff",
                "currency_id": self.euro.id,
                "company_id": self.company.id,
                "item_ids": [
                    (
                        0,
                        0,
                        {
                            "applied_on": "3_global",
                            "compute_price": "percentage",
                            "percent_price": 50,
                        },
                    )
                ],
            }
        )
        self._open(
            "hr_rfid.hr_rfid_ctrl_action",
            self.machine,
            "hr_rfid_vending_price_list_tour",
        )
        self.assertEqual(self.machine.pricelist_id, prices)
        # 0.60 are 12 units: 0x0C, the last pair of the first row.
        self.assertEqual(self.machine.io_table[:16], "0F0F0F0F0F0F000C")

    def test_the_price_list_of_the_machine_is_chosen_with_its_prices(self):
        self._a_price_list_is_chosen()

    def test_the_price_list_of_the_machine_is_chosen_on_a_phone(self):
        self._on_a_phone()
        self._a_price_list_is_chosen()

    def _a_rule_is_changed(self, tour, on_the_product=False):
        """By somebody who keeps the prices and has no right for the machines.
        The coffee of 1.20 becomes 0.90, whichever way they get there."""
        keeper = new_test_user(
            self.env,
            login="moneytour_keeps_the_prices",
            lang="en_US",
            groups="base.group_user,product.group_product_manager,"
            "product.group_product_pricelist",
            company_id=self.company.id,
            company_ids=[(6, 0, self.company.ids)],
        )
        with self.assertRaises(AccessError):
            self.machine.with_user(keeper).read(["io_table"])
        # A module that takes the whole table in one command.
        self.module.write({"hw_version": "50.1", "version": "1.40"})
        coffee = self._a_product("MoneyTour Coffee", 1.20)
        rule = {"applied_on": "3_global", "compute_price": "percentage"}
        if on_the_product:
            rule = {
                "applied_on": "1_product",
                "product_tmpl_id": coffee.id,
                "compute_price": "fixed",
                "fixed_price": 0.60,
            }
        prices = self.env["product.pricelist"].create(
            {
                "name": "MoneyTour Staff",
                "currency_id": self.euro.id,
                "company_id": self.company.id,
                "item_ids": [Command.create(rule)],
            }
        )
        self.machine.pricelist_id = prices
        self._on_sale(coffee)
        sent = self.env["hr.rfid.command"].search([("cmd", "=", "D9")])

        if on_the_product:
            action, record = "product.product_template_action", coffee
        else:
            action, record = "product.product_pricelist_action2", prices
        self._open(action, record, tour, user=keeper)

        # 0.90 are 18 units: 0x12, the last pair of the first row.
        self.assertEqual(self.machine.io_table[:16], "0F0F0F0F0F0F0102")
        command = self.env["hr.rfid.command"].search([("cmd", "=", "D9")]) - sent
        self.assertEqual(command.mapped("controller_id"), self.machine)
        self.assertEqual(len(command), 1)

    def test_a_rule_changed_on_the_price_list_is_sent(self):
        self._a_rule_is_changed("hr_rfid_vending_rule_of_price_list_tour")

    def test_a_rule_changed_on_the_price_list_is_sent_on_a_phone(self):
        self._on_a_phone()
        self._a_rule_is_changed("hr_rfid_vending_rule_of_price_list_tour")

    def test_a_refused_rule_of_the_price_list_is_put_right(self):
        self._a_rule_is_changed("hr_rfid_vending_rule_of_price_list_refused_tour")

    def test_a_refused_rule_of_the_price_list_is_put_right_on_a_phone(self):
        self._on_a_phone()
        self._a_rule_is_changed("hr_rfid_vending_rule_of_price_list_refused_tour")

    def test_a_rule_changed_on_the_product_is_sent(self):
        self._a_rule_is_changed("hr_rfid_vending_rule_of_product_tour", True)

    def test_a_rule_changed_on_the_product_is_sent_on_a_phone(self):
        self._on_a_phone()
        self._a_rule_is_changed("hr_rfid_vending_rule_of_product_tour", True)

    def test_a_refused_rule_of_the_product_is_put_right(self):
        self._a_rule_is_changed("hr_rfid_vending_rule_of_product_refused_tour", True)

    def test_a_refused_rule_of_the_product_is_put_right_on_a_phone(self):
        self._on_a_phone()
        self._a_rule_is_changed("hr_rfid_vending_rule_of_product_refused_tour", True)

    def _the_cash_is_collected(self):
        """0.10 and 0.70 sold for coins: 0.7999... in the computer."""
        self._on_sale(
            self._a_product("MoneyTour Water", 0.10),
            self._a_product("MoneyTour Coffee", 0.70),
        )
        self.machine.cash_contained = 0
        self._buy(slot=1, units=2, card="0000000000")
        self._buy(slot=2, units=14, card="0000000000")
        self.assertLess(self.machine.cash_contained, 0.8, "the case is not made")
        self._open(
            "hr_rfid.hr_rfid_ctrl_action",
            self.machine,
            "hr_rfid_vending_collect_cash_tour",
        )
        self.assertEqual(self.machine.cash_contained, 0)
        log = self.env["hr.rfid.ctrl.cash.log"].search(
            [("controller_id", "=", self.machine.id)]
        )
        self.assertEqual(len(log), 1)
        self.assertAlmostEqual(log.value, 0.80, 2)

    def test_the_cash_of_the_machine_is_collected(self):
        self._the_cash_is_collected()

    def test_the_cash_of_the_machine_is_collected_on_a_phone(self):
        self._on_a_phone()
        self._the_cash_is_collected()

    def _the_limit_is_for_24_hours(self):
        self.buyer.hr_rfid_vending_daily_limit = 0
        self._open(
            "hr.open_view_employee_list_my",
            self.buyer,
            "hr_rfid_vending_daily_limit_tour",
        )
        self.assertEqual(self.buyer.hr_rfid_vending_daily_limit, 4)
        self.assertEqual(self.buyer.daily_limit_type, "last_24")

    def test_the_operator_chooses_what_the_daily_limit_counts(self):
        self._the_limit_is_for_24_hours()

    def test_the_operator_chooses_what_the_daily_limit_counts_on_a_phone(self):
        self._on_a_phone()
        self._the_limit_is_for_24_hours()

    def test_the_operator_chooses_what_the_daily_limit_counts_on_a_tablet(self):
        self.browser_size = "768x1024"
        self.touch_enabled = True
        self._the_limit_is_for_24_hours()

    def _the_balance_is_set(self):
        self._balances(12.35, 4.20)
        self._open(
            "hr.open_view_employee_list_my",
            self.buyer,
            "hr_rfid_vending_set_balance_tour",
        )
        self._assert_balances(10, 4.20)

    def test_set_balance_starts_from_the_present_one(self):
        self._the_balance_is_set()

    def test_set_balance_starts_from_the_present_one_on_a_phone(self):
        self._on_a_phone()
        self._the_balance_is_set()

    def _a_purchase_is_reversed(self):
        self._on_sale(self._a_product("MoneyTour Lunch", 3))
        self._balances(1, 5)
        sale = self._buy(slot=1, units=60)
        self._assert_balances(0, 3)
        self._open(
            "hr_rfid_vending.hr_rfid_vending_event_action",
            sale,
            "hr_rfid_vending_reverse_tour",
        )
        self._assert_balances(1, 5)

    def test_a_reversed_purchase_shows_what_was_the_persons_own(self):
        self._a_purchase_is_reversed()

    def test_a_reversed_purchase_shows_what_was_the_persons_own_on_a_phone(self):
        self._on_a_phone()
        self._a_purchase_is_reversed()
