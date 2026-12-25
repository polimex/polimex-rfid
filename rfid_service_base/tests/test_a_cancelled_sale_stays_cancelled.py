# Copyright 2026 Polimex Holding Ltd.
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
"""The cashier cancels a service, and may sell the same period again.

Until 26.12.2026 the next period of a running service could not be cancelled
("Overlap found"), and a pass for tomorrow cancelled by mistake could not be
sold again ("Only one service for same period").
"""

from datetime import timedelta

from freezegun import freeze_time
from lxml import etree
from psycopg2 import IntegrityError

from odoo.tests import HttpCase
from odoo.tests.common import new_test_user, tagged
from odoo.tools import mute_logger
from odoo.tools.safe_eval import safe_eval

from .test_a_card_with_no_end_buys_a_service import _AtTheTill


class _ACancelledSale(_AtTheTill):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env.ref("base.lang_en").active = True
        cls.cashier = new_test_user(
            cls.env,
            login="cancels_sales",
            password="cancels_sales",
            groups="base.group_user,rfid_service_base.group_card_user",
            lang="en_US",
            tz="Europe/Sofia",
        )


@tagged("post_install", "-at_install", "rfid_service_lifecycle", "rfid_service_cancel")
class TestACancelledSaleStaysCancelled(_ACancelledSale):
    def test_the_next_period_of_a_running_service_is_cancelled(self):
        running, waiting = self._sell_days(-10, 20), self._sell_days(20, 50)

        waiting.with_user(self.cashier).cancel_sale()

        self.assertEqual(waiting.state, "canceled")
        self.assertEqual(running.state, "progress")
        self.assertTrue(self.card.door_rel_ids)
        self.assertEqual(waiting.start_date, self.now + timedelta(days=20))

    def test_the_door_stays_closed_on_the_days_of_the_cancelled_period(self):
        """At its very first second too, and the sale still says "Canceled"."""
        self._sell_days(-10, 20)
        waiting = self._sell_days(20, 50)
        waiting.cancel_sale()

        for after in (timedelta(0), timedelta(seconds=1), timedelta(days=2)):
            with freeze_time(self.now + timedelta(days=20) + after):
                self.env["hr.rfid.card"].do_cron_jobs()
                waiting.access_group_contact_rel._compute_state()
                waiting.fix_partner()

                self.assertEqual(waiting.state, "canceled")
                self.assertFalse(waiting.access_group_contact_rel.state)
        with freeze_time(self.now + timedelta(days=22)):
            self.assertFalse(self.card.door_rel_ids)

    def test_a_running_service_that_is_cancelled_stays_cancelled(self):
        """Its days have not passed: counted again it read "Active"."""
        sale = self._sell_days(-10, 20)
        sale.cancel_sale()

        sale.fix_partner()

        self.assertEqual(sale.state, "canceled")

    def test_the_same_period_is_sold_again(self):
        """A pass for tomorrow, cancelled by mistake."""
        first = self._sell_days(1, 2)
        first.cancel_sale()

        second = self._sell_days(1, 2)

        self.assertNotEqual(second, first)
        self.assertEqual(second.state, "registered")
        with freeze_time(self.now + timedelta(days=1, minutes=2)):
            self.env["hr.rfid.card"].do_cron_jobs()
            self.assertEqual(second.state, "progress")
            self.assertEqual(first.state, "canceled")
            self.assertTrue(self.card.door_rel_ids)

    def test_cancelled_twice_and_sold_a_third_time(self):
        for _time in range(2):
            self._sell_days(1, 2).cancel_sale()

        self.assertEqual(self._sell_days(1, 2).state, "registered")

    def test_the_same_period_is_not_sold_twice(self):
        """NEGATIVE: the database itself refuses the second paid one."""
        sale = self._sell_days(1, 2)

        with (
            self.assertRaises(IntegrityError),
            mute_logger("odoo.sql_db"),
            self.env.cr.savepoint(),
        ):
            sale.copy()
            self.env.flush_all()

    def test_a_bracelet_of_a_cancelled_booking_is_sold_to_another(self):
        first = self._sell_days(1, 2, number="7788990088")
        first.cancel_sale()
        next_customer = self.env["res.partner"].create({"name": "The Next One"})

        second = self._sell_days(0, 5, customer=next_customer, number="7788990088")

        self.assertEqual(second.card_id, first.card_id)
        self.assertEqual(second.card_id.contact_id, next_customer)

    def test_cancel_is_offered_only_while_there_is_what_to_stop(self):
        """To the cashier and the manager alike; nobody else sees it at all."""
        manager = new_test_user(
            self.env,
            login="manages_sales",
            groups="base.group_user,rfid_service_base.group_card_manager",
        )
        sales = self.env["rfid.service.sale"]
        for user in (self.cashier, manager):
            arch = etree.fromstring(sales.with_user(user).get_view()["arch"])
            (button,) = arch.xpath("//button[@name='cancel_sale']")
            hidden = {
                state: safe_eval(button.get("invisible"), {"state": state})
                for state in dict(sales._fields["state"].selection)
            }
            self.assertEqual(
                hidden,
                {
                    "registered": False,
                    "progress": False,
                    "finished": True,
                    "canceled": True,
                },
            )
        reader = new_test_user(
            self.env, login="reads_sales", groups="base.group_erp_manager"
        )
        arch = etree.fromstring(sales.with_user(reader).get_view()["arch"])
        self.assertFalse(arch.xpath("//button[@name='cancel_sale']"))


class _TheCancelScreen(_ACancelledSale, HttpCase):
    def _cancel_on_the_screen(self):
        running, waiting = self._sell_days(-10, 20), self._sell_days(20, 50)

        self.start_tour(
            "/odoo/action-rfid_service_base.hr_rfid_service_sale_action/%s"
            % waiting.id,
            "rfid_service_base_cancel_a_waiting_period",
            login="cancels_sales",
        )

        self.env.invalidate_all()
        self.assertEqual(waiting.state, "canceled")
        self.assertEqual(running.state, "progress")


@tagged("post_install", "-at_install", "rfid_service_tour")
class TestTheCashierCancelsAWaitingPeriod(_TheCancelScreen):
    def test_the_sale_says_canceled_and_the_button_is_gone(self):
        self._cancel_on_the_screen()


@tagged("post_install", "-at_install", "rfid_service_tour")
class TestTheCashierCancelsAWaitingPeriodOnAPhone(_TheCancelScreen):
    browser_size = "375x667"
    touch_enabled = True

    def test_the_sale_says_canceled_and_the_button_is_gone(self):
        self._cancel_on_the_screen()
