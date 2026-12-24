# Copyright 2026 Polimex Holding Ltd.
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
"""A bracelet that is used many times.

The cashier takes it back from one customer and sells the next one a service
with it. The bracelet opens at once, and a service that was cancelled or used
up does not keep it.
"""

from datetime import timedelta

from freezegun import freeze_time

from odoo import fields
from odoo.exceptions import UserError
from odoo.tests.common import TransactionCase, new_test_user, tagged

BRACELET = "7788990011"


class _AtTheTill(TransactionCase):
    """A pool with one door, a monthly pass, and a customer."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        access_group = cls.env["hr.rfid.access.group"].create(
            {"name": "Pool visitors", "company_id": cls.env.company.id}
        )
        access_group.add_doors(cls._one_door("Pool", "8861", 21))
        cls.service = cls.env["rfid.service"].create(
            {
                "name": "Monthly Pool Pass",
                "company_id": cls.env.company.id,
                "service_type": "time",
                "fixed_time": False,
                "time_interval_number": 1,
                "time_interval_type": "months",
                "access_group_id": access_group.id,
            }
        )
        cls.customer = cls.env["res.partner"].create({"name": "A Regular"})

    @classmethod
    def _one_door(cls, name, serial, ctrl_id):
        module = cls.env["hr.rfid.webstack"].create(
            {
                "name": "Module %s" % name,
                "serial": serial,
                "key": "0001",
                "company_id": cls.env.company.id,
                "available": "a",
                "active": True,
            }
        )
        controller = cls.env["hr.rfid.ctrl"].create(
            {
                "name": "Controller %s" % name,
                "ctrl_id": ctrl_id,
                "webstack_id": module.id,
                "hw_version": "6",
            }
        )
        return cls.env["hr.rfid.door"].create(
            {
                "name": name,
                "number": 1,
                "controller_id": controller.id,
                "card_type": cls.env.ref("hr_rfid.hr_rfid_card_type_def").id,
            }
        )


@tagged(
    "post_install", "-at_install", "rfid_service_lifecycle", "rfid_service_bracelet"
)
class TestABraceletGoesToTheNextCustomer(_AtTheTill):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.next_customer = cls.env["res.partner"].create({"name": "The Next One"})

    def _sell(self, customer, **period):
        self.env["rfid.service.sale.wiz"].create(
            {
                "service_id": self.service.id,
                "partner_id": customer.id,
                "mobile": customer.mobile,
                "email": customer.email,
                "card_number": BRACELET,
                **period,
            }
        ).write_card()
        return self.env["rfid.service.sale"].search(
            [("partner_id", "=", customer.id)], order="id desc", limit=1
        )

    def _now(self, **shift):
        return fields.Datetime.now() + timedelta(**shift)

    def test_after_a_cancelled_service_the_bracelet_is_sold_again(self):
        first = self._sell(self.customer)
        self.assertTrue(first.card_id.door_rel_ids)
        first.cancel_sale()

        second = self._sell(self.next_customer)

        self.assertEqual(second.card_id, first.card_id)
        self.assertEqual(second.card_id.contact_id, self.next_customer)
        self.assertTrue(second.card_id.door_rel_ids)

    def test_a_cancelled_long_service_leaves_no_long_period_on_the_bracelet(self):
        first = self._sell(
            self.customer, start_date=self._now(), end_date=self._now(days=300)
        )
        first.cancel_sale()

        second = self._sell(self.next_customer)

        self.assertEqual(second.card_id.deactivate_on, second.end_date)

    def test_after_the_last_visit_the_bracelet_is_sold_again(self):
        self.service.write({"service_type": "time_count", "visits": 1})
        first = self._sell(self.customer)
        first.access_group_contact_rel.visits_counter = 1

        second = self._sell(self.next_customer)

        self.assertEqual(second.card_id.contact_id, self.next_customer)

    def test_a_bracelet_that_has_expired_opens_at_once(self):
        """Without waiting for the scheduler, which comes once a minute."""
        bracelet = self._sell(self.customer).card_id
        self.customer.hr_rfid_access_group_ids.write(
            {"activate_on": self._now(days=-2), "expiration": self._now(days=-1)}
        )
        bracelet.write(
            {"activate_on": self._now(days=-2), "deactivate_on": self._now(days=-1)}
        )
        self.env["hr.rfid.card"]._update_cards()
        self.assertFalse(bracelet.active)

        self._sell(self.next_customer)

        self.assertTrue(bracelet.active)
        self.assertEqual(bracelet.contact_id, self.next_customer)
        self.assertTrue(bracelet.door_rel_ids)

    def test_a_bracelet_sold_for_tomorrow_does_not_open_today(self):
        self._sell(self.customer).cancel_sale()

        sale = self._sell(
            self.next_customer, start_date=self._now(days=1), end_date=self._now(days=2)
        )

        self.assertFalse(sale.card_id.door_rel_ids)

    def _stopped_card_without_an_end(self):
        card = self.env["hr.rfid.card"].create(
            {
                "number": BRACELET,
                "contact_id": self.customer.id,
                "company_id": self.env.company.id,
            }
        )
        card.active = False
        self.assertFalse(card.deactivate_on)
        return card

    def test_a_stopped_card_without_an_end_opens_at_once(self):
        """The scheduler never switches on a card that has no end date."""
        card = self._stopped_card_without_an_end()

        self._sell(self.next_customer)

        self.assertTrue(card.active)
        self.assertTrue(card.door_rel_ids)

    def test_a_stopped_card_without_an_end_is_sold_again_and_again(self):
        """Given with a service, it is a bracelet like any other."""
        self._stopped_card_without_an_end()
        self._sell(self.next_customer).cancel_sale()
        third = self.env["res.partner"].create({"name": "The Third One"})

        sale = self._sell(third)

        self.assertEqual(sale.card_id.contact_id, third)
        self.assertEqual(sale.card_id.deactivate_on, sale.end_date)

    def test_the_customers_own_stopped_card_without_an_end_keeps_none(self):
        card = self._stopped_card_without_an_end()

        self._sell(self.customer)

        self.assertTrue(card.active)
        self.assertFalse(card.deactivate_on)

    def test_a_stopped_card_without_an_end_sold_for_tomorrow_opens_tomorrow(self):
        card = self._stopped_card_without_an_end()
        tomorrow = self._now(days=1)

        self._sell(self.next_customer, start_date=tomorrow, end_date=self._now(days=2))
        self.assertFalse(card.door_rel_ids)

        with freeze_time(tomorrow + timedelta(minutes=1)):
            self.env["hr.rfid.card"].do_cron_jobs()
            self.assertTrue(card.door_rel_ids)

    def test_a_bracelet_sold_for_tomorrow_opens_tomorrow(self):
        self._sell(self.customer).cancel_sale()
        tomorrow = self._now(days=1)
        sale = self._sell(
            self.next_customer, start_date=tomorrow, end_date=self._now(days=2)
        )

        with freeze_time(tomorrow + timedelta(minutes=1)):
            self.env["hr.rfid.card"].do_cron_jobs()
            self.assertTrue(sale.card_id.door_rel_ids)

    def test_an_old_service_of_the_next_customer_opens_nothing(self):
        """Their sauna service is over; the bracelet opens only the pool."""
        sauna = self._one_door("Sauna", "8862", 22)
        group = self.env["hr.rfid.access.group"].create({"name": "Sauna visitors"})
        group.add_doors(sauna)
        for period in ((-9, -8), (8, 9)):
            self.env["hr.rfid.access.group.contact.rel"].create(
                {
                    "access_group_id": group.id,
                    "contact_id": self.next_customer.id,
                    "activate_on": self._now(days=period[0]),
                    "expiration": self._now(days=period[1]),
                }
            )
        self._sell(self.customer).cancel_sale()

        sale = self._sell(self.next_customer)

        self.assertEqual(
            sale.card_id.door_rel_ids.door_id,
            self.service.access_group_id.door_ids.door_id,
        )

    def test_a_cashier_sells_the_bracelet_again(self):
        """Also one whose user has no time zone."""
        cashier = new_test_user(
            self.env,
            "bracelet_cashier",
            "base.group_user,base.group_partner_manager,rfid_service_base.group_card_user",
        )
        cashier.tz = False
        self._sell(self.customer).cancel_sale()

        wizard = (
            self.env["rfid.service.sale.wiz"]
            .with_user(cashier)
            .create({"service_id": self.service.id, "card_number": BRACELET})
        )
        wizard.write_card()

        card = self.env["hr.rfid.card"].search([("number", "=", BRACELET)])
        self.assertNotEqual(card.contact_id, self.customer)
        self.assertTrue(card.door_rel_ids)

    def test_a_bracelet_sold_for_tomorrow_is_not_sold_twice(self):
        """NEGATIVE: it is off until tomorrow, and it has an owner."""
        bracelet = self._sell(self.customer).card_id
        self.customer.hr_rfid_access_group_ids.write(
            {"activate_on": self._now(days=-2), "expiration": self._now(days=-1)}
        )
        bracelet.write(
            {"activate_on": self._now(days=-2), "deactivate_on": self._now(days=-1)}
        )
        self.env["hr.rfid.card"]._update_cards()
        self._sell(
            self.next_customer, start_date=self._now(days=1), end_date=self._now(days=2)
        )
        self.assertFalse(bracelet.active)

        with self.assertRaisesRegex(UserError, "already used by partner The Next One"):
            self._sell(self.customer)

    def test_a_bracelet_stopped_by_hand_is_sold(self):
        """Somebody decided that it does not serve the first customer."""
        self._sell(self.customer).card_id.active = False

        sale = self._sell(self.next_customer)

        self.assertEqual(sale.card_id.contact_id, self.next_customer)

    def test_a_card_given_by_hand_after_a_sale_is_refused(self):
        """NEGATIVE: once a bracelet, now the card of somebody it was not sold to."""
        card = self._sell(self.customer).card_id
        card.contact_id = self.next_customer

        with self.assertRaisesRegex(UserError, "already used by partner The Next One"):
            self._sell(self.env["res.partner"].create({"name": "The Third One"}))

    def test_a_bracelet_in_use_is_refused(self):
        """NEGATIVE: the first customer is still inside the period of the service."""
        self._sell(self.customer)

        with self.assertRaisesRegex(UserError, "already used by partner A Regular"):
            self._sell(self.next_customer)

    def test_a_bracelet_with_a_second_service_is_refused(self):
        """NEGATIVE: one of the two services is cancelled, the other goes on."""
        first = self._sell(
            self.customer, start_date=self._now(), end_date=self._now(days=1)
        )
        self._sell(
            self.customer, start_date=self._now(days=3), end_date=self._now(days=4)
        )
        first.cancel_sale()

        with self.assertRaisesRegex(UserError, "already used by partner A Regular"):
            self._sell(self.next_customer)

    def test_the_card_of_somebody_with_other_access_is_refused(self):
        """NEGATIVE: the service is over, the person still enters by a right given apart from it."""
        self._sell(self.customer).cancel_sale()
        office = self.env["hr.rfid.access.group"].create({"name": "Office"})
        self.env["hr.rfid.access.group.contact.rel"].create(
            {"access_group_id": office.id, "contact_id": self.customer.id}
        )

        with self.assertRaisesRegex(UserError, "already used by partner A Regular"):
            self._sell(self.next_customer)

    def _their_card(self, holder, **vals):
        return self.env["hr.rfid.card"].create(
            {
                "number": BRACELET,
                "company_id": self.env.company.id,
                **holder,
                **vals,
            }
        )

    def test_a_card_that_waits_for_an_access_given_by_hand_is_refused(self):
        """NEGATIVE: a visitor's card made ready for Monday was not sold at the till."""
        office = self.env["hr.rfid.access.group"].create({"name": "Office"})
        self.env["hr.rfid.access.group.contact.rel"].create(
            {
                "access_group_id": office.id,
                "contact_id": self.customer.id,
                "activate_on": self._now(days=3),
            }
        )
        card = self._their_card(
            {"contact_id": self.customer.id},
            activate_on=self._now(days=3),
            deactivate_on=self._now(days=4),
            active=False,
        )

        with self.assertRaisesRegex(UserError, "already used by partner A Regular"):
            self._sell(self.next_customer)
        self.assertEqual(card.contact_id, self.customer)

    def test_the_card_of_an_employee_is_refused(self):
        """NEGATIVE: also one that has an end date."""
        employee = self.env["hr.employee"].create({"name": "Night Guard"})
        card = self._their_card(
            {"employee_id": employee.id}, deactivate_on=self._now(days=30)
        )

        with self.assertRaisesRegex(UserError, "already used by employee Night Guard"):
            self._sell(self.next_customer)
        self.assertEqual(card.employee_id, employee)

    def test_a_card_without_an_end_is_refused(self):
        """NEGATIVE: such a card is the person's own, not a bracelet."""
        self._sell(self.customer).cancel_sale()
        self.env["hr.rfid.card"].search(
            [("number", "=", BRACELET)]
        ).deactivate_on = False

        with self.assertRaisesRegex(UserError, "already used by partner A Regular"):
            self._sell(self.next_customer)
