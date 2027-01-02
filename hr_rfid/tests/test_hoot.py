# Copyright 2027 Polimex Holding Ltd.
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
from odoo.tests import no_retry, tagged

from .hoot_case import HootCase


@tagged("post_install", "-at_install", "rfid_hoot")
class TestTheSetupStepsInTheBrowser(HootCase):
    """The panel with the setup steps above the lists and the cards."""

    @no_retry
    def test_hoot_suite(self):
        self.run_browser_tests(
            "hr_rfid",
            (
                "hr_rfid/static/tests/onboarding_banner.test.js",
                "hr_rfid/static/tests/onboarding_in_any_view.test.js",
            ),
        )
