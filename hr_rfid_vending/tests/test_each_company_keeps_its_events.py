# Copyright 2026 Polimex Holding Ltd.
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
"""Old events are deleted by the term of the company whose they are."""

from datetime import timedelta
from unittest.mock import patch

from odoo import fields
from odoo.tests.common import TransactionCase, tagged


@tagged("post_install", "-at_install", "rfid", "rfid_vending")
class TestEachCompanyKeepsItsEvents(TransactionCase):
    def setUp(self):
        super().setUp()
        self.now = fields.Datetime.now()
        self.machines = {}
        for number, (name, days) in enumerate(
            (("Short", 10), ("Long", 365), ("Nobody", 0)), start=1
        ):
            company = self.env["res.company"].create({"name": name})
            company.event_lifetime = days or 365
            module = self.env["hr.rfid.webstack"].create(
                {
                    "name": name,
                    "serial": "47032%d" % number,
                    "tz": "UTC",
                    "company_id": company.id,
                }
            )
            machine = self.env["hr.rfid.ctrl"].create(
                {
                    "name": name,
                    "ctrl_id": 1,
                    "webstack_id": module.id,
                    "hw_version": "16",
                }
            )
            self.env["hr.rfid.reader"].create(
                {
                    "name": name,
                    "number": 1,
                    "reader_type": "0",
                    "controller_id": machine.id,
                }
            )
            self.machines[name] = machine
            module.company_id = company if days else False

    def _event(self, model, name, days, **values):
        machine = self.machines[name]
        when = self.now - timedelta(days=days)
        by_model = {
            "hr.rfid.event.system": {
                "webstack_id": machine.webstack_id.id,
                "timestamp": when,
                "error_description": "%s %s" % (name, days),
            },
            "hr.rfid.event.user": {
                "ctrl_addr": 1,
                "reader_id": machine.reader_ids.id,
                "event_time": when,
                "event_action": "1",
            },
            "hr.rfid.vending.event": {
                "ctrl_addr": 1,
                "controller_id": machine.id,
                "reader_id": machine.reader_ids.id,
                "event_time": when,
                "event_action": "47",
            },
        }
        return self.env[model].create({**by_model[model], **values})

    def _clean(self, model, method):
        self.env.flush_all()
        with patch.object(self.env.cr, "commit"):
            getattr(self.env[model], method)()
        self.env.invalidate_all()

    def test_only_what_is_old_for_its_own_company_goes(self):
        for model, method in (
            ("hr.rfid.event.system", "_gc_events_life"),
            ("hr.rfid.event.user", "_gc_user_events_life"),
            ("hr.rfid.vending.event", "_gc_delete_old_vending_events"),
        ):
            with self.subTest(model=model):
                gone = (
                    self._event(model, "Short", 30)
                    + self._event(model, "Long", 400)
                    + self._event(model, "Nobody", 400)
                )
                kept = (
                    self._event(model, "Short", 5)
                    + self._event(model, "Long", 30)
                    + self._event(model, "Nobody", 30)
                )
                self._clean(model, method)
                self.assertFalse(gone.exists())
                self.assertEqual(kept.exists(), kept)

    def test_no_number_of_days_keeps_all_events(self):
        for model, method in (
            ("hr.rfid.event.system", "_gc_events_life"),
            ("hr.rfid.event.user", "_gc_user_events_life"),
            ("hr.rfid.vending.event", "_gc_delete_old_vending_events"),
        ):
            with self.subTest(model=model):
                row = self._event(model, "Short", 4000)
                self.machines["Short"].webstack_id.company_id.event_lifetime = 0
                self._clean(model, method)
                self.assertTrue(row.exists())

    def test_an_archived_company_keeps_its_events_no_longer_than_the_others(self):
        old = self._event("hr.rfid.event.system", "Short", 30)
        old.webstack_id.company_id.active = False
        self._clean("hr.rfid.event.system", "_gc_events_life")
        self.assertFalse(old.exists())

    def test_a_row_of_no_module_stays(self):
        """Nobody can say whose it is, nor for how long it is kept."""
        row = self._event("hr.rfid.event.system", "Nobody", 4000, webstack_id=False)
        self._clean("hr.rfid.event.system", "_gc_events_life")
        self.assertTrue(row.exists())

    def test_a_row_that_still_repeats_stays(self):
        model = "hr.rfid.event.system"
        row = self._event(model, "Short", 30, last_occurrence=self.now)
        self._clean(model, "_gc_events_life")
        self.assertTrue(row.exists())

    def test_more_than_a_thousand_old_events_go_in_one_night(self):
        reader = self.machines["Short"].reader_ids
        rows = self.env["hr.rfid.event.user"].create(
            [
                {
                    "ctrl_addr": 1,
                    "reader_id": reader.id,
                    "event_time": self.now - timedelta(days=30),
                    "event_action": "1",
                }
                for _number in range(1001)
            ]
        )
        self._clean("hr.rfid.event.user", "_gc_user_events_life")
        self.assertFalse(rows.exists())
