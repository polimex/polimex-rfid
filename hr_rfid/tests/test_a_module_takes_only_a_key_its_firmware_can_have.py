"""A module is given its key once, and only a key it can really have.

The firmware keeps the module's key as a 16-bit number and sends it as four
hexadecimal digits; "0000" is the factory default, the key of a module nobody
has keyed yet. A module still on "0000" here takes the first real key it
shows. Anything that is not four hexadecimal digits cannot come from a
module's firmware: it used to be cut to four characters and kept, so a
stranger posting a long string in place of a factory-keyed module could key
it for himself.

What is promised:

- a module still on "0000" takes a real key it shows and is accepted with it;
- a module still on "0000" is refused when it shows something that is not a
  key, and keeps "0000";
- a module without any key takes a real key, and nothing else.
"""

from odoo.tests.common import tagged

from .test_a_module_reports_and_is_answered import ConversationCase


@tagged("post_install", "-at_install", "rfid", "rfid_conversation", "rfid_module_key")
class TestAModuleTakesOnlyAKeyItsFirmwareCanHave(ConversationCase):
    def setUp(self):
        super().setUp()
        self.new.key = "0000"

    def _beat(self, key):
        return self.say(self.new, {"FW": "1.44", "heartbeat": 1}, key=key)

    def test_a_module_on_the_factory_key_takes_its_real_key(self):
        reply = self._beat("9F3C")

        self.assertNotEqual(reply.told, {"status": 400})
        self.assertEqual(self.new.key, "9F3C")

    def test_a_long_string_is_not_taken_as_a_key(self):
        """NEGATIVE: what used to be cut to four characters is refused."""
        reply = self._beat("9F3C0000AB")

        self.assertEqual(reply.told, {"status": 400})
        self.assertEqual(self.new.key, "0000")

    def test_four_characters_that_are_not_hexadecimal_are_not_a_key(self):
        reply = self._beat("XYZ1")

        self.assertEqual(reply.told, {"status": 400})
        self.assertEqual(self.new.key, "0000")

    def test_a_module_without_a_key_takes_only_a_real_one(self):
        self.new.key = False

        self._beat("NOT-A-KEY")
        self.assertFalse(self.new.key, "nothing that is not a key is kept")

        self._beat("7A7A")
        self.assertEqual(self.new.key, "7A7A")
