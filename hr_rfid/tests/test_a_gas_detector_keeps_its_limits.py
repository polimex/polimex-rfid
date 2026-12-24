# Copyright 2026 Polimex Holding Ltd.
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
"""The gas detector (hardware 25) goes by two limits: from how much gas the
alarm starts and where it stops. The command that gives a door controller the
schedules of its outputs writes these two limits there."""

from odoo.tests.common import TransactionCase, tagged

from odoo.addons.hr_rfid.tests.hardware import one_door


@tagged("standard", "at_install", "rfid", "rfid_schedules")
class TestAGasDetectorKeepsItsLimits(TransactionCase):
    def _written_after_a_schedule_is_chosen(self, hardware):
        door, _reader_in, _reader_out = one_door(self.env, "Outputs", 7190, 6)
        ctrl = door.controller_id
        ctrl.with_context(from_controller=True).write(
            {"hw_version": hardware, "outputs": 2, "time_schedules": 8}
        )
        schedule = self.env["hr.rfid.time.schedule"].search(
            [("number", "=", 2)], limit=1
        )
        ctrl.output_ts_ids = [
            (0, 0, {"output_number": 1, "time_schedule_id": schedule.id})
        ]
        return self.env["hr.rfid.command"].search_count(
            [("controller_id", "=", ctrl.id), ("cmd", "=", "DF")]
        )

    def test_a_door_controller_gets_the_schedule(self):
        self.assertEqual(self._written_after_a_schedule_is_chosen("11"), 1)

    def test_a_gas_detector_is_not_written(self):
        self.assertEqual(self._written_after_a_schedule_is_chosen("25"), 0)
