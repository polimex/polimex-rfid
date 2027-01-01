# Copyright 2026 Polimex Holding Ltd.
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
"""The type of a service says whether its visits are counted.

Until 25.12.2026 the type was a label only: the visits were counted whenever a
number stood in the field, also for a service "Time based".
"""

import importlib.util
from pathlib import Path

from lxml import etree

from odoo.modules import get_module_path
from odoo.tests import Form
from odoo.tests.common import tagged
from odoo.tools.safe_eval import safe_eval

from .test_a_card_with_no_end_buys_a_service import _AtTheTill


@tagged("post_install", "-at_install", "rfid_service_lifecycle", "rfid_service_type")
class TestTheTypeOfAServiceDecides(_AtTheTill):
    def _access_sold(self):
        return self._sold_at_the_till().access_group_contact_rel

    def test_a_time_based_service_counts_no_visits(self):
        """5 visits left behind from another type are not sold as a limit."""
        self.service.write({"service_type": "time", "visits": 5})

        access = self._access_sold()
        access.visits_counter = 7

        self.assertFalse(access.visits_counting)
        self.assertEqual(access.permitted_visits, 0)
        self.assertTrue(access.state)

    def test_the_other_two_types_count_them(self):
        for service_type in ("count", "time_count"):
            self.service = self.service.copy(
                {"service_type": service_type, "visits": 5}
            )

            sale = self._sold_at_the_till()[:1]

            access = sale.access_group_contact_rel
            self.assertTrue(access.visits_counting)
            self.assertEqual(access.permitted_visits, 5)
            self.assertEqual(sale.visits, 5)
            sale.cancel_sale()

    def test_the_till_shows_the_visits_it_sells(self):
        for service_type, visits in (("time", 0), ("time_count", 5)):
            self.service.write({"service_type": service_type, "visits": 5})

            form = Form(
                self.env["rfid.service.sale.wiz"].with_context(
                    default_service_id=self.service.id
                )
            )

            self.assertEqual(form.visits, visits)

    def test_the_form_asks_for_visits_only_where_they_count(self):
        form = Form(self.env["rfid.service"])
        form.service_type = "count"
        form.visits = 3
        form.service_type = "time"
        with self.assertRaises(AssertionError):
            form.visits = 4

    def _shown_on_the_form(self, name):
        """Whether the form of the service shows the field."""
        arch = etree.fromstring(self.env["rfid.service"].get_view()["arch"])
        values = {
            "service_type": self.service.service_type,
            "fixed_time": self.service.fixed_time,
        }
        conditions = arch.xpath(
            f"//field[@name='{name}']/ancestor-or-self::*/@invisible"
        )
        return not any(safe_eval(condition, values) for condition in conditions)

    def test_every_type_shows_how_long_the_service_lasts(self):
        """A "Visits based" one ends too, and its form did not say when."""
        for service_type in ("time", "count", "time_count"):
            self.service.service_type = service_type

            self.assertTrue(self._shown_on_the_form("time_interval_number"))
            self.assertTrue(self._shown_on_the_form("time_interval_type"))

    def test_the_hours_are_shown_where_they_count(self):
        """Opening hours move the period of a service with "Fixed Time" only."""
        self.service.service_type = "count"
        self.assertFalse(self._shown_on_the_form("time_interval_end"))

        self.service.fixed_time = True

        self.assertTrue(self._shown_on_the_form("time_interval_end"))

    def test_the_help_of_the_hours_promises_no_daily_closing(self):
        """They hold on the first and on the last day; between them it is open."""
        for name in ("time_interval_start", "time_interval_end"):
            told = self.env["rfid.service"].fields_get([name])[name]["help"]

            self.assertIn("day", told)
            self.assertNotIn("Daily", told)
            self.assertNotIn("after-hours", told)
            self.assertIn("Fixed Time", told)

    def test_the_upgrade_keeps_what_the_services_do_today(self):
        """5 visits in a "Time based" service were a limit, and stay one."""
        limited = self.service.copy({"service_type": "time", "visits": 5})
        unlimited = self.service.copy({"service_type": "time", "visits": 0})
        by_visits = self.service.copy({"service_type": "count", "visits": 5})
        self.env.flush_all()
        # The folder carries the version the module is released with.
        (script,) = (
            path
            for path in Path(get_module_path("rfid_service_base")).glob(
                "migrations/*/post-migrate.py"
            )
            if "service_type" in path.read_text()
        )
        spec = importlib.util.spec_from_file_location("the_type_migration", script)
        migration = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(migration)

        migration.migrate(self.env.cr, "19.0.0.12.10")

        self.env.invalidate_all()
        self.assertEqual(limited.service_type, "time_count")
        self.assertEqual(limited.visits, 5)
        self.assertEqual(unlimited.service_type, "time")
        self.assertEqual(by_visits.service_type, "count")
