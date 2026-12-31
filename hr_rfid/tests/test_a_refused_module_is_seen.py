# Part of Polimex Modules. See LICENSE file for full copyright and licensing details.
"""A module that is not accepted is seen on the screen of the system events.

A module with another key, or one that is switched off, is refused with every
report it sends. That was written down, but nobody could see it, and a switched
off module wrote a new row every minute.
"""

import json
from datetime import date, timedelta
from types import SimpleNamespace

from odoo import fields
from odoo.tests.common import HttpCase, new_test_user, tagged

from odoo.addons.hr_rfid.models.hr_rfid_event_system import SYS_EV_DEDUP_WINDOW_SECONDS

from .common import RFIDAppCase, domain_of_the_filter

WRONG_KEY = "Webstack key and key in json did not match"
SWITCHED_OFF = "Webstack is not active"


@tagged("post_install", "-at_install", "rfid", "rfid_webstack", "rfid_refused")
class TestARefusedModuleIsSeen(RFIDAppCase, HttpCase):
    def setUp(self):
        super().setUp()
        self.env["res.lang"]._activate_lang("en_US")
        self.env["res.company"].browse(
            [self.test_company_id, self.test_company2_id]
        ).partner_id.lang = "en_US"
        self.module = self.test_webstack_10_3_id
        self.module.key = "AB12"
        self.counter = 0
        self.guard = self._person("refused_guard", self.test_company_id)

    def _person(self, login, company_id):
        """Somebody with the fewest rights that open the system events."""
        return new_test_user(
            self.env,
            login,
            "base.group_user,hr_rfid.hr_rfid_group_viewer",
            company_id=company_id,
            company_ids=[(6, 0, [company_id])],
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
        self.env["base"].flush()
        response = self.url_open(
            self.app_url,
            data=json.dumps(body),
            timeout=20,
            headers={"Content-Type": "application/json"},
        )
        self.env["base"].invalidate_cache()
        return response

    def _rows(self, user=None):
        events = self.env["hr.rfid.event.system"].with_user(user or self.env.user)
        return events.search([("webstack_id", "=", self.module.id)], order="id")

    def _earlier(self, row, **ago):
        for name in ("timestamp", "last_occurrence"):
            row[name] -= timedelta(**ago)
        self.env["base"].flush()

    def test_the_people_of_its_company_see_why_it_is_refused(self):
        for key, active, says in (
            ("DEAD", True, WRONG_KEY),
            ("AB12", False, SWITCHED_OFF),
        ):
            with self.subTest(says=says):
                self._rows().unlink()
                self.module.active = active
                self.assertEqual(self._reports(key).status_code, 400)
                seen = self._rows(self.guard)
                self.assertEqual(seen.mapped("error_description"), [says])
                self.assertEqual(seen.webstack_id.id, self.module.id)

    def test_a_module_of_another_company_stays_hidden(self):
        """NEGATIVE: only its own company reads about it."""
        self._reports("DEAD")
        stranger = self._person("refused_stranger", self.test_company2_id)
        self.assertEqual(len(self._rows()), 1)
        self.assertFalse(self._rows(stranger))

    def test_a_module_nobody_described_is_refused_and_leaves_nothing(self):
        """In a cloud of many companies modules are added by hand. One that is
        described at no company is refused with whatever it reports: it is not
        added, and nobody reads about a module that is not theirs."""
        settings = self.env["ir.config_parameter"].sudo()
        everything = self.env["hr.rfid.event.system"].sudo()
        modules = self.env["hr.rfid.webstack"].with_context(active_test=False)
        # The person switches the automatic adding off in the settings, and Odoo
        # removes the parameter of a setting that is off.
        for switched_off in ("False", False):
            settings.set_param("hr_rfid.save_new_webstacks", switched_off)
            before = (everything.search([]), modules.search([]))
            self.module = SimpleNamespace(serial="999901")
            for report in (
                {},
                {"event": {"id": 9, "event_n": 3, "card": "0012340001"}},
                {"response": {"id": 9, "c": "F0", "e": 0, "d": ""}},
            ):
                with self.subTest(switched_off=switched_off, report=report):
                    self.assertEqual(self._reports(**report).status_code, 400)
                    self.assertEqual(
                        (everything.search([]), modules.search([])), before
                    )

    def test_modules_are_not_added_by_themselves_unless_it_is_chosen(self):
        """What the settings show while nobody has chosen: the adding by hand."""
        self.env["ir.config_parameter"].sudo().set_param(
            "hr_rfid.save_new_webstacks", False
        )
        chosen = self.env["res.config.settings"].default_get(["save_new_webstacks"])
        self.assertFalse(chosen["save_new_webstacks"])

    def test_an_event_of_a_controller_is_seen_as_before(self):
        """The company of the controller's module reads it, another does not."""
        ctrl = self.env["hr.rfid.ctrl"].create(
            {"name": "Yard", "ctrl_id": 9, "webstack_id": self.module.id}
        )
        ctrl.report_sys_ev("Of the controller")
        stranger = self._person("refused_stranger", self.test_company2_id)
        self.assertEqual(len(self._rows(self.guard)), 1)
        self.assertFalse(self._rows(stranger))

    def test_the_title_names_the_module_and_nothing_else(self):
        """There is no controller: the title read "Test Stack/False"."""
        self._reports("DEAD")
        self.assertEqual(
            self._rows(self.guard).name, "System Event on %s" % self.module.name
        )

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
        self.env.ref("base.module_hr_rfid")._update_translations("bg_BG")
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
        view = self.env.ref("hr_rfid.hr_rfid_sys_ev_view_search")
        domain = domain_of_the_filter(view, name, today)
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
        for day in range(7):
            today = date(2026, 12, 28) + timedelta(days=day)
            with self.subTest(today=today):
                self.assertCountEqual(
                    self._shown("filter_last_week", today),
                    ["last", "until last", "old, last", "goes on"],
                )
                self.assertCountEqual(
                    self._shown("filter_this_week", today),
                    ["goes on", "this", "old, this"],
                )
                # The other lists: last week is over when this Monday begins.
                for view, name, field in (
                    ("hr_rfid_user_ev_view_search", "filter_last_week", "event_time"),
                    (
                        "hr_rfid_ctrl_th_log_search_view",
                        "filter_last_week",
                        "event_time",
                    ),
                    ("hr_rfid_command_view_search", "last_week", "create_date"),
                ):
                    self.assertEqual(
                        domain_of_the_filter(
                            self.env.ref(f"hr_rfid.{view}"), name, today
                        ),
                        [
                            (field, ">=", "2026-12-21 00:00:00"),
                            (field, "<", "2026-12-28 00:00:00"),
                        ],
                        view,
                    )

    def _walk(self, tour):
        action = self.env.ref("hr_rfid.hr_rfid_event_system_action")
        self.start_tour(f"/web#action={action.id}", tour, login="refused_guard")

    def test_a_guard_looks_at_the_events_of_a_week(self):
        now = fields.Datetime.now()
        self._event("Still going on", now - timedelta(days=9), now)
        self._event(
            "Ended long ago", now - timedelta(days=40), now - timedelta(days=30)
        )
        self._walk("hr_rfid_the_events_of_a_week_tour")

    def test_an_old_module_reports_without_an_envelope(self):
        """An old module sends its report bare, with no "jsonrpc" around it."""
        self.module.updated_at = before = fields.Datetime.now() - timedelta(hours=1)
        answer = self._reports()
        self.assertNotIn("jsonrpc", json.loads(answer.request.body))
        self.assertEqual(answer.status_code, 200)
        self.assertNotIn("jsonrpc", answer.text)
        self.assertGreater(self.module.updated_at, before)
        self.assertFalse(self._rows())
        self.assertEqual(self._reports("DEAD").status_code, 400)
        self.assertEqual(self._rows().mapped("error_description"), [WRONG_KEY])

    def test_a_guard_reads_a_refusal_that_goes_on_first(self):
        """It began days ago and is repeated now: it is above what happened
        once today."""
        now = fields.Datetime.now()
        self._event("Refused since last week", now - timedelta(days=9), now)
        a_minute_ago = now - timedelta(minutes=1)
        self._event("Happened once today", a_minute_ago, a_minute_ago)
        self._walk("hr_rfid_a_refusal_that_goes_on_is_first_tour")

    def test_a_guard_opens_the_events_and_reads_it(self):
        """The screen opens on the events of today. A module that is refused
        since yesterday is still refused today, so it is there."""
        self.module.active = False
        self._reports()
        row = self._rows()
        row.timestamp = fields.Datetime.now() - timedelta(days=9)
        self._reports()
        self.assertEqual(row.occurrences, 2)
        self._walk("hr_rfid_a_refused_module_is_seen_tour")
