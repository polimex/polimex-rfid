# Copyright 2026 Polimex Holding Ltd.
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
"""The browser tests of the module, run together with its other tests.

Odoo runs them only from its own suite (web/tests/test_js.py), so
``--test-tags /hr_rfid_vertical_elections`` alone would not notice that the screen
of the hall stopped working once a voting is open.
"""

import logging
import re

from odoo.tests import HttpCase, no_retry, tagged
from odoo.tools import file_open

from odoo.addons.web.tests.test_js import unit_test_error_checker

HOOT_FILES = (
    "hr_rfid_vertical_elections/static/tests/display_time.test.js",
    "hr_rfid_vertical_elections/static/tests/display_view.test.js",
    "hr_rfid_vertical_elections/static/tests/session_remaining_time.test.js",
    "hr_rfid_vertical_elections/static/tests/session_vote_result.test.js",
)
_report = logging.getLogger("odoo.tests.hoot_report")


@tagged("post_install", "-at_install", "rfid_voting_hoot")
class TestTheScreenOfTheHall(HttpCase):
    @no_retry
    def test_hoot_suite(self):
        written = 0
        for path in HOOT_FILES:
            with file_open(path) as test_file:
                written += len(re.findall(r"^\s*test\(", test_file.read(), re.M))
        with self.assertLogs(__name__, level=logging.INFO) as logs:
            try:
                self.browser_js(
                    "/web/tests?headless&loglevel=2&preset=desktop"
                    "&tag=hr_rfid_vertical_elections&timeout=15000",
                    "",
                    "",
                    login="admin",
                    timeout=600,
                    success_signal="[HOOT] Test suite succeeded",
                    error_checker=unit_test_error_checker,
                )
            except AssertionError:
                # assertLogs keeps the report of the browser to itself.
                for line in logs.output:
                    _report.error("%s", line)
                raise
        passed = [
            int(match.group(1))
            for line in logs.output
            for match in [re.search(r"\[HOOT\] Passed (\d+) tests", line)]
            if match
        ]
        # An empty run reports success too.
        self.assertEqual(len(passed), 1)
        self.assertGreaterEqual(passed[0], written)
