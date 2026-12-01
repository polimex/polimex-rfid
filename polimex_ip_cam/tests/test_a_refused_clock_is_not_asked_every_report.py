"""A camera that refuses to have its clock set is not asked on every report.

A camera reports itself every half a minute or so, and a clock that is more
than five minutes off is set from here. A camera with a wrong password
refuses - and used to be asked again on every report: a refused command and
an error in the server log every half a minute, for as long as nobody
corrected the password.

What is promised here:

- after a refusal the camera is asked again only an hour later;
- while a request is waiting, a second one is not queued;
- a camera that accepted its clock is set again as soon as it drifts.
"""

from datetime import timedelta
from unittest.mock import patch

from odoo import fields
from odoo.tests.common import TransactionCase, tagged

from odoo.addons.polimex_ip_cam.helpers.camera_api import HikvisionCamera

TIME = {
    "timeMode": "manual",
    "timeZone": "GMT-02:00",
    "localTime": "2026-11-30T12:00:00",
}
REFUSED = {"status": "failed", "error": "401 Unauthorized"}
ACCEPTED = {"status": "success", "response": "OK"}


@tagged("post_install", "-at_install", "polimex_ip_cam", "ipcam_clock")
class TestARefusedClockIsNotAskedEveryReport(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.camera = cls.env["cctv.camera"].create(
            {
                "name": "Gate camera",
                "company_id": cls.env.company.id,
                "ip_address": "192.0.2.10",
                "port": 80,
                "username": "admin",
                "password": "a wrong one",
            }
        )
        cls.Command = cls.env["cctv.camera.command"]

    def _report_with_a_wrong_clock(self, answer):
        """What a report with a drifted clock does; how often the camera was
        asked, and the command that was queued.

        A queued command is sent once the report is committed; a test commits
        nothing, so the sending is done here.
        """
        with patch.object(
            HikvisionCamera, "set_time_config", return_value=answer
        ) as asked:
            command = self.Command._queue_time_sync(self.camera, TIME)
            command.action_execute()
        return asked.call_count, command

    def test_a_refusal_is_not_repeated_on_the_next_report(self):
        asked, command = self._report_with_a_wrong_clock(REFUSED)
        self.assertEqual((asked, command.state), (1, "error"))

        asked, again = self._report_with_a_wrong_clock(REFUSED)

        self.assertEqual(asked, 0, "the camera was asked again at once")
        self.assertFalse(again, "a second command was queued")

    def test_a_refusing_camera_is_asked_again_after_an_hour(self):
        _asked, command = self._report_with_a_wrong_clock(REFUSED)
        command.execution_time = fields.Datetime.now() - timedelta(
            seconds=self.Command.TIME_SYNC_RETRY_AFTER_REFUSAL_S + 1
        )

        asked, again = self._report_with_a_wrong_clock(ACCEPTED)

        self.assertEqual((asked, again.state), (1, "done"))

    def test_a_waiting_request_is_not_doubled(self):
        waiting = self.Command.with_context(no_hardware_commands=True).create(
            {
                "camera_id": self.camera.id,
                "command_type": "set_time",
                "request_data": "timeMode=manual",
            }
        )
        self.assertEqual(waiting.state, "new")

        asked, again = self._report_with_a_wrong_clock(ACCEPTED)

        self.assertEqual(asked, 0)
        self.assertFalse(again)

    def test_a_camera_that_accepted_is_set_again_when_it_drifts(self):
        self._report_with_a_wrong_clock(ACCEPTED)

        asked, again = self._report_with_a_wrong_clock(ACCEPTED)

        self.assertEqual((asked, again.state), (1, "done"))

    def test_the_request_carries_what_the_camera_is_sent(self):
        with patch.object(
            HikvisionCamera, "set_time_config", return_value=ACCEPTED
        ) as asked:
            self.Command._queue_time_sync(self.camera, TIME).action_execute()

        self.assertEqual(asked.call_args.args[0], TIME)
