# Part of Polimex Modules. See LICENSE file for full copyright and licensing details.
"""A module that is not accepted is seen on the screen of the system events.

A module with another key, or one that is switched off, is refused with every
report it sends. Each report made a row of its own, every minute, and buried
everything else that happened that day.
"""

import json
from datetime import timedelta

from lxml import etree

from odoo import fields
from odoo.tests.common import new_test_user, tagged

from odoo.addons.hr_rfid.models.hr_rfid_event_system import SYS_EV_DEDUP_WINDOW_SECONDS

from .test_a_module_reports_and_is_answered import ConversationCase

WRONG_KEY = "Webstack key and key in json did not match"
SWITCHED_OFF = "Webstack is not active"
EVENTS = "/odoo/action-hr_rfid.hr_rfid_event_system_action"


class RefusedModuleCase(ConversationCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.guard = cls._person("refused_guard", cls.env.company)

    @classmethod
    def _person(cls, login, company):
        """Somebody with the fewest rights that open the system events."""
        return new_test_user(
            cls.env,
            login,
            "base.group_user,hr_rfid.hr_rfid_group_viewer",
            company_id=company.id,
            company_ids=[(6, 0, company.ids)],
            lang="en_US",
            tz="Europe/Sofia",
        )

    def _rows(self, user=None, module=None):
        events = self.SystemEvent.with_user(user or self.env.user)
        return events.search(
            [("webstack_id", "=", (module or self.new).id)], order="id"
        )

    def _earlier(self, row, **ago):
        for name in ("timestamp", "last_occurrence"):
            row[name] -= timedelta(**ago)
        self.env.flush_all()

    def _keep_all_reports(self):
        self.env["ir.config_parameter"].set_param(
            "hr_rfid.save_webstack_communications", "True"
        )


@tagged("post_install", "-at_install", "rfid", "rfid_webstack", "rfid_refused")
class TestARefusedModuleIsSeen(RefusedModuleCase):
    def test_the_people_of_its_company_see_why_it_is_refused(self):
        for key, active, says in (
            ("DEAD", True, WRONG_KEY),
            (None, False, SWITCHED_OFF),
        ):
            with self.subTest(says=says):
                self._rows().unlink()
                self.new.active = active
                self.assertEqual(self.heartbeat(self.new, key=key).told["status"], 400)
                seen = self._rows(self.guard)
                self.assertEqual(seen.mapped("error_description"), [says])
                self.assertEqual(seen.webstack_id.id, self.new.id)

    def test_a_module_of_another_company_stays_hidden(self):
        """NEGATIVE: only its own company reads about it."""
        self.heartbeat(self.new, key="DEAD")
        elsewhere = self.env["res.company"].create({"name": "Elsewhere"})
        self.assertEqual(len(self._rows()), 1)
        self.assertFalse(self._rows(self._person("refused_stranger", elsewhere)))

    def test_a_switched_off_module_fills_one_row(self):
        """It reports every minute: one row, with how many times and since when."""
        for module in (self.new, self.old):
            with self.subTest(module=module.name):
                module.active = False
                # An old module is told with the status of the page.
                self.heartbeat(module, expect_failure=True)
                row = self._rows(module=module)
                self._earlier(row, seconds=60)
                since, last = row.timestamp, row.last_occurrence
                self.heartbeat(module, expect_failure=True)
                self.heartbeat(module, expect_failure=True)
                self.assertEqual(self._rows(module=module), row)
                self.assertEqual(row.occurrences, 3)
                self.assertEqual(row.timestamp, since)
                self.assertGreaterEqual(
                    row.last_occurrence, last + timedelta(seconds=60)
                )

    def test_a_passage_it_hands_over_is_the_same_refusal(self):
        """The same reason and the same module: the kind of the report, what is
        in it and when that happened make no other row. Not even when the site
        keeps all reports."""
        self._keep_all_reports()
        self.new.active = False
        self.say(self.new, {"FW": "1.99", "heartbeat": 1})
        self.say(self.new, {"FW": "1.99", "heartbeat": 2})
        self.passage(self.new_ctrl, 1, when=fields.Datetime.now() - timedelta(days=2))
        row = self._rows()
        self.assertEqual(len(row), 1)
        self.assertEqual((row.occurrences, row.event_action), (3, "99"))
        self.assertGreater(row.timestamp, fields.Datetime.now() - timedelta(hours=1))
        self.assertIn('"heartbeat": 1', row.input_js)

    def test_another_reason_has_its_own_row(self):
        self.heartbeat(self.new, key="DEAD")
        self.new.active = False
        self.heartbeat(self.new)
        self.heartbeat(self.new)
        self.assertEqual(
            self._rows().mapped(lambda row: (row.error_description, row.occurrences)),
            [(WRONG_KEY, 1), (SWITCHED_OFF, 2)],
        )

    def test_another_module_has_its_own_row(self):
        for module in (self.new, self.old):
            self.heartbeat(module, key="DEAD", expect_failure=True)
        for module in (self.new, self.old):
            self.assertEqual(self._rows(module=module).occurrences, 1)

    def test_refused_again_after_a_long_quiet_time_is_a_new_row(self):
        """Nothing was refused for longer than the time within which repeats are
        counted together: what happened before stays as it was written, and the
        new trouble has a row of its own."""
        self.heartbeat(self.new, key="DEAD")
        self._earlier(self._rows(), seconds=SYS_EV_DEDUP_WINDOW_SECONDS + 60)
        self.heartbeat(self.new, key="DEAD")
        self.assertEqual(self._rows().mapped("occurrences"), [1, 1])

    def test_other_events_with_other_contents_stay_apart(self):
        """NEGATIVE: only a refusal looks past what the report carries."""
        self._keep_all_reports()
        for number in (1, 2):
            self.new.report_sys_ev(
                "Something else",
                sys_ev_dict={
                    "event_action": "99",
                    "input_js": json.dumps({"number": number}),
                },
            )
        self.assertEqual(self._rows().mapped("occurrences"), [1, 1])

    def test_what_goes_on_is_above_what_began_later_and_ended(self):
        """A module is refused since yesterday, and still is: it is above an
        event of this morning. A row of an old version, or a brought over one,
        may not say when it was last: it does not push the new ones down."""
        now = fields.Datetime.now()
        went_on, this_morning, old = self.SystemEvent.create(
            [
                {
                    "webstack_id": self.new.id,
                    "error_description": says,
                    "timestamp": now - began,
                    "last_occurrence": now - last,
                }
                for says, began, last in (
                    ("Went on", timedelta(days=1), timedelta()),
                    ("This morning", timedelta(hours=2), timedelta(hours=2)),
                    ("Old", timedelta(days=3000), timedelta(days=3000)),
                )
            ]
        )
        old.last_occurrence = False
        events = self.SystemEvent.with_user(self.guard)
        arch = events.get_view(
            self.env.ref("hr_rfid.hr_rfid_sys_ev_view_list").id, "list"
        )["arch"]
        order = etree.fromstring(arch).get("default_order")
        shown = events.search([("webstack_id", "=", self.new.id)], order=order)
        self.assertEqual(shown.ids, (went_on | this_morning | old).ids)
        # NEGATIVE: whoever asks for the empty ones first gets them first.
        asked = events.search(
            [("webstack_id", "=", self.new.id)],
            order="last_occurrence desc nulls first",
        )
        self.assertEqual(asked.ids, (old | went_on | this_morning).ids)

    def test_the_reason_is_in_the_language_of_the_company(self):
        """A module sends no language, and the row is for the people there."""
        self.env["res.lang"]._activate_lang("bg_BG")
        self.new.company_id.partner_id.lang = "bg_BG"
        self.heartbeat(self.new, key="DEAD")
        self.new.active = False
        self.heartbeat(self.new)
        self.heartbeat(self.new)
        rows = self._rows()
        self.assertEqual(rows.mapped("occurrences"), [1, 2])
        for row in rows:
            self.assertRegex(row.error_description, "[а-я]{4}")
            self.assertNotIn("Webstack", row.error_description)


@tagged("post_install", "-at_install", "rfid", "rfid_refused", "rfid_tour")
class TestAGuardReadsWhyAModuleIsRefused(RefusedModuleCase):
    _registry_readonly_enabled = False

    def test_a_guard_opens_the_events_and_reads_it(self):
        """The screen opens on the events of today. A module that is refused
        since yesterday is still refused today, so it is there."""
        self.new.name = "Test Stack"
        self.new.active = False
        self.heartbeat(self.new)
        row = self._rows()
        row.timestamp = fields.Datetime.now() - timedelta(days=9)
        self.heartbeat(self.new)
        self.assertEqual(row.occurrences, 2)
        self.old.name = "Side Stack"
        self.SystemEvent.create(
            {
                "webstack_id": self.old.id,
                "error_description": "Began later and ended",
                "timestamp": row.last_occurrence - timedelta(seconds=1),
            }
        )
        self.start_tour(
            EVENTS, "hr_rfid_a_refused_module_is_seen_tour", login="refused_guard"
        )

    def test_a_guard_looks_at_the_events_of_a_week(self):
        now = fields.Datetime.now()
        for says, began, last in (
            ("Still going on", now - timedelta(days=9), now),
            ("Ended long ago", now - timedelta(days=40), now - timedelta(days=30)),
        ):
            self.SystemEvent.create(
                {
                    "webstack_id": self.new.id,
                    "error_description": says,
                    "timestamp": began,
                    "last_occurrence": last,
                }
            )
        self.start_tour(
            EVENTS, "hr_rfid_the_events_of_a_week_tour", login="refused_guard"
        )
