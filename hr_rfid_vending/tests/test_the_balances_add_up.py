# Copyright 2026 Polimex Holding Ltd.
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
"""Every cent of a top-up, a purchase and a reversal is in one of the two balances.

A person has company money and money of their own. What is added or spent moves
one or both, the history says how much of it was their own, and a reversed
purchase puts each part back where it came from.
"""

from freezegun import freeze_time
from psycopg2.errors import SerializationFailure

from odoo import fields
from odoo.exceptions import UserError
from odoo.tests.common import TransactionCase, tagged
from odoo.tools import mute_logger

from .vending_common import (
    IO_TABLE_SCALE_FACTOR_5,
    TwoTransactions,
    VendingFlowMixin,
    VendingMoneyCase,
    a_report,
)


@tagged("post_install", "-at_install", "rfid_vending", "rfid_vending_money")
class TestTheBalancesAddUp(VendingMoneyCase):
    # ------------------------------------------------------------------
    # A top-up under a negative personal balance
    # ------------------------------------------------------------------

    def test_a_top_up_smaller_than_the_debt_makes_the_debt_smaller(self):
        """Owes 10.00, gets 4.00: owes 6.00. The 4.00 used to disappear."""
        self._balances(0, -10)

        self.buyer.hr_rfid_vending_add_to_balance(4)

        self._assert_balances(0, -6)
        self._assert_line(self._lines(), change=4, personal=4, result=0)

    def test_a_top_up_equal_to_the_debt_clears_it(self):
        self._balances(0, -4)

        self.buyer.hr_rfid_vending_add_to_balance(4)

        self._assert_balances(0, 0)
        self._assert_line(self._lines(), change=4, personal=4, result=0)

    def test_a_top_up_larger_than_the_debt_leaves_the_rest_to_the_company_balance(self):
        self._balances(0, -4)

        self.buyer.hr_rfid_vending_add_to_balance(10)

        self._assert_balances(6, 0)
        self._assert_line(self._lines(), change=10, personal=4, result=6)

    def test_a_top_up_without_a_debt_leaves_the_personal_money_alone(self):
        self._balances(1, 2)

        self.buyer.hr_rfid_vending_add_to_balance(4)

        self._assert_balances(5, 2)
        self._assert_line(self._lines(), change=4, personal=0, result=5)

    def test_several_people_topped_up_together_each_keep_their_own_sum(self):
        other = self._a_buyer("Money Second", "5588000002")
        self._balances(0, -10)
        self._balances(3, 1, buyer=other)

        (self.buyer + other).hr_rfid_vending_add_to_balance(4)

        self._assert_balances(0, -6)
        self._assert_balances(7, 1, buyer=other)

    # ------------------------------------------------------------------
    # The credit limit
    # ------------------------------------------------------------------

    def test_a_credit_limit_left_filled_in_gives_no_credit(self):
        """Allow Negative Balance is off, 20.00 is still written under Credit
        Limit: a purchase of 3.00 comes out of the person's own 5.00."""
        self._balances(
            0,
            5,
            hr_rfid_vending_negative_balance=False,
            hr_rfid_vending_limit=20,
        )

        self.buyer.hr_rfid_vending_purchase(3)

        self._assert_balances(0, 2)
        self._assert_line(self._lines(), change=-3, personal=-3, result=0)

    def test_with_negative_balance_allowed_the_limit_is_used_first(self):
        """Up to 2.00 on credit, the rest of the 3.00 from the person's own."""
        self._balances(
            0,
            5,
            hr_rfid_vending_negative_balance=True,
            hr_rfid_vending_limit=2,
        )

        self.buyer.hr_rfid_vending_purchase(3)

        self._assert_balances(-2, 4)
        self._assert_line(self._lines(), change=-3, personal=-1, result=-2)

    def test_the_machine_is_offered_the_same_credit_the_purchase_may_use(self):
        """What is offered and what is then charged read one and the same limit."""
        self._balances(1, 0, hr_rfid_vending_limit=2)

        self.buyer.hr_rfid_vending_negative_balance = False
        self.assertAlmostEqual(self.buyer.hr_rfid_vending_current_balance, 1, 2)

        self.buyer.hr_rfid_vending_negative_balance = True
        self.assertAlmostEqual(self.buyer.hr_rfid_vending_current_balance, 3, 2)

    def test_credit_used_before_it_was_switched_off_is_still_owed(self):
        """5.00 owed to the company from when credit was allowed. The next
        purchase of 1.00 moves the debt to the personal balance: 6.00 owed, and
        a reversal leaves the 5.00."""
        self._on_sale(self._a_product("Coffee", 1))
        self._balances(-5, 0, hr_rfid_vending_limit=20)

        sale = self._buy(slot=1, units=20)
        self._assert_balances(0, -6)
        self._assert_line(self._lines(), change=-1, personal=-6, result=0)
        self._give_back(sale)

        self._assert_balances(0, -5)

    def test_a_limit_typed_with_a_minus_is_the_same_limit(self):
        """-2.00 under Credit Limit was read as 2.00 by the purchase and as less
        money by the machine."""
        self._balances(
            1, 0, hr_rfid_vending_negative_balance=True, hr_rfid_vending_limit=-2
        )
        self.assertAlmostEqual(self.buyer.hr_rfid_vending_current_balance, 3, 2)

        self.buyer.hr_rfid_vending_purchase(3)

        self._assert_balances(-2, 0)

    # ------------------------------------------------------------------
    # A reversed purchase
    # ------------------------------------------------------------------

    def _lunch(self):
        """A purchase of 3.00 paid with 1.00 of the company and 2.00 of one's own."""
        self._on_sale(self._a_product("Lunch", 3))
        self._balances(1, 5)
        sale = self._buy(slot=1, units=60)
        self._assert_balances(0, 3)
        self._assert_line(self._lines(), change=-3, personal=-2, result=0)
        return sale

    def test_a_reversal_returns_each_part_where_it_came_from(self):
        sale = self._lunch()

        self._give_back(sale)

        self._assert_balances(1, 5)
        bought, returned = self._lines()
        self._assert_line(returned, change=3, personal=2, result=1)
        self.assertEqual(returned.vending_event_id, sale)
        self._assert_line(bought, change=-3, personal=-2, result=0)

    def test_the_purchase_line_keeps_its_amount_when_there_is_a_daily_limit(self):
        """The history used to say the reversed purchase had cost nothing."""
        self.buyer.hr_rfid_vending_daily_limit = 10
        sale = self._lunch()

        self._give_back(sale)

        self._assert_line(self._lines()[0], change=-3, personal=-2, result=0)
        self.assertAlmostEqual(self.buyer.hr_rfid_vending_spent_today, 0, 2)

    def test_a_purchase_from_before_the_parts_were_kept_returns_to_the_company(self):
        """How much of it was the person's own is not known, so nothing is
        guessed: all of it goes to the company balance, as it always has."""
        sale = self._lunch()
        # A line written by the version before, or brought by an import.
        self._lines().write(
            {"recharge_balance_change": 0, "balance_parts_known": False}
        )

        self._give_back(sale)

        self._assert_balances(3, 3)
        self._assert_line(self._lines()[1], change=3, personal=0, result=3)
        self.assertFalse(self._lines()[0].balance_parts_known)

    def test_a_reversal_after_the_person_fell_in_debt_pays_the_debt_first(self):
        """The same rule as a top-up: company money covers what is owed."""
        sale = self._lunch()
        self._balances(0, -4)

        self._give_back(sale)

        self._assert_balances(0, -1)
        self._assert_line(self._lines()[1], change=3, personal=3, result=0)

    def test_a_reversal_never_makes_company_money_the_persons_own(self):
        """What the person had (company, personal), a purchase, a top-up and the
        reversal. After it everybody has what they would have had without the
        purchase, and no more money of their own than they put in."""
        self._on_sale(self._a_product("Coffee", 1), self._a_product("Lunch", 3))
        cases = (
            # Owes 5.00 to the company, has nothing of their own.
            ((-5, 0), 1, 20, (14, 0), (15, 0)),
            # The same with 10.00 of their own: the purchase took 1.00 of them,
            # the 5.00 owed were not its price.
            ((-5, 10), 1, 0, (0, 4), (0, 5)),
            # Paid 1.00 of the company, 1.00 of their own, and 1.00 is owed.
            ((1, 1), 3, 0, (0, -1), (1, 1)),
            ((1, 1), 3, 20, (19, 0), (21, 1)),
            ((0, 1), 1, 0, (0, 0), (0, 1)),
            ((0, 0), 1, 0, (0, -1), (0, 0)),
            ((0, -2), 1, 0, (0, -3), (0, -2)),
            # The company money had not covered the debt yet; now it has.
            ((5, -2), 1, 0, (2, 0), (3, 0)),
        )
        for before, price, top_up, bought, returned in cases:
            with self.subTest(before=before, price=price, top_up=top_up):
                self._balances(*before)
                sale = self._buy(slot=1 if price == 1 else 2, units=price * 20)
                if top_up:
                    self.buyer.hr_rfid_vending_add_to_balance(top_up)
                self._assert_balances(*bought)

                self._give_back(sale)

                self._assert_balances(*returned)

    def test_a_second_reversal_is_refused_and_gives_nothing(self):
        sale = self._lunch()
        self._give_back(sale)

        with self.assertRaises(UserError) as refused:
            self._give_back(sale)

        self.assertIn("already been reversed", str(refused.exception))
        self._assert_balances(1, 5)

    def test_a_reversal_the_operator_may_not_see_still_counts(self):
        """The operator who sees only their own department's history must not
        give the money back a second time."""
        sale = self._lunch()
        self._give_back(sale)
        self.operator.group_ids += self.env.ref("hr_rfid.hr_rfid_view_own_department")
        self.operator.group_ids -= self.env.ref("hr_rfid.hr_rfid_group_officer")
        self.assertFalse(
            self.env["hr.rfid.vending.balance.history"]
            .with_user(self.operator)
            .search_count([("employee_id", "=", self.buyer.id)])
        )
        wizard = self.env["hr.rfid.vending.event.reverse"].with_user(self.operator)

        self.assertTrue(wizard._is_already_reversed(sale))

    # ------------------------------------------------------------------
    # Spent Today
    # ------------------------------------------------------------------

    def _spent(self, amount, **when):
        """A purchase of this amount, and the moment it was booked."""
        sale = self.env["hr.rfid.vending.event"].create(
            {
                "event_action": "47",
                "event_time": fields.Datetime.now(),
                "controller_id": self.machine.id,
                "ctrl_addr": 1,
                "reader_id": self.machine.reader_ids.id,
                "employee_id": self.buyer.id,
                "transaction_price": amount,
            }
        )
        self._booked_at(self.buyer.hr_rfid_vending_purchase(amount, sale.id), **when)
        return sale

    def _booked_at(self, lines, at=None):
        if at:
            self.env.flush_all()
            self.env.cr.execute(
                "UPDATE hr_rfid_vending_balance_history SET create_date = %s WHERE id = ANY(%s)",
                [at, lines.ids],
            )
        self.env.invalidate_all()

    def _assert_spent(self, amount, left):
        """The number on the person's page and the credit the machine is given."""
        self.assertAlmostEqual(self.buyer.hr_rfid_vending_spent_today, amount, 2)
        self.assertAlmostEqual(self.buyer.hr_rfid_vending_current_balance, left, 2)
        _sent, units = self.buyer.get_employee_balance(self.machine)
        self.assertEqual(units, round(left * 100 / 5), "the answer to the machine")

    def test_a_correction_by_hand_is_not_a_purchase(self):
        """2.00 bought and 5.00 taken off by the operator: 2.00 of the 4.00 a
        day are spent, 2.00 are left."""
        self._balances(20, 0, hr_rfid_vending_daily_limit=4)
        self._spent(2)

        self.buyer.with_user(self.operator).hr_rfid_vending_add_to_balance(-5)

        self._assert_spent(2, left=2)
        self._assert_balances(13, 0)

    def test_the_day_is_the_persons_own(self):
        """01:00 in Sofia is still yesterday in UTC. What was bought at 23:30
        is yesterday's; what was bought at 00:30 is today's."""
        self._balances(20, 0, hr_rfid_vending_daily_limit=4, daily_limit_type="day")
        self._spent(1, at="2026-07-14 20:30:00")
        self._spent(3, at="2026-07-14 21:30:00")

        with freeze_time("2026-07-14 22:00:00"):
            self._assert_spent(3, left=1)

        self.buyer.tz = "UTC"
        with freeze_time("2026-07-14 22:00:00"):
            self._assert_spent(4, left=0)

    def test_the_day_begins_at_midnight_exactly(self):
        self._balances(20, 0, hr_rfid_vending_daily_limit=4, daily_limit_type="day")
        self._spent(1, at="2026-07-14 20:59:59")
        self._spent(2, at="2026-07-14 21:00:00")

        with freeze_time("2026-07-15 09:00:00"):
            self._assert_spent(2, left=2)

    def test_the_last_24_hours_do_not_ask_about_midnight(self):
        self._balances(20, 0, hr_rfid_vending_daily_limit=4, daily_limit_type="last_24")
        self._spent(1, at="2026-07-14 08:59:59")
        self._spent(2, at="2026-07-14 09:00:00")

        with freeze_time("2026-07-15 09:00:00"):
            self._assert_spent(2, left=2)

    def test_a_reversed_purchase_is_not_spent_and_the_others_are(self):
        self._balances(20, 0, hr_rfid_vending_daily_limit=4)
        wrong = self._spent(3)
        self._spent(1)
        self._assert_spent(4, left=0)

        self._give_back(wrong)

        self._assert_spent(1, left=3)

    def test_what_another_person_spends_is_not_mine(self):
        other = self._a_buyer("Money Second", "5588000002")
        self._balances(20, 0, buyer=other, hr_rfid_vending_daily_limit=4)
        self._balances(20, 0)
        self._spent(3)

        self.assertAlmostEqual(other.hr_rfid_vending_spent_today, 0, 2)
        self.assertAlmostEqual(
            (self.buyer + other).mapped("hr_rfid_vending_spent_today")[0], 3, 2
        )


@tagged("post_install", "-at_install", "rfid_vending", "rfid_vending_money")
class TestTwoAtTheSameMoment(TwoTransactions, TransactionCase):
    def _a_machine_with_coffee(self, env, serial):
        """A machine that sells coffee at 1.00, twenty steps of 0.05."""
        module = env["hr.rfid.webstack"].create(
            {"name": "At once", "serial": serial, "key": "7E7E", "tz": "Europe/Sofia"}
        )
        machine = env["hr.rfid.ctrl"].create(
            {
                "name": "At once",
                "ctrl_id": 1,
                "webstack_id": module.id,
                "hw_version": "16",
                "io_table": "0F0F0F0F0F0F0104" + IO_TABLE_SCALE_FACTOR_5[16:],
            }
        )
        env["hr.rfid.reader"].create(
            {
                "name": "At once",
                "number": 1,
                "reader_type": "0",
                "controller_id": machine.id,
            }
        )
        return machine

    def test_two_purchases_of_one_person_are_both_paid(self):
        """One card at two machines at the same moment, 5.00 on it: the second
        purchase is not written over the first, and 3.00 are left."""
        first, second = self._a_transaction(), self._a_transaction()
        buyer = first["hr.employee"].create(
            {"name": "Bought At Once", "hr_rfid_vending_balance": 5}
        )
        card = first["hr.rfid.card"].create(
            {
                "number": "5588000008",
                "card_input_type": "w34",
                "employee_id": buyer.id,
                "company_id": buyer.company_id.id,
            }
        )
        machines = self._a_machine_with_coffee(
            first, "558807"
        ) + self._a_machine_with_coffee(first, "558808")
        number = card.number
        first.cr.commit()
        self.addCleanup(self._forget_the_purchases, buyer.id, machines.ids)
        self.addCleanup(second.cr.rollback)

        def buy(env, machine_id):
            machine = env["hr.rfid.ctrl"].browse(machine_id)
            sale = VendingFlowMixin._sale_dt(1, 20)
            machine.webstack_id._hw_parse_event(a_report(machine, 47, sale, number, 1))
            env.flush_all()

        # From here on the second one sees the database as it is now.
        seen = second["hr.employee"].browse(buyer.id).hr_rfid_vending_balance
        self.assertAlmostEqual(seen, 5, 2)
        buy(first, machines[0].id)
        first.cr.commit()
        with self.assertRaises(SerializationFailure), mute_logger("odoo.sql_db"):
            buy(second, machines[1].id)
        # As Odoo does with a request that lost: again, from the start.
        second.cr.rollback()
        second.invalidate_all()
        buy(second, machines[1].id)

        self.assertAlmostEqual(
            second["hr.employee"].browse(buyer.id).hr_rfid_vending_balance, 3, 2
        )
        lines = second["hr.rfid.vending.balance.history"].search(
            [("employee_id", "=", buyer.id)], order="id"
        )
        self.assertEqual(
            [(line.balance_change, line.balance_result) for line in lines],
            [(-1, 4), (-1, 3)],
        )

    def _forget_the_purchases(self, buyer_id, machine_ids):
        env = self._a_transaction()
        machines = env["hr.rfid.ctrl"].browse(machine_ids)
        of_the_machines = [("controller_id", "in", machine_ids)]
        env["hr.rfid.vending.event"].search(of_the_machines).unlink()
        env["hr.rfid.event.system"].search(of_the_machines).unlink()
        buyer = env["hr.employee"].browse(buyer_id)
        buyer.hr_rfid_card_ids.unlink()
        self._forget_the_person(buyer)
        modules = machines.webstack_id
        machines.unlink()
        modules.unlink()
        env.cr.commit()

    def test_two_who_add_the_missing_rows_add_them_once(self):
        """Prices opened while the hourly job runs: each row is there once."""
        first, second = self._a_transaction(), self._a_transaction()
        machine = self._a_machine_with_coffee(first, "558806")
        machine_id = machine.id
        Row = "hr.rfid.ctrl.vending.row"
        of_the_machine = [("controller_id", "=", machine_id)]
        machine.create_vending_rows()[2:].unlink()
        first.cr.commit()
        self.addCleanup(self._forget_the_machine, machine_id)
        self.addCleanup(second.cr.rollback)

        # From here on the second one sees the database as it is now.
        self.assertEqual(second[Row].search_count(of_the_machine), 2)
        first["hr.rfid.ctrl"].browse(machine_id).create_vending_rows()
        first.cr.commit()
        with self.assertRaises(SerializationFailure), mute_logger("odoo.sql_db"):
            second["hr.rfid.ctrl"].browse(machine_id).create_vending_rows()
        # As Odoo does with a request that lost: again, from the start.
        second.cr.rollback()
        second.invalidate_all()
        rows = second["hr.rfid.ctrl"].browse(machine_id).create_vending_rows()

        self.assertEqual(rows.mapped("row_num"), list(range(1, 19)))

    def _forget_the_machine(self, machine_id):
        env = self._a_transaction()
        machine = env["hr.rfid.ctrl"].browse(machine_id)
        module = machine.webstack_id
        machine.unlink()
        module.unlink()
        env.cr.commit()

    def _reversal(self, env, sale_id):
        return (
            env["hr.rfid.vending.event.reverse"]
            .with_context(active_id=sale_id)
            .create({"reason": "Pressed twice"})
        )

    def test_two_operators_give_the_money_back_once(self):
        first, second = self._a_transaction(), self._a_transaction()
        buyer = first["hr.employee"].create(
            {
                "name": "Reversed At Once",
                "hr_rfid_vending_balance": 1,
                "hr_rfid_vending_recharge_balance": 5,
            }
        )
        module = first["hr.rfid.webstack"].create(
            {"name": "At once", "serial": "558809", "key": "7E7E"}
        )
        machine = first["hr.rfid.ctrl"].create(
            {"name": "At once", "ctrl_id": 1, "webstack_id": module.id}
        )
        reader = first["hr.rfid.reader"].create(
            {
                "name": "At once",
                "number": 1,
                "reader_type": "0",
                "controller_id": machine.id,
            }
        )
        sale = first["hr.rfid.vending.event"].create(
            {
                "event_action": "47",
                "event_time": fields.Datetime.now(),
                "controller_id": machine.id,
                "ctrl_addr": 1,
                "reader_id": reader.id,
                "employee_id": buyer.id,
                "transaction_price": 3,
            }
        )
        buyer.hr_rfid_vending_purchase(3, sale.id)
        first.cr.commit()
        self.addCleanup(self._forget, sale.id, buyer.id, module.id)
        # First of all, or the deletion would wait for what it holds.
        self.addCleanup(second.cr.rollback)
        # From here on the second one sees the database as it is now.
        late = self._reversal(second, sale.id)

        self._reversal(first, sale.id).action_reverse()
        first.cr.commit()
        with self.assertRaises(SerializationFailure), mute_logger("odoo.sql_db"):
            late.action_reverse()
            second.flush_all()
        # As Odoo does with a request that lost: again, from the start.
        second.cr.rollback()
        second.invalidate_all()
        with self.assertRaises(UserError) as refused:
            self._reversal(second, sale.id).action_reverse()

        self.assertIn("already been reversed", str(refused.exception))
        second.cr.rollback()
        second.invalidate_all()
        of_second = second["hr.employee"].browse(buyer.id)
        self.assertAlmostEqual(of_second.hr_rfid_vending_balance, 1, 2)
        self.assertAlmostEqual(of_second.hr_rfid_vending_recharge_balance, 5, 2)

    def _forget(self, sale_id, buyer_id, module_id):
        env = self._a_transaction()
        env["hr.rfid.vending.event"].browse(sale_id).unlink()
        self._forget_the_person(env["hr.employee"].browse(buyer_id))
        env["hr.rfid.webstack"].browse(module_id).controllers.unlink()
        env["hr.rfid.webstack"].browse(module_id).unlink()
        env.cr.commit()
