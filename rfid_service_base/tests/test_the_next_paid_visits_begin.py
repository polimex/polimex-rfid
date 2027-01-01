# Copyright 2026 Polimex Holding Ltd.
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
"""When the visits run out, the next paid period of the service begins.

A customer with one visit and twenty days left pays for the next month. The
next day they use the last visit: until 26.12.2026 they stood in front of the
door for twenty days with ten paid visits.
"""

from datetime import timedelta
from unittest.mock import patch

from odoo import fields
from odoo.exceptions import ValidationError
from odoo.tests.common import tagged

from .test_a_card_with_no_end_buys_a_service import _AtTheTill


@tagged("post_install", "-at_install", "rfid_service_lifecycle", "rfid_service_visits")
class TestTheNextPaidVisitsBegin(_AtTheTill):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.entries = 0
        cls.service.write({"service_type": "time_count", "visits": 2})
        cls.door = cls.service.access_group_id.door_ids.door_id
        cls.reader_in = cls.door.reader_ids.filtered(lambda r: r.reader_type == "0")

    def _enters(self, times=1):
        for _time in range(times):
            # Minutes apart: the same passage within seconds is one entry.
            self.entries += 1
            event = self.env["hr.rfid.event.user"].create(
                {
                    "ctrl_addr": self.door.controller_id.ctrl_id,
                    "door_id": self.door.id,
                    "reader_id": self.reader_in.id,
                    "card_id": self.card.id,
                    "contact_id": self.customer.id,
                    "event_time": self._now(minutes=self.entries),
                    "event_action": "1",
                }
            )
            event._count_the_visit(self.reader_in)

    def _assert_waits(self, sale):
        self.assertEqual(sale.state, "registered")
        self.assertFalse(sale.access_group_contact_rel.state)

    def test_a_refused_start_does_not_lose_the_visit(self):
        """The customer holds the door by a second group since then, and that is
        not allowed any more: the entry and the visit are recorded all the same."""
        first, second = self._sell_days(-10, 20), self._sell_days(20, 50)
        self._enters()

        with (
            patch.object(
                type(self.customer),
                "check_access_group",
                side_effect=ValidationError("The same door twice"),
            ),
            self.assertLogs("odoo.addons.rfid_service_base", "WARNING"),
        ):
            self._enters()

        self.assertEqual(first.visits, 0)
        self.assertEqual(first.state, "finished")
        self._assert_waits(second)
        self.assertEqual(second.start_date, self.now + timedelta(days=20))
        self.assertIn("The same door twice", second.message_ids[0].body)

    def test_the_last_visit_starts_the_next_period(self):
        """It begins at that moment, and ends when it was sold to end."""
        first, second = self._sell_days(-10, 20), self._sell_days(20, 50)
        self._enters()
        self._assert_waits(second)

        self._enters()

        self.assertEqual(first.state, "finished")
        self.assertEqual(second.state, "progress")
        self.assertEqual(second.visits, 2)
        self.assertEqual(second.end_date, self.now + timedelta(days=50))
        access = second.access_group_contact_rel
        self.assertLessEqual(second.start_date, fields.Datetime.now())
        self.assertGreaterEqual(second.start_date, self.now)
        self.assertEqual(access.activate_on, second.start_date)
        self.assertEqual(access.expiration, second.end_date)
        self.assertTrue(self.card.door_rel_ids)

    def test_the_next_entry_is_paid_by_the_period_that_began(self):
        self._sell_days(-10, 20)
        second = self._sell_days(20, 50)

        self._enters(times=3)

        self.assertEqual(second.visits, 1)

    def test_the_sale_tells_why_it_began_earlier(self):
        first, second = self._sell_days(-10, 20), self._sell_days(20, 50)

        self._enters(times=2)

        self.assertIn(first.name, "".join(second.message_ids.mapped("body")))

    def test_only_the_nearest_of_two_paid_periods_begins(self):
        self._sell_days(-10, 20)
        second, third = self._sell_days(20, 50), self._sell_days(50, 80)

        self._enters(times=2)

        self.assertEqual(second.state, "progress")
        self._assert_waits(third)

    def test_a_period_sold_on_another_card_opens_with_that_card(self):
        """The card of the next month was waiting for its first day."""
        self._sell_days(-10, 20)
        second = self._sell_days(20, 50, number="7788990077")
        self.assertFalse(second.card_id.door_rel_ids)

        self._enters(times=2)

        self.assertTrue(second.card_id.active)
        self.assertTrue(second.card_id.door_rel_ids)

    def test_another_card_stopped_by_hand_stays_stopped(self):
        """NEGATIVE: it is lost; the period begins, the card does not work."""
        self._sell_days(-10, 20)
        second = self._sell_days(20, 50, number="7788990077")
        lost = second.card_id
        lost.write({"active": False, "stopped_by": "hand"})

        self._enters(times=2)

        self.env["hr.rfid.card"]._update_cards()
        self.assertEqual(second.state, "progress")
        self.assertFalse(lost.active)
        self.assertEqual(lost.stopped_by, "hand")

    def test_another_card_that_went_to_somebody_else_is_left_alone(self):
        """NEGATIVE"""
        self._sell_days(-10, 20)
        second = self._sell_days(20, 50, number="7788990077")
        card = second.card_id
        card.contact_id = self.env["res.partner"].create({"name": "Somebody Else"})

        self._enters(times=2)

        self.assertEqual(card.activate_on, self.now + timedelta(days=20))

    def test_another_service_or_customer_does_not_begin(self):
        """NEGATIVE: only the same service of the same customer."""
        self._sell_days(-10, 20)
        sauna = self.service.copy(
            {
                "name": "Sauna",
                "access_group_id": self.env["hr.rfid.access.group"]
                .create({"name": "Sauna visitors"})
                .id,
            }
        )
        # The till sells no service without a door: the sale is written here.
        booked = self.env["rfid.service.sale"].create(
            {
                "service_id": sauna.id,
                "partner_id": self.customer.id,
                "start_date": self.now + timedelta(days=5),
                "end_date": self.now + timedelta(days=35),
                "access_group_contact_rel": self.env["hr.rfid.access.group.contact.rel"]
                .create(
                    {
                        "access_group_id": sauna.access_group_id.id,
                        "contact_id": self.customer.id,
                        "activate_on": self.now + timedelta(days=5),
                        "expiration": self.now + timedelta(days=35),
                    }
                )
                .id,
            }
        )
        somebody = self.env["res.partner"].create({"name": "Somebody Else"})
        theirs = self._sell_days(20, 50, customer=somebody, number="7788990077")

        self._enters(times=2)

        self._assert_waits(booked)
        self._assert_waits(theirs)

    def test_a_cancelled_period_does_not_begin(self):
        """NEGATIVE: neither does it stand before the one that is paid."""
        self._sell_days(-10, 20)
        cancelled = self._sell_days(20, 50)
        cancelled.cancel_sale()
        paid = self._sell_days(25, 55)

        self._enters(times=2)

        self.assertEqual(cancelled.state, "canceled")
        self.assertEqual(cancelled.start_date, self.now + timedelta(days=20))
        self.assertEqual(paid.state, "progress")

    def test_cancelling_the_running_period_does_not_start_the_next(self):
        """NEGATIVE: only visits that have run out do."""
        first, second = self._sell_days(-10, 20), self._sell_days(20, 50)

        first.cancel_sale()

        self.assertEqual(first.state, "canceled")
        self._assert_waits(second)
        self.assertEqual(second.start_date, self.now + timedelta(days=20))

    def test_a_limit_switched_off_by_hand_is_not_shown(self):
        """NEGATIVE: "Remaining Visits" says nothing about an access without one."""
        sale = self._sell_days(-10, 20)
        self.assertEqual(sale.visits, 2)

        sale.access_group_contact_rel.visits_counting = False

        self.assertEqual(sale.visits, 0)

    def test_another_access_to_the_same_doors_stands_between(self):
        """NEGATIVE: the last entry is still recorded, and nothing overlaps."""
        first, second = self._sell_days(-10, 20), self._sell_days(30, 60)
        self.env["hr.rfid.access.group.contact.rel"].create(
            {
                "access_group_id": self.service.access_group_id.id,
                "contact_id": self.customer.id,
                "activate_on": self.now + timedelta(days=22),
                "expiration": self.now + timedelta(days=25),
            }
        )

        self._enters(times=2)

        self.assertEqual(first.visits, 0)
        self._assert_waits(second)

    def test_with_nothing_paid_the_door_is_closed(self):
        """NEGATIVE"""
        self._sell_days(-10, 20)

        self._enters(times=2)

        self.assertFalse(self.card.door_rel_ids)

    def test_a_period_with_no_limit_does_not_start_the_next(self):
        """NEGATIVE: "Time based" has no last visit."""
        self.service.service_type = "time"
        self._sell_days(-10, 20)
        second = self._sell_days(20, 50)

        self._enters(times=3)

        self._assert_waits(second)
