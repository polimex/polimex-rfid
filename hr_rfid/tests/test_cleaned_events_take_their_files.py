"""Events that are cleaned up take their files with them.

A camera's snapshot of a passage is a file attached to the event. Old events
are deleted straight in the database, and their files used to stay: the
setting "Event life time" removed the events and freed no place on the disk.

- the clean-up of old events removes their files and leaves the files of the
  events it keeps;
- files left behind by clean-ups of before are found and removed, and the
  files of events that are still here are not touched.
"""

from datetime import timedelta
from unittest.mock import patch

from psycopg2 import sql

from odoo import fields
from odoo.tests import tagged
from odoo.tests.common import TransactionCase


@tagged("post_install", "-at_install", "rfid_events", "rfid_event_files")
class TestCleanedEventsTakeTheirFiles(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        company = cls.env.ref("base.main_company")
        company.event_lifetime = 30
        cls.webstack = cls.env["hr.rfid.webstack"].create(
            {
                "name": "Files WS",
                "serial": "880077",
                "key": "1234",
                "hw_version": "100.1",
                "version": "1.44",
                "active": True,
                "tz": "Europe/Sofia",
                "company_id": company.id,
            }
        )
        cls.ctrl = cls.env["hr.rfid.ctrl"].create(
            {
                "name": "Files CTRL",
                "ctrl_id": 7,
                "serial_number": "8877",
                "webstack_id": cls.webstack.id,
                "hw_version": "9",
                "sw_version": "740",
                "max_cards_count": 100,
                "max_events_count": 100,
                "readers": 2,
                "mode": 2,
                "inputs": 0,
                "outputs": 0,
                "input_states": 0,
                "output_states": 0,
                "alarm_lines": 0,
                "io_table_lines": 0,
                "io_table": "",
            }
        )
        cls.reader = cls.env["hr.rfid.reader"].create(
            {
                "name": "Files R1",
                "number": 1,
                "reader_type": "0",
                "controller_id": cls.ctrl.id,
            }
        )
        cls.old = fields.Datetime.now() - timedelta(days=40)
        cls.recent = fields.Datetime.now() - timedelta(days=2)

    def setUp(self):
        super().setUp()
        # The clean-up commits after every batch; a test may not.
        commit = patch.object(self.env.cr, "commit", self.env.flush_all)
        commit.start()
        self.addCleanup(commit.stop)

    def _system_event(self, when):
        return self.env["hr.rfid.event.system"].create(
            {
                "webstack_id": self.webstack.id,
                "timestamp": when,
                "error_description": "a camera saw something",
            }
        )

    def _user_event(self, when):
        return self.env["hr.rfid.event.user"].create(
            {"reader_id": self.reader.id, "event_time": when, "event_action": "1"}
        )

    def _file_of(self, event, field=False):
        return self.env["ir.attachment"].create(
            {
                "name": "snapshot",
                "res_model": event._name,
                "res_id": event.id,
                "res_field": field,
                "raw": b"a file of event %d %s" % (event.id, str(field).encode()),
            }
        )

    def _cleaned(self, make, gc):
        old, recent = make(self.old), make(self.recent)
        old_files = self._file_of(old, "snapshot") + self._file_of(old)
        recent_file = self._file_of(recent, "snapshot")
        self.env.flush_all()

        getattr(old.browse(), gc)()

        self.assertFalse(old.exists(), "the old event was to be cleaned up")
        self.assertTrue(recent.exists(), "the recent event was to stay")
        self.assertFalse(
            old_files.exists(), "the files of a cleaned-up event stayed behind"
        )
        self.assertTrue(
            recent_file.exists(), "the file of an event that stays was removed"
        )

    def test_old_system_events_take_their_files(self):
        self._cleaned(self._system_event, "_gc_events_life")

    def test_old_passages_take_their_files(self):
        self._cleaned(self._user_event, "_gc_user_events_life")

    def _left_behind(self, make):
        gone, here = make(self.recent), make(self.recent)
        orphans = self._file_of(gone, "snapshot") + self._file_of(gone)
        kept = self._file_of(here, "snapshot")
        self.env.flush_all()
        # As the clean-up of before did: the event goes, its files do not.
        self.env.cr.execute(
            sql.SQL("DELETE FROM {} WHERE id = %s").format(sql.Identifier(gone._table)),
            [gone.id],
        )
        self.env.invalidate_all()
        self.assertTrue(orphans.exists(), "the test needs files left behind")

        removed, more = gone.browse()._gc_files_of_deleted_events()

        self.assertEqual((removed, more), (2, False))
        self.assertFalse(orphans.exists())
        self.assertTrue(kept.exists(), "the file of an event that is here was removed")

    def test_files_left_by_deleted_system_events_are_removed(self):
        self._left_behind(self._system_event)

    def test_files_left_by_deleted_passages_are_removed(self):
        self._left_behind(self._user_event)
