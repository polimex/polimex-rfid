# Copyright 2026 Polimex Holding Ltd.
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
"""A new price in a price list is sent to the machines that sell at it.

Until now the machine kept the old price until somebody opened its Prices window
and pressed Save. Whoever keeps the price lists knows nothing of the machines.
"""

from datetime import timedelta

from freezegun import freeze_time

from odoo.exceptions import AccessError, ValidationError
from odoo.fields import Command
from odoo.tests.common import new_test_user, tagged

from .vending_common import VendingMoneyCase


@tagged("post_install", "-at_install", "rfid_vending", "rfid_vending_money")
class TestAPriceListReachesTheMachine(VendingMoneyCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.coffee = cls._a_product("Coffee", 1.20)
        cls.tea = cls._a_product("Tea", 0.80)
        cls.prices = cls._a_price_list("Staff", price_discount=50)
        cls.rule = cls.prices.item_ids
        # Keeps the products and the prices, and has no right in vending.
        cls.keeper = new_test_user(
            cls.env,
            login="keeps_the_price_lists",
            groups="base.group_user,product.group_product_manager",
            company_id=cls.company.id,
            company_ids=[(6, 0, cls.company.ids)],
        )
        # A module that takes the whole table in one command.
        cls.module.hw_version = "50.1"
        cls.module.version = "1.40"

    @classmethod
    def _a_price_list(cls, name, **rule):
        rule = {"applied_on": "3_global", "compute_price": "discount", **rule}
        return cls.env["product.pricelist"].create(
            {
                "name": name,
                "currency_id": cls.euro.id,
                "company_id": cls.company.id,
                "item_ids": [Command.create(rule)],
            }
        )

    def _fixed(self, product, price, **values):
        return {
            "applied_on": "1_product",
            "product_tmpl_id": product.id,
            "compute_price": "fixed",
            "fixed_price": price,
            **values,
        }

    def _selling(self, machine=None, prices=None):
        """Coffee and tea at half price, and the machine has confirmed them."""
        machine = machine or self.machine
        machine.pricelist_id = prices or self.prices
        self._on_sale(self.coffee, self.tea, machine=machine)
        self._sent_before = self._commands()

    def _commands(self):
        return self.env["hr.rfid.command"].sudo().search([("cmd", "=", "D9")])

    def _sent(self, machine=None):
        """What was sent about the prices since the machine began to sell."""
        new = self._commands() - self._sent_before
        return new.filtered(lambda c: c.controller_id == (machine or self.machine))

    def _shown(self, machine=None, slots=2):
        """The prices of the first slots, in cents."""
        machine = (machine or self.machine).sudo()
        machine.invalidate_recordset(["io_table"])
        row = machine._vending_row_sent(1)
        return [
            machine._vending_number(row[at : at + 4]) * machine.scale_factor
            for at in (12, 8, 4, 0)[:slots]
        ]

    def _told(self, machine=None):
        return (
            self.env["hr.rfid.event.system"]
            .sudo()
            .search([("controller_id", "=", (machine or self.machine).id)])
        )

    def _run_the_job(self):
        job = self.env.ref("hr_rfid_vending.hr_rfid_vending_send_due_prices")
        self.assertTrue(job.active)
        job.with_user(job.user_id).ir_actions_server_id.run()
        self.env.invalidate_all()

    # ------------------------------------------------------------------
    # Somebody changes the price list
    # ------------------------------------------------------------------

    def test_a_changed_rule_is_sent(self):
        self._selling()
        self.assertEqual(self._shown(), [60, 40])

        self.rule.with_user(self.keeper).price_discount = 25

        self.assertEqual(self._shown(), [90, 60])
        self.assertEqual(len(self._sent()), 1, "one command for the machine")

    def test_the_person_has_no_vending_rights(self):
        """What the other tests prove would mean nothing otherwise."""
        with self.assertRaises(AccessError):
            self.machine.with_user(self.keeper).read(["io_table"])
        with self.assertRaises(AccessError):
            self.env["hr.rfid.ctrl.vending.row"].with_user(self.keeper).search([])

    def test_an_added_rule_is_sent(self):
        self._selling()

        self.env["product.pricelist.item"].with_user(self.keeper).create(
            self._fixed(self.coffee, 1, pricelist_id=self.prices.id)
        )

        self.assertEqual(self._shown(), [100, 40])
        self.assertEqual(len(self._sent()), 1)

    def test_a_rule_added_from_its_price_list_is_sent(self):
        """The list of rules opened from a price list says which one it is."""
        self._selling()

        self.env["product.pricelist.item"].with_user(self.keeper).with_context(
            default_pricelist_id=self.prices.id
        ).create(self._fixed(self.coffee, 1))

        self.assertEqual(self._shown(), [100, 40])
        self.assertEqual(len(self._sent()), 1)

    def test_a_removed_rule_is_sent(self):
        self._selling()

        self.rule.with_user(self.keeper).unlink()

        self.assertEqual(self._shown(), [120, 80], "the sales prices")
        self.assertEqual(len(self._sent()), 1)

    def test_a_rule_moved_to_the_price_list_of_the_machine_is_sent(self):
        other = self._a_price_list("Visitors", price_discount=0)
        other.item_ids.write(self._fixed(self.coffee, 1))
        self._selling()

        other.item_ids.with_user(self.keeper).pricelist_id = self.prices

        self.assertEqual(self._shown(), [100, 40])

    def test_a_price_list_saved_with_many_changes_is_one_command(self):
        """The form saves them together: one changed, one added, one removed."""
        extra = self.env["product.pricelist.item"].create(
            self._fixed(self.tea, 0.30, pricelist_id=self.prices.id)
        )
        self._selling()
        self.assertEqual(self._shown(), [60, 30])

        self.prices.with_user(self.keeper).with_context(
            default_pricelist_id=self.env["product.pricelist"].create({"name": "X"}).id,
            default_status="Success",
        ).write(
            {
                "item_ids": [
                    Command.update(self.rule.id, {"price_discount": 25}),
                    Command.create(self._fixed(self.coffee, 1)),
                    Command.delete(extra.id),
                ]
            }
        )

        self.assertEqual(self._shown(), [100, 60])
        self.assertEqual(len(self._sent()), 1)
        self.assertEqual(self._sent().status, "Wait")
        # The defaults of the screen it was saved from are not of the machine.
        self.assertEqual(self.machine.pricelist_id, self.prices)

    def test_two_rules_changed_together_are_one_command(self):
        second = self.env["product.pricelist.item"].create(
            self._fixed(self.tea, 0.30, pricelist_id=self.prices.id)
        )
        self._selling()

        (self.rule + second).with_user(self.keeper).write(
            {"compute_price": "fixed", "fixed_price": 0.50}
        )

        self.assertEqual(self._shown(), [50, 50])
        self.assertEqual(len(self._sent()), 1)

    def test_nothing_is_sent_when_no_price_of_the_machine_changes(self):
        self._selling()
        rules = self.env["product.pricelist.item"].with_user(self.keeper)

        self.rule.with_user(self.keeper).min_quantity = 1
        chair = self._a_product("Chair", 80)
        rules.create(self._fixed(chair, 70, pricelist_id=self.prices.id))
        # Two coffees at once: the machine sells them one by one.
        rules.create(
            self._fixed(self.coffee, 1, pricelist_id=self.prices.id, min_quantity=2)
        )
        self.prices.with_user(self.keeper).name = "Staff only"
        self._a_price_list("Visitors").item_ids.with_user(
            self.keeper
        ).price_discount = 10

        self.assertFalse(self._sent())
        self.assertEqual(self._shown(), [60, 40])

    def test_a_rule_that_starts_later_is_not_sent_now(self):
        self._selling()

        self.env["product.pricelist.item"].with_user(self.keeper).create(
            self._fixed(
                self.coffee, 1, pricelist_id=self.prices.id, date_start="2126-01-01"
            )
        )

        self.assertFalse(self._sent())

    def test_only_the_machines_of_the_price_list_are_sent_it(self):
        office = self._a_machine("558802")
        self._selling(machine=office, prices=self._a_price_list("Office"))
        self._selling()

        self.rule.with_user(self.keeper).price_discount = 25

        self.assertEqual(self._shown(), [90, 60])
        self.assertFalse(self._sent(office))

    def test_a_price_list_based_on_the_changed_one_is_sent_too(self):
        """Interns pay the staff price less a half, two price lists away."""
        middle = self._a_price_list(
            "Middle", base="pricelist", base_pricelist_id=self.prices.id
        )
        interns = self._a_price_list(
            "Interns",
            base="pricelist",
            base_pricelist_id=middle.id,
            price_discount=50,
        )
        self._selling(prices=interns)
        self.assertEqual(self._shown(), [30, 20])

        self.rule.with_user(self.keeper).price_discount = 0

        self.assertEqual(self._shown(), [60, 40])
        self.assertEqual(len(self._sent()), 1)

    def test_a_deleted_price_list_leaves_the_sales_price(self):
        self._selling()

        self.prices.with_user(self.keeper).unlink()

        self.assertFalse(self.machine.pricelist_id)
        self.assertEqual(self._shown(), [120, 80])

    def test_a_rule_edited_on_the_product_is_sent(self):
        """The product form keeps its rules too, beside the Sales Price."""
        self._selling()

        self.coffee.with_user(self.keeper).write(
            {
                "list_price": 2,
                "pricelist_rule_ids": [
                    Command.create(
                        self._fixed(self.coffee, 1, pricelist_id=self.prices.id)
                    )
                ],
            }
        )

        self.assertEqual(self._shown(), [100, 40])
        self.assertEqual(len(self._sent()), 1)

    def test_a_fixed_price_edited_on_the_product_form_is_sent_once(self):
        """The form keeps the fixed prices in a field of their own: the new
        Sales Price and the new price of the list are one change for the machine."""
        self._selling()

        self.coffee.with_user(self.keeper).write(
            {
                "list_price": 2,
                "fixed_pricelist_rule_ids": [
                    Command.create(
                        self._fixed(self.coffee, 1, pricelist_id=self.prices.id)
                    )
                ],
            }
        )

        self.assertEqual(self._shown(), [100, 40])
        self.assertEqual(len(self._sent()), 1)

    def test_a_new_sales_price_of_two_products_is_one_command(self):
        self._selling()

        (self.coffee + self.tea).with_user(self.keeper).list_price = 2

        self.assertEqual(self._shown(), [100, 100])
        self.assertEqual(len(self._sent()), 1)

    def test_the_other_settings_of_the_machine_stay(self):
        """0 seconds is a value too, and was sent back as 10."""
        self.machine.pricelist_id = self.prices
        self._slots(self.coffee, self.tea)
        self._settings(show_price_timeout=0, scale_factor=10).save_settings()
        self._machine_answers()

        self.rule.with_user(self.keeper).price_discount = 0

        self.assertEqual(self._shown(), [120, 80])
        self.assertEqual(self.machine.show_price_timeout, 0)
        self.assertEqual(self.machine.scale_factor, 10)

    def test_every_vending_firmware(self):
        """16 and 20 take prices from Odoo. 21 keeps its own and is sent none."""
        for hw_version, sent in (("16", 1), ("20", 1), ("21", 0)):
            with self.subTest(hw_version=hw_version):
                self.machine.hw_version = "16"
                self.rule.price_discount = 50
                self._selling()
                self.machine.hw_version = hw_version

                self.rule.with_user(self.keeper).price_discount = 25
                self._run_the_job()

                self.assertEqual(len(self._sent()), sent)

    # ------------------------------------------------------------------
    # A price the machine cannot show
    # ------------------------------------------------------------------

    def test_a_price_the_machine_cannot_show_is_refused(self):
        self._selling()

        with self.assertRaises(ValidationError) as refused, self.env.cr.savepoint():
            self.env["product.pricelist.item"].with_user(self.keeper).create(
                self._fixed(self.coffee, 1.12, pricelist_id=self.prices.id)
            )

        self.assertIn("Machine 558801 cannot show", str(refused.exception))
        self.assertIn("Coffee", str(refused.exception))
        self.assertNotIn("Tea", str(refused.exception))
        self.assertEqual(self._shown(), [60, 40])

    def test_a_price_that_does_not_fit_stays_when_another_one_is_changed(self):
        """The coffee is 1.12 since today. Whoever changes the price of the tea,
        before the job has met it or after, does not make the coffee 1.10."""
        with freeze_time("2026-07-14 10:00:00"):
            self._selling()
            self._in_august(1.12)
            tea = self._in_august(0.50, self.tea)

        with freeze_time("2026-08-01 01:00:00"):
            tea.with_user(self.keeper).fixed_price = 0.55
            self.assertEqual(self._shown(), [60, 55])
            self._run_the_job()
            self.assertIn("1.12", self._told().error_description)

            tea.with_user(self.keeper).fixed_price = 0.65
            self.tea.with_user(self.keeper).list_price = 3

        self.assertEqual(self._shown(), [60, 65])

    def test_prices_the_machine_cannot_reach_do_not_hold_the_others(self):
        """It goes up to 12.75. Two items cost more since today, and each of
        them, like the third one, can be put right by itself."""
        water = self._a_product("Water", 1)
        with freeze_time("2026-07-14 10:00:00"):
            self.machine.pricelist_id = self.prices
            self._on_sale(self.coffee, self.tea, water)
            self._sent_before = self._commands()
            coffee = self._in_august(13)
            tea = self._in_august(14, self.tea)

        with freeze_time("2026-08-01 01:00:00"):
            self.env["product.pricelist.item"].with_user(self.keeper).create(
                self._fixed(water, 0.70, pricelist_id=self.prices.id)
            )
            self.assertEqual(self._shown(slots=3), [60, 40, 70])

            coffee.with_user(self.keeper).fixed_price = 1
            self.assertEqual(self._shown(slots=3), [100, 40, 70])

            with self.assertRaises(ValidationError) as refused, self.env.cr.savepoint():
                tea.with_user(self.keeper).fixed_price = 15
            self.assertIn("Tea", str(refused.exception))
            self.assertNotIn("Coffee", str(refused.exception))

    def test_a_slot_without_a_product_stays_when_a_price_is_changed(self):
        """What somebody set on the machine itself is not of Odoo to empty."""
        self._selling()
        table = self.machine.io_table
        self.machine.with_context(from_controller=True).io_table = (
            "00000009" + table[8:]
        )

        self.rule.with_user(self.keeper).price_discount = 25

        self.assertEqual(self._shown(), [90, 60])
        self.assertEqual(self.machine.io_table[:8], "00000009")

    # ------------------------------------------------------------------
    # A cost, a currency rate and another company
    # ------------------------------------------------------------------

    def test_another_cost_is_sent_by_the_job(self):
        """The coffee is sold at what it costs, and each company has its own
        cost of it."""
        self.coffee.company_id = False
        second = self.env["res.company"].create({"name": "Second"})
        self.coffee.with_company(second).standard_price = 3
        self.coffee.standard_price = 1
        self.env["product.pricelist.item"].create(
            self._fixed(
                self.coffee,
                0,
                pricelist_id=self.prices.id,
                compute_price="discount",
                base="standard_price",
            )
        )
        self._selling()
        self.assertEqual(self._shown(), [100, 40])

        self.coffee.with_company(second).standard_price = 4
        self._run_the_job()
        self.assertFalse(self._sent(), "the cost of the other company")

        self.coffee.with_user(self.keeper).standard_price = 1.50
        self._run_the_job()

        self.assertEqual(self._shown(), [150, 40])
        self.assertEqual(len(self._sent()), 1)

    def test_another_currency_rate_is_sent_by_the_job(self):
        """3.00 of a money that is 2 to the euro, and then 3 to the euro."""
        other = self.env["res.currency"].create({"name": "VMT", "symbol": "vmt"})
        rate, _euro = self.env["res.currency.rate"].create(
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
        self.prices.currency_id = other
        self.rule.write({"compute_price": "fixed", "fixed_price": 3})
        self._selling()
        self.assertEqual(self._shown(), [150, 150])

        rate.rate = 3
        self._run_the_job()

        self.assertEqual(self._shown(), [100, 100])
        self.assertEqual(len(self._sent()), 1)

    def test_a_shared_price_list_reaches_the_machines_of_every_company(self):
        """Another company sells at a price list of its own, based on the shared
        one. Whoever changes the shared one sees neither it nor the machine."""
        second = self.env["res.company"].create(
            {"name": "Vending Second", "currency_id": self.euro.id}
        )
        shared = self._a_price_list("Shared", price_discount=0)
        shared.company_id = False
        (self.coffee + self.tea).company_id = False
        theirs = self._a_price_list(
            "Theirs", base="pricelist", base_pricelist_id=shared.id, price_discount=50
        )
        theirs.company_id = second
        machine = self._a_machine("558803")
        machine.webstack_id.company_id = second
        machine.pricelist_id = theirs
        self._slots(self.coffee, self.tea, machine=machine)
        self._settings(machine=machine, user=self.env.user).save_settings()
        self._sent_before = self._commands()
        self.assertEqual(self._shown(machine), [60, 40])
        with self.assertRaises(AccessError):
            theirs.with_user(self.keeper).read(["name"])

        shared.item_ids.with_user(self.keeper).price_discount = 50

        self.assertEqual(self._shown(machine), [30, 20])
        self.assertEqual(len(self._sent(machine)), 1)

    # ------------------------------------------------------------------
    # A rule starts or ends by its date
    # ------------------------------------------------------------------

    def _in_august(self, price, product=None):
        """A rule of the price list for August alone."""
        return self.env["product.pricelist.item"].create(
            self._fixed(
                product or self.coffee,
                price,
                pricelist_id=self.prices.id,
                date_start="2026-08-01 00:00:00",
                date_end="2026-08-31 23:59:59",
            )
        )

    def test_a_rule_that_starts_and_ends_is_sent_each_time(self):
        with freeze_time("2026-07-14 10:00:00"):
            self._selling()
            self._in_august(1)
            self._run_the_job()
            self.assertFalse(self._sent(), "nothing has changed yet")

        with freeze_time("2026-08-01 01:00:00"):
            self._run_the_job()
            self._run_the_job()
            self.assertEqual(self._shown(), [100, 40])
            self.assertEqual(len(self._sent()), 1, "once, however often it runs")
            self._machine_answers()

        with freeze_time("2026-09-01 01:00:00"):
            self._run_the_job()
            self.assertEqual(self._shown(), [60, 40])
            self.assertEqual(len(self._sent()), 2)
        self.assertFalse(self._told(), "nothing went wrong, so nothing is said")

    def test_the_job_sends_what_changed_before_the_update(self):
        """A price list changed while nobody sent it, as left by the version
        before this one."""
        self._selling()
        self.rule.with_context(vending_prices_followed=True).price_discount = 25
        self.assertEqual(self._shown(), [60, 40], "the case is not made")

        self._run_the_job()

        self.assertEqual(self._shown(), [90, 60])

    def test_a_started_price_that_cannot_be_shown_holds_only_itself(self):
        """The coffee at 1.12 stays at the old price and the operator reads it
        on the machine, once. The tea of the same day is sent."""
        with freeze_time("2026-07-14 10:00:00"):
            self._selling()
            self._in_august(1.12)
            self._in_august(0.50, self.tea)

        for hour in (1, 2, 3):
            with freeze_time("2026-08-01 %02d:00:00" % hour):
                self._run_the_job()

        self.assertEqual(self._shown(), [60, 50])
        self.assertEqual(len(self._sent()), 1)
        told = self._told()
        self.assertEqual(len(told), 1)
        self.assertIn("Coffee", told.error_description)
        self.assertRegex(told.error_description, r"1\.12")
        self.assertNotIn("Tea", told.error_description)
        self.assertIn("no new price is sent", told.error_description)
        self.assertEqual(told.occurrences, 3)

    def test_what_is_still_not_sent_is_told_every_day(self):
        """An operator who missed the event of Monday reads one of Tuesday."""
        with freeze_time("2026-07-31 23:00:00") as clock:
            self._selling()
            self._in_august(1.12)
            for _hour in range(25):
                clock.tick(timedelta(hours=1))
                self._run_the_job()

        first, second = self._told().sorted("timestamp")
        self.assertEqual(str(first.timestamp), "2026-08-01 00:00:00")
        self.assertEqual(str(second.timestamp), "2026-08-02 00:00:00")
        self.assertEqual((first.occurrences, second.occurrences), (24, 1))

    def test_one_machine_does_not_hold_the_others(self):
        """The table of the first cannot be written at all."""
        office = self._a_machine("558802")
        with freeze_time("2026-07-14 10:00:00"):
            self._selling(machine=office)
            self._selling()
            self._in_august(1)
        self.machine.io_table_lines = 27

        with (
            freeze_time("2026-08-01 01:00:00"),
            self.assertLogs(
                "odoo.addons.hr_rfid_vending.models.hr_rfid_ctrl", "WARNING"
            ) as logged,
        ):
            self._run_the_job()

        self.assertIn("Machine 558801", logged.output[0])
        self.assertEqual(self._shown(), [60, 40])
        self.assertEqual(self._shown(office), [100, 40])
        # Nobody reads the log of the server: it is told on the machine too.
        self.assertIn(
            "could not be sent to Machine 558801", self._told().error_description
        )
        self.assertIn("press Save", self._told().error_description)
        self.assertFalse(self._told(office))
        with freeze_time("2026-08-01 02:00:00"), self.assertLogs(level="WARNING"):
            self._run_the_job()
        self.assertEqual(self._told().occurrences, 2)

    def test_the_job_leaves_what_nobody_keeps_in_odoo(self):
        """A slot with a price and no product, and a machine without prices."""
        self._selling()
        empty = self._a_machine("558802")
        empty.pricelist_id = self.prices
        empty.with_context(from_controller=True).io_table = False
        self._slots(self.coffee, machine=empty)
        table = self.machine.io_table
        self.machine.with_context(from_controller=True).io_table = (
            "00000009" + table[8:]
        )

        self._run_the_job()
        self.assertFalse(self._sent())
        self.assertFalse(self._sent(empty))

        # The machine keeps something of its own beside the seconds, in the row
        # after the prices: no price is another, so nothing is written over it.
        table = self.machine.io_table
        seconds = 18 * 16
        self.machine.with_context(from_controller=True).io_table = (
            table[:seconds] + "00000007" + table[seconds + 8 :]
        )
        self._run_the_job()
        self.assertFalse(self._sent())

        self.rule.with_context(vending_prices_followed=True).price_discount = 25
        self._run_the_job()

        self.assertEqual(self._shown(), [90, 60])
        self.assertEqual(self.machine.io_table[:8], "00000009")
