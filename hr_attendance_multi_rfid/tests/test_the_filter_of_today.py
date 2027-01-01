# Copyright 2026 Polimex Holding Ltd.
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
from datetime import date

from odoo.tests.common import TransactionCase, tagged

from .common import domain_of_the_filter


@tagged("post_install", "-at_install", "rfid_attendance_zone")
class TestTheFilterOfToday(TransactionCase):
    def test_today_is_the_day_of_the_person_who_looks(self):
        """Neither yesterday's stays nor those of the first hours of tomorrow."""
        self.assertEqual(
            domain_of_the_filter(
                self.env.ref(
                    "hr_attendance_multi_rfid.hr_attendance_view_filter_inherit"
                ),
                "today",
                date(2026, 12, 23),
                "Europe/Sofia",
            ),
            [
                ("check_in", ">=", "2026-12-22 22:00:00"),
                ("check_in", "<", "2026-12-23 22:00:00"),
            ],
        )
