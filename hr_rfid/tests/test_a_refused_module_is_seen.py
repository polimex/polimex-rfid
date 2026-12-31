# Part of Polimex Modules. See LICENSE file for full copyright and licensing details.
"""A module that is not accepted is seen on the screen of the system events.

A module with another key, or one that is switched off, is refused with every
report it sends. That was written down, but nobody could see it, and a switched
off module wrote a new row every minute.
"""

import datetime
import json
from datetime import date, timedelta
from types import SimpleNamespace

from lxml import etree

from odoo import fields
from odoo.tests.common import HttpCase, new_test_user, tagged
from odoo.tools.safe_eval import safe_eval

from odoo.addons.hr_rfid.models.hr_rfid_event_system import SYS_EV_DEDUP_WINDOW_SECONDS

WRONG_KEY = "Webstack key and key in json did not match"
SWITCHED_OFF = "Webstack is not active"


@tagged("post_install", "-at_install", "rfid", "rfid_webstack", "rfid_refused")
class TestARefusedModuleIsSeen(HttpCase):
    def setUp(self):
        super().setUp()
        self.env["res.lang"]._activate_lang("en_US")
        self.company, self.company_2 = self.env["res.company"].create(
            [{"name": "Refused Here"}, {"name": "Refused There"}]
        )
        (self.company + self.company_2).partner_id.lang = "en_US"
        self.module = self.env["hr.rfid.webstack"].create(
            {
                "name": "Test Stack",
                "serial": "234567",
                "key": "AB12",
                "company_id": self.company.id,
                "available": "a",
                "tz": "Europe/Sofia",
                "active": True,
            }
        )
        self.counter = 0
        self.guard = self._person("refused_guard", self.company)

    def _person(self, login, company):
        """Somebody with the fewest rights that open the system events."""
        return new_test_user(
            self.env,
            login,
            "base.group_user,hr_rfid.hr_rfid_group_viewer",
            company_id=company.id,
            company_ids=[(6, 0, company.ids)],
            lang="en_US",
            tz="Europe/Sofia",
        )

    def _reports(self, key="AB12", **report):
        """The module says that it is alive, as it does every minute."""
        self.counter += 1
        body = {
            "convertor": self.module.serial,
            "key": key,
            **(report or {"FW": "1.35", "heartbeat": self.counter}),
        }
        self.env.flush_all()
        response = self.url_open(
            "/hr/rfid/event",
            data=json.dumps({"jsonrpc": "2.0", "method": "call", "params": body}),
            timeout=20,
            headers={"Content-Type": "application/json"},
        )
        self.env.invalidate_all()
        return response.json()["result"]

    def _rows(self, user=None):
        events = self.env["hr.rfid.event.system"].with_user(user or self.env.user)
        return events.search([("webstack_id", "=", self.module.id)], order="id")

    def _earlier(self, row, **ago):
        for name in ("timestamp", "last_occurrence"):
            row[name] -= timedelta(**ago)
        self.env.flush_all()

    def test_the_people_of_its_company_see_why_it_is_refused(self):
        for key, active, says in (
            ("DEAD", True, WRONG_KEY),
            ("AB12", False, SWITCHED_OFF),
        ):
            with self.subTest(says=says):
                self._rows().unlink()
                self.module.active = active
                self.assertEqual(self._reports(key), {"status": 400})
                seen = self._rows(self.guard)
                self.assertEqual(seen.mapped("error_description"), [says])
                self.assertEqual(seen.webstack_id.id, self.module.id)

    def test_an_accepted_module_writes_no_refusal(self):
        """NEGATIVE: the right key and switched on, it is answered as before."""
        self.assertEqual(self._reports(), {"status": 200})
        self.assertFalse(self._rows())

    def test_a_module_of_another_company_stays_hidden(self):
        """NEGATIVE: only its own company reads about it."""
        self._reports("DEAD")
        stranger = self._person("refused_stranger", self.company_2)
        self.assertEqual(len(self._rows()), 1)
        self.assertFalse(self._rows(stranger))

    def test_an_event_of_a_controller_is_seen_as_before(self):
        """The company of the controller's module reads it, another does not."""
        ctrl = self.env["hr.rfid.ctrl"].create(
            {"name": "Yard", "ctrl_id": 9, "webstack_id": self.module.id}
        )
        ctrl.report_sys_ev("Of the controller")
        stranger = self._person("refused_stranger", self.company_2)
        self.assertEqual(len(self._rows(self.guard)), 1)
        self.assertFalse(self._rows(stranger))
        self.assertEqual(self._rows(self.guard).name, "System Event on Test Stack/Yard")

    def test_the_title_names_the_module_and_nothing_else(self):
        """There is no controller: the title read "Test Stack/False"."""
        self._reports("DEAD")
        self.assertEqual(self._rows(self.guard).name, "System Event on Test Stack")

    def test_a_switched_off_module_fills_one_row(self):
        """It reports every minute: one row, with how many times and since when."""
        self.module.active = False
        self._reports()
        row = self._rows()
        self._earlier(row, seconds=60)
        since, last = row.timestamp, row.last_occurrence
        self._reports()
        self._reports()
        self.assertEqual(self._rows(), row)
        self.assertEqual(row.occurrences, 3)
        self.assertEqual(row.timestamp, since)
        self.assertGreaterEqual(row.last_occurrence, last + timedelta(seconds=60))

    def test_a_passage_it_hands_over_is_the_same_refusal(self):
        """The same reason and the same module: the kind of the report, and what
        is in it, make no other row. Not even when the site keeps all reports."""
        self.env["ir.config_parameter"].set_param(
            "hr_rfid.save_webstack_communications", "True"
        )
        self.module.active = False
        self._reports()
        self._reports()
        self._reports(event={"id": 9, "event_n": 3, "card": "0012340001"})
        row = self._rows()
        self.assertEqual(len(row), 1)
        self.assertEqual((row.occurrences, row.event_action), (3, "99"))
        self.assertIn('"heartbeat": 1', row.input_js)

    def test_another_reason_has_its_own_row(self):
        self._reports("DEAD")
        self.module.active = False
        self._reports()
        self._reports()
        self.assertEqual(
            self._rows().mapped(lambda row: (row.error_description, row.occurrences)),
            [(WRONG_KEY, 1), (SWITCHED_OFF, 2)],
        )

    def test_an_event_in_between_makes_no_other_row(self):
        """The real module and one with another key report by turns: the trouble
        is still one row, whatever else is written about the module meanwhile."""
        self._reports("DEAD")
        refused = self._rows()
        self.module.report_sys_ev(
            "Something else",
            sys_ev_dict={"timestamp": fields.Datetime.now() + timedelta(seconds=30)},
        )
        self._reports("DEAD")
        self.assertEqual(len(self._rows()), 2)
        self.assertEqual(refused.occurrences, 2)

    def test_another_module_has_its_own_row(self):
        self._reports("DEAD")
        first = self.module
        self.module = self.module.copy({"serial": "234568", "key": "AB12"})
        self._reports("DEAD")
        self.assertEqual(self._rows().occurrences, 1)
        self.module = first
        self.assertEqual(self._rows().occurrences, 1)

    def test_refused_again_after_a_long_quiet_time_is_a_new_row(self):
        """Nothing was refused for longer than the time within which repeats are
        counted together: what happened before stays as it was written, and the
        new trouble has a row of its own."""
        self._reports("DEAD")
        before = self._rows()
        self._earlier(before, seconds=SYS_EV_DEDUP_WINDOW_SECONDS + 60)
        self._reports("DEAD")
        self.assertEqual(self._rows().mapped("occurrences"), [1, 1])

    def test_other_events_with_other_contents_stay_apart(self):
        """NEGATIVE: only a refusal looks past what the report carries."""
        self.env["ir.config_parameter"].set_param(
            "hr_rfid.save_webstack_communications", "True"
        )
        for number in (1, 2):
            self.module.report_sys_ev(
                "Something else",
                sys_ev_dict={
                    "event_action": "99",
                    "input_js": json.dumps({"number": number}),
                },
            )
        self.assertEqual(self._rows().mapped("occurrences"), [1, 1])

    def test_the_reason_is_in_the_language_of_the_company(self):
        """A module sends no language, and the row is for the people there."""
        self.env["res.lang"]._activate_lang("bg_BG")
        self.module.company_id.partner_id.lang = "bg_BG"
        self._reports("DEAD")
        self.module.active = False
        self._reports()
        self._reports()
        rows = self._rows()
        self.assertEqual(rows.mapped("occurrences"), [1, 2])
        for row in rows:
            self.assertRegex(row.error_description, "[а-я]{4}")
            self.assertNotIn("Webstack", row.error_description)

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
        return event

    def _shown(self, name, today):
        """The events a filter of the screen shows on that day, in UTC."""

        class Today(date):
            @classmethod
            def today(cls):
                return today

        view = self.env.ref("hr_rfid.hr_rfid_sys_ev_view_search")
        chosen = etree.fromstring(view.arch).find(f".//filter[@name='{name}']")
        domain = safe_eval(
            chosen.get("domain"),
            {
                "datetime": SimpleNamespace(date=Today, timedelta=timedelta),
                "context_today": lambda: today,
            },
        )
        return (
            self.env["hr.rfid.event.system"]
            .search([("webstack_id", "=", self.module.id), *domain])
            .mapped("error_description")
        )

    def test_an_event_that_goes_on_is_in_the_period(self):
        """One row is all the repeats of an event: a trouble that began before
        the period and was still there in it belongs to the period too."""
        today = date(2026, 12, 30)  # a Wednesday
        for name, start in (
            ("this_day", datetime.datetime(2026, 12, 30)),
            ("this_week", datetime.datetime(2026, 12, 28)),
            ("this_month", datetime.datetime(2026, 12, 1)),
            ("this_year", datetime.datetime(2026, 1, 1)),
            ("last_week", datetime.datetime(2026, 12, 23)),
            ("last_month", datetime.datetime(2026, 11, 30)),
            ("last_year", datetime.datetime(2025, 12, 30)),
        ):
            with self.subTest(name=name):
                self._rows().unlink()
                just_before = start - timedelta(seconds=1)
                long_before = start - timedelta(days=9)
                next_year = datetime.datetime(2027, 1, 9)
                for says, began, last in (
                    ("ended before", long_before, just_before),
                    ("old, before", just_before, False),
                    ("goes on", long_before, start),
                    ("began in it", start, start),
                    ("old, in it", start, False),
                    ("later", next_year, next_year),
                ):
                    self._event(says, began, last)
                expected = ["goes on", "began in it", "old, in it"]
                if name not in ("this_week", "this_year"):
                    # The other periods have no end.
                    expected.append("later")
                self.assertCountEqual(self._shown(name, today), expected)

    def _today_whatever_the_hour(self):
        """A time that "today" of the screen has at every hour of the night.

        The screen takes the day of the person for the day in UTC, and what
        happens just after midnight there is still of yesterday here.
        """
        return fields.Datetime.now() + timedelta(days=1)

    def test_a_guard_looks_at_the_events_of_a_period(self):
        now = self._today_whatever_the_hour()
        self._event("Still going on", now - timedelta(days=9), now)
        self._event(
            "Ended long ago", now - timedelta(days=40), now - timedelta(days=30)
        )
        self._walk("hr_rfid_the_events_of_a_period_tour")

    def test_a_guard_sees_first_what_still_goes_on(self):
        """A refusal that began yesterday and goes on is above what happened
        today and is over: a list with many events of today does not hide it."""
        now = self._today_whatever_the_hour()
        earlier = now - timedelta(hours=1)
        self._event("Still going on", now - timedelta(days=2), now)
        self._event("Happened once", earlier, earlier)
        self._walk("hr_rfid_the_latest_trouble_is_first_tour")

    def test_a_guard_opens_the_events_and_reads_it(self):
        """The screen opens on the events of today. A module that is refused
        since yesterday is still refused today, so it is there."""
        self.module.active = False
        self._reports()
        row = self._rows()
        row.timestamp = fields.Datetime.now() - timedelta(days=9)
        self._reports()
        self.assertEqual(row.occurrences, 2)
        row.last_occurrence = self._today_whatever_the_hour()
        self._walk("hr_rfid_a_refused_module_is_seen_tour")

    def _walk(self, tour):
        action = self.env.ref("hr_rfid.hr_rfid_event_system_action")
        self.start_tour(f"/web#action={action.id}", tour, login="refused_guard")
