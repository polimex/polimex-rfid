# Copyright 2026 Polimex Holding Ltd.
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
from datetime import date

from odoo.tests.common import TransactionCase, tagged

from odoo.addons.hr_rfid.tests.common import domain_of_the_filter


@tagged("post_install", "-at_install", "rfid", "rfid_elections")
class TestTheVotesOfToday(TransactionCase):
    def test_today_is_the_day_of_the_person_who_looks(self):
        self.assertEqual(
            domain_of_the_filter(
                self.env.ref("hr_rfid_vertical_elections.voting_vote_view_search"),
                "votes_today",
                date(2026, 12, 23),
                "Europe/Sofia",
            ),
            [("vote_time", ">=", "2026-12-22 22:00:00")],
        )
