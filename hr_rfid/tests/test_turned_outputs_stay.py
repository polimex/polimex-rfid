# Copyright 2027 Polimex Holding Ltd.
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
"""An output turned over with another program stays so after a change of an input.

One command (DD) writes both, and Odoo used to write zeros for the outputs: a
lock working the other way round would have been left open or dead.
"""

from importlib.util import module_from_spec, spec_from_file_location

from odoo.tests.common import tagged
from odoo.tools.misc import file_path

from odoo.addons.hr_rfid.tests.test_inputs_eight_and_up import TestInputsEightAndUp


@tagged("standard", "at_install", "rfid", "rfid_inputs")
class TestTurnedOutputsStay(TestInputsEightAndUp):
    def _is(self, hw_version, inputs, **vals):
        self.ctrl.with_context(from_controller=True).write(
            {"hw_version": hw_version, "inputs": inputs, **vals}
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

    def test_a_failed_change_of_such_a_controller_is_sent_again(self):
        self.ctrl.input_mask_ids.unlink()
        self._is("6", 3)
        self._controller_says("07000200")
        self._input(3).with_context(rfid_only_queue=True).i_mask = False
        failed = self._asked("DD")
        failed.status = "Failure"

        failed.with_context(rfid_only_queue=True).resend_action()

        self.assertEqual(self._asked("DD").cmd_data, "03020200")

    def test_a_vending_machine_speaks_of_output_eight_only_with_input_eight_at_zero(
        self,
    ):
        for answer, sent in (
            ("7f010301", "7D010300"),
            ("7f000301", "7D000301"),
        ):
            with self.subTest(answer=answer):
                self.ctrl.input_mask_ids.unlink()
                self._is("16", 8)
                self._controller_says(answer)

                self._input(2).i_mask = False

                self.assertEqual(self._sent(), sent)

    def test_what_is_known_of_output_eight_stays_when_the_answer_cannot_say_it(self):
        self.ctrl.input_mask_ids.unlink()
        self._is("16", 8)
        self._controller_says("7f000301")
        self._controller_says("7f010301")

        self._input(2).i_mask = False

        self.assertEqual(self._sent(), "7D010301")

    def test_an_answer_without_the_outputs_leaves_them_as_known(self):
        self._controller_says("7f7f0500")
        self._controller_says("7f7f")

        self._input(2).i_mask = False

        self.assertEqual(self._sent(), "7D7F0500")

    def test_another_firmware_of_the_same_machine_keeps_output_eight(self):
        self.ctrl.input_mask_ids.unlink()
        self._is("16", 8)
        self._controller_says("7f000301")
        self._is("16", 8, inputs_known=False)
        self._controller_says("7f010301")

        self._input(2).i_mask = False

        self.assertEqual(self._sent(), "7D010301")

    def test_the_update_makes_again_a_change_not_delivered_yet(self):
        self._controller_says("7f7f0000")
        self._input(2).with_context(rfid_only_queue=True).i_mask = False
        self.assertEqual(self._asked("DD").cmd_data, "7D7F0000")
        self._is("10", 10, outputs_known=False)

        self.env.flush_all()
        spec = spec_from_file_location(
            "outputs_migration",
            file_path("hr_rfid/migrations/17.0.2.2.32/post-migrate.py"),
        )
        migration = module_from_spec(spec)
        spec.loader.exec_module(migration)
        migration.migrate(self.env.cr, "17.0.2.2.31")
        self.env.invalidate_all()

        self.assertFalse(self._asked("DD"))
        self.assertEqual(len(self._asked("FB")), 1)
        self._controller_says("7f7f0400")
        self.assertEqual(self._sent(), "7D7F0400")

    def test_a_controller_read_before_the_update_is_asked_first(self):
        """Its inputs are known, its outputs were never kept."""
        self._controller_says("7f7f0000")
        self._is("10", 10, outputs_known=False)

        self._input(2).with_context(rfid_only_queue=True).i_mask = False

        self.assertFalse(self._asked("DD"))
        self.assertEqual(len(self._asked("FB")), 1)
        self._controller_says("7f7f0400")
        self.assertEqual(self._sent(), "7D7F0400")
        self.assertFalse(self._input(2).i_mask)

    def test_a_relay_controller_goes_by_its_setting(self):
        self._is("31", 5)
        self._controller_says("1f000000")
        self._is("31", 5, outputs_known=False)

        self._input(2).i_mask = False

        self.assertEqual(self._sent(), "1D000000")
