# Copyright 2026 Polimex Holding Ltd.
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
"""Deleting a sale takes back what that sale gave, and nothing else.

Until 25.12.2026 the accesses of the customer were found by their dates: one
given by hand for the same days went away with the sale, and the sale's own
stayed when somebody had changed its dates.
"""

from datetime import timedelta

from freezegun import freeze_time

from odoo import fields
from odoo.exceptions import AccessError, UserError
from odoo.tests import Form
from odoo.tests.common import new_test_user, tagged
from odoo.tools.misc import format_datetime

from odoo.addons.hr_rfid.tests.hardware import one_door

from .test_a_card_with_no_end_buys_a_service import _AtTheTill

BRACELET = "7788990055"


@tagged("post_install", "-at_install", "rfid_service_lifecycle", "rfid_service_delete")
class TestADeletedSaleTakesOnlyItsOwn(_AtTheTill):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.scanned = BRACELET
        cls.office = cls.env["hr.rfid.access.group"].create({"name": "Office"})

    def _by_hand(self, start, end, group=None):
        return self.env["hr.rfid.access.group.contact.rel"].create(
            {
                "access_group_id": (group or self.office).id,
                "contact_id": self.customer.id,
                "activate_on": self.now + timedelta(days=start),
                "expiration": end is not None and self.now + timedelta(days=end),
            }
        )

    def test_an_access_given_by_hand_for_the_same_days_stays(self):
        sale = self._sell_days(0, 30)
        own, by_hand = sale.access_group_contact_rel, self._by_hand(0, 30)

        sale.unlink()

        self.assertFalse(own.exists())
        self.assertTrue(by_hand.exists())

    def test_its_own_access_goes_also_with_other_dates(self):
        """Prolonged by hand it kept the door open after the sale was deleted."""
        sale = self._sell_days(0, 30)
        sale.access_group_contact_rel.expiration = self.now + timedelta(days=60)
        self.assertTrue(sale.card_id.door_rel_ids)
        card = sale.card_id

        sale.unlink()

        self.assertFalse(self.customer.hr_rfid_access_group_ids)
        self.assertFalse(card.door_rel_ids)

    def test_an_access_another_sale_stands_on_stays(self):
        sale = self._sell_days(0, 30)
        other = sale.copy({"start_date": self.now + timedelta(days=1)})
        self.assertEqual(other.access_group_contact_rel, sale.access_group_contact_rel)

        sale.unlink()

        self.assertTrue(other.access_group_contact_rel.exists())

        other.unlink()

        self.assertFalse(self.customer.hr_rfid_access_group_ids)

    def test_the_bracelet_is_free_for_the_next_customer(self):
        """With its only sale gone the till took it for the customer's own card."""
        sale = self._sell_days(0, 30)
        bracelet = sale.card_id

        sale.unlink()

        self.assertLessEqual(bracelet.deactivate_on, fields.Datetime.now())
        self.assertFalse(bracelet.active)
        self.assertFalse(bracelet.stopped_by)
        next_customer = self.env["res.partner"].create({"name": "The Next One"})
        again = self._sell_days(0, 30, customer=next_customer)
        self.assertEqual(again.card_id, bracelet)
        self.assertTrue(bracelet.door_rel_ids)

    def test_the_bracelet_of_a_booking_is_free_too(self):
        """Sold for the day after tomorrow and deleted before it began."""
        sale = self._sell_days(2, 30)
        bracelet = sale.card_id
        self.assertGreater(bracelet.activate_on, self.now)

        sale.unlink()

        self.assertLessEqual(bracelet.activate_on, bracelet.deactivate_on)
        next_customer = self.env["res.partner"].create({"name": "The Next One"})
        self.assertEqual(
            self._sell_days(0, 30, customer=next_customer).card_id, bracelet
        )
        self.assertTrue(bracelet.door_rel_ids)

    def test_the_card_ends_with_the_service_that_stays(self):
        """Paid until day 30 and until day 60: without the second it is day 30."""
        first, second = self._sell_days(0, 30), self._sell_days(30, 60)
        card = first.card_id
        self.assertEqual(card.deactivate_on, second.end_date)

        second.unlink()

        self.assertEqual(card.deactivate_on, first.end_date)
        self.assertTrue(card.active)
        self.assertTrue(card.door_rel_ids)

    def test_the_first_of_two_is_deleted(self):
        """NEGATIVE: the card serves until day 60, as paid."""
        first, second = self._sell_days(0, 30), self._sell_days(30, 60)

        first.unlink()

        self.assertEqual(second.card_id.deactivate_on, second.end_date)

    def test_both_are_deleted_at_once(self):
        sales = self._sell_days(0, 30) | self._sell_days(30, 60)
        card = sales.card_id

        sales.unlink()

        self.assertFalse(card.active)
        self.assertFalse(card.door_rel_ids)

    def test_a_card_an_access_by_hand_needs_is_not_shortened(self):
        """NEGATIVE: the customer still enters the office with it."""
        for ends in (5, None):
            by_hand = self._by_hand(0, ends)
            sale = self._sell_days(0, 30)
            card = sale.card_id

            sale.unlink()

            self.assertEqual(card.deactivate_on, self.now + timedelta(days=30))
            self.assertTrue(card.active)
            by_hand.unlink()

    def test_an_access_made_unlimited_by_hand_keeps_the_card(self):
        """NEGATIVE: the service that stays no longer has an end."""
        stays = self._sell_days(0, 30)
        beside = self._sell_beside()
        stays.access_group_contact_rel.expiration = False

        beside.unlink()

        self.assertTrue(stays.card_id.active)
        self.assertEqual(stays.card_id.deactivate_on, self.now + timedelta(days=45))

    def _sell_beside(self):
        """Another service of the customer, for 45 days on the same card."""
        service = self.service.copy(
            {"name": "Office Pass", "access_group_id": self.office.id}
        )
        door, _reader_in, _reader_out = one_door(self.env, "Office", 8864, 24)
        self.office.add_doors(door)
        return self._sell_days(0, 45, service_id=service.id)

    def test_the_customers_own_card_keeps_its_own_end(self):
        """NEGATIVE: no end, and an end later than the service, are not the till's."""
        for own_end in (False, self.now + timedelta(days=90)):
            self.card.deactivate_on = own_end
            sale = self._sell_days(0, 30, number=self.card.number)
            self.assertEqual(sale.card_end_before, own_end)
            self.assertEqual(
                self.card.deactivate_on, own_end, "the sale changed nothing"
            )

            sale.unlink()

            self.assertEqual(self.card.deactivate_on, own_end)
            self.assertTrue(self.card.active)

    def test_the_customers_own_card_that_opens_now_opens_until_the_service_too(self):
        """No Activate On is valid at once. The next period, sold ahead, closed
        the doors the customer opens with it today until it began."""
        door, _reader_in, _reader_out = one_door(self.env, "Office", 8864, 24)
        self.office.add_doors(door)
        self._by_hand(0, None)
        self.card.activate_on = False
        for own_end in (False, self.now + timedelta(days=90)):
            self.card.deactivate_on = own_end
            doors = self.card.door_rel_ids.door_id
            self.assertTrue(doors)

            sale = self._sell_days(10, 40, number=self.card.number)

            self.assertFalse(self.card.activate_on)
            self.assertTrue(self.card.active)
            self.assertLessEqual(doors, self.card.door_rel_ids.door_id)
            sale.unlink()

    def test_the_customers_own_card_ends_again_on_its_own_day(self):
        """Theirs until day 5; the service made it last until day 30."""
        self.card.deactivate_on = self.now + timedelta(days=5)
        sale = self._sell_days(0, 30, number=self.card.number)
        self.assertEqual(self.card.deactivate_on, sale.end_date)

        sale.unlink()

        self.assertEqual(self.card.deactivate_on, self.now + timedelta(days=5))
        self.assertTrue(self.card.active)

    def test_an_access_by_hand_does_not_prolong_the_customers_own_card(self):
        """The office access has no end; the card for it was until day 5."""
        self._by_hand(0, None)
        self.card.deactivate_on = self.now + timedelta(days=5)

        self._sell_days(0, 30, number=self.card.number).unlink()

        self.assertEqual(self.card.deactivate_on, self.now + timedelta(days=5))

    def test_two_sales_on_the_customers_own_card_are_deleted(self):
        """In either order, and both at once: day 5 again."""
        own_end = self.now + timedelta(days=5)
        for order in ((0, 1), (1, 0), None):
            self.card.deactivate_on = own_end
            sales = self._sell_days(0, 30, number=self.card.number)
            sales += self._sell_days(30, 60, number=self.card.number)

            if order:
                sales[order[0]].unlink()
                self.assertGreater(self.card.deactivate_on, own_end)
                sales[order[1]].unlink()
            else:
                sales.unlink()

            self.assertEqual(self.card.deactivate_on, own_end)
            self.assertTrue(self.card.active)

    def test_the_own_day_of_the_card_has_passed(self):
        """NEGATIVE: without the service the card is over, it ends now."""
        self.card.deactivate_on = self.now + timedelta(days=5)
        sale = self._sell_days(0, 30, number=self.card.number)

        with freeze_time(self.now + timedelta(days=10)):
            sale.unlink()

            self.assertEqual(self.card.deactivate_on, self._now())
            self.assertFalse(self.card.active)

    def _is_stopped_by_hand(self, card):
        card.active = False
        self.assertEqual(card.stopped_by, "hand")

    def _assert_stays_stopped(self, card):
        self.env["hr.rfid.card"]._update_cards()
        self.assertFalse(card.active)
        self.assertFalse(card.door_rel_ids)
        self.assertEqual(card.stopped_by, "hand")

    def test_a_lost_bracelet_stays_stopped(self):
        """Stopped by hand, it does not open again when a sale is deleted."""
        self._sell_days(0, 30)
        second = self._sell_days(30, 60)
        bracelet = second.card_id
        self._is_stopped_by_hand(bracelet)

        second.unlink()

        self.assertEqual(bracelet.deactivate_on, self.now + timedelta(days=30))
        self._assert_stays_stopped(bracelet)

    def test_a_lost_bracelet_with_no_other_service_stays_stopped(self):
        sale = self._sell_days(0, 30)
        bracelet = sale.card_id
        self._is_stopped_by_hand(bracelet)

        sale.unlink()

        self._assert_stays_stopped(bracelet)

    def test_the_customers_own_lost_card_stays_stopped(self):
        """It gets its own end back, and nothing more."""
        self.card.deactivate_on = self.now + timedelta(days=5)
        sale = self._sell_days(0, 30, number=self.card.number)
        self._is_stopped_by_hand(self.card)

        sale.unlink()

        self.assertEqual(self.card.deactivate_on, self.now + timedelta(days=5))
        self._assert_stays_stopped(self.card)

    def _sold_without_the_link(self):
        """As the sales brought from the old system: nobody wrote the access."""
        sale = self._sell_days(0, 30)
        access = sale.access_group_contact_rel
        sale.access_group_contact_rel = False
        return sale, access

    def test_a_sale_that_lost_its_access_takes_it_back_too(self):
        """Found by the customer, the doors and the days of the sale."""
        sale, access = self._sold_without_the_link()
        card = sale.card_id
        by_hand = self._by_hand(0, 30)

        sale.unlink()

        self.assertFalse(access.exists())
        self.assertTrue(by_hand.exists())
        self.assertFalse(card.door_rel_ids)

    def test_a_sale_whose_access_is_not_clear_is_not_deleted(self):
        """Its days were changed: the message says which access to look at."""
        sale, access = self._sold_without_the_link()
        access.expiration = self.now + timedelta(days=60)

        with self.assertRaises(UserError) as refused:
            sale.unlink()

        message = str(refused.exception)
        self.assertIn(sale.name, message)
        self.assertIn(self.customer.name, message)
        self.assertIn("Pool visitors", message)
        self.assertIn(format_datetime(self.env, self.now + timedelta(days=60)), message)

        access.unlink()
        sale.unlink()

        self.assertFalse(sale.exists())

    def test_an_old_sale_is_deleted_beside_an_access_given_by_hand(self):
        """Its days are over, so nothing it gave is still open."""
        sale, access = self._sold_without_the_link()
        access.unlink()
        by_hand = self._by_hand(0, 90, self.service.access_group_id)

        with freeze_time(self.now + timedelta(days=31)):
            sale.unlink()

        self.assertFalse(sale.exists())
        self.assertTrue(by_hand.exists())

    def test_a_sale_the_access_is_not_from_is_ended_then_deleted(self):
        """The second way the message names."""
        sale, access = self._sold_without_the_link()
        access.unlink()
        by_hand = self._by_hand(0, 90, self.service.access_group_id)
        with self.assertRaises(UserError):
            sale.unlink()

        with Form(sale) as form:
            form.end_date = self.now - timedelta(days=1)
        sale.unlink()

        self.assertFalse(sale.exists())
        self.assertTrue(by_hand.exists())

    def test_the_own_card_that_ends_with_the_service_is_not_shortened(self):
        self.card.deactivate_on = self.now + timedelta(days=30)
        sale = self._sell_days(0, 30, number=self.card.number)

        sale.unlink()

        self.assertEqual(self.card.deactivate_on, self.now + timedelta(days=30))
        self.assertTrue(self.card.active)

    def test_the_own_card_after_a_longer_and_a_shorter_service(self):
        """Both are deleted, the longer one first: the card ends as before them."""
        self.card.deactivate_on = self.now + timedelta(days=10)
        longer = self._sell_days(0, 60, number=self.card.number)
        sauna = self.env["hr.rfid.access.group"].create({"name": "Sauna visitors"})
        sauna.add_doors(one_door(self.env, "Sauna", 8862, 22)[0])
        self.service = self.service.copy({"name": "Sauna", "access_group_id": sauna.id})
        shorter = self._sell_days(0, 30, number=self.card.number)

        longer.unlink()
        self.assertEqual(self.card.deactivate_on, self.now + timedelta(days=30))
        shorter.unlink()

        self.assertEqual(self.card.deactivate_on, self.now + timedelta(days=10))
        self.assertTrue(self.card.active)

    def test_the_own_card_of_a_period_sold_again(self):
        """Sold, cancelled, sold again for the same days, deleted."""
        self.card.deactivate_on = self.now + timedelta(days=10)
        self._sell_days(0, 30, number=self.card.number).cancel_sale()
        again = self._sell_days(0, 30, number=self.card.number)

        again.unlink()

        self.assertEqual(self.card.deactivate_on, self.now + timedelta(days=10))
        self.assertTrue(self.card.active)

    def test_the_access_of_another_sale_is_not_in_the_way(self):
        """NEGATIVE: the sale lost its access, and the next one has its own."""
        sale, access = self._sold_without_the_link()
        access.unlink()
        next_sale = self._sell_days(30, 60)

        sale.unlink()

        self.assertTrue(next_sale.access_group_contact_rel.exists())

    def test_a_sale_that_shows_its_access_asks_nothing(self):
        """NEGATIVE: an access by hand for later days is not in question."""
        sale = self._sell_days(0, 30)
        later = self.env["hr.rfid.access.group.contact.rel"].create(
            {
                "access_group_id": self.service.access_group_id.id,
                "contact_id": self.customer.id,
                "activate_on": self.now + timedelta(days=40),
                "expiration": self.now + timedelta(days=50),
            }
        )

        sale.unlink()

        self.assertTrue(later.exists())

    def test_a_sale_with_no_access_and_nothing_left_open_is_deleted(self):
        """NEGATIVE: an old access that is over opens nothing."""
        sale, access = self._sold_without_the_link()
        access.write(
            {
                "activate_on": self.now - timedelta(days=9),
                "expiration": self.now - timedelta(days=5),
            }
        )

        sale.unlink()

        self.assertFalse(sale.exists())
        self.assertTrue(access.exists())

    def test_a_card_given_to_somebody_else_is_left_alone(self):
        """NEGATIVE"""
        sale = self._sell_days(0, 30)
        card = sale.card_id
        card.contact_id = self.env["res.partner"].create({"name": "Somebody Else"})

        sale.unlink()

        self.assertTrue(card.active)
        self.assertEqual(card.deactivate_on, self.now + timedelta(days=30))

    def test_a_sale_that_ended_long_ago_leaves_the_card_as_it_is(self):
        """NEGATIVE: the end that passed stays the true one."""
        sale = self._sell_days(0, 30)
        ended = self.now - timedelta(days=5)
        sale.access_group_contact_rel.write(
            {"activate_on": self.now - timedelta(days=30), "expiration": ended}
        )
        sale.write({"start_date": self.now - timedelta(days=30), "end_date": ended})
        sale.card_id.deactivate_on = ended
        card = sale.card_id

        sale.unlink()

        self.assertEqual(card.deactivate_on, ended)

    def test_who_may_delete_a_sale_needs_no_right_on_the_accesses(self):
        manager = new_test_user(
            self.env,
            login="deletes_sales",
            groups="base.group_erp_manager,rfid_service_base.group_card_manager",
        )
        sale = self._sell_days(0, 30)
        access = sale.access_group_contact_rel

        sale.with_user(manager).unlink()

        self.assertFalse(access.exists())

    def test_a_cashier_does_not_delete(self):
        """NEGATIVE: and the access of the customer stays."""
        cashier = new_test_user(
            self.env,
            login="deletes_nothing",
            groups="base.group_user,rfid_service_base.group_card_user",
        )
        sale = self._sell_days(0, 30)

        try:
            sale.with_user(cashier).unlink()
        except AccessError:
            refused = True
        else:
            refused = False

        self.assertTrue(refused)
        self.assertTrue(sale.access_group_contact_rel.exists())
