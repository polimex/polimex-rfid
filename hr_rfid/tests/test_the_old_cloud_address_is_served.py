"""The modules of the old cloud report to the address they were set up with.

They post to a path ending in ``/v11``, and an old module (10.3) cannot be
given another path from afar. So that path is served for as long as those
modules live - by the same code, with the same key check and the same
replies as the address every other module uses.

What is promised:

- a heartbeat, a passage and the answer to a command sent to the old
  address are handled exactly as at the usual one;
- a module that is not accepted is refused there the same way;
- nothing else answers at that address.
"""

import json

from odoo import fields
from odoo.tests.common import tagged

from ..controllers.polimex import OLD_CLOUD_EVENT_PATH
from .test_a_module_reports_and_is_answered import GRANTED_AT_READER, ConversationCase


@tagged("post_install", "-at_install", "rfid", "rfid_conversation", "rfid_old_cloud_path")
class TestTheOldCloudAddressIsServed(ConversationCase):
    def _post(self, body, key=None, method="POST", module=None, serial=None):
        module = module or self.old
        payload = dict(body, convertor=serial or module.serial, key=key or module.key)
        response = self.opener.request(
            method,
            self.base_url() + OLD_CLOUD_EVENT_PATH,
            data=json.dumps(payload),
            timeout=60,
            headers={"Content-Type": "application/json"},
        )
        self.env.invalidate_all()
        return response

    def _passage(self, when):
        local = when + self.old._get_tz_offset()
        return {
            "event": {
                "id": 33,
                "cmd": "FA",
                "tos": 9,
                "bos": 8,
                "err": 0,
                "event_n": GRANTED_AT_READER[1],
                "reader": 1,
                "card": self.card.number,
                "dt": "0000",
                "date": local.strftime("%d.%m.%y"),
                "time": local.strftime("%H:%M:%S"),
                "day": local.isoweekday(),
            }
        }

    def test_the_address_is_the_one_the_old_modules_know(self):
        self.assertEqual(OLD_CLOUD_EVENT_PATH, "/v11")

    def test_a_heartbeat_there_keeps_the_module_alive(self):
        reply = self._post({"FW": "1.35", "heartbeat": 1})

        self.assertEqual((reply.status_code, reply.text), (200, ""))
        self.assertTrue(self.old.updated_at)

    def test_a_passage_there_is_recorded(self):
        happened = fields.Datetime.now().replace(microsecond=0)

        reply = self._post(self._passage(happened))

        self.assertEqual(reply.status_code, 200)
        self.assertEqual(
            self.UserEvent.search([("card_id", "=", self.card.id)]).mapped("event_time"),
            [happened],
        )

    def test_a_command_goes_out_there_and_its_answer_is_taken(self):
        self.a_change_of_access(self.old_ctrl)

        handed = self._post({"FW": "1.35", "heartbeat": 1})
        command = handed.json()["cmd"]
        answered = self._post(
            {"response": {"id": 33, "c": command["c"], "e": 0, "d": ""}}
        )

        self.assertEqual(answered.status_code, 200)
        self.assertFalse(self.out(self.old), "the command was answered")

    def test_a_module_that_is_not_accepted_is_refused_there_too(self):
        reply = self._post(self._passage(fields.Datetime.now()), key="FFFF")

        self.assertEqual((reply.status_code, reply.text), (403, ""))
        self.assertFalse(self.UserEvent.search([("card_id", "=", self.card.id)]))

    def test_a_module_switched_off_is_refused_there_and_keeps_its_passage(self):
        self.old.active = False

        reply = self._post(self._passage(fields.Datetime.now()))

        self.assertEqual((reply.status_code, reply.text), (403, ""))
        self.assertFalse(self.UserEvent.search([("card_id", "=", self.card.id)]))

    def test_a_module_nobody_registered_is_refused_there(self):
        """NEGATIVE: the old address registers nobody the usual one would not."""
        self.env["ir.config_parameter"].sudo().set_param("hr_rfid.save_new_webstacks", "False")

        reply = self._post({"FW": "1.44", "heartbeat": 1}, serial="499001", key="E5F6")

        self.assertEqual((reply.status_code, reply.json()), (200, {"status": 400}))
        self.assertFalse(self.env["hr.rfid.webstack"].with_context(active_test=False).search(
            [("serial", "=", "499001")]))

    def test_a_new_module_switched_off_reads_its_refusal_there(self):
        """A module that reads the reply is told in the reply, as at the usual address."""
        self.new.active = False

        reply = self._post({"FW": "1.44", "heartbeat": 1}, module=self.new)

        self.assertEqual((reply.status_code, reply.json()), (200, {"status": 400}))

    def test_the_address_only_takes_what_a_module_posts(self):
        """NEGATIVE: it is not a page anybody can open."""
        reply = self._post({"FW": "1.35", "heartbeat": 1}, method="GET")

        self.assertEqual(reply.status_code, 405)
