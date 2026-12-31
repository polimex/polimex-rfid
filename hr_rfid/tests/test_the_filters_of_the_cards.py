# Copyright 2026 Polimex Holding Ltd.
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
"""The filters of the cards count the time of the person who looks."""

from datetime import timedelta

from odoo import fields
from odoo.tests.common import TransactionCase, tagged

from .common import domain_of_the_filter


@tagged("post_install", "-at_install", "rfid", "rfid_card")
class TestTheFiltersOfTheCards(TransactionCase):
    def test_a_card_is_expired_from_its_moment_on(self):
        """Sofia is two or three hours before UTC, New York four or five after."""
        contact = self.env["res.partner"].create({"name": "A Visitor"})
        now = fields.Datetime.now()
        hour = timedelta(hours=1)
        ended, on, later = self.env["hr.rfid.card"].create(
            [
                {
                    "number": number,
                    "contact_id": contact.id,
                    "activate_on": start,
                    "deactivate_on": end,
                }
                for number, start, end in (
                    ("0012340081", now - 9 * hour, now - hour),
                    ("0012340082", now - hour, now + hour),
                    ("0012340083", now + hour, now + 9 * hour),
                )
            ]
        )
        view = self.env.ref("hr_rfid.hr_rfid_card_view_search")
        for tz in ("UTC", "Europe/Sofia", "America/New_York"):
            for name, found in (
                ("filter_expired", ended),
                ("filter_not_activated_yet_by_date", later),
            ):
                with self.subTest(tz=tz, name=name):
                    cards = (
                        (ended | on | later)
                        .with_context(active_test=False)
                        .search(
                            [
                                ("id", "in", (ended | on | later).ids),
                                *domain_of_the_filter(view, name, now.date(), tz),
                            ]
                        )
                    )
                    self.assertEqual(cards, found)
