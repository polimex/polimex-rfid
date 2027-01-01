"""A change of access reaches its controller, however long the module was away.

A site loses its internet for three weeks. Meanwhile somebody leaves the
company and their card is taken away. When the site is back, the controller
must be told - otherwise the card goes on opening the door, and nothing in the
system says so. The nightly clean-up of old commands used to delete what was
still waiting to be delivered.

What is over (carried out, given up) and what belongs to a moment long gone
(the clock, a status reading, a door opened from the screen, the erasing of
events) is still removed.
"""

from datetime import timedelta
from unittest.mock import patch

from odoo import fields
from odoo.tests.common import tagged

from .test_a_module_reports_and_is_answered import ConversationCase

CARD = "0012340001"


@tagged("post_install", "-at_install", "rfid", "rfid_conversation")
class TestAChangeWaitsForItsModuleHoweverLong(ConversationCase):
    def the_nightly_clean_up(self):
        # It reads the table itself, in a transaction of its own, and commits
        # after every batch; a test does neither.
        self.env.flush_all()
        with patch.object(self.env.cr, "commit", self.env.flush_all):
            deleted, _more = self.Command._gc_clean_old_commands()
        self.env.invalidate_all()
        return deleted

    def days_ago(self, commands, days):
        self.env.flush_all()
        self.env.cr.execute(
            "UPDATE hr_rfid_command SET create_date = %s, asked_at = %s WHERE id = ANY(%s)",
            [fields.Datetime.now() - timedelta(days=days)] * 2 + [commands.ids],
        )
        self.env.invalidate_all()

    def a_command(self, cmd, **values):
        return self.Command.create(
            [
                {
                    "webstack_id": self.old.id,
                    "controller_id": self.old_ctrl.id,
                    "cmd": cmd,
                    **values,
                }
            ]
        )

    def a_card_taken_away(self):
        """No rights at either reader: what a removed card queues."""
        return self.Command.create_d1_cmd(
            self.old.id, self.old_ctrl.id, CARD, "0000", "00000000", 0, 3, False
        )

    def test_a_card_taken_away_while_the_site_was_offline_is_still_removed(self):
        """Three weeks without a connection: the first report brings the removal."""
        removal = self.a_card_taken_away()
        self.days_ago(removal, 21)

        self.the_nightly_clean_up()
        reply = self.heartbeat(self.old)

        self.assertEqual((reply.command["id"], reply.command["c"]), (33, "D1"))
        self.answer(self.old_ctrl, reply.command)
        self.assertEqual(removal.status, "Success")

    def test_a_change_handed_over_as_the_connection_dropped_is_sent_again(self):
        """It went out, no answer came for three weeks: it is not lost either."""
        removal = self.a_card_taken_away()
        self.heartbeat(self.old)
        self.assertEqual(removal.status, "Process")
        self.days_ago(removal, 21)
        self.grow_old(removal)

        self.the_nightly_clean_up()

        self.assertEqual(self.heartbeat(self.old).command["c"], "D1")

    def test_a_command_sent_again_by_hand_is_not_cleaned_before_it_goes_out(self):
        """The operator presses Resend on an old failed command: it waits like a new one."""
        command = self.a_card_taken_away()
        command.status = "Failure"
        self.days_ago(command, 21)
        command.resend_action()

        self.the_nightly_clean_up()

        self.assertEqual(self.heartbeat(self.old).command["c"], "D1")

    def test_what_is_over_is_cleaned(self):
        """Carried out or given up: removed after two weeks, not before."""
        old_done, old_failed, recent = (self.a_card_taken_away() for _i in range(3))
        (old_done | recent).status = "Success"
        old_failed.status = "Failure"
        self.days_ago(old_done | old_failed, 15)
        self.days_ago(recent, 13)

        self.the_nightly_clean_up()

        self.assertFalse((old_done | old_failed).exists())
        self.assertTrue(recent.exists())

    def test_an_emergency_that_waits_is_not_cleaned(self):
        """Deleted, the doors would stay as they are and nobody would know."""
        # Opened for a moment, a door left open, an emergency that is over.
        gone = self.a_command("DB", cmd_data="630105", single_attempt=True)
        gone |= self.a_command("DB", cmd_data="010100")
        gone |= self.a_command("DB", cmd_data="630100", status="Failure")
        kept = self.a_command("DB", cmd_data="630000", status="Process")
        kept |= self.a_command("DB", cmd_data="630100")
        self.assertEqual(len((kept | gone).exists()), 5)
        self.days_ago(kept | gone, 15)

        self.the_nightly_clean_up()

        self.assertEqual((kept | gone).exists(), kept)

    def test_the_moment_long_gone_is_cleaned(self):
        """NEGATIVE: the clock, a status reading and a door opened from the screen."""
        gone = self.a_command("D7") | self.a_command("B3")
        gone |= self.a_command("DB", cmd_data="010103", single_attempt=True)
        # Erasing the events, held for weeks, would lose the passages meanwhile.
        gone |= self.a_command("DC", cmd_data="0404")
        self.days_ago(gone, 15)

        self.the_nightly_clean_up()

        self.assertFalse(gone.exists())
