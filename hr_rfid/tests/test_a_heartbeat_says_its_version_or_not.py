"""A heartbeat is a heartbeat, whether or not it says the firmware version.

The modules in the field send their version three ways: as text, as a number,
or - the oldest ones - not at all. A heartbeat without it used to fail: the
module was answered with an error on every beat and each one left a system
event behind.

What is promised:

- a heartbeat with no version is accepted, and what is known of the module
  stays as it is;
- a version sent as a number is kept the way the same version reads as text;
- a version sent as text is kept as before;
- a heartbeat with no version still hands the module the command waiting for
  it.
"""

from odoo.tests.common import tagged

from .test_a_module_reports_and_is_answered import ConversationCase


@tagged("post_install", "-at_install", "rfid", "rfid_conversation", "rfid_heartbeat_fw")
class TestAHeartbeatSaysItsVersionOrNot(ConversationCase):
    def test_a_heartbeat_with_no_version_is_accepted(self):
        before = self.old.version

        reply = self.say(self.old, {"heartbeat": 1})

        self.assertEqual(reply.http_status, 200)
        self.assertEqual(self.old.version, before)

    def test_a_version_sent_as_a_number_is_kept(self):
        self.say(self.old, {"FW": 1.36, "heartbeat": 1})

        self.assertEqual(self.old.version, "1.36")

    def test_a_version_sent_as_text_is_kept(self):
        self.say(self.old, {"FW": "1.34", "heartbeat": 1})

        self.assertEqual(self.old.version, "1.34")

    def test_a_heartbeat_with_no_version_still_carries_a_command(self):
        self.old_ctrl.read_status()

        reply = self.say(self.old, {"heartbeat": 1})

        self.assertTrue(reply.command, "the waiting command was not handed over")
        self.assertEqual(reply.command["id"], self.old_ctrl.ctrl_id)
