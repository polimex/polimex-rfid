"""A module may refuse the address of the real-time connection Odoo gives it.

Told over plain http, a 100.1 remembers the first server and refuses another
one, or the same one without encryption. It says so in every heartbeat while it
holds.

What is promised:

- the person sees on the form of the module that it refused, why, and what to
  do; and stops seeing it once the module says nothing of it;
- a set up from Odoo gives the module the address again, because after it the
  module takes whatever it is told next;
- a heartbeat with this in it is a heartbeat like any other.
"""

from unittest.mock import patch

import requests

from odoo.tests.common import tagged

from .test_a_module_is_asked_with_its_password import WEBSTACK, Module, TourOfAModule
from .test_a_module_reports_and_is_answered import ConversationCase


@tagged("post_install", "-at_install", "rfid", "rfid_conversation", "rfid_ws")
class TestAModuleRefusesANewAddress(ConversationCase):
    def _beat(self, **more):
        return self.say(self.new, {"FW": "2.01", "heartbeat": 1, **more})

    def test_the_refusal_is_kept_while_the_module_says_it(self):
        for reason in ("host", "tls"):
            with self.subTest(reason=reason):
                self._beat(ws_refused=reason)
                self.assertEqual(self.new.ws_refused, reason)
                self._beat()
                self.assertFalse(self.new.ws_refused)

    def test_another_report_does_not_settle_it(self):
        """Only the heartbeat says it, so only the heartbeat takes it back."""
        self._beat(ws_refused="host")
        self.event(self.new_ctrl, 30)
        self.assertEqual(self.new.ws_refused, "host")

    def test_a_heartbeat_that_says_it_still_carries_a_command(self):
        """With words Odoo does not know as well: newer firmware may have more."""
        for said, kept in (
            ("host", "host"),
            ("something new", "other"),
            (1, "other"),
            (["host"], "other"),
            ({"host": 1}, "other"),
            (None, False),
        ):
            with self.subTest(said=said):
                self.new_ctrl.read_status()
                reply = self._beat(ws_refused=said)
                self.assertEqual(reply.told["status"], 200)
                self.assertTrue(reply.command)
                self.assertEqual(self.new.ws_refused, kept)
                self.env["hr.rfid.command"].search(
                    [("webstack_id", "=", self.new.id)]
                ).unlink()

    def test_a_refused_address_is_offered_until_it_is_taken(self):
        """The module went back to the address it kept, came in real time and so
        settled the delivery; later that address stopped answering. A person who
        allows the new one on the page of the module expects it to arrive."""
        self.new.action_ws_enable()
        self.new.ws_provision_pending = False

        self.assertEqual(self._beat(ws_refused="host").told["ws"]["en"], 1)

        self.assertIn("ws", self._beat().told)

    def test_a_module_without_the_real_time_connection_is_offered_nothing(self):
        self.assertNotIn("ws", self._beat(ws_refused="host").told)
        self.assertFalse(self.new.ws_provision_pending)

    def test_from_the_refusal_to_the_address_it_takes(self):
        """The whole way: the module refuses, a person sets it up, the module
        comes with its key again and is told the address Odoo shows."""
        self.env["ir.config_parameter"].set_param(
            "hr_rfid.ws_base_url", "http://new.example.test"
        )
        self.new.write({"last_ip": "192.0.2.13", "behind_nat": False})
        self.new.action_ws_enable()
        self.new.ws_provision_pending = False
        self._beat(ws_refused="host")
        self.assertEqual(self.new.ws_address, "http://new.example.test")

        module = Module()
        with (
            patch(f"{WEBSTACK}.get_local_ip", return_value="192.0.2.1"),
            patch.object(requests, "get", side_effect=module.ask),
            patch.object(requests, "post", side_effect=module.ask),
        ):
            self.new.action_set_webstack_settings()
        self.assertFalse(self.new.key)
        told = self.say(self.new, {"FW": "2.01", "heartbeat": 1, "key": "C3D4"}).told

        self.assertEqual(told["ws"]["url"], "http://new.example.test")
        self.assertFalse(self.new.ws_refused)

    def test_the_same_refusal_is_written_once(self):
        """Each write refreshes the screens that show the module."""
        self._beat(ws_refused="host")
        told = []
        field = type(self.new).ws_refused
        self.patch(field, "write", lambda records, value: told.append(value))
        self.new._ws_note_refused_address("host")
        self.assertEqual(told, [])
        self.new._ws_note_refused_address("tls")
        self.assertEqual(told, ["tls"])


@tagged("post_install", "-at_install", "rfid_webstack", "rfid_tour", "rfid_ws")
class TestThePersonSettlesARefusedAddress(TourOfAModule):
    def _gate(self, **vals):
        return self.env["hr.rfid.webstack"].create(
            {
                "name": "FRONT GATE",
                "serial": "470201",
                "last_ip": "192.0.2.13",
                "behind_nat": False,
                "hw_version": "100.1",
                "key": "A1B2",
                "tz": "Europe/Sofia",
                "active": True,
                "ws_enabled": True,
                **vals,
            }
        )

    def _open(self, gate, tour):
        self.env["ir.config_parameter"].set_param(
            "hr_rfid.ws_base_url", "http://new.example.test"
        )
        module = Module()
        self._walk(
            module, tour, f"/odoo/action-hr_rfid.hr_rfid_webstack_action/{gate.id}"
        )
        return module

    def test_a_set_up_gives_the_address_again(self):
        """The module refused, the person reads why and presses the button the
        message names; the address waits for the next report of the module."""
        gate = self._gate(ws_refused="host")

        module = self._open(gate, "hr_rfid_a_refused_address_is_given_again_tour")

        self.assertIn(("/protect/config.htm", 200), module.pages())
        self.assertTrue(gate.ws_provision_pending)

    def test_a_module_odoo_cannot_reach_is_settled_on_its_own_page(self):
        """The set up button is not on its form, so the message does not name it."""
        gate = self._gate(ws_refused="tls", behind_nat=True)
        self._open(gate, "hr_rfid_a_refused_address_behind_nat_tour")

    def test_a_reason_odoo_does_not_know_is_said_without_one(self):
        """The person still learns that the address was refused, and what to do."""
        gate = self._gate(ws_refused="other")
        self._open(gate, "hr_rfid_an_address_refused_for_another_reason_tour")


@tagged("post_install", "-at_install", "rfid_webstack", "rfid_tour", "rfid_ws")
class TestARefusedAddressIsSettledOnAPhone(TestThePersonSettlesARefusedAddress):
    """The same two tours for a person who stands in front of the door."""

    allow_inherited_tests_method = True
    browser_size = "375x667"
    touch_enabled = True
