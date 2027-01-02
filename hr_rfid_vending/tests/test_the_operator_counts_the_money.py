# Copyright 2026 Polimex Holding Ltd.
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
"""The cash in the machine, the balance set by hand and the refill of the month."""

from datetime import datetime
from unittest.mock import patch

from dateutil.relativedelta import relativedelta
from freezegun import freeze_time

from odoo.exceptions import ValidationError
from odoo.tests.common import TransactionCase, tagged
from odoo.tools import mute_logger

from .vending_common import TwoTransactions, VendingMoneyCase, units_hex

REFILL_LOG = "odoo.addons.hr_rfid_vending.models.auto_refill"
REFILL_SCHEDULE = (
    "refill_interval_number",
    "refill_interval_type",
    "refill_nextcall",
    "refill_failure_told",
)


@tagged("post_install", "-at_install", "rfid_vending", "rfid_vending_money")
class TestTheOperatorCountsTheMoney(VendingMoneyCase):
    # ------------------------------------------------------------------
    # The cash in the machine
    # ------------------------------------------------------------------

    def _put_on_the_card(self, units, **report):
        """Event 50: coins the machine keeps, loaded on a card (item 99)."""
        self._report(50, "000063%s%s" % (units_hex(0), units_hex(units)), **report)

    def _told_about_cash(self):
        return self.env["hr.rfid.event.system"].search(
            [("controller_id", "=", self.machine.id), ("event_action", "=", "50")]
        )

    def _collect(self, **values):
        return (
            self.env["hr.rfid.ctrl.cash.wiz"]
            .with_user(self.operator)
            .with_context(
                active_ids=self.machine.ids,
                allowed_company_ids=self.operator.company_ids.ids,
            )
            .create(values)
        )

    def test_cash_put_on_a_card_is_in_the_machine(self):
        """2.00 in coins on the card: the person has 2.00 more of their own,
        and the machine holds 2.00 more to be collected. Nothing is to be given
        back, so the operator is told nothing."""
        self.machine.cash_contained = 1
        self._balances(3, 0.50)

        self._put_on_the_card(units=40)

        self._assert_balances(3, 2.50)
        self.assertAlmostEqual(self.machine.cash_contained, 3, 2)
        self.assertFalse(self._lines(), "the event itself is the record of it")
        self.assertFalse(self._told_about_cash())

        self._collect(value=3).collect()
        self.assertAlmostEqual(self.machine.cash_contained, 0, 2)

    def test_the_amount_offered_for_collecting_is_accepted(self):
        """0.10 and 0.70 are 0.7999... in the computer; 0.80 are in the machine."""
        water, coffee = self._a_product("Water", 0.10), self._a_product("Coffee", 0.70)
        self._on_sale(water, coffee)
        self.machine.cash_contained = 0
        self._buy(slot=1, units=2, card="0000000000")
        self._buy(slot=2, units=14, card="0000000000")
        self.assertLess(self.machine.cash_contained, 0.8, "the case is not made")

        self._collect().collect()

        self.assertEqual(self.machine.cash_contained, 0)

    def test_more_than_there_is_cannot_be_collected(self):
        self.machine.cash_contained = 0.80

        with self.assertRaises(ValidationError) as refused:
            self._collect(value=0.81).collect()

        self.assertIn("more than the amount in the machine", str(refused.exception))
        self.assertAlmostEqual(self.machine.cash_contained, 0.80, 2)

    def test_the_cash_is_in_the_money_of_the_machines_company(self):
        """The operator's own company keeps another money than the machine's."""
        theirs = self.env["res.currency"].create({"name": "VMT", "symbol": "vmt"})
        self.operator.company_id.currency_id = theirs
        second = self.env["res.company"].create(
            {"name": "Vending Money Second", "currency_id": self.euro.id}
        )
        self.operator.company_ids += second
        self.machine.webstack_id.company_id = second
        self.machine.cash_contained = 2
        window = self._collect(value=2.50)
        self.assertEqual(window.currency_id, self.euro)

        with self.assertRaises(ValidationError) as refused:
            window.collect()
        self.assertIn(self.euro.symbol, str(refused.exception))
        self.assertNotIn("vmt", str(refused.exception))
        window.value = 2
        window.collect()

        log = self.env["hr.rfid.ctrl.cash.log"].search(
            [("controller_id", "=", self.machine.id)]
        )
        self.assertEqual((log.value, log.currency_id), (2, self.euro))
        self.assertIn(self.euro.symbol, self.machine.message_ids[0].body)

    def test_the_currency_of_a_collection_is_the_machines_whoever_writes_it(self):
        """Written by a program, for a machine of a company with another money.
        When that company changes its money later, what was collected stays in
        the money it was collected in."""
        theirs = self.env["res.currency"].create({"name": "VMT", "symbol": "vmt"})
        second = self.env["res.company"].create(
            {"name": "Vending Money Second", "currency_id": theirs.id}
        )
        self.machine.webstack_id.company_id = second

        log = self.env["hr.rfid.ctrl.cash.log"].create(
            {"controller_id": self.machine.id, "value": 2}
        )
        self.assertEqual(log.currency_id, theirs)

        self.env.flush_all()
        second.currency_id = self.euro
        self.env.flush_all()
        self.env.invalidate_all()
        self.assertEqual(log.currency_id, theirs)

    def test_cash_on_a_card_of_nobody_is_told_to_the_operator(self):
        """A visitor's card has no employee: the coins are in the machine and
        in nobody's balance, so the operator reads the card and the amount."""
        visitor = self.env["res.partner"].create({"name": "Money Visitor"})
        card = self.env["hr.rfid.card"].create(
            {
                "number": "5588000009",
                "card_input_type": "w34",
                "contact_id": visitor.id,
                "company_id": self.company.id,
            }
        )
        self.machine.cash_contained = 0

        self._put_on_the_card(units=40, card=card.number)

        self.assertAlmostEqual(self.machine.cash_contained, 2, 2)
        told = self._told_about_cash()
        self.assertEqual(len(told), 1)
        self.assertIn(card.number, told.error_description)
        self.assertIn("2.00", told.error_description)

    def test_cash_on_a_card_that_is_not_in_odoo_is_counted_and_told(self):
        """The coins are in the machine whoever's card it was."""
        self.machine.cash_contained = 0

        self._put_on_the_card(units=40, card="0099900099")

        self.assertAlmostEqual(self.machine.cash_contained, 2, 2)
        told = self._told_about_cash()
        self.assertEqual(len(told), 1)
        for word in ("0099900099", "2.00", "not among the cards"):
            self.assertIn(word, told.error_description)

    def test_the_same_amount_twice_is_told_twice(self):
        """Two coins of 1.00 one after the other: 2.00 are to be given back."""
        for _coin in range(2):
            self._put_on_the_card(units=20, card="0099900099")

        self.assertEqual(sum(self._told_about_cash().mapped("occurrences")), 2)
        self.assertEqual(len(self._told_about_cash()), 2)

    def test_cash_while_the_scale_factor_is_not_known_is_told(self):
        self.machine.cash_contained = 0
        self._balances(3, 0.50)
        with patch.object(
            self.env.registry["hr.rfid.ctrl"], "_vending_scale", lambda *a: 0
        ):
            self._put_on_the_card(units=40)

        self._assert_balances(3, 0.50)
        self.assertEqual(self.machine.cash_contained, 0)
        told = self._told_about_cash()
        self.assertEqual(len(told), 1)
        for word in ("40", "Scale Factor"):
            self.assertIn(word, told.error_description)

    # ------------------------------------------------------------------
    # The figures of the digest
    # ------------------------------------------------------------------

    def _digest(self):
        """What the digest of the last day says: refilled, sold, how many."""
        self.env.flush_all()
        now = datetime.now()
        digest = (
            self.env["digest.digest"]
            .create({"name": "Vending digest", "company_id": self.company.id})
            .with_user(self.operator)
            .with_context(
                start_datetime=now - relativedelta(days=1),
                end_datetime=now + relativedelta(days=1),
            )
        )
        return (
            round(digest.kpi_hr_rfid_vending_refill_value, 2),
            round(digest.kpi_hr_rfid_vending_sale_value, 2),
            digest.kpi_hr_rfid_vending_sale_count_value,
        )

    def test_the_digest_counts_what_was_bought(self):
        """1.00 and 3.00 bought, the 3.00 reversed; 5.00 taken off and 7.00
        added by hand: one sale of 1.00, and the 3.00 that came back are not a
        refill."""
        self._on_sale(self._a_product("Coffee", 1), self._a_product("Lunch", 3))
        self._balances(20, 0)
        self._buy(slot=1, units=20)
        lunch = self._buy(slot=2, units=60)
        self.assertEqual(self._digest(), (0, 4, 2))

        self._give_back(lunch)
        self.buyer.hr_rfid_vending_add_to_balance(-5)
        self.buyer.hr_rfid_vending_add_to_balance(7)

        self.assertEqual(self._digest(), (7, 1, 1))

    def test_a_sale_reversed_after_the_period_is_no_sale_in_it(self):
        self._on_sale(self._a_product("Lunch", 3))
        self._balances(20, 0)
        lunch = self._buy(slot=1, units=60)
        self._give_back(lunch)
        self.env.flush_all()
        self.env.cr.execute(
            "UPDATE hr_rfid_vending_balance_history SET create_date = %s WHERE id = %s",
            [datetime.now() + relativedelta(days=3), self._lines()[-1].id],
        )
        self.env.invalidate_all()

        self.assertEqual(self._digest(), (0, 0, 0))

    def test_the_figures_of_the_digest_lead_to_the_history(self):
        settings = self.env["digest.digest"]._get_kpi_custom_settings(
            self.company, self.operator
        )
        menu = self.env.ref("hr_rfid_vending.hr_rfid_vending_menu")
        for figure in ("refill", "sale", "sale_count"):
            self.assertEqual(
                settings["kpi_action"][f"kpi_hr_rfid_vending_{figure}"],
                "hr_rfid_vending.hr_rfid_vending_balance_history_action"
                f"?menu_id={menu.id}",
            )

    # ------------------------------------------------------------------
    # A balance set by hand
    # ------------------------------------------------------------------

    def _balance_window(self, people, setting, **values):
        return (
            self.env["hr.employee.vending.balance.wiz"]
            .with_user(self.operator)
            .with_context(active_ids=people.ids, setting_balance=setting)
            .create(values)
        )

    def test_set_starts_from_the_present_balance(self):
        self._balances(12.35, 4.20)

        self.assertAlmostEqual(self._balance_window(self.buyer, 2).value, 12.35, 2)
        self.assertAlmostEqual(self._balance_window(self.buyer, 3).value, 4.20, 2)

    def test_add_and_several_people_start_from_nothing(self):
        other = self._a_buyer("Money Second", "5588000002")
        self._balances(12.35, 4.20)

        self.assertEqual(self._balance_window(self.buyer, 1).value, 0)
        self.assertEqual(self._balance_window(self.buyer + other, 2).value, 0)
        self.assertEqual(self._balance_window(self.buyer + other, 3).value, 0)

    def test_the_company_balance_is_set_to_the_amount(self):
        self._balances(12.35, 4.20)

        self._balance_window(self.buyer, 2, value=10).set_value()

        self._assert_balances(10, 4.20)
        self._assert_line(self._lines(), change=-2.35, personal=0, result=10)

    def test_the_note_about_a_personal_balance_keeps_the_cents(self):
        self._balances(1, 4.20)

        self._balance_window(self.buyer, 3, value=7.55).set_value()

        self._assert_balances(1, 7.55)
        note = self.buyer.message_ids[0].body
        self.assertIn("4.20", note)
        self.assertIn("7.55", note)

    def test_add_and_subtract_move_the_company_balance(self):
        self._balances(1, 0)

        self._balance_window(self.buyer, 1, value=2.50).add_value()
        self._assert_balances(3.50, 0)
        self._balance_window(self.buyer, 1, value=0.40).subtract_value()

        self._assert_balances(3.10, 0)
        self.assertEqual(
            [round(line.balance_change, 2) for line in self._lines()], [2.50, -0.40]
        )

    # ------------------------------------------------------------------
    # The refill of the period
    # ------------------------------------------------------------------

    def _refill_every_month(self, company, since):
        # Only the companies of the test are due.
        self.env["res.company"].search([]).refill_nextcall = False
        company.write(
            {
                "refill_interval_number": 1,
                "refill_interval_type": "months",
                "refill_nextcall": since,
            }
        )

    def _up_to(self, company, personal, buyer=None):
        self._balances(
            company,
            personal,
            buyer=buyer,
            hr_rfid_vending_auto_refill=True,
            hr_rfid_vending_refill_type="up_to",
            hr_rfid_vending_refill_amount=10,
            hr_rfid_vending_refill_max=100,
        )

    def _run_the_job(self):
        self.env["hr.rfid.vending.auto.refill"].auto_refill_job()
        self.env.invalidate_all()

    def test_missed_months_are_paid_once(self):
        """Four months without the job: one refill of 10.00, and the next one
        is in the month to come, on the same day."""
        self._refill_every_month(self.company, since=datetime(2026, 3, 5, 1, 0))
        self._up_to(0, 0)

        with freeze_time("2026-07-14 10:00:00"):
            self._run_the_job()
            self._run_the_job()

        self._assert_balances(10, 0)
        self._assert_line(self._lines(), change=10, personal=0, result=10)
        self.assertEqual(self.company.refill_nextcall, datetime(2026, 8, 5, 1, 0))

    def test_a_refill_due_this_very_second_is_paid_now(self):
        self._refill_every_month(self.company, since=datetime(2026, 7, 14, 10, 0))
        self._up_to(0, 0)

        with freeze_time("2026-07-14 10:00:00"):
            self._run_the_job()

        self._assert_balances(10, 0)
        self.assertEqual(self.company.refill_nextcall, datetime(2026, 8, 14, 10, 0))

    def test_a_refill_under_a_debt_pays_part_of_it(self):
        """Owes 25.00 of their own money, 10.00 a month: owes 15.00."""
        self._refill_every_month(self.company, since=datetime(2026, 7, 1))
        self._up_to(0, -25)

        with freeze_time("2026-07-14 10:00:00"):
            self._run_the_job()

        self._assert_balances(0, -15)
        self._assert_line(self._lines(), change=10, personal=10, result=0)

    def test_a_fixed_refill_under_a_debt_pays_part_of_it(self):
        """Fixed at 10.00, owes 25.00 of their own money: the debt comes first,
        so nothing is left on the company balance and 15.00 are owed."""
        self._refill_every_month(self.company, since=datetime(2026, 7, 1))
        self._balances(
            0,
            -25,
            hr_rfid_vending_auto_refill=True,
            hr_rfid_vending_refill_type="fixed",
            hr_rfid_vending_refill_amount=10,
        )

        with freeze_time("2026-07-14 10:00:00"):
            self._run_the_job()

        self._assert_balances(0, -15)
        self._assert_line(self._lines(), change=10, personal=10, result=0)
        for field in ("hr_rfid_vending_refill_amount", "hr_rfid_vending_refill_type"):
            self.assertIn("debt", self.env["hr.employee"]._fields[field].help)

    def test_an_error_in_one_company_does_not_stop_the_others(self):
        """The first company's refill fails half way: its people keep what they
        had and are tried again at the next run; the second one is paid."""
        failing = self.company
        paid = self.env["res.company"].create(
            {"name": "Vending Money Second", "currency_id": self.euro.id}
        )
        self._refill_every_month(failing, since=datetime(2026, 7, 1))
        paid.write(
            {
                "refill_interval_number": 1,
                "refill_interval_type": "months",
                "refill_nextcall": datetime(2026, 7, 1),
            }
        )
        second_buyer = self.env["hr.employee"].create(
            {"name": "Paid Anyway", "company_id": paid.id}
        )
        self._up_to(0, 0)
        self._up_to(0, 0, buyer=second_buyer)
        Refill = type(self.env["hr.rfid.vending.auto.refill"])
        refill = Refill._auto_refill

        def half_way(model):
            result = refill(model)
            if model.env.company == failing:
                raise ValueError("the first company cannot be refilled")
            return result

        self.patch(Refill, "_auto_refill", half_way)
        with (
            freeze_time("2026-07-14 10:00:00"),
            self.assertLogs(REFILL_LOG, "ERROR") as logged,
        ):
            self._run_the_job()

        self.assertIn(failing.name, logged.output[0])
        self._assert_balances(0, 0)
        self.assertFalse(self._lines())
        self.assertEqual(failing.refill_nextcall, datetime(2026, 7, 1))
        self._assert_balances(10, 0, buyer=second_buyer)
        self.assertEqual(paid.refill_nextcall, datetime(2026, 8, 1))

    def test_an_interval_of_nothing_pays_nobody_and_says_so(self):
        """With every 0 months the next date never comes, and the job would never
        end. The form refuses it now; a company saved before that may still have
        it. The administrators read once where it is set."""
        self._refill_every_month(self.company, since=datetime(2026, 7, 1))
        self._up_to(0, 0)
        self.assertFalse(self._told_to_the_administrators())

        for number, unit in ((0, "months"), (-1, "months"), (1, None)):
            with self.subTest(number=number, unit=unit):
                self.env.flush_all()
                self.env.cr.execute(
                    "UPDATE res_company SET refill_interval_number = %s, "
                    "refill_interval_type = %s WHERE id = %s",
                    [number, unit, self.company.id],
                )
                self.env.invalidate_all()
                with (
                    freeze_time("2026-07-14 10:00:00"),
                    self.assertLogs(REFILL_LOG, "WARNING") as logged,
                ):
                    self._run_the_job()

                self.assertIn(self.company.name, "".join(logged.output))
                self._assert_balances(0, 0)
                self.assertEqual(self.company.refill_nextcall, datetime(2026, 7, 1))
                told = self._told_to_the_administrators()
                self.assertEqual(len(told), 1, "once for the date")
                self.assertIn("Execute Every", told.body)
                self.assertIn("Vending", told.body)

    def test_a_message_that_cannot_be_sent_does_not_take_the_refills_back(self):
        """One company fails, and so does the message about it: the other one is
        refilled all the same, and the message is tried at the next run."""
        paid = self.env["res.company"].create(
            {"name": "Vending Money Second", "currency_id": self.euro.id}
        )
        self._refill_every_month(self.company, since=datetime(2026, 7, 1))
        paid.refill_nextcall = datetime(2026, 7, 1)
        second_buyer = self.env["hr.employee"].create(
            {"name": "Paid Anyway", "company_id": paid.id}
        )
        self._up_to(0, 0, buyer=second_buyer)
        self._no_interval(self.company)
        Cron = type(self.env["ir.cron"])
        notify = Cron._notify_admin
        works = {"now": False}

        def broken(model, message):
            if not works["now"]:
                # As the database refuses a message it cannot keep.
                model.env.cr.execute("SELECT 1 / 0")
            return notify(model, message)

        self.patch(Cron, "_notify_admin", broken)
        with (
            freeze_time("2026-07-14 10:00:00"),
            mute_logger("odoo.sql_db"),
            self.assertLogs(REFILL_LOG, "ERROR") as logged,
        ):
            self._run_the_job()

        self.assertIn(self.company.name, "".join(logged.output))
        self._assert_balances(10, 0, buyer=second_buyer)
        self.assertEqual(paid.refill_nextcall, datetime(2026, 8, 1))
        self.assertFalse(self._told_to_the_administrators())

        works["now"] = True
        with freeze_time("2026-07-14 10:10:00"), mute_logger(REFILL_LOG):
            self._run_the_job()
        self.assertEqual(len(self._told_to_the_administrators()), 1)

    def _no_interval(self, company):
        """As a company saved before the form refused it."""
        self.env.flush_all()
        self.env.cr.execute(
            "UPDATE res_company SET refill_interval_number = 0 WHERE id = %s",
            [company.id],
        )
        self.env.invalidate_all()

    def test_an_interval_of_nothing_is_not_saved(self):
        """Whoever keeps the company reads why, instead of a refill that never
        comes."""
        for number, unit in ((0, "months"), (-1, "months"), (1, False)):
            with self.subTest(number=number, unit=unit):
                with self.assertRaises(ValidationError) as refused:
                    self.company.write(
                        {"refill_interval_number": number, "refill_interval_type": unit}
                    )
                self.assertIn("Execute Every", str(refused.exception))
        self.company.write(
            {"refill_interval_number": 1, "refill_interval_type": "days"}
        )

    def _told_to_the_administrators(self):
        """The messages of the administrators' channel about this company."""
        return (
            self.env.ref("mail.channel_admin")
            .message_ids.sorted("id")
            .filtered(lambda message: self.company.name in message.body)
        )

    def test_a_refill_that_fails_is_told_to_the_administrators_once(self):
        """The job tries again every ten minutes. The administrators read it
        once for each date that was missed, not at every try."""
        self._refill_every_month(self.company, since=datetime(2026, 7, 1))
        self._up_to(0, 0)
        works = {"now": False}
        Refill = type(self.env["hr.rfid.vending.auto.refill"])
        refill = Refill._auto_refill

        def sometimes(model):
            if works["now"]:
                return refill(model)
            raise ValueError("somebody cannot be refilled")

        self.patch(Refill, "_auto_refill", sometimes)
        with freeze_time("2026-07-14 10:00:00"), mute_logger(REFILL_LOG):
            self._run_the_job()
            self._run_the_job()
        told = self._told_to_the_administrators()
        self.assertEqual(len(told), 1)
        self.assertIn("somebody cannot be refilled", told.body)

        works["now"] = True
        with freeze_time("2026-07-14 10:20:00"):
            self._run_the_job()
        self._assert_balances(10, 0)
        self.assertEqual(self._told_to_the_administrators(), told)

        works["now"] = False
        with freeze_time("2026-08-14 10:00:00"), mute_logger(REFILL_LOG):
            self._run_the_job()
        self.assertEqual(len(self._told_to_the_administrators()), 2, "the next date")

    def test_every_unit_of_the_interval_is_understood(self):
        since = datetime(2026, 7, 14, 9, 0)
        steps = {
            "hours": relativedelta(hours=2),
            "days": relativedelta(days=2),
            "weeks": relativedelta(weeks=2),
            "months": relativedelta(months=2),
        }
        for unit, step in steps.items():
            with self.subTest(unit=unit), mute_logger(REFILL_LOG):
                self._refill_every_month(self.company, since=since)
                self.company.write(
                    {"refill_interval_number": 2, "refill_interval_type": unit}
                )
                with freeze_time("2026-07-14 10:00:00"):
                    self._run_the_job()
                self.assertEqual(self.company.refill_nextcall, since + step)


@tagged("post_install", "-at_install", "rfid_vending", "rfid_vending_money")
class TestTheRefillMeetsSomebodyElse(TwoTransactions, TransactionCase):
    """The refill and somebody else change the same record at the same moment.

    That is no failure: PostgreSQL refuses the later one, and the job comes back
    in ten minutes. Two real transactions, as in TestTwoAtTheSameMoment.
    """

    def setUp(self):
        super().setUp()
        self.first, self.second = self._a_transaction(), self._a_transaction()
        company = self.first.ref("base.main_company")
        before = {name: company[name] for name in REFILL_SCHEDULE}
        company.write(
            {
                "refill_interval_number": 1,
                "refill_interval_type": "months",
                "refill_nextcall": datetime(2026, 7, 1),
                "refill_failure_told": False,
            }
        )
        buyer = self.first["hr.employee"].create(
            {
                "name": "Refilled At Once",
                "company_id": company.id,
                "hr_rfid_vending_auto_refill": True,
                "hr_rfid_vending_refill_type": "fixed",
                "hr_rfid_vending_refill_amount": 10,
            }
        )
        self.first.cr.commit()
        self.addCleanup(self._forget, buyer.id, before)
        # First of all, or the deletion would wait for what it holds.
        self.addCleanup(self.second.cr.rollback)
        self.addCleanup(self.first.cr.rollback)
        self.company = self.second["res.company"].browse(company.id)
        self.buyer = self.second["hr.employee"].browse(buyer.id)
        # Seen by the second one alone, and never kept: nobody else is due.
        self.second["res.company"].search(
            [("id", "!=", company.id)]
        ).refill_nextcall = False
        self.second["hr.employee"].with_context(active_test=False).search(
            [("hr_rfid_vending_auto_refill", "=", True), ("id", "!=", buyer.id)]
        ).hr_rfid_vending_auto_refill = False
        self.other = self.second["res.company"].create(
            {"name": "Refilled Meanwhile", "refill_nextcall": datetime(2026, 7, 1)}
        )
        self.other_buyer = self.second["hr.employee"].create(
            {
                "name": "Paid Meanwhile",
                "company_id": self.other.id,
                "hr_rfid_vending_auto_refill": True,
                "hr_rfid_vending_refill_type": "fixed",
                "hr_rfid_vending_refill_amount": 10,
            }
        )
        self.second.flush_all()

    def _forget(self, buyer_id, schedule):
        env = self._a_transaction()
        env.ref("base.main_company").write(schedule)
        self._forget_the_person(env["hr.employee"].browse(buyer_id))
        env.cr.commit()

    def _meanwhile(self, query, record):
        """Somebody else changes the record and is done first."""
        self.first.cr.execute(query, [record.id])
        self.first.cr.commit()

    def _run_the_job(self):
        with (
            freeze_time("2026-07-14 10:00:00"),
            mute_logger("odoo.sql_db"),
            self.assertLogs(REFILL_LOG, "INFO") as logged,
        ):
            self.second["hr.rfid.vending.auto.refill"].auto_refill_job()
            self.second.flush_all()
        self.second.invalidate_all()
        return logged.records

    def _assert_the_other_is_paid(self):
        self.assertEqual(self.other_buyer.hr_rfid_vending_balance, 10)
        self.assertEqual(self.other.refill_nextcall, datetime(2026, 8, 1))

    def _assert_it_waits_for_the_next_run(self, records):
        self.assertEqual(self.buyer.hr_rfid_vending_balance, 0)
        self.assertEqual(self.company.refill_nextcall, datetime(2026, 7, 1))
        self.assertFalse(self.company.refill_failure_told, "nobody is alarmed")
        self.assertFalse([r for r in records if r.levelname != "INFO"])
        self.assertTrue(
            [
                r
                for r in records
                if self.company.name in r.getMessage() and "next run" in r.getMessage()
            ]
        )

    def test_a_person_who_buys_during_the_refill(self):
        self._meanwhile(
            "UPDATE hr_employee SET active = active WHERE id = %s", self.buyer
        )

        records = self._run_the_job()

        self._assert_it_waits_for_the_next_run(records)
        self._assert_the_other_is_paid()

    def test_a_company_that_is_saved_during_the_refill(self):
        """Its people are refilled and its date cannot be moved: neither is
        kept, or the same month would be paid again at the next run."""
        self._meanwhile(
            "UPDATE res_company SET active = active WHERE id = %s", self.company
        )

        records = self._run_the_job()

        self._assert_it_waits_for_the_next_run(records)
        self._assert_the_other_is_paid()

    def test_a_company_that_is_saved_while_its_failure_is_told(self):
        """The message waits for the next run. The refill of the others stays."""
        Refill = type(self.second["hr.rfid.vending.auto.refill"])
        refill = Refill._auto_refill

        def fails_here(model):
            if model.env.company == self.company:
                raise ValueError("somebody cannot be refilled")
            return refill(model)

        self.patch(Refill, "_auto_refill", fails_here)
        self._meanwhile(
            "UPDATE res_company SET active = active WHERE id = %s", self.company
        )

        records = self._run_the_job()

        self._assert_the_other_is_paid()
        self.assertFalse(self.company.refill_failure_told)
        errors = [r for r in records if r.levelname == "ERROR"]
        self.assertEqual(len(errors), 1, "the refill itself, not the message")
