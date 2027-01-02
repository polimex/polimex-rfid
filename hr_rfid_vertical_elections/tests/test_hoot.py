# Copyright 2026 Polimex Holding Ltd.
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
from odoo.tests import no_retry, tagged

from odoo.addons.hr_rfid.tests.hoot_case import HootCase


@tagged("post_install", "-at_install", "rfid_voting_hoot")
class TestTheScreenOfTheHall(HootCase):
    """The screen of the hall while a voting is open."""

    @no_retry
    def test_hoot_suite(self):
        self.run_browser_tests(
            "hr_rfid_vertical_elections",
            (
                "hr_rfid_vertical_elections/static/tests/display_time.test.js",
                "hr_rfid_vertical_elections/static/tests/display_view.test.js",
                "hr_rfid_vertical_elections/static/tests/session_remaining_time.test.js",
                "hr_rfid_vertical_elections/static/tests/session_vote_result.test.js",
            ),
        )
