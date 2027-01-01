# Copyright 2026 Polimex Holding Ltd.
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
"""Whoever changes a price in the demo sees it sent to the demo machine.

The demo machine did not say how many rows its price table has, and had two of
its 18 rows of items, so each new price was refused with an error, on the
Prices window and in the hourly job.
"""

from odoo.fields import Command
from odoo.tests.common import tagged
from odoo.tools import mute_logger

from odoo.addons.hr_rfid.tests.hardware import demo_tables, run_post_migration

from .vending_common import VendingMoneyCase

JOB_LOGGER = "odoo.addons.hr_rfid_vending.models.hr_rfid_ctrl"


@tagged("post_install", "-at_install", "rfid_vending", "rfid_vending_money")
class TestTheDemoMachineTakesNewPrices(VendingMoneyCase):
    def _named(self, xmlid, record):
        """Give a record the name the demo data gives, whether a demo is loaded."""
        module, name = xmlid.split(".")
        names = self.env["ir.model.data"].sudo()
        names.search([("module", "=", module), ("name", "=", name)]).unlink()
        names.create(
            {
                "module": module,
                "name": name,
                "model": record._name,
                "res_id": record.id,
            }
        )

    def _rows(self):
        return self.env["hr.rfid.ctrl.vending.row"].search(
            [("controller_id", "=", self.machine.id)]
        )

    def _as_the_demo_was_installed(self):
        """Two rows of items, the second with furniture, and no number of rows."""
        desk = self._a_product("Desk", 750)
        table = self._a_product("Conference Table", 33)
        self._named("product.product_product_4_product_template", desk)
        self._named("product.product_product_11_product_template", table)
        self._named("hr_rfid_vending.demo_ctrl_vending", self.machine)
        self._rows()[2:].unlink()
        second = self._rows()[1]
        second.write({"item1": desk.id, "item2": table.id})
        self._named("hr_rfid_vending.demo_vending_row_2", second)
        self.machine.io_table_lines = 0

    def _run_the_job(self):
        """The hourly job; what it sent to the machine."""
        before = self._commands()
        self.env.ref(
            "hr_rfid_vending.hr_rfid_vending_send_due_prices"
        ).ir_actions_server_id.run()
        self.env.invalidate_all()
        return self._commands() - before

    def _commands(self):
        return (
            self.env["hr.rfid.command"]
            .sudo()
            .search([("cmd", "=", "D9"), ("controller_id", "=", self.machine.id)])
        )

    def test_the_demo_machine_says_how_many_rows_it_has(self):
        tables = list(
            demo_tables("hr_rfid_vending", "demo/hr_rfid_vending_demo_showcase.xml")
        )

        self.assertEqual(len(tables), 1)
        for _name, rows, table in tables:
            self.assertEqual(rows, 20)
            self.assertEqual(len(table), rows * 16)

    def test_a_demo_already_there_sends_the_new_price(self):
        # A module that takes the whole table in one command.
        self.module.hw_version = "50.1"
        self.module.version = "1.40"
        coffee = self._a_product("Coffee", 1.20)
        self._slots(coffee)
        self.machine.pricelist_id = self.env["product.pricelist"].create(
            {
                "name": "Demo",
                "currency_id": self.euro.id,
                "company_id": self.company.id,
                "item_ids": [
                    Command.create(
                        {
                            "applied_on": "3_global",
                            "compute_price": "percentage",
                            "percent_price": 50,
                        }
                    )
                ],
            }
        )
        self._as_the_demo_was_installed()
        with mute_logger(JOB_LOGGER):
            self.assertFalse(self._run_the_job(), "refused, as before the update")

        run_post_migration(
            self.env, "19.0.1.8.10", "19.0.1.8.9", module="hr_rfid_vending"
        )

        self.assertEqual(self.machine.io_table_lines, 20)
        self.assertEqual(len(self._run_the_job()), 1)
        # 0.60 in steps of 0.05
        self.assertEqual(
            self.machine._vending_number(self.machine._vending_row_sent(1)[-4:]), 12
        )
        self.assertEqual(self._rows().mapped("row_num"), list(range(1, 19)))
        self.assertEqual(self._rows()[0].item1, coffee)
        self.assertFalse(self.machine._vending_items() - coffee, "no furniture")

    def test_what_somebody_has_put_in_the_demo_stays(self):
        self._as_the_demo_was_installed()
        tea = self._a_product("Tea", 0.80)
        second = self._rows()[1]
        second.item1 = tea

        run_post_migration(
            self.env, "19.0.1.8.10", "19.0.1.8.9", module="hr_rfid_vending"
        )

        self.assertEqual(second.item1, tea)
        self.assertFalse(second.item2)

    def test_the_rows_there_keep_their_items(self):
        """A machine with some of its rows gets the others, and loses nothing."""
        tea = self._a_product("Tea", 0.80)
        self._slots(tea)
        self._rows()[5:].unlink()

        self.machine.create_vending_rows()

        self.assertEqual(self._rows().mapped("row_num"), list(range(1, 19)))
        self.assertEqual(self._rows()[0].item1, tea)
