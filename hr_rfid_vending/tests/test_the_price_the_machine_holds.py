# Copyright 2026 Polimex Holding Ltd.
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
"""New prices are the machine's prices only once it has taken them.

Until it answers, and when it never does, the person sees the old price and
pays the old price. A sale kept in the memory of the machine since before the
change belongs to the old prices too.
"""

from freezegun import freeze_time

from odoo.tests.common import tagged

from .vending_common import (
    IO_TABLE_SCALE_FACTOR_5,
    VendingFlowMixin,
    VendingMoneyCase,
    a_report,
    units_hex,
)

CASH = "0000000000"
NO_PRICE = "0F0F"


@tagged("post_install", "-at_install", "rfid_vending", "rfid_vending_money")
class TestThePriceTheMachineHolds(VendingMoneyCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.coffee = cls._a_product("Coffee", 0.80)

    def _on_sale_at_080(self):
        self._on_sale(self.coffee)
        self._balances(5, 0)
        self.machine.cash_contained = 0

    def _told(self):
        return self.env["hr.rfid.event.system"].search(
            [("controller_id", "=", self.machine.id), ("event_action", "=", "47")]
        )

    def _a_sale(self, slot, units, card=None):
        """A sale the machine has not reported yet."""
        self._place = getattr(self, "_place", 0) + 1
        return a_report(
            self.machine,
            47,
            VendingFlowMixin._sale_dt(slot, units),
            card or self.buyer.hr_rfid_card_ids.number,
            self._place,
        )

    def _reported(self, report):
        self.module.sudo()._hw_parse_event(report)

    # ------------------------------------------------------------------
    # The new prices are on their way, or did not arrive
    # ------------------------------------------------------------------

    def test_until_the_machine_takes_the_new_price_the_old_one_is_paid(self):
        """0.80 on the machine, 1.00 in Odoo and still on its way: 0.80 is paid
        by card, 0.80 is in the machine, and the operator reads both prices."""
        self._on_sale_at_080()

        self.coffee.list_price = 1
        self._buy(slot=1, units=16)
        self._buy(slot=1, units=16, card=CASH)

        self._assert_balances(4.20, 0)
        self._assert_line(self._lines(), change=-0.80, personal=0, result=4.20)
        self.assertAlmostEqual(self.machine.cash_contained, 0.80, 2)
        told = self._told()
        self.assertEqual(sum(told.mapped("occurrences")), 2)
        self.assertIn("Coffee was charged at 0.80", told[0].error_description)
        self.assertIn("1.00", told[0].error_description)

    def test_a_price_the_machine_refused_is_not_charged(self):
        self._on_sale_at_080()

        self.coffee.list_price = 1
        self._machine_answers(error=4)
        self._buy(slot=1, units=16)

        self._assert_balances(4.20, 0)

    def test_once_the_machine_takes_the_new_price_it_is_paid(self):
        """At 0.80 before the answer, at 1.00 after it."""
        self._on_sale_at_080()
        self.coffee.list_price = 1
        self._machine_answers()

        self._buy(slot=1, units=20)

        self._assert_balances(4, 0)
        self.assertFalse(self._told())

    def test_a_new_price_taken_without_an_answer_is_paid_as_reported(self):
        """The machine took 1.00 and its answer was lost."""
        self._on_sale_at_080()
        self.coffee.list_price = 1

        self._buy(slot=1, units=20)

        self._assert_balances(4, 0)
        self.assertFalse(self._told(), "Odoo and the machine say 1.00")

    def test_a_sale_reported_without_a_price_costs_the_last_price_taken(self):
        self._on_sale_at_080()
        self.coffee.list_price = 1

        self._buy(slot=1, units=0)

        self._assert_balances(4.20, 0)

    def test_an_item_made_free_and_not_taken_yet_is_paid_and_told(self):
        """0.80 on the machine, 0.00 on its way."""
        self._on_sale_at_080()
        self.coffee.list_price = 0

        self._buy(slot=1, units=16)

        self._assert_balances(4.20, 0)
        self.assertIn("0.00 sent from Odoo", self._told().error_description)

    def test_commands_closed_without_an_answer(self):
        """The demo has no machine and closes its commands itself: what was
        written is taken, and a reading brings nothing."""
        self._on_sale_at_080()
        self.coffee.list_price = 1
        held = self.machine.vending_rows_held
        commands = self.env["hr.rfid.command"].sudo()
        waiting = [("controller_id", "=", self.machine.id), ("status", "=", "Wait")]
        written = commands.search(waiting + [("cmd", "=", "D9")])
        self.machine.read_io_table_cmd()

        commands.search(waiting + [("cmd", "=", "F9")]).write({"status": "Success"})
        self.assertEqual(self.machine.vending_rows_held, held)
        written.write({"status": "Success"})
        self._buy(slot=1, units=0)

        self._assert_balances(4, 0)

    def test_the_whole_table_in_one_command_is_followed_too(self):
        """A newer module gets all rows at once, an old one a row at a time."""
        self.module.hw_version = "50.1"
        self.module.version = "2.00"
        self.assertFalse(self.module.is_10_3())
        self._on_sale_at_080()
        self.coffee.list_price = 1

        self._buy(slot=1, units=16)
        self._assert_balances(4.20, 0)
        self._machine_answers()
        self._buy(slot=1, units=20)

        self._assert_balances(3.20, 0)

    def test_a_row_the_machine_took_is_paid_while_the_others_wait(self):
        """An old module writes the table row by row: the coffee of row 1 is
        1.00 already, the tea of row 2 is still 0.50."""
        self.assertTrue(self.module.is_10_3())
        tea = self._a_product("Tea", 0.50)
        self._on_sale(self.coffee, *[self.coffee] * 3, tea)
        self._balances(5, 0)
        prices = self.env["product.pricelist"].create(
            {
                "name": "All at 1.00",
                "currency_id": self.euro.id,
                "company_id": self.company.id,
                "item_ids": [
                    (0, 0, {"applied_on": "3_global", "compute_price": "fixed"})
                ],
            }
        )
        prices.item_ids.fixed_price = 1
        self.machine.pricelist_id = prices
        self._settings().save_settings()

        self._machine_answers(only=1)
        self._buy(slot=1, units=0)
        self._assert_balances(4, 0)
        self._buy(slot=5, units=0)

        self._assert_balances(3.50, 0)

    # ------------------------------------------------------------------
    # The machine reports another price than the one it took
    # ------------------------------------------------------------------

    def test_the_cash_is_what_the_machine_asked_for(self):
        """It took 0.80 and asks for 1.00: so many coins went in. The operator
        reads both numbers."""
        self._on_sale_at_080()

        sale = self._buy(slot=1, units=20, card=CASH)

        self.assertAlmostEqual(self.machine.cash_contained, 1, 2)
        self.assertAlmostEqual(sale.transaction_price, 1, 2)
        self.assertIn("sold for cash at 1.00", self._told().error_description)
        self.assertIn("0.80", self._told().error_description)

    def test_cash_without_a_reported_price_is_the_price_on_the_machine(self):
        self._on_sale_at_080()

        self._buy(slot=1, units=0, card=CASH)

        self.assertAlmostEqual(self.machine.cash_contained, 0.80, 2)

    # ------------------------------------------------------------------
    # Sales from before the change
    # ------------------------------------------------------------------

    def _a_sale_from_before_the_change(self, units, **sale):
        """Sold at 10:00 for 0.80 while the module was out of touch. The machine
        took 1.00 at 12:00, and only then the sale is reported."""
        with freeze_time("2026-07-14 09:00:00"):
            self._on_sale_at_080()
        with freeze_time("2026-07-14 10:00:00"):
            report = self._a_sale(slot=1, units=units, **sale)
        with freeze_time("2026-07-14 12:00:00"):
            self.coffee.list_price = 1
            self._machine_answers()
            self._reported(report)

    def test_a_sale_from_before_the_change_costs_the_old_price(self):
        """The machine reads the price from its table when it reports the sale,
        so it says 1.00 for an item sold at 0.80."""
        self._a_sale_from_before_the_change(units=20)

        self._assert_balances(4.20, 0)
        told = self._told().error_description
        self.assertIn("Coffee was charged at 0.80", told)
        self.assertIn("1.00", told)

    def test_a_sale_read_before_the_change_costs_the_old_price_without_a_word(self):
        """The module had read it already: it says 0.80."""
        self._a_sale_from_before_the_change(units=16)

        self._assert_balances(4.20, 0)
        self.assertFalse(self._told())

    def test_cash_from_before_the_change_is_the_old_price(self):
        self._a_sale_from_before_the_change(units=20, card=CASH)

        self.assertAlmostEqual(self.machine.cash_contained, 0.80, 2)

    def test_a_sale_at_the_moment_of_the_change_costs_the_new_price(self):
        with freeze_time("2026-07-14 09:00:00"):
            self._on_sale_at_080()
        with freeze_time("2026-07-14 12:00:10"):
            self.coffee.list_price = 1
            self._machine_answers()
        self._place = 0
        with freeze_time("2026-07-14 12:00:00"):
            self._reported(self._a_sale(slot=1, units=0))

        self._assert_balances(4, 0)

    def test_a_machine_that_lost_its_clock_sells_at_the_present_price(self):
        """A sale dated years before the first price is no sale from before the
        change: the clock of the machine has stopped."""
        with freeze_time("2026-07-14 09:00:00"):
            self._on_sale_at_080()
        with freeze_time("2026-07-14 12:00:00"):
            self.coffee.list_price = 1
            self._machine_answers()
        with freeze_time("2001-01-01 00:00:00"):
            report = self._a_sale(slot=1, units=20)
        self._reported(report)

        self._assert_balances(4, 0)
        self.assertFalse(self._told())

    def test_only_the_last_prices_are_kept(self):
        """The list does not grow for ever; the present price stays right."""
        self._on_sale_at_080()
        for cents in range(5, 100, 5):
            self.coffee.list_price = cents / 100
            self._machine_answers()

        self.assertLessEqual(len(self.machine.vending_rows_held["1"]), 10)
        self._buy(slot=1, units=0)
        self._assert_balances(4.05, 0)

    # ------------------------------------------------------------------
    # The step of the prices
    # ------------------------------------------------------------------

    def _credit_given(self):
        """The credit of the last answer to a card, in units of the machine."""
        self._report(64, "00000000000000")
        credit = (
            self.env["hr.rfid.command"]
            .sudo()
            .search(
                [("controller_id", "=", self.machine.id), ("cmd", "=", "DB2")],
                order="id desc",
                limit=1,
            )
        )
        return int(credit.cmd_data[-3] + credit.cmd_data[-1], 16)

    def test_a_new_scale_factor_counts_once_the_machine_has_it(self):
        """Steps of 0.05 on the machine, 0.10 on their way: 5.00 is 100 steps,
        16 steps are 0.80 and 40 steps of cash are 2.00."""
        self._on_sale_at_080()
        self._settings(scale_factor=10).save_settings()

        self.assertEqual(self._credit_given(), 100)
        self._buy(slot=1, units=16)
        self._report(50, "000063%s%s" % (units_hex(0), units_hex(40)))
        self._assert_balances(4.20, 2)

        self._machine_answers()
        self.assertEqual(self._credit_given(), 62, "6.20 in steps of 0.10")
        self._buy(slot=1, units=8)
        self._assert_balances(3.40, 2)

    def test_a_sale_from_before_a_new_scale_factor_costs_the_old_price(self):
        with freeze_time("2026-07-14 09:00:00"):
            self._on_sale_at_080()
        with freeze_time("2026-07-14 10:00:00"):
            report = self._a_sale(slot=1, units=8)
        with freeze_time("2026-07-14 12:00:00"):
            self._settings(scale_factor=10).save_settings()
            self._machine_answers()
            self._reported(report)

        self._assert_balances(4.20, 0)
        # Reported after the change, in the new steps: 8 of 0.10.
        self.assertFalse(self._told())

    # ------------------------------------------------------------------
    # The highest price, the empty slot and the free item
    # ------------------------------------------------------------------

    def _the_machine_says(self, table):
        """Its table is read."""
        self.machine.read_io_table_cmd()
        self._machine_answers(table=table)
        self.assertEqual(self.machine.io_table, table)

    def test_the_highest_price_is_paid_as_reported(self):
        """255 steps look like a slot without a price in the table."""
        prices = self.env["product.pricelist"].create(
            {
                "name": "Lunch",
                "currency_id": self.euro.id,
                "company_id": self.company.id,
                "item_ids": [
                    (0, 0, {"applied_on": "3_global", "compute_price": "fixed"})
                ],
            }
        )
        prices.item_ids.fixed_price = 12.75
        self.machine.pricelist_id = prices
        self._on_sale(self.coffee)
        self._balances(20, 0)
        # As a rule that has just started by its date: nobody saved it.
        prices.item_ids.with_context(vending_prices_followed=True).fixed_price = 10

        self._buy(slot=1, units=255)

        self._assert_balances(7.25, 0)
        self.assertFalse(self._told())

    def test_a_slot_nobody_priced_costs_the_price_in_odoo(self):
        """The table of the machine was only read, and has 0000 in the slot.
        The machine gives the item for nothing; the person is charged the price
        in Odoo, as always, and the operator reads both."""
        self._slots(self.coffee)
        self._balances(5, 0)
        self._the_machine_says("0000" * 4 + IO_TABLE_SCALE_FACTOR_5[16:])

        self._buy(slot=1, units=0)

        self._assert_balances(4.20, 0)
        self.assertIn("charged at 0.80", self._told().error_description)

    def test_a_slot_nobody_priced_is_not_made_free_by_another_price(self):
        """The coffee has no price in the machine and one it cannot show. The
        price of the tea is sent, and the coffee must not go with 0000."""
        tea = self._a_product("Tea", 1.15)
        self._slots(self.coffee, tea)
        self._balances(5, 0)
        self._the_machine_says("0000" * 4 + IO_TABLE_SCALE_FACTOR_5[16:])
        self.env.cr.execute(
            "UPDATE product_template SET list_price = 1.12 WHERE id = %s",
            [self.coffee.id],
        )
        self.env.invalidate_all()

        tea.list_price = 1.20
        self._machine_answers()

        self.assertEqual(self.machine._vending_row_sent(1), "0F0F0F0F01080F0F")
        self._buy(slot=1, units=0)
        self._assert_balances(3.88, 0)

    def test_a_price_is_changed_before_the_machine_was_ever_read(self):
        """Brought from another system: the products are there, the table not."""
        self._slots(self.coffee)
        self.machine.with_context(from_controller=True).io_table = False

        self.coffee.list_price = 1.20

        self.assertEqual(self.machine._vending_row_sent(1), "0F0F0F0F0F0F0108")

    def _free_coffee(self):
        self.coffee.list_price = 0
        self._on_sale(self.coffee)
        self._balances(5, 0)

    def _now_080_in_the_price_list(self):
        prices = self.env["product.pricelist"].create(
            {
                "name": "Not sent yet",
                "currency_id": self.euro.id,
                "company_id": self.company.id,
                "item_ids": [
                    (0, 0, {"applied_on": "3_global", "compute_price": "fixed"})
                ],
            }
        )
        prices.item_ids.fixed_price = 0.80
        self.machine.pricelist_id = prices

    def test_an_item_sent_as_free_is_free(self):
        """0.00 was sent and is shown; the price list says 0.80 since, and is
        not sent. Reading the table back changes nothing."""
        self._free_coffee()
        self._now_080_in_the_price_list()

        self._buy(slot=1, units=0)
        self._assert_balances(5, 0)
        self._the_machine_says(self.machine.io_table)
        self._buy(slot=1, units=0)

        self._assert_balances(5, 0)
        self.assertFalse(self._told())

    def test_a_table_wiped_by_the_machine_gives_nothing_for_free(self):
        """0.80 was sent; read again, the slot is 0000: nobody made it free."""
        self._on_sale_at_080()
        self._the_machine_says("0000" * 4 + self.machine.io_table[16:])

        self._buy(slot=1, units=0)

        self._assert_balances(4.20, 0)

    def _no_scale_factor_on_the_machine(self):
        """A new machine: its table is read, and there is nothing in it."""
        self._balances(5, 0)
        self._the_machine_says("0000" * 4 * 20)

    def test_a_machine_without_a_scale_factor_counts_with_the_one_sent(self):
        """0.05 was sent and is still on its way: the credit is given and the
        coins put on a card are counted, not lost."""
        self._no_scale_factor_on_the_machine()
        self._settings(scale_factor=5).save_settings()

        self.assertEqual(self._credit_given(), 100, "5.00 in steps of 0.05")
        self._report(50, "000063%s%s" % (units_hex(0), units_hex(40)))

        self._assert_balances(5, 2)

    def test_cash_from_before_the_first_scale_factor_is_counted(self):
        """The coins went in at 10:00, the machine took 0.05 at 12:00 and
        reported them after that."""
        with freeze_time("2026-07-14 09:00:00"):
            self._no_scale_factor_on_the_machine()
        with freeze_time("2026-07-14 10:00:00"):
            report = a_report(
                self.machine,
                50,
                "000063%s%s" % (units_hex(0), units_hex(40)),
                self.buyer.hr_rfid_card_ids.number,
                50,
            )
        with freeze_time("2026-07-14 12:00:00"):
            self._settings(scale_factor=5).save_settings()
            self._machine_answers()
            # The next one is on its way and is not the one of the machine yet.
            self._settings(scale_factor=10).save_settings()
            self._reported(report)

        self._assert_balances(5, 2)

    def test_a_price_read_from_the_machine_is_the_present_one(self):
        """0.80 was sent; the machine is read and has 0.50."""
        self._on_sale_at_080()
        self._the_machine_says("0F0F0F0F0F0F000A" + self.machine.io_table[16:])

        self._buy(slot=1, units=0)

        self._assert_balances(4.50, 0)

    def test_reading_the_same_prices_does_not_push_out_the_old_ones(self):
        """The table is read twelve times after the change. The sale from before
        it still costs the old price."""
        with freeze_time("2026-07-14 09:00:00"):
            self._on_sale_at_080()
        with freeze_time("2026-07-14 10:00:00"):
            report = self._a_sale(slot=1, units=20)
        with freeze_time("2026-07-14 12:00:00"):
            self.coffee.list_price = 1
            self._machine_answers()
        with freeze_time("2026-07-14 13:00:00"):
            for _reading in range(12):
                self._the_machine_says(self.machine.io_table)
            self._reported(report)

        self._assert_balances(4.20, 0)

    def test_prices_that_were_only_read_are_the_prices_paid(self):
        """The table of the machine says 0.10 for the slot, Odoo 0.80."""
        self._slots(self.coffee)
        self._balances(5, 0)
        self._the_machine_says("0f0f0f0f0f0f0002" + IO_TABLE_SCALE_FACTOR_5[16:])

        self._buy(slot=1, units=2)

        self._assert_balances(4.90, 0)
        self.assertFalse(self._told())

    def test_a_slot_read_as_empty_costs_the_price_in_odoo(self):
        self._slots(self.coffee)
        self._balances(5, 0)
        self._the_machine_says(NO_PRICE * 4 + IO_TABLE_SCALE_FACTOR_5[16:])

        self._buy(slot=1, units=16)

        self._assert_balances(4.20, 0)

    # ------------------------------------------------------------------
    # Another machine in its place
    # ------------------------------------------------------------------

    def test_another_device_does_not_hold_the_prices_of_the_old_one(self):
        """It says 1.00 where the old one had taken 0.80."""
        for change in ({"serial_number": "5588"}, {"hw_version": "20"}):
            with self.subTest(change):
                self._on_sale_at_080()
                self.assertTrue(self.machine.vending_rows_held)

                self.machine.with_context(from_controller=True).write(change)
                self.assertFalse(self.machine.vending_rows_held)
                self._buy(slot=1, units=20)

                self._assert_balances(4, 0)
                self.machine.with_context(from_controller=True).io_table = False

    def test_only_the_replaced_one_of_two_forgets_its_prices(self):
        """Both are saved at once, and just one is another device now."""
        same = self._a_machine("558802")
        same.serial_number = "5588"
        self._on_sale(self.coffee)
        self._on_sale(self.coffee, machine=same)

        (self.machine + same).with_context(from_controller=True).write(
            {"serial_number": "5588"}
        )

        self.assertFalse(self.machine.vending_rows_held)
        self.assertTrue(same.vending_rows_held)

    def test_the_same_device_read_again_keeps_its_prices(self):
        self._on_sale_at_080()
        held = self.machine.vending_rows_held

        self.machine.with_context(from_controller=True).write(
            {
                "serial_number": self.machine.serial_number,
                "hw_version": self.machine.hw_version,
                "sw_version": "745",
            }
        )

        self.assertEqual(self.machine.vending_rows_held, held)

    # ------------------------------------------------------------------
    # A machine that keeps its own prices
    # ------------------------------------------------------------------

    def test_a_machine_with_its_own_prices_is_not_asked_about_the_sales_price(self):
        """Its firmware was changed to MDB and its slots are still in Odoo: any
        Sales Price is saved and nothing is sent to it."""
        self._on_sale_at_080()
        self.machine.with_context(from_controller=True).hw_version = "21"
        table = self.machine.io_table

        self.coffee.with_user(self.operator).list_price = 1.12
        self.coffee.with_user(self.operator).list_price = 1.10

        self.assertEqual(self.coffee.list_price, 1.10)
        self.assertEqual(self.machine.io_table, table)
        self.assertFalse(
            self.env["hr.rfid.command"].search_count(
                [
                    ("controller_id", "=", self.machine.id),
                    ("cmd", "=", "D9"),
                    ("status", "=", "Wait"),
                ]
            )
        )

    def test_only_a_machine_with_prices_from_odoo_is_followed(self):
        """The same command writes the inputs and outputs of a door."""
        self.machine.with_context(from_controller=True).hw_version = "21"
        self.machine.write_io_table_cmd("00" + IO_TABLE_SCALE_FACTOR_5)

        self._machine_answers()

        self.assertFalse(self.machine.vending_rows_held)
