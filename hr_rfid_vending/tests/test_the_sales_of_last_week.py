# Copyright 2026 Polimex Holding Ltd.
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
"""On a Monday the sales, balances and refills of last week are those from
Monday to Sunday."""

from datetime import date

from odoo.tests.common import TransactionCase, tagged

from odoo.addons.hr_rfid.tests.common import domain_of_the_filter


@tagged("standard", "post_install", "-at_install", "rfid", "rfid_vending")
class TestTheSalesOfLastWeek(TransactionCase):
    def test_last_week_is_whole_when_it_is_looked_at_on_a_monday(self):
        for view, name, field in (
            ("hr_rfid_vending_event_search", "filter_last_week", "event_time"),
            ("hr_rfid_vending_auto_refill_search", "last_week", "create_date"),
            ("hr_rfid_vending_balance_history_search", "last_week", "create_date"),
        ):
            with self.subTest(view=view):
                self.assertEqual(
                    domain_of_the_filter(
                        self.env.ref(f"hr_rfid_vending.{view}"),
                        name,
                        date(2026, 12, 28),
                    ),
                    [
                        (field, ">=", "2026-12-21 00:00:00"),
                        (field, "<", "2026-12-28 00:00:00"),
                    ],
                )
