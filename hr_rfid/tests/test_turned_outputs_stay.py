# Copyright 2027 Polimex Holding Ltd.
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
"""An output turned over with another program stays so after a change of an input,
and one that is not is not turned over by it."""

from importlib.util import module_from_spec, spec_from_file_location

from odoo.modules.module import get_module_resource
from odoo.tests.common import tagged

from odoo.addons.hr_rfid.tests.test_inputs_eight_and_up import TestInputsEightAndUp


@tagged("standard", "at_install", "rfid", "rfid_inputs")
class TestTurnedOutputsStay(TestInputsEightAndUp):
    def _is(self, hw_version, inputs, **vals):
        self.ctrl.with_context(from_controller=True).write(
            dict(vals, hw_version=hw_version, inputs=inputs)
        )

    def test_they_go_back_as_the_controller_has_them(self):
        self._controller_says("7f7f0501")

        self._input(2).i_mask = False

        self.assertEqual(self._sent(), "7D7F0501")

    def test_some_controllers_are_told_in_the_second_byte(self):
        for hw_version in ("6", "8"):
            with self.subTest(hw_version=hw_version):
                self.ctrl.input_mask_ids.unlink()
                self._is(hw_version, 3)
                self._controller_says("07000200")

                self._input(3).i_mask = False

                self.assertEqual(self._sent(), "03020200")
                self.assertEqual(self._checked(), [1, 2])

    def _vending_machine_says(self, *answers):
        self.ctrl.input_mask_ids.unlink()
        self._is("16", 8)
        for answer in answers:
            self._controller_says(answer)

    def test_a_vending_machine_does_not_say_output_eight_with_input_eight(self):
        self._vending_machine_says("7f010301")

        self._input(2).i_mask = False

        self.assertEqual(self._sent(), "7D010300")

    def test_what_is_known_of_output_eight_stays(self):
        self._vending_machine_says("7f000301", "7f010301")

        self._input(2).i_mask = False

        self.assertEqual(self._sent(), "7D010301")

    def test_a_failed_change_from_before_the_update_can_be_sent_again(self):
        self._vending_machine_says("7f010000")
        self._input(2).with_context(rfid_only_queue=True).i_mask = False
        failed = self._asked("DD")
        failed.write({"cmd_data": "7D010001", "status": "Failure"})

        failed.with_context(rfid_only_queue=True).resend_action()

        self.assertEqual(self._asked("DD").cmd_data, "7D010000")

    def test_the_update_forgets_what_was_never_said(self):
        self._vending_machine_says("7f010000")
        self.ctrl.with_context(from_controller=True).inputs_mask |= 1 << 21
        self._input(2).with_context(rfid_only_queue=True).i_mask = False
        self.assertEqual(self._asked("DD").cmd_data, "7D010001")

        self._update()

        self.assertFalse(self._asked("DD"))
        self._controller_says("7f010001")
        self.assertEqual(self._sent(), "7D010000")

    def test_the_update_asks_what_the_old_change_has_left(self):
        self.ctrl.input_mask_ids.unlink()
        self._is("6", 3)
        self._controller_says("07000200")

        self._update()
        self._input(3).with_context(rfid_only_queue=True).i_mask = False

        self.assertFalse(self._asked("DD"))
        self._controller_says("07000000")
        self.assertEqual(self._sent(), "03000000")

    def _update(self):
        self.env["base"].flush()
        spec = spec_from_file_location(
            "outputs_migration",
            get_module_resource(
                "hr_rfid", "migrations", "15.0.2.5.34", "post-migrate.py"
            ),
        )
        migration = module_from_spec(spec)
        spec.loader.exec_module(migration)
        migration.migrate(self.env.cr, "15.0.2.5.33")
        self.env.cache.invalidate()
