"""Vending events that are cleaned up take their files with them.

Old vending events are deleted straight in the database, as the access
events are (hr_rfid, test_cleaned_events_take_their_files). A file attached
to one of them used to stay behind for good.
"""

from datetime import timedelta
from unittest.mock import patch

from odoo import fields
from odoo.tests.common import TransactionCase, tagged

from .test_vending_event_search import vending_event, vending_machine


@tagged("post_install", "-at_install", "rfid_vending", "rfid_vending_event_files")
class TestCleanedVendingEventsTakeTheirFiles(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env.company.event_lifetime = 30
        cls.ctrl, cls.reader = vending_machine(cls.env, "VFILE0001")

    def setUp(self):
        super().setUp()
        # The clean-up commits after every batch; a test may not.
        commit = patch.object(self.env.cr, "commit", self.env.flush_all)
        commit.start()
        self.addCleanup(commit.stop)

    def _event(self, days_ago):
        return vending_event(
            self.env,
            self.ctrl,
            self.reader,
            "50",
            event_time=fields.Datetime.now() - timedelta(days=days_ago),
        )

    def _file_of(self, event):
        return self.env["ir.attachment"].create(
            {
                "name": "a receipt",
                "res_model": event._name,
                "res_id": event.id,
                "raw": b"a file of vending event %d" % event.id,
            }
        )

    def test_old_vending_events_take_their_files(self):
        old, recent = self._event(40), self._event(2)
        old_file, recent_file = self._file_of(old), self._file_of(recent)
        self.env.flush_all()

        self.env["hr.rfid.vending.event"]._gc_delete_old_vending_events()

        self.assertFalse(old.exists(), "the old event was to be cleaned up")
        self.assertTrue(recent.exists(), "the recent event was to stay")
        self.assertFalse(old_file.exists(), "the file of a cleaned-up event stayed")
        self.assertTrue(recent_file.exists(), "the file of a kept event was removed")

    def test_old_vending_events_take_their_messages(self):
        old, recent = self._event(40), self._event(2)
        self.assertFalse(old.message_ids, "no note that it was created")
        gone = old.message_post(body="the coin got stuck")
        kept = recent.message_post(body="the coin got stuck")
        self.env.flush_all()

        self.env["hr.rfid.vending.event"]._gc_delete_old_vending_events()

        self.assertFalse(gone.exists())
        self.assertTrue(kept.exists())

    def test_no_number_of_days_keeps_all_vending_events(self):
        """0 or an emptied field deleted every sale of the company."""
        for days in (0, False):
            self.env.company.event_lifetime = days
            old = self._event(4000)
            self.env.flush_all()

            self.env["hr.rfid.vending.event"]._gc_delete_old_vending_events()

            self.assertTrue(old.exists(), days)

    def test_each_company_keeps_its_vending_events_as_long_as_it_says(self):
        for_ever, a_month = self.env["res.company"].create(
            [
                {"name": "Keeps For Ever", "event_lifetime": 0},
                {"name": "Keeps A Month", "event_lifetime": 30},
            ]
        )
        sales = []
        for company, serial in (for_ever, "VF0002"), (a_month, "VF0003"):
            ctrl, reader = vending_machine(
                self.env["base"].with_company(company).env, serial
            )
            for days_ago in 40, 2:
                at = fields.Datetime.now() - timedelta(days=days_ago)
                sales.append(vending_event(self.env, ctrl, reader, "50", event_time=at))
        self.env.flush_all()

        self.env["hr.rfid.vending.event"]._gc_delete_old_vending_events()

        self.env.invalidate_all()
        self.assertEqual(
            [bool(sale.exists()) for sale in sales], [True, True, False, True]
        )

    def test_a_sale_known_only_by_its_reader_goes_with_its_company(self):
        sale = self._event(40)
        sale.controller_id = False
        self.env.flush_all()

        self.env["hr.rfid.vending.event"]._gc_delete_old_vending_events()

        self.assertFalse(sale.exists())

    def test_files_left_by_deleted_vending_events_are_removed(self):
        gone, here = self._event(2), self._event(2)
        orphan, kept = self._file_of(gone), self._file_of(here)
        self.env.flush_all()
        self.env.cr.execute(
            "DELETE FROM hr_rfid_vending_event WHERE id = %s", [gone.id]
        )
        self.env.invalidate_all()

        removed, more = self.env["hr.rfid.vending.event"]._gc_files_of_deleted_events()

        self.assertEqual((removed, more), (1, False))
        self.assertFalse(orphan.exists())
        self.assertTrue(kept.exists())

    def test_the_clean_up_of_passages_leaves_the_files_of_vending_events(self):
        """A vending event is a kind of passage and inherits its clean-up.

        That clean-up deletes passages, by their own numbers. A vending event
        that happens to carry the number of a deleted passage keeps its file.
        """
        sale = self._event(2)
        sale_file = self._file_of(sale)
        passage = self.env["hr.rfid.event.user"].create(
            {
                "reader_id": self.reader.id,
                "event_time": fields.Datetime.now() - timedelta(days=40),
                "event_action": "1",
            }
        )
        # The two tables count by themselves: give the passage the sale's number,
        # which a passage of the database itself may have by now.
        if passage.id != sale.id:
            self.env["hr.rfid.event.user"].browse(sale.id).exists().unlink()
            self.env.flush_all()
            self.env.cr.execute(
                "UPDATE hr_rfid_event_user SET id = %s WHERE id = %s",
                [sale.id, passage.id],
            )
        self.env.invalidate_all()

        self.env["hr.rfid.vending.event"]._gc_user_events_life()

        self.env.cr.execute(
            "SELECT count(*) FROM hr_rfid_event_user WHERE id = %s", [sale.id]
        )
        self.assertEqual(self.env.cr.fetchone()[0], 0, "the old passage was to go")
        self.assertTrue(sale.exists())
        self.assertTrue(sale_file.exists(), "the file of a vending event was removed")
