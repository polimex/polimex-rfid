# Copyright 2027 Polimex Holding Ltd.
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
from odoo.tests import no_retry, tagged

from odoo.addons.hr_rfid.tests.hoot_case import HootCase


@tagged("post_install", "-at_install", "rfid_site_hoot")
class TestTheStructureOnTheForm(HootCase):
    """The structure of the sites on the form of a site."""

    @no_retry
    def test_hoot_suite(self):
        self.run_browser_tests(
            "hr_rfid_site_manager",
            ("hr_rfid_site_manager/static/tests/site_chart.test.js",),
        )
