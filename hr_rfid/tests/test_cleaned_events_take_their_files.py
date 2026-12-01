"""Events that are cleaned up take their files with them.

A camera's snapshot of a passage is a file attached to the event. Old events
are deleted straight in the database, and for years their files stayed: the
setting "Event life time" removed the events and freed no place on the disk.
A site with number-plate cameras filled its disk that way.

What is promised here:

- the clean-up of old events removes their files, and leaves the files of
  the events it keeps;
- files left behind by clean-ups of before are found and removed, and the
  files of events that are still here are not touched.
"""

from datetime import timedelta
from unittest.mock import patch

from psycopg2 import sql

from odoo import fields
from odoo.tests.common import HttpCase, tagged

from odoo.addons.hr_rfid.tests.controller import RFIDController


@tagged("standard", "at_install", "rfid", "rfid_events", "rfid_event_files")
class TestCleanedEventsTakeTheirFiles(RFIDController, HttpCase):
    _registry_readonly_enabled = False

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env["res.company"].browse(cls.test_company_id)
        cls.company.event_lifetime = 30
        cls.module = cls.test_webstack_10_3_id
        cls.old = fields.Datetime.now() - timedelta(days=40)
        cls.recent = fields.Datetime.now() - timedelta(days=2)

    def setUp(self):
        super().setUp()
        self._add_iCon110()
        self.reader = self.env["hr.rfid.reader"].search(
            [("controller_id.webstack_id", "=", self.module.id)], limit=1
        )
        self.assertTrue(self.reader, "the fixture gave no reader")
        # The clean-up commits after every batch; a test may not.
        commit = patch.object(self.env.cr, "commit", self.env.flush_all)
        commit.start()
        self.addCleanup(commit.stop)

    def _system_event(self, when):
        return self.env["hr.rfid.event.system"].create(
            {
                "webstack_id": self.module.id,
                "timestamp": when,
                "error_description": "a camera saw something",
            }
        )

    def _user_event(self, when):
        return self.env["hr.rfid.event.user"].create(
            {
                "reader_id": self.reader.id,
                "door_id": self.reader.door_id.id,
                "event_time": when,
                "event_action": "1",
            }
        )

    def _snapshot_of(self, event):
        """A file as a camera's snapshot is kept: the file of a field."""
        return self.env["ir.attachment"].create(
            {
                "name": "snapshot",
                "res_model": event._name,
                "res_id": event.id,
                "res_field": "snapshot",
                "raw": b"a picture of the passage %d" % event.id,
            }
        )

    def _plain_file_of(self, event):
        return self.env["ir.attachment"].create(
            {
                "name": "a note",
                "res_model": event._name,
                "res_id": event.id,
                "raw": b"a file somebody attached %d" % event.id,
            }
        )

    def _cleaned(self, model, gc):
        make = (
            self._system_event if model == "hr.rfid.event.system" else self._user_event
        )
        old, recent = make(self.old), make(self.recent)
        old_files = self._snapshot_of(old) + self._plain_file_of(old)
        recent_file = self._snapshot_of(recent)
        self.env.flush_all()

        getattr(self.env[model], gc)()

        self.assertFalse(old.exists(), "the old event was to be cleaned up")
        self.assertTrue(recent.exists(), "the recent event was to stay")
        self.assertFalse(
            old_files.exists(), "the files of a cleaned-up event stayed behind"
        )
        self.assertTrue(
            recent_file.exists(), "the file of an event that stays was removed"
        )

    def test_old_system_events_take_their_files(self):
        self._cleaned("hr.rfid.event.system", "_gc_events_life")

    def test_old_passages_take_their_files(self):
        self._cleaned("hr.rfid.event.user", "_gc_user_events_life")

    def _left_behind(self, model, table, make):
        gone, here = make(self.recent), make(self.recent)
        orphans = self._snapshot_of(gone) + self._plain_file_of(gone)
        kept = self._snapshot_of(here)
        self.env.flush_all()
        # As the clean-up of before did: the event goes, its files do not.
        self.env.cr.execute(
            sql.SQL("DELETE FROM {} WHERE id = %s").format(sql.Identifier(table)),
            [gone.id],
        )
        self.env.invalidate_all()
        self.assertTrue(orphans.exists(), "the test needs files left behind")

        removed, more = self.env[model]._gc_files_of_deleted_events()

        self.assertEqual(removed, 2)
        self.assertFalse(more)
        self.assertFalse(orphans.exists(), "files of a deleted event are still here")
        self.assertTrue(kept.exists(), "the file of an event that is here was removed")

    def test_files_left_by_deleted_system_events_are_removed(self):
        self._left_behind(
            "hr.rfid.event.system", "hr_rfid_event_system", self._system_event
        )

    def test_files_left_by_deleted_passages_are_removed(self):
        self._left_behind("hr.rfid.event.user", "hr_rfid_event_user", self._user_event)

    def test_a_sweep_that_reaches_its_limit_asks_to_be_called_again(self):
        gone = self._system_event(self.recent)
        files = self._snapshot_of(gone) + self._plain_file_of(gone)
        self.env.flush_all()
        self.env.cr.execute("DELETE FROM hr_rfid_event_system WHERE id = %s", [gone.id])
        self.env.invalidate_all()

        with (
            patch("odoo.addons.hr_rfid.models.event_attachments.ORPHANS_PER_BATCH", 1),
            patch(
                "odoo.addons.hr_rfid.models.event_attachments.ORPHAN_BATCHES_PER_SWEEP",
                1,
            ),
        ):
            removed, more = self.env[
                "hr.rfid.event.system"
            ]._gc_files_of_deleted_events()

        self.assertEqual((removed, more), (1, True))
        self.assertEqual(len(files.exists()), 1)
