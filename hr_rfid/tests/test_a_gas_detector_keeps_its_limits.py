# Copyright 2026 Polimex Holding Ltd.
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
"""The gas detector (hardware 25) goes by two limits: from how much gas the
alarm starts and where it stops. The command that gives a door controller the
schedules of its outputs writes these two limits there."""

from odoo.tests.common import HttpCase, tagged

from .controller import RFIDController


@tagged("standard", "post_install", "-at_install", "rfid", "rfid_schedules")
class TestAGasDetectorKeepsItsLimits(RFIDController, HttpCase):
    _registry_readonly_enabled = False

    def _found(self, hardware):
        """A controller Odoo has just met, with an answer to its first F0."""
        ctrl = self.env["hr.rfid.ctrl"].create(
            {
                "name": "Just found",
                "ctrl_id": self._get_id_num(),
                "webstack_id": self.test_webstack_10_3_id.id,
            }
        )
        ctrl.read_controller_information_cmd()
        asked = self._hearbeat(ctrl.webstack_id)
        self._send_cmd_response(asked, hardware + self.default_F0[11][4:])
        return ctrl

    def _sent(self, ctrl, cmd):
        return self.env["hr.rfid.command"].search_count(
            [("controller_id", "=", ctrl.id), ("cmd", "=", cmd)]
        )

    def _schedule_for_the_first_output(self, ctrl):
        schedule = self.env["hr.rfid.time.schedule"].search(
            [("company_id", "=", self.test_company_id), ("number", "=", 2)]
        )
        ctrl.output_ts_ids = [
            (0, 0, {"output_number": 1, "time_schedule_id": schedule.id})
        ]

    def test_a_door_controller_is_asked_and_gets_the_schedule(self):
        ctrl = self._found("0101")
        self.assertEqual(ctrl.hw_version, "11")
        self.assertEqual(self._sent(ctrl, "FF"), 1)

        self._schedule_for_the_first_output(ctrl)

        self.assertEqual(self._sent(ctrl, "DF"), 1)

    def test_a_gas_detector_is_neither_asked_nor_written(self):
        ctrl = self._found("0205")
        self.assertEqual(ctrl.hw_version, "25")
        self.assertEqual(self._sent(ctrl, "FF"), 0, "it would answer with its limits")

        self._schedule_for_the_first_output(ctrl)

        self.assertEqual(self._sent(ctrl, "DF"), 0, "it would change its limits")
