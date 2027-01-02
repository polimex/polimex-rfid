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
from psycopg2.errors import SerializationFailure

from odoo import fields
from odoo.tests.common import HttpCase, tagged

from odoo.addons.hr_rfid.models.event_cleanup import unlink_correspondence_of
from odoo.addons.hr_rfid.tests.controller import RFIDController


@tagged(
    "standard", "post_install", "-at_install", "rfid", "rfid_events", "rfid_event_files"
)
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

    def _messages_of_events_long_gone(self, count):
        return self.env["mail.message"].create(
            [
                {
                    "model": "hr.rfid.event.user",
                    "res_id": 2_000_000_000 + number,
                    # Else it is looked for in the company of the event.
                    "reply_to": "guard@example.com",
                }
                for number in range(count)
            ]
        )

    def test_old_system_events_take_their_files(self):
        self._cleaned("hr.rfid.event.system", "_gc_events_life")

    def test_old_passages_take_their_files(self):
        self._cleaned("hr.rfid.event.user", "_gc_user_events_life")

    def _correspondence_of(self, event):
        """What people leave on an event: a note, a follower, a task."""
        partner = self.env.ref("base.partner_admin")
        note = event.message_post(body="seen by the guard")
        event.message_subscribe(partner.ids)
        activity = self.env["mail.activity"].create(
            {
                "res_model_id": self.env["ir.model"]._get_id(event._name),
                "res_id": event.id,
                "user_id": self.env.ref("base.user_admin").id,
                "summary": "look at the camera",
            }
        )
        return note, event.message_follower_ids, activity

    def _takes_its_correspondence(self, make, gc):
        old, recent = make(self.old), make(self.recent)
        gone, kept = self._correspondence_of(old), self._correspondence_of(recent)
        self.env.flush_all()

        gc()

        self.env.invalidate_all()
        self.assertFalse(old.exists())
        for records in gone:
            self.assertFalse(records.exists(), "%s stayed behind" % records._name)
        for records in kept:
            self.assertTrue(records.exists(), "%s of a kept event" % records._name)

    def test_old_system_events_take_their_correspondence(self):
        self._takes_its_correspondence(
            self._system_event, self.env["hr.rfid.event.system"]._gc_events_life
        )

    def test_old_passages_take_their_correspondence(self):
        self._takes_its_correspondence(
            self._user_event, self.env["hr.rfid.event.user"]._gc_user_events_life
        )

    def test_messages_left_by_the_clean_ups_of_before_are_removed(self):
        for make in self._system_event, self._user_event:
            gone, here = make(self.recent), make(self.recent)
            left, kept = self._correspondence_of(gone), self._correspondence_of(here)
            self.env.flush_all()
            self.env.cr.execute(
                sql.SQL("DELETE FROM {} WHERE id = %s").format(
                    sql.Identifier(gone._table)
                ),
                [gone.id],
            )
            self.env.invalidate_all()

            removed, more = self.env[gone._name]._gc_mail_of_deleted_events()

            self.assertGreaterEqual(removed, 3, "a note, a follower, a task")
            self.assertFalse(more)
            for records in left:
                self.assertFalse(records.exists(), records._name)
            for records in kept:
                self.assertTrue(records.exists(), records._name)

    def test_the_sweep_of_messages_goes_on_where_it_stopped(self):
        name = "hr.rfid.event.user"
        left = self._messages_of_events_long_gone(3)
        self.env.flush_all()
        cleanup = "odoo.addons.hr_rfid.models.event_attachments."
        sweep = self.env[name]._gc_mail_of_deleted_events
        with (
            patch(cleanup + "ORPHANS_PER_BATCH", 1),
            patch(cleanup + "ORPHAN_BATCHES_PER_SWEEP", 2),
        ):
            self.assertEqual(sweep(), (2, True))
            self.assertEqual(sweep(), (1, False))
        self.assertFalse(left.exists())

    def test_one_bad_message_costs_the_sweep_that_message_alone(self):
        """It holds back neither the others, nor the followers, and it is not
        met again and again in one night."""
        name = "hr.rfid.event.user"
        partner = self.env.ref("base.partner_admin")
        first, bad, last = self._messages_of_events_long_gone(3)
        follower = self.env["mail.followers"].create(
            {
                "res_model": name,
                "res_id": 2_000_000_000,
                "partner_id": partner.id,
            }
        )
        self.env.flush_all()
        Message = type(self.env["mail.message"])
        unlink = Message.unlink

        def refuses_one(messages):
            if bad in messages:
                raise ValueError("this one does not go")
            return unlink(messages)

        sweep = self.env[name]._gc_mail_of_deleted_events
        with (
            patch.object(Message, "unlink", refuses_one),
            self.assertLogs(
                "odoo.addons.hr_rfid.models.event_attachments", "ERROR"
            ) as log,
        ):
            self.assertEqual(sweep(), (3, False))
            with patch(
                "odoo.addons.hr_rfid.models.event_attachments.ORPHANS_PER_BATCH", 1
            ):
                self.assertEqual(sweep(), (0, False), "nothing more can go")
        self.assertIn(str(bad.id), log.output[0])
        self.env.invalidate_all()
        self.assertFalse((first + last).exists())
        self.assertFalse(follower.exists())
        self.assertTrue(bad.exists())

    def test_the_sweep_saves_every_batch(self):
        name = "hr.rfid.event.user"
        self._messages_of_events_long_gone(3)
        self.env.flush_all()
        saved = []
        with (
            patch("odoo.addons.hr_rfid.models.event_attachments.ORPHANS_PER_BATCH", 1),
            patch.object(self.env.cr, "commit", lambda: saved.append(1)),
        ):
            self.env[name]._gc_mail_of_deleted_events()
        self.assertGreaterEqual(len(saved), 3)

    def test_a_message_that_cannot_be_removed_does_not_keep_the_event(self):
        old = self._user_event(self.old)
        note = old.message_post(body="seen by the guard")
        self.env.flush_all()
        with (
            patch.object(
                type(self.env["mail.message"]), "unlink", side_effect=ValueError("no")
            ),
            self.assertLogs("odoo.addons.hr_rfid.models.event_cleanup", "ERROR"),
        ):
            self.env["hr.rfid.event.user"]._gc_user_events_life()
        self.env.invalidate_all()
        self.assertFalse(old.exists())
        self.assertTrue(note.exists(), "left to the nightly sweep")

    def test_a_message_held_by_somebody_else_is_not_taken_for_an_error(self):
        event = self._user_event(self.old)
        event.message_post(body="seen by the guard")
        with (
            patch.object(
                type(self.env["mail.message"]),
                "unlink",
                side_effect=SerializationFailure("held by another one"),
            ),
            self.assertRaises(SerializationFailure),
        ):
            unlink_correspondence_of(self.env, event._name, event.ids)

        self._messages_of_events_long_gone(1)
        with (
            patch.object(
                type(self.env["mail.message"]),
                "unlink",
                side_effect=SerializationFailure("held by another one"),
            ),
            self.assertRaises(SerializationFailure),
        ):
            event._gc_mail_of_deleted_events()

    def test_the_clean_up_goes_on_where_it_stopped(self):
        """It takes a part at a time and asks to be called for the rest."""
        self.env["hr.rfid.event.user"].search([]).unlink()
        events = [self._user_event(self.old - timedelta(hours=n)) for n in range(3)]
        cleanup = "odoo.addons.hr_rfid.models.event_cleanup."
        with (
            patch(cleanup + "EVENTS_PER_BATCH", 1),
            patch(cleanup + "BATCHES_PER_COMPANY", 2),
            patch.object(
                type(self.env["ir.cron"]), "_commit_progress", autospec=True
            ) as saved,
        ):
            clean_up = self.env["hr.rfid.event.user"]._gc_user_events_life
            self.assertEqual(clean_up(), (2, True))
            self.assertGreaterEqual(saved.call_count, 2, "each part is saved")
            self.assertEqual(clean_up(), (1, False))
        self.env.invalidate_all()
        self.assertFalse([event for event in events if event.exists()])

    def test_what_cannot_be_deleted_of_one_company_does_not_stop_the_next(self):
        broken = self.env["res.company"].create({"name": "Broken", "sequence": -1})
        broken.event_lifetime = 30
        old = self._user_event(self.old)
        self.env.flush_all()
        real_cutoff = type(broken)._events_cutoff

        def cutoff(company):
            if company == broken:
                raise ValueError("something is wrong here")
            return real_cutoff(company)

        with (
            patch.object(type(broken), "_events_cutoff", cutoff),
            patch.object(self.env.cr, "rollback", lambda: None),
            self.assertLogs("odoo.addons.hr_rfid.models.event_cleanup", "ERROR"),
        ):
            self.env["hr.rfid.event.user"]._gc_user_events_life()

        self.env.invalidate_all()
        self.assertFalse(old.exists())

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
