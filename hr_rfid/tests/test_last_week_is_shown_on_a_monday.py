"""The filter for last week shows all of it, on a Monday too.

On a Monday it ended on the day it began, so the list was empty. One row of the
system events is all the repeats of an event, so it is in every day and week it
went on in, and not only where it began.
"""

from datetime import timedelta

from odoo import fields
from odoo.tests.common import HttpCase, TransactionCase, new_test_user, tagged

from odoo.addons.hr_rfid.tests.common import read_english
from odoo.addons.hr_rfid.tests.weeks import (
    LAST_WEEK,
    THIS_WEEK,
    domain_of_the_filter,
    weeks_shown,
)


@tagged("post_install", "-at_install", "rfid", "rfid_week_filters")
class TestLastWeekIsShownOnAMonday(TransactionCase):
    def test_last_week_is_the_same_on_every_day(self):
        for view, name in (
            ("hr_rfid_user_ev_view_search", "filter_last_week"),
            ("hr_rfid_command_view_search", "last_week"),
            ("hr_rfid_ctrl_th_log_search_view", "filter_last_week"),
        ):
            with self.subTest(view=view, name=name):
                self.assertEqual(
                    weeks_shown(self.env, f"hr_rfid.{view}", name), LAST_WEEK
                )


@tagged("post_install", "-at_install", "rfid", "rfid_week_filters")
class TestAnEventIsInEveryPeriodItWentOnIn(TransactionCase):
    def setUp(self):
        super().setUp()
        self.module = self.env["hr.rfid.webstack"].create(
            {"name": "Gate", "serial": "470201"}
        )

    def _event(self, says, began, last):
        """An event of the module, as it is kept; ``last`` empty - an old one."""
        event = self.env["hr.rfid.event.system"].create(
            {
                "webstack_id": self.module.id,
                "error_description": says,
                "timestamp": began,
            }
        )
        event.last_occurrence = last

    def _shown(self, name, today):
        """The events a filter of the screen shows on that day, in UTC."""
        domain = domain_of_the_filter(
            self.env, "hr_rfid.hr_rfid_sys_ev_view_search", name, today
        )
        return (
            self.env["hr.rfid.event.system"]
            .search([("webstack_id", "=", self.module.id), *domain])
            .mapped("error_description")
        )

    def test_the_events_of_a_week_are_those_that_went_on_in_it(self):
        """From Monday to Sunday: a row is in every week between its first and
        its last time."""
        for says, began, last in (
            ("ended before", "2026-12-10 10:00:00", "2026-12-20 23:59:59"),
            ("old, before", "2026-12-20 23:59:59", False),
            ("last", "2026-12-21 00:00:00", "2026-12-27 23:59:59"),
            ("until last", "2026-12-10 10:00:00", "2026-12-21 00:00:00"),
            ("old, last", "2026-12-21 00:00:00", False),
            ("goes on", "2026-12-10 10:00:00", "2026-12-28 00:00:00"),
            ("this", "2026-12-28 00:00:00", "2027-01-03 23:59:59"),
            ("old, this", "2027-01-03 23:59:59", False),
            ("next", "2027-01-04 00:00:00", "2027-01-04 00:00:00"),
        ):
            self._event(says, began, last)
        for today in THIS_WEEK:
            with self.subTest(today=today):
                self.assertCountEqual(
                    self._shown("filter_last_week", today),
                    ["last", "until last", "old, last", "goes on"],
                )
                self.assertCountEqual(
                    self._shown("filter_this_week", today),
                    ["goes on", "this", "old, this"],
                )

    def test_the_events_of_today_are_those_that_went_on_today(self):
        today = THIS_WEEK[2]
        for says, began, last in (
            ("yesterday", "2026-12-28 10:00:00", "2026-12-29 23:59:59"),
            ("old, yesterday", "2026-12-29 23:59:59", False),
            ("until today", "2026-12-28 10:00:00", "2026-12-30 00:00:00"),
            ("today", "2026-12-30 00:00:00", "2026-12-30 10:00:00"),
            ("old, today", "2026-12-30 00:00:00", False),
        ):
            self._event(says, began, last)
        self.assertCountEqual(
            self._shown("filter_this_day", today),
            ["until today", "today", "old, today"],
        )


@tagged("post_install", "-at_install", "rfid", "rfid_week_filters")
class TestACardIsLookedForByTheHour(HttpCase):
    def test_a_guard_looks_for_the_cards_that_are_over(self):
        """The hour is the one of the guard: far from UTC, where the day differs."""
        read_english(self.env)
        new_test_user(
            self.env,
            "card_guard",
            "base.group_user,hr_rfid.hr_rfid_group_manager",
            lang="en_US",
            tz="Pacific/Kiritimati",
        )
        now = fields.Datetime.now()
        hour = timedelta(hours=1)
        for number, (says, dates) in enumerate(
            (
                ("Over an hour ago", {"deactivate_on": now - hour}),
                ("Over in an hour", {"deactivate_on": now + hour}),
                ("Begins in an hour", {"activate_on": now + hour}),
            ),
            start=1,
        ):
            self.env["hr.rfid.card"].create(
                {
                    "number": f"00470210{number:02}",
                    "card_reference": says,
                    "contact_id": self.env["res.partner"].create({"name": says}).id,
                    "activate_on": now - 48 * hour,
                    **dates,
                }
            )
        self.start_tour(
            "/odoo/action-hr_rfid.hr_rfid_card_action",
            "hr_rfid_card_filters_by_the_hour_tour",
            login="card_guard",
        )
