# Part of Polimex Modules. See LICENSE file for full copyright and licensing details.
"""What is sold for cash is in the cash box, at the price the machine reported,
and a machine is told all the units a balance pays for."""

import json
from datetime import datetime

from odoo.tests.common import HttpCase, tagged

CARD = "0012340009"


@tagged("post_install", "-at_install", "rfid", "rfid_vending")
class TestASaleForCash(HttpCase):
    def setUp(self):
        super().setUp()
        self.env["res.lang"]._activate_lang("en_US")
        self.env.company.partner_id.lang = "en_US"
        self.module = self.env["hr.rfid.webstack"].create(
            {
                "name": "Canteen",
                "serial": "470311",
                "key": "AB12",
                "hw_version": "10.3",
                "version": "1.35",
                "tz": "UTC",
                "active": True,
            }
        )
        self.machine = self.env["hr.rfid.ctrl"].create(
            {
                "name": "Coffee",
                "ctrl_id": 5,
                "webstack_id": self.module.id,
                "hw_version": "16",
            }
        )
        self.env["hr.rfid.reader"].create(
            {
                "name": "Coffee reader",
                "number": 1,
                "reader_type": "0",
                "controller_id": self.machine.id,
            }
        )
        self.buyer = self.env["hr.employee"].create({"name": "Buyer"})
        self.env["hr.rfid.card"].create({"number": CARD, "employee_id": self.buyer.id})
        self.env["hr.rfid.command"].search(
            [("webstack_id", "=", self.module.id)]
        ).unlink()

    def _sells(self, **changes):
        """The machine sold something for the card, for 10 units."""
        date, time = datetime.utcnow().strftime(self.module.time_format).split()
        event = {
            "bos": 1,
            "tos": 1,
            "card": CARD,
            "cmd": "FA",
            "date": date,
            "day": 1,
            "dt": "000000000A0000",
            "time": time,
            "err": 0,
            "event_n": 47,
            "id": self.machine.ctrl_id,
            "reader": 1,
            **changes,
        }
        report = {"convertor": self.module.serial, "key": "AB12", "event": event}
        self.env["base"].flush()
        reply = self.url_open(
            "/hr/rfid/event",
            data=json.dumps({"jsonrpc": "2.0", "params": report}),
            timeout=30,
            headers={"Content-Type": "application/json"},
        )
        self.env["base"].invalidate_cache()
        return reply

    def _sales(self):
        return self.env["hr.rfid.vending.event"].search(
            [("controller_id", "=", self.machine.id)]
        )

    def _sells_tea(self, price):
        """Item 2 of the machine, at this price in Odoo."""
        tea = self.env["product.template"].create({"name": "Tea", "list_price": price})
        self.machine.create_vending_rows()
        self.env["hr.rfid.ctrl.vending.row"].search(
            [("controller_id", "=", self.machine.id), ("row_num", "=", 1)]
        ).item2 = tea
        return tea

    def test_a_sale_for_cash_is_in_the_cash_box_at_the_price_reported(self):
        """An item that is not in the price table, a sale with no item, a report
        with the item and the price in the next bytes, an item with another
        price in Odoo."""
        # The machine counts money in units of 5 hundredths: row 0x14, byte 7.
        self.machine.io_table = "0" * 316 + "0005"
        price = 10 * 5 / 100
        self._sells_tea(1.2)
        for dt in (
            "000005000A0000",
            "000000000A0000",
            "0000000003000A",
            "000002000A0000",
        ):
            with self.subTest(dt=dt):
                before = self.machine.cash_contained
                self._sales().unlink()
                self._sells(card="0000000000", dt=dt)
                self.assertAlmostEqual(self.machine.cash_contained - before, price)
                self.assertAlmostEqual(self._sales().transaction_price, price)

    def test_a_balance_is_all_the_units_it_pays_for(self):
        """The machine counts in units of 5 cents; 1.15 is 22.999 units in floats."""
        self.machine.io_table = "0" * 316 + "0005"
        for balance, units in ((1.15, 23), (1.9, 38), (0.29, 5), (0.04, 0), (99, 0xFF)):
            with self.subTest(balance=balance):
                self.buyer.hr_rfid_vending_balance = balance
                self.assertEqual(
                    self.buyer.get_employee_balance(self.machine)[1], units
                )

    def test_a_sale_for_cash_with_no_price_reported_is_at_the_price_in_odoo(self):
        self._sells_tea(1.2)
        before = self.machine.cash_contained
        self._sells(card="0000000000", dt="00000200000000")
        self.assertAlmostEqual(self.machine.cash_contained - before, 1.2)
        self.assertAlmostEqual(self._sales().transaction_price, 1.2)

    def test_money_put_on_a_card_with_an_unreadable_time_is_not_lost(self):
        self.machine.io_table = "0" * 316 + "0005"
        self._sells(event_n=50, dt="00006300000014", date="45.13.26")
        self.assertAlmostEqual(self.buyer.hr_rfid_vending_recharge_balance, 1)
        self.assertEqual(self._sales().event_action, "50")

    def test_a_card_pays_the_price_in_odoo(self):
        self.machine.io_table = "0" * 316 + "0005"
        self._sells_tea(1.2)
        self.buyer.hr_rfid_vending_balance = 10
        self._sells(dt="000002000A0000")
        self.assertAlmostEqual(self._sales().transaction_price, 1.2)
        self.assertAlmostEqual(self.buyer.hr_rfid_vending_balance, 8.8)

    def test_a_sale_with_an_unreadable_time_is_not_lost(self):
        """The clock of the controller is broken, the money is in the machine."""
        self.machine.io_table = "0" * 316 + "0005"
        self.buyer.hr_rfid_vending_balance = 10
        for card in ("0000000000", CARD):
            with self.subTest(card=card):
                self._sales().unlink()
                self._sells(card=card, date="45.13.26")
                sale = self._sales()
                self.assertAlmostEqual(sale.transaction_price, 0.5)
                self.assertLess(
                    abs((datetime.utcnow() - sale.event_time).total_seconds()), 60
                )
        self.assertAlmostEqual(self.machine.cash_contained, 0.5)
        self.assertAlmostEqual(self.buyer.hr_rfid_vending_balance, 9.5)
        said = self.env["hr.rfid.event.system"].search(
            [("webstack_id", "=", self.module.id)]
        )
        self.assertIn("45.13.26", said.mapped("error_description")[0])

    def test_a_card_pays_the_shown_price_after_the_list_changed(self):
        """A discount in percents leaves parts of a cent; a list on the cost in
        another currency needs the company, and a machine reports with no user."""
        self.machine.io_table = "0" * 316 + "0005"
        self.env.ref("base.USD").active = True
        self.machine.pricelist_id = self.env["product.pricelist"].create(
            {
                "name": "Canteen",
                "currency_id": self.env.ref("base.USD").id,
                "item_ids": [
                    (
                        0,
                        0,
                        {
                            "applied_on": "3_global",
                            "compute_price": "formula",
                            "base": "standard_price",
                            "price_discount": 10,
                        },
                    )
                ],
            }
        )
        self._sells_tea(2)
        self.buyer.hr_rfid_vending_balance = 10
        self._sells(dt="00000201070000")
        self.assertAlmostEqual(self._sales().transaction_price, 1.15)
        self.assertAlmostEqual(self.buyer.hr_rfid_vending_balance, 8.85)

    def test_a_discount_is_no_difference_in_the_price(self):
        self.machine.io_table = "0" * 316 + "0005"
        self.machine.pricelist_id = self.env["product.pricelist"].create(
            {
                "name": "Canteen",
                "item_ids": [
                    (
                        0,
                        0,
                        {
                            "applied_on": "3_global",
                            "compute_price": "percentage",
                            "percent_price": 42,
                        },
                    )
                ],
            }
        )
        self._sells_tea(2)
        self._sells(dt="00000201070000")
        self.assertFalse(
            self.env["hr.rfid.event.system"].search(
                [("webstack_id", "=", self.module.id)]
            )
        )

    def test_a_card_pays_what_the_machine_shows(self):
        """The price list of the machine, not the sales price."""
        self.machine.io_table = "0" * 316 + "0005"
        self.machine.pricelist_id = self.env["product.pricelist"].create(
            {
                "name": "Canteen",
                "item_ids": [
                    (
                        0,
                        0,
                        {
                            "applied_on": "3_global",
                            "compute_price": "fixed",
                            "fixed_price": 1.15,
                        },
                    )
                ],
            }
        )
        self._sells_tea(2)
        self.buyer.hr_rfid_vending_balance = 10
        self._sells(dt="00000201070000")
        self.assertAlmostEqual(self._sales().transaction_price, 1.15)
        self.assertAlmostEqual(self.buyer.hr_rfid_vending_balance, 8.85)
        self.assertFalse(
            self.env["hr.rfid.event.system"].search(
                [("webstack_id", "=", self.module.id)]
            )
        )

    def test_the_machine_shows_the_whole_price_of_a_price_list(self):
        self.machine.io_table_lines = 20
        # The new scale counts, not the 10 cents of now.
        self.machine.io_table = "0" * 316 + "000A"
        self.machine.pricelist_id = self.env["product.pricelist"].create(
            {
                "name": "Canteen",
                "item_ids": [
                    (
                        0,
                        0,
                        {
                            "applied_on": "3_global",
                            "compute_price": "fixed",
                            "fixed_price": 1.15,
                        },
                    )
                ],
            }
        )
        self._sells_tea(2)
        self.env["hr.rfid.ctrl.vending.settings"].with_context(
            active_ids=self.machine.ids
        ).create({"scale_factor": 5}).save_settings()
        row = self.env["hr.rfid.command"].search(
            [("controller_id", "=", self.machine.id), ("cmd", "=", "D9")]
        )
        # 23 units of 5 cents: 0x17, a digit in each byte; items 4, 3, 2, 1.
        self.assertIn("0F0F0F0F01070F0F", "".join(row.mapped("cmd_data")))

    def test_money_added_to_a_bigger_debt_makes_it_smaller(self):
        self.buyer.hr_rfid_vending_recharge_balance = -10
        self.buyer.hr_rfid_vending_add_to_balance(5)
        self.assertEqual(self.buyer.hr_rfid_vending_recharge_balance, -5)
        self.assertEqual(self.buyer.hr_rfid_vending_balance, 0)
