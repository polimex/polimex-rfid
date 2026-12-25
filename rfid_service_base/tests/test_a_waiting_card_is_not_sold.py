# Copyright 2026 Polimex Holding Ltd.
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
"""A card that waits for its first day has a holder, and is not sold to another.

A card made ready for a later day is off until then. The scheduler switches it
on within a minute of its start. In that time the till took it for a card whose
period is over.
"""

from datetime import timedelta

from freezegun import freeze_time

from odoo.exceptions import UserError
from odoo.tests.common import tagged

from .test_a_card_with_no_end_buys_a_service import _AtTheTill

NUMBER = "7788990066"


@tagged(
    "post_install", "-at_install", "rfid_service_lifecycle", "rfid_service_bracelet"
)
class TestAWaitingCardIsNotSold(_AtTheTill):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.next_customer = cls.env["res.partner"].create({"name": "The Next One"})
        cls.office = cls.env["hr.rfid.access.group"].create({"name": "Office"})

    def _made_ready(self, starts, ends=False, access=True):
        """A card given by hand an hour before its start, not switched on yet."""
        if access:
            self.env["hr.rfid.access.group.contact.rel"].create(
                {
                    "access_group_id": self.office.id,
                    "contact_id": self.customer.id,
                    "activate_on": starts,
                }
            )
        with freeze_time(starts - timedelta(hours=1)):
            card = self._made_off(starts, ends)
        self.assertFalse(card.stopped_by)
        return card

    def _made_off(self, starts, ends=False):
        return self.env["hr.rfid.card"].create(
            {
                "number": NUMBER,
                "contact_id": self.customer.id,
                "company_id": self.env.company.id,
                "activate_on": starts,
                "deactivate_on": ends,
                "active": False,
            }
        )

    def _sell_to_the_next(self):
        self.env["rfid.service.sale.wiz"].create(
            {
                "service_id": self.service.id,
                "partner_id": self.next_customer.id,
                "card_number": NUMBER,
            }
        ).write_card()

    def _assert_refused(self, card):
        with self.assertRaises(UserError) as refused:
            self._sell_to_the_next()
        self.assertIn("already used by partner A Regular", str(refused.exception))
        self.assertEqual(card.contact_id, self.customer)

    def test_seconds_after_its_start(self):
        """The scheduler has not come yet."""
        self._assert_refused(
            self._made_ready(self._now(seconds=-20), self._now(days=30))
        )

    def test_seconds_after_its_start_with_the_access_still_to_be_given(self):
        self._assert_refused(
            self._made_ready(self._now(seconds=-20), self._now(days=30), access=False)
        )

    def test_with_no_end_date(self):
        self._assert_refused(self._made_ready(self._now(seconds=-20)))

    def test_with_no_end_date_and_the_access_still_to_be_given(self):
        self._assert_refused(self._made_ready(self._now(seconds=-20), access=False))

    def test_before_its_start(self):
        self._assert_refused(self._made_ready(self._now(days=2)))

    def test_a_card_that_is_over_is_sold(self):
        """NEGATIVE: the holder's other access does not need this card."""
        card = self._made_ready(self._now(days=-9), self._now(days=-1))

        self._sell_to_the_next()

        self.assertEqual(card.contact_id, self.next_customer)
        self.assertTrue(card.door_rel_ids)

    def test_a_card_made_off_after_its_start_is_sold(self):
        """NEGATIVE: it waits for nothing, so it is a stopped card."""
        card = self._made_off(self._now(days=-2))
        self.assertEqual(card.stopped_by, "hand")

        self._sell_to_the_next()

        self.assertEqual(card.contact_id, self.next_customer)
