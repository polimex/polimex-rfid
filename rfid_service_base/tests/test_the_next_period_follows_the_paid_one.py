# Copyright 2026 Polimex Holding Ltd.
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
"""A customer who pays for the next period loses no day of the one that runs.

Until 25.12.2026 a rolling service was prolonged from the moment of the sale
plus one day: the till refused it while the service still ran, and on its last
day the customer stayed a day without access.
"""

from datetime import datetime, timedelta

from dateutil.relativedelta import relativedelta
from freezegun import freeze_time

from odoo import fields
from odoo.exceptions import UserError
from odoo.tests import Form, HttpCase
from odoo.tests.common import new_test_user, tagged
from odoo.tools.misc import format_datetime

from .test_a_card_with_no_end_buys_a_service import _AtTheTill

# 10:00 in Sofia, on a Monday far from any change of the clock.
MONDAY_AT_TEN = datetime(2030, 5, 20, 7, 0)
# The site opens at 08:00 and closes at 17:00 in Sofia.
OPENS, CLOSES = timedelta(hours=5), timedelta(hours=14)


class _TheNextPeriod(_AtTheTill):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env.user.tz = "Europe/Sofia"

    def _wizard(self, **context):
        return self.env["rfid.service.sale.wiz"].with_context(**context)

    def _extend(self, sale):
        """The button on the sale, then "Register" on the screen it opens."""
        form = Form(self._wizard(**sale.extend_service()["context"]))
        offered = form.start_date, form.end_date
        form.save().write_card()
        new = self._last_sale()
        self.assertNotEqual(new, sale)
        self.assertEqual((new.start_date, new.end_date), offered)
        access = new.access_group_contact_rel
        self.assertEqual((access.activate_on, access.expiration), offered)
        return new


@tagged("post_install", "-at_install", "rfid_service_lifecycle", "rfid_service_next")
class TestTheNextPeriodOfARollingService(_TheNextPeriod):
    """One month from the moment of the sale, by the clock."""

    def _sold_days_ago(self, days, last=30):
        start = fields.Datetime.now() - timedelta(days=days)
        return self._sell(start_date=start, end_date=start + timedelta(days=last))

    def test_the_next_month_starts_when_the_running_one_ends(self):
        """20 of 30 days are gone: the customer gets the 10 left and a month."""
        first = self._sold_days_ago(20)

        second = self._extend(first)

        self.assertEqual(second.start_date, first.end_date)
        self.assertEqual(second.end_date, first.end_date + relativedelta(months=1))
        self.assertEqual(first.state, "progress")
        self.assertEqual(second.state, "registered")
        self.assertEqual(
            self.customer.hr_rfid_access_group_ids.mapped("state"), [True, False]
        )

    def test_the_door_opens_on_both_sides_of_the_change(self):
        first = self._sold_days_ago(29)
        second = self._extend(first)
        self.assertTrue(self.card.door_rel_ids)

        with freeze_time(second.start_date + timedelta(minutes=1)):
            self.env["hr.rfid.card"].do_cron_jobs()
            self.assertTrue(self.card.door_rel_ids)
        with freeze_time(second.end_date + timedelta(minutes=2)):
            self.env["hr.rfid.card"].do_cron_jobs()
            self.assertFalse(self.card.door_rel_ids)

    def test_on_the_last_day_no_day_is_lost(self):
        """Half a day is left - the next month starts in 12 hours, not in 24."""
        first = self._sold_days_ago(29.5)

        second = self._extend(first)

        self.assertEqual(second.start_date, first.end_date)

    def test_a_service_that_is_over_starts_now(self):
        with freeze_time(datetime.now() - timedelta(days=40)):
            first = self._sell()
        now = fields.Datetime.now()

        second = self._extend(first)

        self.assertLess(second.start_date - now, timedelta(minutes=1))
        self.assertEqual(second.end_date, second.start_date + relativedelta(months=1))
        self.assertEqual(second.state, "progress")

    def test_a_service_with_no_visits_left_starts_now(self):
        """Paid again, the customer is not kept out until the old end."""
        self.service.write({"service_type": "time_count", "visits": 10})
        first = self._sold_days_ago(5)
        first.access_group_contact_rel.visits_counter = 10

        second = self._extend(first)

        self.assertEqual(second.state, "progress")
        self.assertEqual(second.visits, 10)

    def test_a_cancelled_service_starts_now(self):
        first = self._sold_days_ago(5)
        first.cancel_sale()

        self.assertEqual(self._extend(first).state, "progress")

    def test_extended_twice_the_periods_stand_one_after_the_other(self):
        """Also when the button is pressed on the first sale both times."""
        first = self._sold_days_ago(20)
        second = self._extend(first)

        third = self._extend(first)

        self.assertEqual(third.start_date, second.end_date)
        self.assertEqual(third.end_date, second.end_date + relativedelta(months=1))

    def test_a_new_sale_to_a_customer_whose_service_runs(self):
        """Not only "Extend Service": the same service sold from the catalogue."""
        first = self._sold_days_ago(20)

        form = Form(self._wizard(default_service_id=self.service.id))
        self.assertLess(form.start_date, first.end_date)
        form.partner_id = self.customer
        self.assertEqual(form.start_date, first.end_date)
        self.assertEqual(form.end_date, first.end_date + relativedelta(months=1))

        form.partner_id = self.env["res.partner"].create({"name": "Somebody New"})
        self.assertLess(form.start_date, first.end_date)

    def test_a_sale_with_no_customer_does_not_move_a_new_visitor(self):
        """NEGATIVE: an old sale lost its customer; the visitor starts now."""
        first = self._sold_days_ago(20)
        first.partner_id = False

        form = Form(self._wizard(default_service_id=self.service.id))

        self.assertLess(form.start_date, first.end_date)

    def test_a_start_typed_by_hand_stays_when_the_customer_is_chosen(self):
        """Booked for the day after the paid period, then the customer picked."""
        first = self._sold_days_ago(20)
        typed = first.end_date + timedelta(days=1)
        form = Form(self._wizard(default_service_id=self.service.id))

        form.start_date = typed
        form.partner_id = self.customer

        self.assertEqual(form.start_date, typed)
        self.assertEqual(form.end_date, typed + relativedelta(months=1))

    def test_a_period_that_ended_while_the_form_was_open(self):
        """Opened at 10:00, the customer's service ends at 10:05, and they are
        chosen at 10:06: the new one starts then, not inside the old one."""
        with freeze_time(MONDAY_AT_TEN) as clock:
            self._sell(
                start_date=MONDAY_AT_TEN - timedelta(days=30),
                end_date=MONDAY_AT_TEN + timedelta(minutes=5),
            )
            form = Form(self._wizard(default_service_id=self.service.id))
            clock.tick(timedelta(minutes=6))

            form.partner_id = self.customer
            form.card_number = self.card.number
            form.save().write_card()

            self.assertEqual(
                self._last_sale().start_date, MONDAY_AT_TEN + timedelta(minutes=6)
            )

    def test_an_end_typed_by_hand_stays_when_the_customer_is_chosen(self):
        """Ten days instead of a month, for a customer with nothing paid."""
        with freeze_time(MONDAY_AT_TEN) as clock:
            form = Form(self._wizard(default_service_id=self.service.id))
            form.end_date = MONDAY_AT_TEN + timedelta(days=10)
            clock.tick(20)

            form.partner_id = self.customer

            self.assertEqual(form.start_date, MONDAY_AT_TEN)
            self.assertEqual(form.end_date, MONDAY_AT_TEN + timedelta(days=10))

    def test_the_cashier_with_the_services_role_sees_the_same_period(self):
        first = self._sold_days_ago(20)
        cashier = new_test_user(
            self.env,
            login="next_period_cashier",
            groups="base.group_user,rfid_service_base.group_card_user",
        )

        action = first.with_user(cashier).extend_service()
        form = Form(
            self.env["rfid.service.sale.wiz"]
            .with_user(cashier)
            .with_context(**action["context"])
        )

        self.assertEqual(form.start_date, first.end_date)

    def test_a_short_period_fits_before_one_sold_for_later(self):
        """A month from now does not touch the one paid for after 60 days."""
        later = fields.Datetime.now() + timedelta(days=60)
        self._sell(start_date=later, end_date=later + timedelta(days=30))

        self.assertEqual(self._sell().state, "progress")

    def test_a_period_that_meets_one_sold_for_later_goes_after_it(self):
        later = fields.Datetime.now() + timedelta(days=10)
        booked = self._sell(start_date=later, end_date=later + timedelta(days=30))

        self.assertEqual(self._sell().start_date, booked.end_date)

    def test_extending_one_sold_for_later_goes_after_it(self):
        later = fields.Datetime.now() + timedelta(days=60)
        booked = self._sell(start_date=later, end_date=later + timedelta(days=30))

        self.assertEqual(self._extend(booked).start_date, booked.end_date)

    def test_another_service_does_not_move_the_start(self):
        """NEGATIVE: the sauna the customer also pays for has its own period."""
        self._sold_days_ago(20)
        sauna = self.service.copy(
            {
                "name": "Monthly Sauna Pass",
                "access_group_id": self.env["hr.rfid.access.group"]
                .create({"name": "Sauna visitors"})
                .id,
            }
        )

        wizard = self._wizard().create(
            {
                "service_id": sauna.id,
                "partner_id": self.customer.id,
                "card_number": self.card.number,
            }
        )

        self.assertLess(wizard.start_date - fields.Datetime.now(), timedelta(minutes=1))

    def test_a_start_typed_inside_the_running_period_is_refused(self):
        """NEGATIVE: the same days are not sold twice."""
        first = self._sold_days_ago(20)

        with self.assertRaises(UserError) as refused:
            self._sell(
                start_date=first.end_date - timedelta(days=3),
                end_date=first.end_date + timedelta(days=27),
            )

        self._assert_says_until_when(refused, first)

    def _assert_says_until_when(self, refused, sale):
        message = str(refused.exception)
        self.assertIn(self.customer.name, message)
        self.assertIn(format_datetime(self.env, sale.end_date), message)
        self.assertIn("open the sale again", message)

    def test_a_period_around_the_paid_one_is_refused(self):
        """NEGATIVE: the paid one is wholly inside, and has not begun."""
        booked = self._sell(start_date=self._now(days=5), end_date=self._now(days=9))

        with self.assertRaises(UserError) as refused:
            self._sell(start_date=self._now(days=2), end_date=self._now(days=20))

        self._assert_says_until_when(refused, booked)

    def test_the_screen_was_opened_twice_and_registered_twice(self):
        """Both tills offer the month after the running one; one of them sells it."""
        first = self._sold_days_ago(20)
        context = first.extend_service()["context"]
        here, there = (Form(self._wizard(**context)) for _till in range(2))
        self.assertEqual(here.start_date, there.start_date)
        here.save().write_card()
        second = self._last_sale()

        with self.assertRaises(UserError) as refused:
            there.save().write_card()

        self._assert_says_until_when(refused, second)
        self.assertEqual(
            self.env["rfid.service.sale"].search(
                [("partner_id", "=", self.customer.id)]
            ),
            first + second,
        )
        self.assertEqual(self._extend(first).start_date, second.end_date)

    def test_an_access_with_no_end_is_refused(self):
        """NEGATIVE: given by hand to the same doors, it needs no service."""
        self.env["hr.rfid.access.group.contact.rel"].create(
            {
                "access_group_id": self.service.access_group_id.id,
                "contact_id": self.customer.id,
            }
        )

        with self.assertRaises(UserError) as refused:
            self._sell()

        self.assertIn("unlimited", str(refused.exception))

    def test_without_a_start_or_an_end_nothing_is_sold(self):
        """The cashier emptied the field: the message says what to fill in."""
        for empty in ("start_date", "end_date"):
            wizard = self._wizard().create(
                {
                    "service_id": self.service.id,
                    "partner_id": self.customer.id,
                    "card_number": self.card.number,
                }
            )
            wizard[empty] = False

            with self.assertRaises(UserError) as refused:
                wizard.write_card()

            self.assertIn("Service start", str(refused.exception))
            self.assertIn("Service end", str(refused.exception))

    def test_the_screen_asks_for_a_start_and_an_end(self):
        for empty in ("start_date", "end_date"):
            form = Form(self._wizard(default_service_id=self.service.id))
            form.card_number = self.card.number
            form[empty] = False

            with self.assertRaises(AssertionError) as refused:
                form.save()

            self.assertIn("required", str(refused.exception))


@tagged("post_install", "-at_install", "rfid_service_lifecycle", "rfid_service_next")
class TestTheNextPeriodOfAServiceWithOpeningHours(_TheNextPeriod):
    """From 08:00 to 17:00 on the days of the site."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.service.write(
            {
                "fixed_time": True,
                "time_interval_start": 8,
                "time_interval_end": 17,
                "time_interval_type": "days",
                "time_interval_number": 1,
            }
        )

    def _day(self, number, hour):
        return datetime(2030, 5, number) + hour

    def test_the_next_pass_starts_at_the_first_opening_after_the_old_one(self):
        """Monday 08:00 - Tuesday 17:00, then Wednesday 08:00 - Thursday 17:00."""
        with freeze_time(MONDAY_AT_TEN):
            first = self._sell()
            self.assertEqual(
                (first.start_date, first.end_date),
                (self._day(20, OPENS), self._day(21, CLOSES)),
            )

            second = self._extend(first)

            self.assertEqual(
                (second.start_date, second.end_date),
                (self._day(22, OPENS), self._day(23, CLOSES)),
            )

    def test_with_no_hours_the_next_pass_starts_the_same_midnight(self):
        self.service.write({"time_interval_start": 0, "time_interval_end": 0})
        with freeze_time(MONDAY_AT_TEN):
            first = self._sell()

            second = self._extend(first)

            self.assertEqual(second.start_date, first.end_date)
            self.assertEqual(second.end_date - second.start_date, timedelta(days=1))

    def test_a_pass_that_is_over_starts_today(self):
        with freeze_time(MONDAY_AT_TEN):
            first = self._sell()
        with freeze_time(MONDAY_AT_TEN + timedelta(days=7)):
            second = self._extend(first)

            self.assertEqual(second.start_date, self._day(27, OPENS))
            self.assertEqual(second.state, "progress")

    def test_after_closing_the_pass_is_for_tomorrow(self):
        self.service.write({"time_interval_type": "hours", "time_interval_number": 4})
        with freeze_time(MONDAY_AT_TEN + timedelta(hours=10)):
            sale = self._sell()

            self.assertEqual(
                (sale.start_date, sale.end_date),
                (self._day(21, OPENS), self._day(21, CLOSES)),
            )

    def test_sold_again_the_same_day_after_it_was_used_up(self):
        """Two sales with the very same period cannot stand: it starts now."""
        self.service.write({"service_type": "time_count", "visits": 1})
        with freeze_time(MONDAY_AT_TEN):
            first = self._sell()
            first.access_group_contact_rel.visits_counter = 1

            second = self._extend(first)

            self.assertEqual(second.start_date, MONDAY_AT_TEN)
            self.assertEqual(second.end_date, first.end_date)
            self.assertEqual(second.state, "progress")

    def test_a_pass_for_tomorrow_that_was_cancelled_does_not_open_tonight(self):
        """NEGATIVE: sold again it is still for tomorrow - the till says so."""
        self.service.write({"time_interval_type": "hours", "time_interval_number": 4})
        with freeze_time(MONDAY_AT_TEN + timedelta(hours=10)):
            self._sell().cancel_sale()

            again = self._sell()

            self.assertEqual(again.start_date, self._day(21, OPENS))
            self.assertEqual(again.state, "registered")
            self.assertFalse(self.card.door_rel_ids)

    def _three_days(self):
        self.service.time_interval_number = 3

    def test_a_pass_cancelled_the_next_morning_is_sold_again_from_now(self):
        """Monday to Thursday, cancelled on Tuesday at 10:00, sold at 10:05."""
        self._three_days()
        with freeze_time(MONDAY_AT_TEN):
            first = self._sell()
        with freeze_time(MONDAY_AT_TEN + timedelta(days=1)):
            first.cancel_sale()
        five_past = MONDAY_AT_TEN + timedelta(days=1, minutes=5)
        with freeze_time(five_past):
            second = self._sell()

            self.assertEqual(second.start_date, five_past)
            self.assertEqual(second.end_date, self._day(24, CLOSES))
            self.assertEqual(second.state, "progress")

    def test_a_pass_used_up_the_next_morning_is_sold_again_from_now(self):
        self._three_days()
        self.service.write({"service_type": "time_count", "visits": 1})
        with freeze_time(MONDAY_AT_TEN):
            first = self._sell()
        with freeze_time(MONDAY_AT_TEN + timedelta(days=1)):
            first.access_group_contact_rel.visits_counter = 1

            self.assertEqual(self._sell().start_date, MONDAY_AT_TEN + timedelta(days=1))

    def test_a_used_up_pass_sold_again_before_opening_waits_for_it(self):
        """NEGATIVE: at 07:00 the pool is closed; the new pass is from 08:00."""
        self._three_days()
        self.service.write({"service_type": "time_count", "visits": 1})
        with freeze_time(MONDAY_AT_TEN):
            first = self._sell()
            first.access_group_contact_rel.visits_counter = 1
        with freeze_time(MONDAY_AT_TEN + timedelta(days=1, hours=-3)):
            second = self._extend(first)

            self.assertEqual(second.start_date, self._day(21, OPENS))

    def test_a_pass_that_ended_yesterday_starts_at_todays_opening(self):
        """NEGATIVE: it is over since closing time, today is a whole day."""
        with freeze_time(MONDAY_AT_TEN - timedelta(days=2)):
            self._sell()
        with freeze_time(MONDAY_AT_TEN):
            self.assertEqual(self._sell().start_date, self._day(20, OPENS))

    def _used_up_today(self):
        self.service.write({"service_type": "time_count", "visits": 1})
        self._sell().access_group_contact_rel.visits_counter = 1

    def test_a_customer_picked_after_the_sale_was_opened_starts_now(self):
        """ "New sale" on the service offers 08:00; today's pass is used up."""
        for before in (self._used_up_today, lambda: self._sell().cancel_sale()):
            with freeze_time(MONDAY_AT_TEN), self.env.cr.savepoint() as savepoint:
                before()
                form = Form(self._wizard(default_service_id=self.service.id))
                self.assertEqual(form.start_date, self._day(20, OPENS))

                form.partner_id = self.customer

                self.assertEqual(form.start_date, MONDAY_AT_TEN)
                self.assertEqual(form.end_date, self._day(21, CLOSES))
                form.card_number = self.card.number
                form.save().write_card()
                self.assertEqual(self._last_sale().state, "progress")
                savepoint.rollback()
                self.env.invalidate_all()

    def test_a_start_typed_by_hand_stays_with_opening_hours_too(self):
        with freeze_time(MONDAY_AT_TEN):
            self._used_up_today()
            form = Form(self._wizard(default_service_id=self.service.id))
            form.start_date = MONDAY_AT_TEN + timedelta(hours=2)

            form.partner_id = self.customer

            self.assertEqual(form.start_date, MONDAY_AT_TEN + timedelta(hours=2))


class _TheExtendScreen(_TheNextPeriod, HttpCase):
    def _a_month_that_runs(self):
        self.env.ref("base.lang_en").active = True
        self.cashier = new_test_user(
            self.env,
            login="tour_cashier",
            password="tour_cashier",
            groups="base.group_user,rfid_service_base.group_card_user",
            lang="en_US",
            tz="Europe/Sofia",
        )
        start = fields.Datetime.now() - timedelta(days=20)
        return self._sell(start_date=start, end_date=start + timedelta(days=30))

    def _extend_on_the_screen(self):
        first = self._a_month_that_runs()

        self.start_tour(
            "/odoo/action-rfid_service_base.hr_rfid_service_sale_action/%s" % first.id,
            "rfid_service_base_extend_a_running_service",
            login="tour_cashier",
        )

        self.env.invalidate_all()
        second = self._last_sale()
        self.assertNotEqual(second, first)
        self.assertEqual(second.start_date, first.end_date)
        self.assertEqual(second.end_date, first.end_date + relativedelta(months=1))


@tagged("post_install", "-at_install", "rfid_service_tour")
class TestTheCashierExtendsAServiceOnTheScreen(_TheExtendScreen):
    def test_the_new_start_on_the_screen_is_the_old_end(self):
        self._extend_on_the_screen()


@tagged("post_install", "-at_install", "rfid_service_tour")
class TestTheCashierExtendsAServiceOnAPhone(_TheExtendScreen):
    browser_size = "375x667"
    touch_enabled = True

    def test_the_new_start_on_the_screen_is_the_old_end(self):
        self._extend_on_the_screen()
