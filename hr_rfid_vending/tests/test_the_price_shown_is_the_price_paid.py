# Copyright 2026 Polimex Holding Ltd.
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
"""The price on the machine's screen is the price the person pays.

The machine shows what the Prices window wrote into it, in steps of its Scale
Factor. A sale is charged at the price of the same item for the same machine,
and a price the machine cannot show is not saved.
"""

from freezegun import freeze_time

from odoo.exceptions import UserError, ValidationError
from odoo.tests.common import new_test_user, tagged

from .vending_common import IO_TABLE_SCALE_FACTOR_5, VendingMoneyCase

# Four slots without a price.
EMPTY_ROW = "0F0F" * 4


@tagged("post_install", "-at_install", "rfid_vending", "rfid_vending_money")
class TestThePriceShownIsThePricePaid(VendingMoneyCase):
    def _units(self, slot, machine=None):
        """The price of a slot in the table of the machine, in its own units."""
        machine = machine or self.machine
        machine.invalidate_recordset(["io_table"])
        row, position = divmod(slot - 1, 4)
        at = row * 16 + (3 - position) * 4
        pair = machine.io_table[at : at + 4]
        return int(pair[1] + pair[3], 16)

    def _price_list(self, **rule):
        return self.env["product.pricelist"].create(
            {
                "name": "Staff prices",
                "currency_id": self.euro.id,
                "company_id": self.company.id,
                "item_ids": [
                    (0, 0, {"applied_on": "3_global", "min_quantity": 0, **rule})
                ],
            }
        )

    def _sales(self):
        """What the machine sold, the newest first."""
        return self.env["hr.rfid.vending.event"].search(
            [("controller_id", "=", self.machine.id), ("event_action", "=", "47")],
            order="id desc",
        )

    def _refusal(self, settings):
        with self.assertRaises(ValidationError) as refused:
            settings.save_settings()
        return str(refused.exception).replace("\N{NO-BREAK SPACE}", " ")

    # ------------------------------------------------------------------
    # The price list of the machine
    # ------------------------------------------------------------------

    def test_a_machine_with_a_price_list_shows_and_charges_its_price(self):
        """Coffee is 1.20, half price for the staff: 0.60 on the machine, 0.60
        off the balance. Save used to fail, and the sale took 1.20."""
        self._slots(self._a_product("Coffee", 1.20))
        self.machine.pricelist_id = self._price_list(
            compute_price="percentage", percent_price=50
        )
        self._balances(5, 0)

        self._settings().save_settings()
        self.assertEqual(self._units(1), 12, "0.60 in steps of 0.05")
        sale = self._buy(slot=1, units=12)

        self._assert_balances(4.40, 0)
        self._assert_line(self._lines(), change=-0.60, personal=0, result=4.40)
        self.assertAlmostEqual(sale.transaction_price, 0.60, 2)
        self.assertFalse(self._difference(), "both sides say 0.60")

    def test_a_machine_without_a_price_list_shows_and_charges_the_sales_price(self):
        self._slots(self._a_product("Coffee", 1.20))
        self._balances(5, 0)

        self._settings().save_settings()
        self.assertEqual(self._units(1), 24)
        self._buy(slot=1, units=24)

        self._assert_balances(3.80, 0)
        self._assert_line(self._lines(), change=-1.20, personal=0, result=3.80)
        self.assertFalse(self._difference())

    def test_two_machines_with_the_same_coffee_each_charge_their_own_price(self):
        coffee = self._a_product("Coffee", 1.20)
        office = self._a_machine("558802")
        office.pricelist_id = self._price_list(compute_price="fixed", fixed_price=0.80)
        self._on_sale(coffee)
        self._on_sale(coffee, machine=office)
        self._balances(5, 0)

        self._buy(slot=1, units=24)
        self._buy(slot=1, units=16, machine=office)

        self._assert_balances(3, 0)
        self.assertEqual(
            [round(line.balance_change, 2) for line in self._lines()], [-1.20, -0.80]
        )

    def test_the_price_is_in_the_money_of_the_machines_company(self):
        """A price list kept in another currency at 2 to the euro: 3.00 there
        is 1.50 here, on the screen of the machine and off the balance."""
        self.machine.pricelist_id = self._price_list_in_another_currency(3)
        self._slots(self._a_product("Coffee", 1.20))
        self._balances(5, 0)

        self._settings().save_settings()
        self.assertEqual(self._units(1), 30, "1.50 in steps of 0.05")
        self._buy(slot=1, units=30)

        self._assert_balances(3.50, 0)
        self._assert_line(self._lines(), change=-1.50, personal=0, result=3.50)
        self.assertFalse(self._difference())

    def _price_list_in_another_currency(self, price):
        """Everything costs this much of a money that is 2 to the euro."""
        other = self.env["res.currency"].create({"name": "VMT", "symbol": "vmt"})
        self.env["res.currency.rate"].create(
            [
                {
                    "currency_id": currency.id,
                    "company_id": self.company.id,
                    "name": "2020-01-01",
                    "rate": rate,
                }
                for currency, rate in ((other, 2), (self.euro, 1))
            ]
        )
        prices = self._price_list(compute_price="fixed", fixed_price=price)
        prices.currency_id = other
        return prices

    def test_a_price_is_whole_cents(self):
        """A third off 1.00 is 0.67, not 0.66666."""
        self.machine.pricelist_id = self._price_list(
            compute_price="percentage", percent_price=33.333
        )

        price = self.machine._vending_item_price(self._a_product("Tea", 1))

        self.assertEqual(price, 0.67)

    def test_a_machine_that_reports_another_price_is_still_told_on(self):
        """The machine was sent 0.60 and still sells at the old 1.20: 0.60 is
        charged and the operator reads both numbers."""
        self.machine.pricelist_id = self._price_list(
            compute_price="percentage", percent_price=50
        )
        self._on_sale(self._a_product("Coffee", 1.20))
        self._balances(5, 0)

        self._buy(slot=1, units=24)

        self._assert_balances(4.40, 0)
        told = self._difference().error_description
        self.assertIn("Coffee was charged at 0.60", told)
        self.assertIn("a sale at 1.20", told)

    def test_a_free_item_costs_nothing(self):
        self._on_sale(self._a_product("Water", 0))
        self._balances(5, 0)

        self._buy(slot=1, units=24)

        self._assert_balances(5, 0)
        self.assertIn("charged at 0.00", self._difference().error_description)

    # ------------------------------------------------------------------
    # The price changed in Odoo after it was sent to the machine
    # ------------------------------------------------------------------

    def _assert_charged_as_shown(self, slot, units, price):
        """The person sees this price, buys, and pays exactly it."""
        self._balances(5, 0)
        self.assertEqual(self._units(slot), units, "the price on the machine")
        sale = self._buy(slot=slot, units=units)

        self._assert_balances(5 - price, 0)
        self._assert_line(
            self._lines()[-1], change=-price, personal=0, result=5 - price
        )
        self.assertAlmostEqual(sale.transaction_price, price, 2)
        self.assertFalse(self._difference(), "both sides say the same")

    def test_a_changed_price_list_is_paid_once_the_machine_shows_it(self):
        """The new 0.50 is sent by itself. The machine shows 1.00 until it has
        taken it, so 1.00 is paid until then."""
        prices = self._price_list(compute_price="fixed", fixed_price=1)
        self.machine.pricelist_id = prices
        self._on_sale(self._a_product("Coffee", 1.20))

        prices.item_ids.fixed_price = 0.50
        self._balances(5, 0)
        self._buy(slot=1, units=20)
        self._assert_balances(4, 0)
        told = self._difference()
        self.assertIn("0.50 sent from Odoo has not reached it", told.error_description)
        told.unlink()

        self._machine_answers()
        self._assert_charged_as_shown(slot=1, units=10, price=0.50)

    def test_a_price_whose_date_has_passed_is_paid_while_it_is_shown(self):
        """0.60 until the end of July. In August nobody has touched anything,
        and the machine still shows 0.60."""
        self.machine.pricelist_id = self._price_list(
            compute_price="fixed", fixed_price=0.60, date_end="2026-07-31 23:59:59"
        )
        coffee = self._a_product("Coffee", 1.20)
        with freeze_time("2026-07-14 10:00:00"):
            self._on_sale(coffee)

        with freeze_time("2026-08-01 10:00:00"):
            self.assertAlmostEqual(self.machine._vending_item_price(coffee), 1.20, 2)
            self._assert_charged_as_shown(slot=1, units=12, price=0.60)

    def test_another_rate_does_not_change_what_is_paid(self):
        prices = self._price_list_in_another_currency(3)
        self.machine.pricelist_id = prices
        self._on_sale(self._a_product("Coffee", 1.20))

        prices.currency_id.rate_ids.rate = 3

        self._assert_charged_as_shown(slot=1, units=30, price=1.50)

    def test_a_product_replaced_and_not_sent_is_paid_at_the_price_shown(self):
        """Tea at 1.12 was put in the slot of the coffee and Save was refused."""
        self._on_sale(self._a_product("Coffee", 1))
        self._slots(self._a_product("Tea", 1.12))
        self._refusal(self._settings())

        self._assert_charged_as_shown(slot=1, units=20, price=1)

    def test_every_slot_is_paid_at_its_own_price(self):
        """Five prices, the fifth on the next row, at another Scale Factor."""
        names = ("Water", "Tea", "Coffee", "Juice", "Lunch")
        prices = (0.10, 0.30, 0.50, 0.70, 0.90)
        self._slots(*map(self._a_product, names, prices))
        self._settings(scale_factor=2).save_settings()

        for slot, price in enumerate(prices, start=1):
            with self.subTest(slot=slot):
                self._assert_charged_as_shown(slot, round(price * 50), price)

    def test_cash_is_counted_at_the_price_shown(self):
        prices = self._price_list(compute_price="fixed", fixed_price=1)
        self.machine.pricelist_id = prices
        self._on_sale(self._a_product("Coffee", 1.20))
        self.machine.cash_contained = 0
        prices.item_ids.fixed_price = 0.50

        self._buy(slot=1, units=20, card="0000000000")

        self.assertAlmostEqual(self.machine.cash_contained, 1, 2)

    def test_a_sale_without_an_item_and_with_change_is_paid_at_its_price(self):
        """000000 0003 000A: no item, three steps of 0.05 paid, ten given back.

        It was read as item 3 at ten steps, and took 0.50 instead of 0.15."""
        self._on_sale(
            *(self._a_product(name, 0.50) for name in ("Tea", "Milk", "Cake"))
        )
        shown = self.machine.vending_rows_held
        for case, held in (("confirmed prices", shown), ("not confirmed", False)):
            with self.subTest(case):
                self.machine.sudo().vending_rows_held = held
                self._balances(5, 0)
                self.machine.cash_contained = 0

                self._report(47, "0000000003000A")
                self._report(47, "0000000003000A", card="0000000000")

                self._assert_balances(4.85, 0)
                self.assertAlmostEqual(self.machine.cash_contained, 0.15, 2)
                self.assertFalse(self._difference())
                sales = self._sales()[:2]
                self.assertEqual(len(sales), 2)
                for sale in sales:
                    self.assertFalse(sale.item_sold_id)
                    self.assertFalse(sale.item_sold)
                    self.assertAlmostEqual(sale.transaction_price, 0.15, 2)

    def test_a_sale_report_cut_short_is_refused_whole(self):
        """The price came through and the change did not: nobody pays on half a report."""
        self._on_sale(self._a_product("Tea", 0.50))
        self._balances(5, 0)
        self.machine.cash_contained = 0
        for card in (None, "0000000000"):
            with self.subTest(card=card):
                # Not assertRaises: it takes back what was written before the
                # refusal, and that is what is looked at below.
                try:
                    self._report(47, "0000000003", card=card)
                except ValueError:
                    continue
                self.fail("half a report was taken for a whole one")
        self._assert_balances(5, 0)
        self.assertEqual(self.machine.cash_contained, 0)
        self.assertFalse(self._sales())

    # ------------------------------------------------------------------
    # A machine whose table says no price for the slot
    # ------------------------------------------------------------------

    def _table(self, table):
        self.machine.with_context(from_controller=True).io_table = table

    def test_the_table_of_a_door_controller_holds_no_prices(self):
        """The same rows mean inputs and outputs there, not a Scale Factor."""
        self._table(IO_TABLE_SCALE_FACTOR_5)
        self.assertEqual(self.machine.scale_factor, 5)

        self.machine.hw_version = "6"

        self.assertEqual(self.machine.scale_factor, 0)
        self.assertEqual(self.machine.show_price_timeout, 0)

    def test_without_a_price_in_the_machine_the_price_in_odoo_is_paid(self):
        """Nothing was ever sent to it, or its slot is empty."""
        self._slots(self._a_product("Coffee", 1.20))
        tables = {
            "no table": False,
            "a table cut short": IO_TABLE_SCALE_FACTOR_5[:16],
            "no scale factor": IO_TABLE_SCALE_FACTOR_5[:-4] + "0000",
            "an empty slot": EMPTY_ROW + IO_TABLE_SCALE_FACTOR_5[16:],
        }
        for case, table in tables.items():
            with self.subTest(case):
                self._table(table)
                self._balances(5, 0)

                self._buy(slot=1, units=24)

                self._assert_balances(3.80, 0)

    def test_a_price_below_nothing_never_pays_the_buyer(self):
        """A mistake in the price list, -1.00, on a slot the machine has no
        price for: what the machine reports is charged."""
        self._slots(self._a_product("Coffee", 1.20))
        self._table(EMPTY_ROW + IO_TABLE_SCALE_FACTOR_5[16:])
        self.machine.pricelist_id = self._price_list(
            compute_price="fixed", fixed_price=-1
        )
        self._balances(5, 0)

        self._buy(slot=1, units=24)

        self._assert_balances(3.80, 0)
        self._assert_line(self._lines(), change=-1.20, personal=0, result=3.80)

    def _difference(self):
        return self.env["hr.rfid.event.system"].search(
            [("controller_id", "=", self.machine.id), ("event_action", "=", "47")]
        )

    # ------------------------------------------------------------------
    # A price the machine cannot show
    # ------------------------------------------------------------------

    def test_a_price_between_two_steps_is_refused_and_named(self):
        """1.12 in steps of 0.05 was shown as 1.10 and charged as 1.12."""
        self._slots(
            self._a_product("Coffee", 1.12),
            self._a_product("Tea", 0.50),
            self._a_product("Juice", 1.13),
        )

        told = self._refusal(self._settings())

        self.assertRegex(told, r"Coffee: \D*1\.12")
        self.assertIn("Juice", told)
        self.assertNotIn("Tea", told)
        self.assertIn("0.05", told)
        self.assertIn("Scale Factor", told)
        self.machine.invalidate_recordset(["io_table"])
        self.assertEqual(self.machine.io_table, IO_TABLE_SCALE_FACTOR_5)

    def test_a_price_over_the_range_is_named_in_the_same_message(self):
        """255 steps of 0.05 are 12.75."""
        self._slots(
            self._a_product("Lunch", 14),
            self._a_product("Coffee", 1.12),
            self._a_product("Dinner", 12.80),
        )

        told = self._refusal(self._settings())

        for name in ("Lunch", "Coffee", "Dinner"):
            self.assertIn(name, told)
        self.assertIn("14.00", told)
        self.assertIn("12.75", told)
        self.assertIn(self.euro.symbol, told)

    def test_a_product_in_two_slots_is_named_once(self):
        coffee = self._a_product("Coffee", 1.12)
        self._slots(coffee, coffee)

        self.assertEqual(self._refusal(self._settings()).count("Coffee"), 1)

    def test_another_scale_factor_lets_the_same_price_in(self):
        """What the message advises works: at Scale Factor 1 the step is 0.01."""
        self._slots(self._a_product("Coffee", 1.12))

        self._settings(scale_factor=1).save_settings()

        self.assertEqual(self._units(1), 112)
        self.assertEqual(self.machine.scale_factor, 1)

    def test_prices_that_fit_are_sent_as_before(self):
        """Free, one step, 1.15 (22.999 steps in floats) and the largest one."""
        self._slots(
            self._a_product("Water", 0),
            self._a_product("Gum", 0.05),
            self._a_product("Coffee", 1.15),
            self._a_product("Lunch", 12.75),
        )

        self._settings().save_settings()

        self.assertEqual([self._units(slot) for slot in (1, 2, 3, 4)], [0, 1, 23, 255])
        self.assertEqual(self.machine.io_table[:16], "0F0F010700010000")
        self.assertEqual(self.machine.io_table[16:32], "0F0F" * 4, "empty slots")

    def test_a_negative_price_is_refused(self):
        coffee = self._a_product("Coffee", 1)
        self._slots(coffee)
        self.machine.pricelist_id = self._price_list(
            compute_price="fixed", fixed_price=-1
        )

        self.assertIn("Coffee", self._refusal(self._settings()))

    def test_a_scale_factor_of_nothing_is_refused_in_words(self):
        """It used to pass the check and divide by zero."""
        self._slots(self._a_product("Coffee", 1))

        told = self._refusal(self._settings(scale_factor=0))

        self.assertIn("Scale Factor", told)
        self.assertIn("between 1 and 255", told)

    def test_the_largest_scale_factor_is_accepted(self):
        self._slots(self._a_product("Coffee", 5.10))

        self._settings(scale_factor=255).save_settings()

        self.assertEqual(self._units(1), 2)

    def test_a_price_table_without_rows_says_what_to_do(self):
        settings = self._settings()
        settings.vending_row_ids = [(5, 0, 0)]

        self.assertIn("open it again", self._refusal(settings))

    # ------------------------------------------------------------------
    # The price is changed on the product
    # ------------------------------------------------------------------

    def test_a_new_sales_price_reaches_the_machine(self):
        coffee = self._a_product("Coffee", 1.20)
        self._slots(coffee)

        coffee.with_user(self.operator).list_price = 1.50

        self.assertEqual(self._units(1), 30)

    def _a_person_for_the_prices(self, *groups):
        """Keeps the products and has nothing to do with the machines."""
        return new_test_user(
            self.env,
            login="keeps_the_prices",
            groups=",".join(
                ("base.group_user", "product.group_product_manager", *groups)
            ),
            company_id=self.company.id,
            company_ids=[(6, 0, self.company.ids)],
        )

    def test_whoever_keeps_the_products_changes_their_prices(self):
        coffee, chair = self._a_product("Coffee", 1.20), self._a_product("Chair", 80)
        self._slots(coffee)
        person = self._a_person_for_the_prices()

        chair.with_user(person).list_price = 90
        coffee.with_user(person).list_price = 1.50

        self.assertEqual((chair.list_price, coffee.list_price), (90, 1.50))
        self.assertEqual(self._units(1), 30)

    def test_a_vending_operator_without_the_access_control_changes_prices(self):
        coffee = self._a_product("Coffee", 1.20)
        self._slots(coffee)
        person = self._a_person_for_the_prices("hr_rfid_vending.group_operator")

        coffee.with_user(person).list_price = 1.50

        self.assertEqual(self._units(1), 30)

    def test_whoever_keeps_the_products_is_told_what_the_machine_cannot_show(self):
        coffee = self._a_product("Coffee", 1.20)
        self._slots(coffee)
        self._settings().save_settings()

        with self.assertRaises(ValidationError) as refused:
            coffee.with_user(self._a_person_for_the_prices()).list_price = 1.12

        self.assertIn("Coffee", str(refused.exception))
        self.assertEqual(self._units(1), 24)

    def test_a_new_sales_price_the_machine_cannot_show_is_refused(self):
        coffee = self._a_product("Coffee", 1.20)
        self._slots(coffee)

        with self.assertRaises(UserError) as refused:
            coffee.with_user(self.operator).list_price = 1.12

        # The person is on the product: which machine refuses is said too.
        self.assertIn("Machine 558801 cannot show", str(refused.exception))
        self.assertIn("Coffee", str(refused.exception))
        self.assertIn("Scale Factor", str(refused.exception))

    def test_an_old_price_between_two_steps_does_not_hold_the_others(self):
        """Two products kept prices between two steps from before. Each can be
        put right by itself: the other one stays on the machine as it was."""
        coffee, tea = self._a_product("Coffee", 1.12), self._a_product("Tea", 1.13)
        self._slots(coffee, tea)
        # Both are on the machine at 1.10, as they were rounded then.
        self.machine.with_context(from_controller=True).io_table = (
            "0F0F0F0F01060106" + self.machine.io_table[16:]
        )

        coffee.with_user(self.operator).list_price = 1.10
        self.assertEqual([self._units(1), self._units(2)], [22, 22])
        tea.with_user(self.operator).list_price = 1.15

        self.assertEqual([self._units(1), self._units(2)], [22, 23])

    def _a_coffee_of_two_companies(self):
        """One coffee of no company, on this machine and on one of another company."""
        coffee = self._a_product("Coffee", 1.20)
        coffee.company_id = False
        second = self.env["res.company"].create(
            {"name": "Vending Money Second", "currency_id": self.euro.id}
        )
        theirs = self._a_machine("558803")
        theirs.webstack_id.company_id = second
        self._on_sale(coffee)
        self._slots(coffee, machine=theirs)
        self._their_settings(theirs).save_settings()
        return coffee, theirs

    def _their_settings(self, machine, **values):
        """The Prices window as the other company opens it."""
        return self._settings(machine=machine, user=self.env.user, **values)

    def test_a_new_sales_price_reaches_every_machine_that_sells_it(self):
        """Whoever changes it sees neither the machines nor the other company."""
        coffee, theirs = self._a_coffee_of_two_companies()

        coffee.with_user(self._a_person_for_the_prices()).list_price = 1.50

        self.assertEqual([self._units(1), self._units(1, theirs)], [30, 30])

    def test_one_machine_that_cannot_show_the_price_holds_all_of_them(self):
        """1.25 is 25 steps of 0.05 here, and no whole number of 0.10 there."""
        coffee, theirs = self._a_coffee_of_two_companies()
        self._their_settings(theirs, scale_factor=10).save_settings()

        with self.assertRaises(ValidationError) as refused, self.env.cr.savepoint():
            coffee.with_user(self._a_person_for_the_prices()).list_price = 1.25

        self.assertIn("Machine 558803 cannot show", str(refused.exception))
        self.env.invalidate_all()
        self.assertAlmostEqual(coffee.list_price, 1.20, 2)
        self.assertEqual([self._units(1), self._units(1, theirs)], [24, 12])

    def test_a_sales_price_the_machine_does_not_use_is_not_refused(self):
        """The coffee is 1.13 in the price list, changed and not sent yet. Its
        Sales Price is another matter, and the machine stays as it was."""
        prices = self._price_list(compute_price="fixed", fixed_price=1)
        self.machine.pricelist_id = prices
        coffee = self._a_product("Coffee", 2)
        self._on_sale(coffee)
        # As a rule that has just started by its date: nobody saved it.
        prices.item_ids.with_context(vending_prices_followed=True).fixed_price = 1.13

        coffee.with_user(self._a_person_for_the_prices()).list_price = 3

        self.assertEqual(coffee.list_price, 3)
        self.assertEqual(self._units(1), 20)
