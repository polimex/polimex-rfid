# Copyright 2026 Polimex Holding Ltd.
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
"""On a Monday the sales of last week are those from Monday to Sunday."""

from datetime import date

from odoo.tests.common import TransactionCase, tagged

from odoo.addons.hr_rfid.tests.common import domain_of_the_filter


@tagged("standard", "post_install", "-at_install", "rfid", "rfid_service")
class TestTheSalesOfLastWeek(TransactionCase):
    def test_last_week_is_whole_when_it_is_looked_at_on_a_monday(self):
        view = self.env.ref("rfid_service_base.hr_rfid_service_sale_action_search")
        for name, field in (
            ("filter_last_week_start", "start_date"),
            ("filter_last_week_create", "create_date"),
        ):
            with self.subTest(name=name):
                self.assertEqual(
                    domain_of_the_filter(view, name, date(2026, 12, 28)),
                    [
                        (field, ">=", "2026-12-21 00:00:00"),
                        (field, "<", "2026-12-28 00:00:00"),
                    ],
                )
