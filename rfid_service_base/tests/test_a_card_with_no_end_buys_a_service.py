# Copyright 2026 Polimex Holding Ltd.
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
"""A customer who already has a card buys a service at the till.

The till stretches the card's own period so that it covers the service, and
looks for the card only among those of the service's company.
"""

from datetime import timedelta

from odoo import fields
from odoo.exceptions import UserError
from odoo.tests.common import tagged

from .test_a_bracelet_goes_to_the_next_customer import _AtTheTill


class _WithACard(_AtTheTill):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.card = cls.env["hr.rfid.card"].create(
            {
                "number": "6677889900",
                "contact_id": cls.customer.id,
                "company_id": cls.env.company.id,
            }
        )

    def _sold_with_number(self, number):
        self.env["rfid.service.sale.wiz"].create(
            {
                "service_id": self.service.id,
                "partner_id": self.customer.id,
                "mobile": self.customer.mobile,
                "email": self.customer.email,
                "card_number": number,
            }
        ).write_card()
        return self.env["rfid.service.sale"].search(
            [("partner_id", "=", self.customer.id)]
        )

    def _sold_at_the_till(self):
        return self._sold_with_number(self.card.number)


@tagged("post_install", "-at_install", "rfid_service_lifecycle", "rfid_service_till")
class TestACustomerWithACardBuysAService(_WithACard):
    def test_a_card_that_never_expires_buys_a_service(self):
        """The customer's card has no end date: the sale is made and the card still has none."""
        self.assertFalse(self.card.deactivate_on, "the starting point")

        sale = self._sold_at_the_till()

        self.assertEqual(len(sale), 1)
        self.assertEqual(sale.state, "progress")
        self.assertEqual(sale.card_id, self.card)
        self.assertFalse(self.card.deactivate_on, "the card got an end date")

    def test_a_card_that_ends_sooner_is_valid_until_the_service_ends(self):
        """A card that would run out tomorrow lasts as long as the service bought on it."""
        self.card.deactivate_on = fields.Datetime.now() + timedelta(days=1)

        sale = self._sold_at_the_till()

        self.assertEqual(self.card.deactivate_on, sale.end_date)

    def test_a_card_that_ends_later_keeps_its_own_end(self):
        """NEGATIVE: a sale never shortens the customer's card."""
        in_three_months = (fields.Datetime.now() + timedelta(days=90)).replace(
            microsecond=0
        )
        self.card.deactivate_on = in_three_months

        self._sold_at_the_till()

        self.assertEqual(self.card.deactivate_on, in_three_months)


@tagged("post_install", "-at_install", "rfid_service_lifecycle", "rfid_service_till")
class TestTheCardIsTheOneOfTheServicesCompany(_WithACard):
    """A card number is unique within a company, not across companies.

    The till used to look for the card in
    every company - with the same number in two companies the sale stopped
    with an error, and a number taken in another company showed the cashier
    the name of that company's customer.
    """

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.other_company = cls.env["res.company"].create({"name": "Another Tenant"})
        cls.their_customer = cls.env["res.partner"].create(
            {"name": "Their Customer", "company_id": cls.other_company.id}
        )
        cls.their_card = cls.env["hr.rfid.card"].create(
            {
                "number": "5544332211",
                "contact_id": cls.their_customer.id,
                "company_id": cls.other_company.id,
            }
        )

    def test_a_number_another_company_uses_is_sold_here_on_a_card_of_this_company(self):
        """The same number in another company does not stop the sale: the customer gets a card of this company."""
        sale = self._sold_with_number("5544332211")

        self.assertEqual(sale.state, "progress")
        self.assertEqual(sale.card_id.number, "5544332211")
        self.assertEqual(sale.card_id.company_id, self.env.company)
        self.assertEqual(sale.card_id.contact_id, self.customer)

    def test_the_other_companys_card_is_left_as_it_was(self):
        """NEGATIVE: the other company's card keeps its holder and its period."""
        before = (
            self.their_card.contact_id,
            self.their_card.activate_on,
            self.their_card.deactivate_on,
        )

        self._sold_with_number("5544332211")

        after = (
            self.their_card.contact_id,
            self.their_card.activate_on,
            self.their_card.deactivate_on,
        )
        self.assertEqual(after, before)

    def test_a_number_taken_in_this_company_is_still_refused(self):
        """NEGATIVE: a card of this company held by somebody else is not handed to the customer."""
        somebody = self.env["res.partner"].create({"name": "Somebody Here"})
        self.env["hr.rfid.card"].create(
            {
                "number": "5544332299",
                "contact_id": somebody.id,
                "company_id": self.env.company.id,
            }
        )

        with self.assertRaisesRegex(UserError, "already used by partner Somebody Here"):
            self._sold_with_number("5544332299")

    def test_a_card_of_no_company_is_the_customers_card(self):
        """A card that belongs to no company is found by its number, as before."""
        loose = self.env["hr.rfid.card"].create(
            {
                "number": "5544332277",
                "contact_id": self.customer.id,
                "company_id": False,
            }
        )

        sale = self._sold_with_number("5544332277")

        self.assertEqual(sale.card_id, loose)
