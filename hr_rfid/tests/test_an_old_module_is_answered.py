# Part of Polimex Modules. See LICENSE file for full copyright and licensing details.
"""An old module sends its report alone, without the envelope of JSON-RPC.

It reads the status line of the answer, and a command in the body. "HTTP 200"
means delivered: the passage is erased from the controller. Refused, the module
must hear an error, and it keeps what it could not hand over.
"""

import json
from datetime import datetime
from unittest.mock import patch

from odoo.http import request
from odoo.tests.common import HttpCase, tagged
from odoo.tools import mute_logger

from odoo.addons.hr_rfid.controllers.main import WebRfidController

from .common import create_card, create_contacts, create_webstacks

CARD = "0012340001"


@tagged("post_install", "-at_install", "rfid", "rfid_webstack")
class TestAnOldModuleIsAnswered(HttpCase):
    def setUp(self):
        super().setUp()
        self.env["res.lang"]._activate_lang("en_US")
        self.env.company.partner_id.lang = "en_US"
        self.module = create_webstacks(self.env, webstacks=1, controllers=[2])
        self.module.write({"hw_version": "10.3", "version": "1.30", "tz": "UTC"})
        self.ctrl = self.module.controllers
        self.contact = create_contacts(self.env, ["Guest"])
        create_card(self.env, CARD, self.contact)
        self._commands().unlink()

    def _commands(self):
        return self.env["hr.rfid.command"].search(
            [("webstack_id", "=", self.module.id)]
        )

    def _rows(self):
        return self.env["hr.rfid.event.system"].search(
            [("webstack_id", "=", self.module.id)]
        )

    def _passages(self):
        return self.env["hr.rfid.event.user"].search(
            [("door_id", "in", self.ctrl.door_ids.ids)]
        )

    def _post(self, body):
        self.env.flush_all()
        response = self.url_open(
            "/hr/rfid/event",
            data=json.dumps(body),
            timeout=60,
            headers={"Content-Type": "application/json"},
        )
        self.env.invalidate_all()
        return response

    def _alive(self, **changes):
        return {
            "convertor": self.module.serial,
            "key": "0000",
            "FW": "1.30",
            "heartbeat": 1,
            **changes,
        }

    def _passage(self, **changes):
        now = datetime.utcnow()
        event = {
            "bos": 1,
            "tos": 1,
            "card": CARD,
            "cmd": "FA",
            # The day first, as a module before 1.35 says it.
            "date": now.strftime("%d.%m.%y"),
            "day": 1,
            "dt": "00000000000000",
            "time": now.strftime("%H:%M:%S"),
            "err": 0,
            "event_n": 3,
            "id": self.ctrl.ctrl_id,
            "reader": 1,
        }
        report = {"convertor": self.module.serial, "key": "0000", "event": event}
        return {**report, **changes}

    def test_it_says_that_it_is_alive(self):
        reply = self._post(self._alive())
        self.assertEqual((reply.status_code, reply.text), (200, ""))
        self.assertEqual(self.module.version, "1.30")
        self.assertFalse(self._rows())

    def test_a_passage_is_recorded_and_delivered(self):
        reply = self._post(self._passage())
        self.assertEqual((reply.status_code, reply.text), (200, ""))
        passage = self._passages()
        self.assertEqual(passage.contact_id, self.contact)
        self.assertEqual(passage.event_action, "1")
        self.assertFalse(self._rows())

    def test_a_command_travels_in_the_answer(self):
        """The body is the command alone: such a module knows no envelope."""
        command = self.env["hr.rfid.command"].create(
            {
                "webstack_id": self.module.id,
                "controller_id": self.ctrl.id,
                "cmd": "F6",
                "status": "Wait",
            }
        )
        for report in (self._alive(), self._passage()):
            with self.subTest(report=list(report)):
                command.status = "Wait"
                reply = self._post(report)
                self.assertEqual(reply.status_code, 200)
                self.assertEqual(
                    reply.json(),
                    {"cmd": {"id": self.ctrl.ctrl_id, "c": "F6", "d": ""}},
                )
                self.assertEqual(command.status, "Process")

    def test_refused_it_hears_an_error_and_keeps_the_passage(self):
        for key, active, why in (
            ("DEAD", True, "Webstack key and key in json did not match"),
            ("0000", False, "Webstack is not active"),
        ):
            with self.subTest(why=why):
                self._rows().unlink()
                self.module.active = active
                reply = self._post(self._passage(key=key))
                self.assertEqual((reply.status_code, reply.text), (400, ""))
                self._post(self._passage(key=key))
                self.assertFalse(self._passages())
                row = self._rows()
                self.assertEqual(row.mapped("error_description"), [why])
                self.assertEqual(row.occurrences, 2)

    def test_a_module_nobody_registered_hears_an_error(self):
        self.env["ir.config_parameter"].set_param("hr_rfid.save_new_webstacks", "False")
        reply = self._post(self._alive(convertor="999999"))
        self.assertEqual((reply.status_code, reply.text), (400, ""))

    def test_a_module_that_reads_the_answer_is_told_in_it_as_before(self):
        """NEGATIVE: with the envelope the refusal is in the body."""
        for envelope in ({"jsonrpc": "2.0"}, {"id": 7}):
            with self.subTest(envelope=envelope):
                reply = self._post({**envelope, "params": self._alive(key="DEAD")})
                self.assertEqual(reply.status_code, 200)
                self.assertEqual(
                    reply.json(),
                    {
                        "jsonrpc": "2.0",
                        "id": envelope.get("id"),
                        "result": {"status": 400},
                    },
                )

    @mute_logger("odoo.addons.hr_rfid.controllers.main")
    def test_what_odoo_cannot_handle_is_written_down_and_delivered(self):
        """It would come again for ever and hold up all the others."""
        report = self._passage()
        report["event"]["event_n"] = 1  # not implemented
        reply = self._post(report)
        self.assertEqual((reply.status_code, reply.text), (200, ""))
        self.assertEqual(self._rows().mapped("error_description"), ["Not Implemented"])

    def test_a_database_busy_through_every_try_erases_nothing(self):
        """Odoo handles the report again by itself; when that does not help
        either, the module is told to keep it."""
        tries = []

        def busy(controller, post_data, webstack):
            tries.append(True)
            request.env.cr.execute(
                "DO $$ BEGIN RAISE EXCEPTION 'taken' USING ERRCODE = '40001'; END $$"
            )

        with (
            mute_logger("odoo.http", "odoo.service.model", "odoo.sql_db"),
            patch("random.uniform", return_value=0),
            patch.object(WebRfidController, "_parse_event", busy),
        ):
            self.assertEqual(self._post(self._passage()).status_code, 500)
            self.assertGreater(len(tries), 1)
            # NEGATIVE: with the envelope the error is in the body.
            reply = self._post({"jsonrpc": "2.0", "params": self._passage()})
        self.assertEqual(reply.status_code, 200)
        self.assertIn("SerializationFailure", reply.json()["error"]["data"]["name"])

    def test_a_report_of_another_device_is_answered(self):
        """A device that is not a module has no number of a module in it."""
        reply = self._post({"something": "else"})
        self.assertEqual((reply.status_code, reply.text), (200, ""))

    @mute_logger("odoo.http")
    def test_an_error_of_odoo_is_still_said(self):
        """NEGATIVE: an error that is not of the busy database is in the body."""
        with patch.object(
            WebRfidController, "_parse_raw_data", side_effect=TypeError("a bug")
        ):
            reply = self._post({"something": "else"})
        self.assertEqual(reply.json()["error"]["data"]["message"], "a bug")

    def test_another_page_of_odoo_answers_as_before(self):
        """NEGATIVE: only the reports of the modules are answered so."""
        reply = self.url_open(
            "/web/webclient/version_info",
            data="{}",
            headers={"Content-Type": "application/json"},
        )
        self.assertIn("server_version", reply.json()["result"])
