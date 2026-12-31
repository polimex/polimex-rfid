# Part of Polimex Modules. See LICENSE file for full copyright and licensing details.
"""A module with the newer firmware has a key of its own. It sends the key once
and works only after a person compares its code with the one on the module's own
page and approves it. Until then nothing goes to it."""

import json
import secrets
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import patch

import psycopg2
import requests
from lxml import etree

from odoo import fields
from odoo.exceptions import AccessError, ConcurrencyError, UserError, ValidationError
from odoo.tests.common import TransactionCase, new_test_user, tagged
from odoo.tools import mute_logger
from odoo.tools.safe_eval import safe_eval

from odoo.addons.hr_rfid.models import hr_rfid_webstack_ws
from odoo.addons.polimex_ws.lib import proto4
from odoo.addons.polimex_ws.models.ws_mixin import BYE, HELLO_ACK, SYNC

SERIAL = "470010"
LABEL = "9F3A"
WSREQUEST = "odoo.addons.polimex_ws.models.ws_proto4.wsrequest"


class Firmware:
    """The module's side of the real-time connection."""

    def __init__(self, env, serial=SERIAL):
        self.env = env
        self.serial = serial
        self.secret = secrets.token_hex(32)
        self.session = None
        self.counter = 0

    def _serve(self, frame):
        request = SimpleNamespace(
            httprequest=SimpleNamespace(scheme="https", remote_addr="192.0.2.10")
        )
        bus = type(self.env["bus.bus"])
        with patch.object(bus, "_sendone") as sendone, patch(WSREQUEST, request):
            self.env["ir.websocket"]._serve_ir_websocket("hr_rfid", frame)
        self.env.invalidate_all()
        return [call.args[-2:] for call in sendone.call_args_list]

    def send(self, kind, **said):
        """A signed message after the hello."""
        self.counter += 1
        frame = {"v": 4, "t": kind, "s": self.serial, "k": LABEL, **said}
        return self._serve(proto4.sign_frame(self.session, frame, self.counter))

    def hello(self, enroll=False, **said):
        nonce = secrets.token_hex(16)
        frame = {
            "v": 4,
            "t": "hello",
            "s": self.serial,
            "k": LABEL,
            "nonce": nonce,
            "auth": proto4.hello_auth(self.secret, self.serial, nonce),
            "fw": "2.1",
            "hw": "100.1",
            "ctrl": [],
            "ch": ["hr_rfid"],
            **said,
        }
        if enroll:
            frame["enroll"] = {"secret": self.secret}
        published = self._serve(frame)
        answer = next(payload for kind, payload in published if kind == HELLO_ACK)
        if answer.get("ok"):
            self.counter = 0
            self.session = proto4.session_key(
                self.secret, self.serial, nonce, answer["snonce"]
            )
        return answer, [payload for kind, payload in published if kind == "hr_rfid.cmd"]


@tagged("post_install", "-at_install", "rfid", "rfid_ws", "rfid_approval")
class TestAModuleIsApprovedOnce(TransactionCase):
    def setUp(self):
        super().setUp()
        self.module = self.env["hr.rfid.webstack"].create(
            {
                "name": "Approval WS",
                "serial": SERIAL,
                "tz": "Europe/Sofia",
                "hw_version": "100.1",
                "active": True,
            }
        )
        self.ctrl = self.env["hr.rfid.ctrl"].create(
            {
                "name": "Approval controller",
                "ctrl_id": 5,
                "webstack_id": self.module.id,
                "hw_version": "11",
                "mode": 1,
            }
        )
        self.firmware = Firmware(self.env)
        self.officer = new_test_user(
            self.env, "approval_officer", "hr_rfid.hr_rfid_group_officer"
        )

    def _approve(self, user=None, code=None):
        module = self.module.with_user(user or self.officer)
        module.with_context(
            ws_check_code=code or module.ws_check_code
        ).action_ws_allow()
        self.env.invalidate_all()

    def _command(self, cmd="D7"):
        return self.env["hr.rfid.command"].create(
            {
                "webstack_id": self.module.id,
                "controller_id": self.ctrl.id,
                "cmd": cmd,
            }
        )

    def test_a_module_waits_until_an_officer_approves_it(self):
        self.assertEqual(self.module.ws_key_state, "none")
        command = self._command()
        answer, commands = self.firmware.hello(enroll=True)
        self.assertFalse(answer["ok"])
        self.assertFalse(commands)
        self.assertEqual(command.status, "Wait")
        self.assertEqual(self.module.ws_key_state, "waiting")
        self.assertIn(
            self.module,
            self.env["hr.rfid.webstack"].search([("ws_key_state", "=", "waiting")]),
        )
        self.assertEqual(
            self.module.with_user(self.officer).ws_check_code,
            proto4.check_code(self.firmware.secret, SERIAL),
        )

        self._approve()

        self.assertEqual(self.module.ws_key_state, "allowed")
        self.assertTrue(self.module.ws_enabled)
        answer, _commands = self.firmware.hello()
        self.assertTrue(answer["ok"])

    def test_a_user_who_only_looks_cannot_approve(self):
        self.firmware.hello(enroll=True)
        viewer = new_test_user(
            self.env, "approval_viewer", "hr_rfid.hr_rfid_group_viewer"
        )
        with self.assertRaises(AccessError):
            self._approve(viewer, proto4.check_code(self.firmware.secret, SERIAL))
        self.assertEqual(self.module.ws_key_state, "waiting")

    def test_the_code_of_another_key_approves_nothing(self):
        self.firmware.hello(enroll=True)
        with self.assertRaises(UserError):
            self._approve(code="00000000")
        self.assertEqual(self.module.ws_key_state, "waiting")

    def test_a_new_key_is_approved_again(self):
        self.firmware.hello(enroll=True)
        self._approve()
        self.module.with_user(self.officer).action_ws_rekey()
        self.env.invalidate_all()
        self.assertEqual(self.module.ws_key_state, "none")

        self.firmware.secret = secrets.token_hex(32)
        self.firmware.hello(enroll=True)

        self.assertEqual(self.module.ws_key_state, "waiting")

    def test_a_command_for_a_module_that_is_not_connected_keeps_waiting(self):
        """Approved, but not on the line yet: marked as sent, the command would
        wait for an answer nobody gives."""
        self.firmware.hello(enroll=True)
        self._approve()
        command = self._command()

        self.assertFalse(self.module._ws_publish_command(command))

        self.assertEqual(command.status, "Wait")
        self.assertFalse(command.sent_at)
        answer, commands = self.firmware.hello()
        self.assertTrue(answer["ok"])
        self.assertEqual([sent["cid"] for sent in commands], [command.id])
        self.assertEqual(command.status, "Process")

    def test_what_did_not_go_out_is_not_counted_as_an_attempt(self):
        """The module was online a moment ago and has no session now. After five
        such minutes the command was closed as sent and not answered."""
        self.module.sudo().write(
            {"key": "A1B2", "ws_enabled": True, "ws_last_seen": fields.Datetime.now()}
        )
        command = self._command("F0")
        command.write({"status": "Process", "retries": 2})
        self.env.flush_all()
        self.env.cr.execute(
            "UPDATE hr_rfid_command SET write_date = %s WHERE id = %s",
            (fields.Datetime.now() - timedelta(minutes=1), command.id),
        )
        self.env.invalidate_all()
        module = type(self.env["hr.rfid.webstack"])
        for sent, attempts in ((False, 2), (True, 3)):
            with patch.object(module, "_ws_send", return_value=sent) as send:
                self.env["hr.rfid.command"]._ws_republish_cron()
            self.assertTrue(send.called)
            self.assertEqual(command.retries, attempts)
            self.env.flush_all()
            self.env.cr.execute(
                "UPDATE hr_rfid_command SET write_date = %s WHERE id = %s",
                (fields.Datetime.now() - timedelta(minutes=1), command.id),
            )
            self.env.invalidate_all()

    def _deleted(self):
        """What is said to the module, and how many of its connections close."""
        connection = SimpleNamespace(
            _channels={("db", "hr_rfid#%s#x" % SERIAL)}, closed=[]
        )
        connection._disconnect = connection.closed.append
        with (
            patch.object(type(self.env["bus.bus"]), "_sendone") as sendone,
            patch.object(hr_rfid_webstack_ws, "_websocket_instances", [connection]),
        ):
            self.module.unlink()
        return [call.args[-2] for call in sendone.call_args_list], connection.closed

    def test_a_deleted_module_is_asked_for_a_new_hello(self):
        """A goodbye would keep it silent for minutes; it can be added again at
        once."""
        self.firmware.hello(enroll=True)
        self._approve()
        self.firmware.hello()
        sent, closed = self._deleted()
        self.assertIn(SYNC, sent)
        self.assertNotIn(BYE, sent)
        self.assertFalse(closed)

    def test_a_deleted_module_of_older_firmware_gets_its_goodbye(self):
        self.module.sudo().write({"key": "A1B2", "ws_enabled": True})
        sent, closed = self._deleted()
        self.assertIn(BYE, sent)
        self.assertTrue(closed)

    def test_a_deleted_module_that_cannot_be_asked_is_let_go(self):
        """Approved, with no session: nothing reaches it, so an open connection
        would stay deaf."""
        self.firmware.hello(enroll=True)
        self._approve()
        _sent, closed = self._deleted()
        self.assertTrue(closed)

    def _shown(self, **state):
        """The notices and the buttons of the form in this state."""
        values = {
            "ws_key_state": "none",
            "ws_key_conflict": False,
            "ws_proto": 0,
            "ws_enabled": False,
            "key": False,
            "hw_version": "100.1",
            **state,
        }
        arch = etree.fromstring(
            self.env["hr.rfid.webstack"]
            .with_user(self.officer)
            .get_view(self.env.ref("hr_rfid.hr_rfid_webstack_view_form").id, "form")[
                "arch"
            ]
        )
        notices = arch.xpath("//div[@role='alert'][contains(@invisible, 'ws_key')]")
        buttons = arch.xpath("//button[starts-with(@name, 'action_ws_')]")
        return [
            node.get("string") or node.text.split(".")[0].strip()
            for node in notices + buttons
            if not safe_eval(node.get("invisible") or "False", values)
        ]

    def test_the_form_says_what_waits_and_offers_what_can_be_done(self):
        waits = "This module is waiting for approval"
        older = "This module works with older firmware, but a key came for its serial number"
        several = "Different keys came for this serial number"
        for state, shown in (
            ({}, ["Enable real-time"]),
            ({"ws_key_state": "waiting"}, [waits, "Approve", "New Key"]),
            (
                {"ws_key_state": "waiting", "ws_proto": 4},
                [waits, "Approve", "New Key"],
            ),
            # It works the classic way and may still be turned to real time.
            (
                {"ws_key_state": "waiting", "key": "A1B2"},
                [waits, "Approve", "Enable real-time", "New Key"],
            ),
            (
                {
                    "ws_key_state": "waiting",
                    "ws_proto": 3,
                    "ws_enabled": True,
                    "key": "A1B2",
                },
                [older, "Approve", "Disable real-time", "Accept new key"],
            ),
            (
                {"ws_key_state": "waiting", "ws_key_conflict": True},
                [several, "Approve", "New Key"],
            ),
            (
                {"ws_key_state": "waiting", "ws_key_conflict": True, "ws_proto": 3},
                [several, "Approve", "Enable real-time", "New Key"],
            ),
            (
                {"ws_key_state": "allowed", "ws_proto": 4, "ws_enabled": True},
                ["Disable real-time", "New Key"],
            ),
            (
                {"ws_proto": 3, "ws_enabled": True, "key": "A1B2"},
                ["Disable real-time", "Accept new key"],
            ),
        ):
            with self.subTest(state=state):
                self.assertEqual(self._shown(**state), shown)

    def test_a_module_that_is_already_here_is_not_added_in_silence(self):
        wizard = self.env["hr.rfid.webstack.manual.create"].create(
            {"webstack_name": "Again", "webstack_serial": SERIAL}
        )
        for active in (True, False):
            with self.subTest(active=active):
                self.module.active = active
                with self.assertRaisesRegex(ValidationError, "already registered"):
                    wizard.create_webstack()

        wizard = self.env["hr.rfid.webstack.manual.create"].create(
            {"webstack_name": "Nothing said", "webstack_serial": ""}
        )
        with self.assertRaisesRegex(ValidationError, "serial number"):
            wizard.create_webstack()

    def test_what_is_not_a_fault_of_the_module_is_not_called_one(self):
        """Odoo repeats a save two people made at once and says itself that a
        number is taken or a right is missing, unless it is hidden from it."""
        self.module.write({"last_ip": "192.0.2.10", "behind_nat": False})
        answer = SimpleNamespace(
            status_code=200,
            json=lambda: {
                "convertor": SERIAL,
                "sdk": {"sdkVersion": "2.1", "sdkHardware": "100.1", "devFound": 0},
                "netConfig": {"Host_Name": "approval"},
            },
        )
        self.module.name = "Module %s" % SERIAL
        webstack = type(self.env["hr.rfid.webstack"])
        for ask in ("action_check_if_ws_available", "get_controllers"):
            for fault in (
                ConcurrencyError("twice"),
                psycopg2.errors.SerializationFailure("twice"),
                psycopg2.errors.UniqueViolation("taken"),
                AccessError("no right"),
            ):
                with (
                    self.subTest(ask=ask, fault=type(fault).__name__),
                    patch.object(requests, "get", return_value=answer),
                    patch.object(webstack, "write", side_effect=fault),
                    self.assertRaises(type(fault)),
                ):
                    getattr(self.module, ask)()

    def test_an_older_module_that_refuses_the_settings_is_quoted(self):
        """Its answer was lost: the message said only 'response'."""
        self.module.write(
            {"last_ip": "192.0.2.10", "behind_nat": False, "hw_version": "10.3"}
        )
        accepted = SimpleNamespace(status_code=200, reason="OK", text="")
        refused = SimpleNamespace(status_code=401, reason="Unauthorized", text="")
        described = SimpleNamespace(status_code=200, json=dict)
        with (
            patch.object(requests, "get", return_value=described),
            patch.object(requests, "post", side_effect=[accepted, refused]),
            self.assertRaisesRegex(ValidationError, r"Unauthorized\(401\)"),
        ):
            self.module.action_set_webstack_settings()

    def test_the_message_names_the_module_whose_answer_cannot_be_read(self):
        """Whoever reads the controllers of a module is told at which address the
        answer was not a module's. A server error came instead of the message."""
        self.module.write({"last_ip": "192.0.2.10", "behind_nat": False})
        answer = SimpleNamespace(
            status_code=200, json=lambda: {"convertor": SERIAL, "sdk": {}}
        )
        with (
            patch.object(requests, "get", return_value=answer),
            self.assertRaisesRegex(ValidationError, r"webstack at 192\.0\.2\.10 is"),
        ):
            self.module.get_controllers()

    def test_the_log_says_with_what_code_a_module_refused_a_command(self):
        """Half the lines about a refused command were about the message itself
        ("not all arguments converted"), not about the refusal."""
        self.module.write({"last_ip": "192.0.2.10", "behind_nat": False})
        refused = SimpleNamespace(
            status_code=503, content=b"busy", json=lambda: json.loads("busy")
        )
        with (
            patch.object(requests, "post", return_value=refused),
            self.assertLogs(level="ERROR") as log,
        ):
            answer = self.module._execute_direct_cmd(
                {"cmd": {"id": 5, "c": "D7", "d": ""}}
            )
        self.assertFalse(answer, "a refusal is not an answer")
        about_something_else = [
            line
            for line in (record.getMessage() for record in log.records)
            if "it returned code 503 with body:\nbusy" not in line
        ]
        self.assertEqual(about_something_else, [])

    @mute_logger("odoo.addons.hr_rfid.models.hr_rfid_webstack")
    def test_a_module_that_does_not_answer_is_still_said_so(self):
        """NEGATIVE: the message about the module stays as it was."""
        self.module.write({"last_ip": "192.0.2.10", "behind_nat": False})
        for fault, said in (
            (requests.ConnectTimeout("late"), "Could not connect to the module"),
            (OSError("no route"), "Module connection error"),
        ):
            with (
                self.subTest(said=said),
                patch.object(requests, "get", side_effect=fault),
                self.assertRaisesRegex(ValidationError, said),
            ):
                self.module.action_check_if_ws_available()
