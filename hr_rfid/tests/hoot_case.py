# Copyright 2027 Polimex Holding Ltd.
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
"""The browser tests of one module, run together with its Python tests.

Odoo runs them only from its own suite (web/tests/test_js.py), so
``--test-tags /my_module`` alone would not notice that a screen is broken.
"""

import logging
import re

from odoo.tests import HttpCase
from odoo.tools import file_open

from odoo.addons.web.tests.test_js import unit_test_error_checker

_report = logging.getLogger("odoo.tests.hoot_report")


class HootCase(HttpCase):
    def run_browser_tests(self, module, files):
        """Run the browser tests of a module and count them.

        :param module: the technical name of the module
        :param files: the paths of all its ``.test.js`` files
        """
        written = 0
        for path in files:
            with file_open(path) as test_file:
                source = test_file.read()
            # An indented test stands in a loop and runs twice.
            written += len(re.findall(r"^test\(", source, re.M))
            written += 2 * len(re.findall(r"^ +test\(", source, re.M))
        with self.assertLogs(type(self).__module__, level=logging.INFO) as logs:
            try:
                self.browser_js(
                    "/web/tests?headless&loglevel=2&preset=desktop"
                    f"&tag={module}&timeout=15000",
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
        # An empty run reports success too, and so does one without a whole file.
        self.assertEqual(passed, [written])
