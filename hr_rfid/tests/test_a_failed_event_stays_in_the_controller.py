import json
from unittest.mock import patch

from odoo.http import request
from odoo.tests.common import HttpCase, tagged
from odoo.tools import mute_logger

from odoo.addons.hr_rfid.controllers.main import WebRfidController
from odoo.addons.hr_rfid.controllers.polimex import FAILED_EVENT_REFUSALS_MAX

from .controller import RFIDController


@tagged("rfid_webstack")
class AFailedEventStaysInTheController(RFIDController, HttpCase):
    """An old module erases an event from the controller at "HTTP 200" and
    sends it again at anything else. A failure here must lose no passage, and
    one that never passes must not hold up the module."""

    def setUp(self):
        super().setUp()
        self._add_iCon110()
        self.webstack = self.c_110.webstack_id
        self.minute = 0

    def _failing(self, times=None):
        """The passage is recorded, then the handling fails."""
        original = WebRfidController._parse_event
        left = [times]

        def fails(controller, post_data, webstack):
            result = original(controller, post_data=post_data, webstack=webstack)
            if left[0] == 0:
                return result
            if left[0]:
                left[0] -= 1
            raise ValueError("it failed after the passage was written")

        return patch.object(WebRfidController, "_parse_event", fails)

    @mute_logger("odoo.addons.hr_rfid.controllers.main")
    def _passage(self, rpc=False, **changes):
        event = {
            "bos": 1,
            "tos": 1,
            "card": self.test_card_employee.number,
            "cmd": "FA",
            "date": self.test_date_10_3,
            "day": self.test_dow_10_3,
            "dt": "00000000000000",
            "time": "10:%02d:00" % self.minute,
            "err": 0,
            "event_n": 3,
            "id": self.c_110.ctrl_id,
            "reader": 1,
        }
        event.update(changes)
        report = {
            "convertor": self.webstack.serial,
            "event": event,
            "key": self.webstack.key,
        }
        if rpc:
            report = {"jsonrpc": "2.0", "id": 7, "params": report}
        return self.url_open(
            self.app_url,
            data=json.dumps(report),
            timeout=20,
            headers={"Content-Type": "application/json"},
        )

    def _on_record(self):
        return self.env["hr.rfid.event.user"].search_count(
            [("door_id", "in", self.c_110.door_ids.ids)]
        )

    def _failures(self):
        return self.env["hr.rfid.event.system"].search_count(
            [
                ("webstack_id", "=", self.webstack.id),
                ("error_description", "ilike", "it failed after"),
            ]
        )

    def test_a_failure_that_passes_loses_no_passage_and_doubles_none(self):
        with self._failing(times=1):
            self.assertEqual(self._passage().status_code, 500)
            self.assertEqual(self._on_record(), 0)
            self.assertEqual(self._passage().status_code, 200)
        self.assertEqual(self._on_record(), 1)
        self.assertEqual(self._failures(), 1)
        self.assertEqual(
            self.c_110.read(["refused_event_count"])[0]["refused_event_count"], 0
        )

    def test_a_passage_that_never_passes_does_not_stop_the_module(self):
        with self._failing():
            told = [
                self._passage().status_code
                for _try in range(FAILED_EVENT_REFUSALS_MAX + 1)
            ]
        self.assertEqual(told, [500] * FAILED_EVENT_REFUSALS_MAX + [200])
        self.assertGreaterEqual(self._failures(), 1)
        self.minute = 1
        self.assertEqual(self._passage().status_code, 200)
        self.assertEqual(self._on_record(), 1)

    def test_the_next_passage_starts_its_own_count(self):
        with self._failing():
            for _try in range(FAILED_EVENT_REFUSALS_MAX):
                self._passage()
            self.minute = 1
            self.assertEqual(self._passage().status_code, 500)

    def test_a_controllers_question_is_not_kept_for_later(self):
        with self._failing():
            self.assertEqual(self._passage(event_n=64).status_code, 200)

    def test_an_event_from_an_unknown_address_is_accepted(self):
        with self._failing():
            self.assertEqual(self._passage(id=self.c_110.ctrl_id + 9).status_code, 200)

    def test_a_module_that_reads_the_reply_is_told_in_it(self):
        with self._failing():
            reply = self._passage(rpc=True)
        self.assertEqual(reply.status_code, 200)
        self.assertEqual(reply.json()["result"], {"status": 500})

    def test_a_database_busy_through_every_try_erases_nothing(self):
        """Odoo runs the report again by itself; when that does not help
        either, the module is told to keep it."""

        tries = []

        def busy(controller, post_data, webstack):
            tries.append(True)
            request.env.cr.execute(
                "DO $$ BEGIN RAISE EXCEPTION 'taken' USING ERRCODE = '40001'; END $$"
            )

        logs = mute_logger(
            "odoo.http",
            "odoo.service.model",
            "odoo.sql_db",
            "odoo.addons.base.models.ir_http",
        )
        with (
            logs,
            patch("random.uniform", return_value=0),
            patch.object(WebRfidController, "_parse_event", busy),
        ):
            self.assertEqual(self._passage().status_code, 500)
        self.assertGreater(len(tries), 1)

    def test_a_command_that_cannot_be_put_together_costs_no_passage(self):
        command = self.env["hr.rfid.command"].create(
            {
                "webstack_id": self.webstack.id,
                "controller_id": self.c_110.id,
                "cmd": "D1",
                "card_number": False,
            }
        )
        self.env["hr.rfid.command"].search(
            [
                ("webstack_id", "=", self.webstack.id),
                ("status", "in", ("Wait", "Process")),
                ("id", "!=", command.id),
            ]
        ).write({"status": "Success"})
        with mute_logger("odoo.addons.hr_rfid.models.hr_rfid_webstack"):
            self.assertEqual(self._passage().status_code, 200)
        self.assertEqual(self._on_record(), 1)
        self.assertEqual(command.read(["status"])[0]["status"], "Failure")
