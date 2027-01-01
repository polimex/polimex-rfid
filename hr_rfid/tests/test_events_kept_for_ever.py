# Copyright 2026 Polimex Holding Ltd.
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
"""How long events are kept: 0 or an emptied field keeps them all.

The field is a number and is never "not set": 0 meant "older than now", and
the clean-up of that night deleted every event the company had.
"""

from datetime import timedelta
from unittest.mock import patch

from odoo import fields
from odoo.exceptions import ValidationError
from odoo.tests import HttpCase, new_test_user, tagged

from odoo.addons.hr_rfid.tests.hardware import one_door


@tagged("post_install", "-at_install", "rfid", "rfid_event_lifetime")
class TestEventsKeptForEver(HttpCase):
    _registry_readonly_enabled = False

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env["res.lang"]._activate_lang("en_US")
        cls.company = cls.env.company
        cls.door, cls.reader, _out = one_door(cls.env, "Kept", 7306, 10)
        cls.module = cls.door.controller_id.webstack_id

    def setUp(self):
        super().setUp()
        # The clean-up commits after every batch; a test may not.
        commit = patch.object(self.env.cr, "commit", self.env.flush_all)
        commit.start()
        self.addCleanup(commit.stop)

    def _old_records(self, days=4000):
        when = fields.Datetime.now() - timedelta(days=days)
        exchange = self.env["hr.rfid.barcode.exchange"].create(
            {"webstack_id": self.module.id, "received_at": when}
        )
        return [
            self.env["hr.rfid.event.user"].create(
                {
                    "door_id": self.door.id,
                    "reader_id": self.reader.id,
                    "event_time": when,
                    "event_action": "2",
                }
            ),
            self.env["hr.rfid.event.system"].create(
                {
                    "webstack_id": self.module.id,
                    "timestamp": when,
                    "event_action": "30",
                }
            ),
            exchange,
        ]

    def _clean_up(self):
        self.env.flush_all()
        self.env["hr.rfid.event.user"]._gc_user_events_life()
        self.env["hr.rfid.event.system"]._gc_events_life()
        self.env["hr.rfid.barcode.exchange"]._gc_barcode_exchanges()
        self.env.invalidate_all()

    def _left(self, records):
        return [record._name for record in records if record.exists()]

    def test_nothing_is_deleted_without_a_number_of_days(self):
        # The last one is more days than there are in the calendar.
        for days in (0, False, 9_999_999):
            self.company.event_lifetime = days
            records = self._old_records()

            self._clean_up()

            self.assertEqual(
                self._left(records), [record._name for record in records], days
            )

    def test_a_negative_number_left_from_before_deletes_nothing(self):
        self.env.flush_all()
        self.env.cr.execute(
            "UPDATE res_company SET event_lifetime = -5 WHERE id = %s",
            [self.company.id],
        )
        self.env.invalidate_all()
        records = self._old_records()

        self._clean_up()

        self.assertEqual(len(self._left(records)), 3)

    def test_an_empty_column_deletes_nothing(self):
        self.env.flush_all()
        self.env.cr.execute(
            "UPDATE res_company SET event_lifetime = NULL WHERE id = %s",
            [self.company.id],
        )
        self.env.invalidate_all()
        records = self._old_records()

        self._clean_up()

        self.assertEqual(len(self._left(records)), 3)

    def test_the_events_of_an_archived_company_go_too(self):
        closed = self.env["res.company"].create(
            {"name": "Closed Shop", "event_lifetime": 30}
        )
        self.module.company_id = closed
        closed.active = False
        old, recent = self._old_records(31), self._old_records(29)

        self._clean_up()

        self.assertFalse(self._left(old))
        self.assertEqual(len(self._left(recent)), 3)

    def test_the_events_of_no_company_go_by_the_days_of_a_new_one(self):
        self.module.company_id = False
        old, recent = self._old_records(366), self._old_records(364)

        self._clean_up()

        self.assertFalse(self._left(old))
        self.assertEqual(len(self._left(recent)), 3)

    def test_the_events_of_no_module_stay(self):
        """Those of a camera: their company is the camera's, not known here."""
        old = self._old_records(4000)
        old[0].reader_id = self.env["hr.rfid.reader"].create(
            {"name": "Plate", "number": 1, "reader_type": "0"}
        )
        old[1].webstack_id = False

        self._clean_up()

        self.assertEqual(len(self._left(old[:2])), 2)

    def test_with_a_number_of_days_the_older_ones_go(self):
        self.company.event_lifetime = 30
        old, recent = self._old_records(31), self._old_records(29)

        self._clean_up()

        self.assertFalse(self._left(old))
        self.assertEqual(len(self._left(recent)), 3)

    def test_what_belongs_to_no_company_goes_by_the_value_of_a_new_one(self):
        self.company.event_lifetime = 0
        exchange = self._old_records()[2]
        self.env.flush_all()
        self.env.cr.execute(
            "UPDATE hr_rfid_barcode_exchange SET company_id = NULL WHERE id = %s",
            [exchange.id],
        )
        self.env.invalidate_all()

        self._clean_up()

        self.assertFalse(exchange.exists())

    def test_a_negative_number_is_refused(self):
        with self.assertRaises(ValidationError) as caught:
            self.company.event_lifetime = -1
        self.assertIn("0 to keep", str(caught.exception))

    def test_the_settings_refuse_a_negative_number_and_take_zero(self):
        self.company.event_lifetime = 365
        new_test_user(
            self.env,
            login="lifetime_manager",
            groups="base.group_system,hr_rfid.hr_rfid_group_manager",
            lang="en_US",
        )

        self.start_tour(
            "/odoo/settings", "hr_rfid_event_lifetime_tour", login="lifetime_manager"
        )

        self.env.invalidate_all()
        self.assertEqual(self.company.event_lifetime, 0)
