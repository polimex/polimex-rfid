# Copyright 2026 Polimex Holding Ltd.
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
"""A line of the balance history says itself what it was.

The events of the machines are cleaned after a time. A purchase whose event is
gone is still a purchase, and one that was given back is still not spent.
"""

from datetime import datetime
from importlib.util import module_from_spec, spec_from_file_location

from odoo.exceptions import UserError
from odoo.tests.common import tagged
from odoo.tools.misc import file_path

from .vending_common import VendingMoneyCase, units_hex


@tagged("post_install", "-at_install", "rfid_vending", "rfid_vending_money")
class TestABalanceChangeKeepsItsKind(VendingMoneyCase):
    def _bought(self, limit=0):
        """Coffee at 1.00 and lunch at 3.00, and 20.00 to spend."""
        self._on_sale(self._a_product("Coffee", 1), self._a_product("Lunch", 3))
        self._balances(20, 0, hr_rfid_vending_daily_limit=limit)
        return self._buy(slot=1, units=20), self._buy(slot=2, units=60)

    def _digest(self):
        """What the digest of today says: refilled, sold, how many."""
        self.env.flush_all()
        digest = (
            self.env["digest.digest"]
            .create({"name": "Vending digest", "company_id": self.company.id})
            .with_user(self.operator)
            .with_context(
                start_datetime=datetime(2000, 1, 1), end_datetime=datetime(2100, 1, 1)
            )
        )
        return (
            digest.kpi_hr_rfid_vending_refill_value,
            digest.kpi_hr_rfid_vending_sale_value,
            digest.kpi_hr_rfid_vending_sale_count_value,
        )

    def _forget(self, sales):
        """The old events are cleaned."""
        sales.sudo().unlink()
        self.env.flush_all()
        self.env.invalidate_all()

    def test_every_way_to_change_a_balance_says_its_kind(self):
        _coffee, lunch = self._bought()
        self._give_back(lunch)
        self.buyer.hr_rfid_vending_add_to_balance(5)
        self.buyer.hr_rfid_vending_add_to_balance(-2)
        self.buyer.hr_rfid_vending_set_balance(8)
        self.buyer.write(
            {"hr_rfid_vending_auto_refill": True, "hr_rfid_vending_refill_amount": 10}
        )
        self.env["hr.rfid.vending.auto.refill"]._auto_refill()

        lines = self._lines()

        self.assertEqual(
            lines.mapped("kind"),
            ["purchase", "purchase", "reversal"] + ["manual"] * 3 + ["refill"],
        )
        self.assertEqual(lines[2].reversed_line_id, lines[1])

    def test_a_caller_that_names_only_the_sale_gets_the_right_kind(self):
        """Another module may still call it the old way."""
        coffee, _lunch = self._bought()

        self.assertEqual(
            self.buyer.hr_rfid_vending_add_to_balance(1, coffee.id).kind, "reversal"
        )
        self.assertEqual(
            self.buyer.hr_rfid_vending_add_to_balance(-1, coffee.id).kind, "purchase"
        )

    def test_a_purchase_is_spent_after_its_event_is_cleaned(self):
        """4.00 a day, 1.00 bought and 3.00 given back: 1.00 is spent, before
        the cleaning and after it, on the screen, in the digest and in the credit
        the machine is given."""
        coffee, lunch = self._bought(limit=4)
        self._give_back(lunch)
        self.assertAlmostEqual(self.buyer.hr_rfid_vending_spent_today, 1, 2)
        self.assertEqual(self._digest(), (0, 1, 1))

        self._forget(coffee + lunch)

        self.assertAlmostEqual(self.buyer.hr_rfid_vending_spent_today, 1, 2)
        self.assertAlmostEqual(self.buyer.hr_rfid_vending_current_balance, 3, 2)
        self.assertEqual(self._digest(), (0, 1, 1), "no refill of 3.00 either")
        self.assertEqual(
            self._lines().mapped("name"), ["Coffee", "Lunch", "Reversal: Lunch"]
        )

    def test_the_digest_counts_only_what_was_sold(self):
        """Of 1.00 and 3.00 sold the second was given back, and 2.00 were taken
        by hand: 1.00 is sold, in one sale."""
        _coffee, lunch = self._bought()
        self._give_back(lunch)
        self.buyer.hr_rfid_vending_add_to_balance(-2)

        _refilled, sold, count = self._digest()

        self.assertEqual((sold, count), (1, 1))

    def test_the_operator_finds_the_lines_of_a_kind(self):
        """Under Vending Balance History, after the cleaning too."""
        coffee, lunch = self._bought()
        self._give_back(lunch)
        self._forget(coffee + lunch)
        view = self.env.ref("hr_rfid_vending.hr_rfid_vending_balance_history_search")

        for name, kind, count in (
            ("purchases", "purchase", 2),
            ("reversals", "reversal", 1),
        ):
            with self.subTest(name):
                self.assertIn('name="%s"' % name, view.arch)
                self.assertIn("[('kind','=','%s')]" % kind, view.arch)
                self.assertEqual(
                    self.env["hr.rfid.vending.balance.history"]
                    .with_user(self.operator)
                    .search_count(
                        [("kind", "=", kind), ("employee_id", "=", self.buyer.id)]
                    ),
                    count,
                )

    # ------------------------------------------------------------------
    # Lines from before the kind was kept
    # ------------------------------------------------------------------

    def _from_before(self, lines):
        self.env.flush_all()
        self.env.cr.execute(
            "UPDATE hr_rfid_vending_balance_history "
            "SET kind = NULL, reversed_line_id = NULL WHERE id = ANY(%s)",
            [lines.ids],
        )
        self.env.invalidate_all()

    def _the_update(self):
        self.env.flush_all()
        spec = spec_from_file_location(
            "kinds_migration",
            file_path("hr_rfid_vending/migrations/19.0.1.8.6/post-migrate.py"),
        )
        migration = module_from_spec(spec)
        spec.loader.exec_module(migration)
        migration.migrate(self.env.cr, "19.0.1.8.5")
        self.env.invalidate_all()

    def test_lines_without_a_kind_count_as_before(self):
        """An import writes them: the event says what they were."""
        _coffee, lunch = self._bought()
        self._give_back(lunch)
        self.buyer.hr_rfid_vending_add_to_balance(7)
        self._from_before(self._lines())

        self.assertAlmostEqual(self.buyer.hr_rfid_vending_spent_today, 1, 2)
        self.assertEqual(self._digest(), (7, 1, 1))
        self.assertIn("Reversal: Lunch", self._lines().mapped("name"))

    def test_the_update_names_what_can_still_be_known(self):
        coffee, lunch = self._bought()
        self._give_back(lunch)
        self.buyer.hr_rfid_vending_add_to_balance(5)
        self.buyer.write(
            {"hr_rfid_vending_auto_refill": True, "hr_rfid_vending_refill_amount": 10}
        )
        self.env["hr.rfid.vending.auto.refill"]._auto_refill()
        lines = self._lines()
        self._from_before(lines)
        self._forget(coffee)

        self._the_update()

        # The coffee has no event any more, only its product. Nothing is left
        # to say that the 5.00 were added by hand, so nothing is said.
        self.assertEqual(
            lines.mapped("kind"),
            ["purchase", "purchase", "reversal", False, "refill"],
        )
        self.assertEqual(lines[2].reversed_line_id, lines[1])
        self.assertFalse((lines - lines[2]).reversed_line_id)

    def test_the_update_leaves_a_kind_that_is_known(self):
        self._bought()
        self.buyer.hr_rfid_vending_add_to_balance(5)
        lines = self._lines()

        self._the_update()

        self.assertEqual(lines.mapped("kind"), ["purchase", "purchase", "manual"])

    def test_the_update_learns_which_prices_the_machine_took(self):
        """0.80 taken, 1.00 not answered yet when the module is updated: the
        machine sells at 0.80, and 0.80 is paid."""
        coffee = self._a_product("Coffee", 0.80)
        self._on_sale(coffee)
        self._balances(5, 0)
        held = self.machine.vending_rows_held
        coffee.list_price = 1
        self.machine.vending_rows_held = False

        self._the_update()

        self.assertEqual(
            {row: versions[-1][1:] for row, versions in held.items()},
            {
                row: versions[-1][1:]
                for row, versions in self.machine.vending_rows_held.items()
            },
        )
        self._buy(slot=1, units=0)
        self._assert_balances(4.20, 0)

    def test_the_update_does_not_guess_the_prices_of_a_machine(self):
        """No command about its prices is left, so what it reports is paid."""
        self._on_sale(self._a_product("Coffee", 0.80))
        self._balances(5, 0)
        self.env["hr.rfid.command"].sudo().search(
            [("controller_id", "=", self.machine.id)]
        ).unlink()
        self.machine.vending_rows_held = False

        self._the_update()

        self.assertFalse(self.machine.vending_rows_held)
        self._buy(slot=1, units=20)
        self._assert_balances(4, 0)

    # ------------------------------------------------------------------
    # A sale on a card of nobody
    # ------------------------------------------------------------------

    def _a_visitors_card(self):
        visitor = self.env["res.partner"].create({"name": "Money Visitor"})
        return self.env["hr.rfid.card"].create(
            {
                "number": "5588000009",
                "card_input_type": "w34",
                "contact_id": visitor.id,
                "company_id": self.company.id,
            }
        )

    def _told(self):
        return self.env["hr.rfid.event.system"].search(
            [("controller_id", "=", self.machine.id), ("event_action", "=", "47")]
        )

    def test_a_sale_on_a_card_of_nobody_is_told_to_the_operator(self):
        """The item is gone and no balance has paid it: the operator reads the
        item, the amount and the card. A sale to an employee says nothing."""
        self._bought()
        self.assertFalse(self._told())
        card = self._a_visitors_card()

        self._buy(slot=2, units=60, card=card.number)

        told = self._told()
        self.assertEqual(len(told), 1)
        for word in ("Lunch", "3.00", card.number, "no employee"):
            self.assertIn(word, told.error_description)

    def test_a_sale_on_a_card_that_is_not_in_odoo_is_told(self):
        """Nobody pays it, and it is not cash either."""
        self._bought()
        self.machine.cash_contained = 0

        self._buy(slot=2, units=60, card="0099900099")

        told = self._told()
        self.assertEqual(len(told), 1)
        for word in ("Lunch", "3.00", "0099900099", "not among the cards"):
            self.assertIn(word, told.error_description)
        self.assertEqual(self.machine.cash_contained, 0)

    def test_an_item_the_machine_cannot_have_is_told_on_such_a_card(self):
        self._buy(slot=73, units=60, card="0099900099")

        text = " ".join(self._told().mapped("error_description"))
        for word in ("Item 73", "3.00", "0099900099"):
            self.assertIn(word, text)

    def test_a_sale_nobody_paid_is_not_said_to_be_charged(self):
        """The machine reports another price than Odoo sent, and the card is
        nobody's: one message, and it says that nothing was charged."""
        self._bought()
        self.machine.sudo().vending_rows_held = False

        self._buy(slot=2, units=40, card="0099900099")
        self._buy(slot=2, units=40, card=self._a_visitors_card().number)

        told = self._told()
        self.assertEqual(len(told), 2)
        for text in told.mapped("error_description"):
            self.assertIn("No balance was charged", text)

    def test_such_a_sale_without_a_product_is_told_too(self):
        self._buy(slot=5, units=60, card=self._a_visitors_card().number)

        self.assertIn("no employee", " ".join(self._told().mapped("error_description")))

    def test_the_reversal_of_such_a_sale_says_what_is_true(self):
        """It was no cash purchase: nobody's balance was touched."""
        self._bought()
        by_card = self._buy(slot=1, units=20, card=self._a_visitors_card().number)
        in_cash = self._buy(slot=1, units=20, card="0000000000")

        with self.assertRaises(UserError) as refused:
            self._give_back(by_card)
        self.assertIn("5588000009", str(refused.exception))
        self.assertIn("no employee", str(refused.exception))
        self.assertNotIn("cash", str(refused.exception))
        with self.assertRaises(UserError) as refused:
            self._give_back(in_cash)
        self.assertIn("cash purchase", str(refused.exception))

    # ------------------------------------------------------------------
    # One way to read and write a number of the machine
    # ------------------------------------------------------------------

    def test_a_number_is_written_and_read_the_way_the_machine_does(self):
        for number, symbols in (
            (0, "0000"),
            (10, "000A"),
            (127, "070F"),
            (255, "0F0F"),
        ):
            with self.subTest(number):
                self.assertEqual(self.machine._vending_symbols(number), symbols)
                self.assertEqual(self.machine._vending_number(symbols), number)
                self.assertEqual(units_hex(number).upper(), symbols)
        self.assertIsNone(self.machine._vending_number("0F0"))
        self.assertIsNone(self.machine._vending_number(""))
