"""The filter for last week shows all of it, on a Monday too.

On a Monday it ended on the day it began, so the list was empty.
"""

from odoo.tests.common import TransactionCase, tagged

from odoo.addons.hr_rfid.tests.weeks import LAST_WEEK, weeks_shown


@tagged("post_install", "-at_install", "rfid", "rfid_week_filters")
class TestLastWeekIsShownOnAMonday(TransactionCase):
    def test_last_week_is_the_same_on_every_day(self):
        for view, name in (
            ("hr_rfid_service_sale_action_search", "filter_last_week_start"),
            ("hr_rfid_service_sale_action_search", "filter_last_week_create"),
        ):
            with self.subTest(view=view, name=name):
                self.assertEqual(
                    weeks_shown(self.env, f"rfid_service_base.{view}", name), LAST_WEEK
                )
