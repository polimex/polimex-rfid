# Copyright 2026 Polimex Holding Ltd.
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
"""The inputs of a controller, as it reports them and as they are written back.

Inputs 8 and up were always read as unchecked, so a change of any other input
wrote the emergency input of an iCON180 (number 10) turned over - and with
nothing connected to it the doors open and stay open.
"""

from importlib.util import module_from_spec, spec_from_file_location

from odoo.tests.common import HttpCase, TransactionCase, tagged
from odoo.tools.misc import file_path

from odoo.addons.hr_rfid.tests.controller import RFIDController
from odoo.addons.hr_rfid.tests.hardware import one_door

ALL_ON = 0x3FFF


@tagged("standard", "at_install", "rfid", "rfid_inputs")
class TestInputsEightAndUp(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        door, _reader_in, _reader_out = one_door(cls.env, "Inputs", 7180, 5)
        cls.ctrl = door.controller_id
        cls.ctrl.with_context(from_controller=True).write(
            {"hw_version": "10", "sw_version": "747", "inputs": 10}
        )
        cls.Command = cls.env["hr.rfid.command"]

    def _controller_says(self, data):
        command = self.Command.create(
            {
                "webstack_id": self.ctrl.webstack_id.id,
                "controller_id": self.ctrl.id,
                "cmd": "FB",
                "status": "Process",
            }
        )
        self.ctrl.webstack_id.parse_response(
            {
                "convertor": self.ctrl.webstack_id.serial,
                "response": {"id": 5, "c": "FB", "e": 0, "d": data},
            },
            direct_cmd=command,
        )

    def _checked(self):
        return self.ctrl.input_mask_ids.filtered("i_mask").mapped("i_number")

    def _sent(self):
        return self.Command.search(
            [("controller_id", "=", self.ctrl.id), ("cmd", "=", "DD")],
            order="id desc",
            limit=1,
        ).cmd_data

    def _input(self, number):
        return self.ctrl.input_mask_ids.filtered(lambda i: i.i_number == number)

    def test_every_input_is_read(self):
        """The answer of an iCON180 as it leaves the factory."""
        self._controller_says("7f7f0000")

        self.assertEqual(self._checked(), list(range(1, 11)))
        self.assertEqual(self.ctrl.inputs_mask, ALL_ON)
        self.assertFalse(self.ctrl.emergency_input_when_open)

    def test_the_first_input_of_the_second_byte_is_the_eighth(self):
        self._controller_says("00010000")

        self.assertEqual(self._checked(), [8])

    def test_a_change_of_one_input_leaves_the_emergency_input_alone(self):
        self._controller_says("7f7f0000")

        self.ctrl.write({"input_mask_ids": [(1, self._input(2).id, {"i_mask": False})]})

        self.assertEqual(self._sent(), "7D7F0000")

    def test_everything_unchecked_is_sent_as_unchecked(self):
        """It used to send what was there before."""
        self._controller_says("07000000")

        self.ctrl.input_mask_ids.write({"i_mask": False})

        self.assertEqual(self._sent(), "00000000")

    def test_everything_reported_unchecked_is_shown_so(self):
        self._controller_says("7f7f0000")

        self._controller_says("00000000")

        self.assertEqual(self._checked(), [])

    def test_the_screen_warns_about_the_emergency_input_only(self):
        self._controller_says("7f7f0000")

        self._input(9).i_mask = False
        self.assertFalse(self.ctrl.emergency_input_when_open)
        self._input(10).i_mask = False

        self.assertEqual(self.ctrl.emergency_input, 10)
        self.assertTrue(self.ctrl.emergency_input_when_open)

        # An older firmware does not turn that input over.
        self.ctrl.with_context(from_controller=True).sw_version = "744"
        self.assertFalse(self.ctrl.emergency_input_when_open)

    def test_inputs_without_a_row_stay_as_reported(self):
        """A board attached to a relay controller: its inputs are not on the screen."""
        self.ctrl.with_context(from_controller=True).write(
            {"hw_version": "31", "inputs": 5}
        )
        self._controller_says("5f7f0000")

        self.ctrl.relay_output_mask = True

        self.assertEqual(self._sent(), "5F7F7F7F")

    def _asked(self, command, status=("Wait", "Process")):
        return self.Command.search(
            [
                ("controller_id", "=", self.ctrl.id),
                ("cmd", "=", command),
                ("status", "in", status),
            ]
        )

    def test_a_change_before_the_first_reading_waits_for_the_answer(self):
        self.ctrl.with_context(from_controller=True).write(
            {"hw_version": "31", "inputs": 5}
        )

        self.ctrl.relay_output_mask = True

        self.assertFalse(self._asked("DD"))
        self.assertEqual(len(self._asked("FB")), 1)
        self._controller_says("5f7f0000")
        self.assertEqual(self._sent(), "5F7F7F7F")
        self.assertTrue(self.ctrl.relay_output_mask)

    def test_an_answer_older_than_the_change_does_not_undo_it(self):
        self._controller_says("7f7f0000")
        reading = self.ctrl.with_context(rfid_only_queue=True).read_input_masks_cmd()
        self._input(2).with_context(rfid_only_queue=True).i_mask = False
        reading.status = "Process"

        self.ctrl.webstack_id.parse_response(
            {
                "convertor": self.ctrl.webstack_id.serial,
                "response": {"id": 5, "c": "FB", "e": 0, "d": "7f7f0000"},
            },
            direct_cmd=reading,
        )

        self.assertFalse(self._input(2).i_mask)

    def _failed_change(self):
        """Input 2 unchecked, written as it was before inputs 8 and up were read."""
        return self.Command.create(
            {
                "webstack_id": self.ctrl.webstack_id.id,
                "controller_id": self.ctrl.id,
                "cmd": "DD",
                "cmd_data": "7D000000",
                "status": "Failure",
            }
        ).with_context(rfid_only_queue=True)

    def test_a_failed_change_sent_again_carries_the_inputs_of_now(self):
        self._controller_says("7d7f0000")

        self._failed_change().resend_action()

        self.assertEqual(self._sent(), "7D7F0000")

    def test_a_failed_change_the_screen_no_longer_shows_is_not_sent_again(self):
        self._controller_says("7f7f0000")

        answer = self._failed_change().resend_action()

        self.assertFalse(self._asked("DD"))
        self.assertEqual(answer["params"]["type"], "warning")

    def test_a_failed_change_of_an_input_above_the_seventh_read_back_since(self):
        self._controller_says("7f7f0000")
        failed = self._failed_change()
        failed.cmd_data = "7F7D0000"

        answer = failed.resend_action()

        self.assertFalse(self._asked("DD"))
        self.assertEqual(answer["params"]["type"], "warning")

    def test_a_failed_change_waits_for_a_controller_not_known_yet(self):
        self._controller_says("7d000000")
        self.ctrl.with_context(from_controller=True).inputs_known = False

        self._failed_change().resend_action()

        self.assertFalse(self._asked("DD"))
        self._controller_says("7f7f0000")
        self.assertEqual(self._sent(), "7D7F0000")

    def _change_waiting_for_an_answer(self):
        self._controller_says("7f7f0000")
        self.ctrl.with_context(from_controller=True).inputs_known = False
        self._input(2).with_context(rfid_only_queue=True).i_mask = False
        self.assertEqual(len(self._asked("FB")), 1)

    def test_a_controller_that_was_switched_off_is_asked_again(self):
        self._change_waiting_for_an_answer()
        self._asked("FB").status = "Failure"

        self.Command.with_context(rfid_only_queue=True)._sync_clocks()

        self.assertEqual(len(self._asked("FB")), 1)
        self._controller_says("7f7f0000")
        self.assertEqual(self._sent(), "7D7F0000")

    def test_what_was_meant_for_another_device_waits_for_the_answer_of_this_one(self):
        self._controller_says("7f7f0000")
        self._input(2).with_context(rfid_only_queue=True).i_mask = False
        self.assertEqual(len(self._asked("DD")), 1)
        self.ctrl.with_context(from_controller=True).inputs_known = False

        self.ctrl._hold_back_inputs()

        self.assertFalse(self._asked("DD"))
        self._controller_says("7f030000")
        self.assertEqual(self._sent(), "7D070000")

    def test_a_change_waiting_follows_the_controller_to_a_new_module(self):
        self._change_waiting_for_an_answer()
        new_module = self.ctrl.webstack_id.copy({"serial": "718099", "name": "New"})

        self.ctrl.with_context(from_controller=True).webstack_id = new_module
        self.Command._follow_moved_controllers(self.ctrl)

        self.assertEqual(self._asked("FB").webstack_id, new_module)

    def _update_from_the_old_reading(self):
        self.ctrl.with_context(from_controller=True).inputs_known = False
        self.env.flush_all()
        spec = spec_from_file_location(
            "inputs_migration",
            file_path("hr_rfid/migrations/18.0.2.5.31/post-migrate.py"),
        )
        migration = module_from_spec(spec)
        spec.loader.exec_module(migration)
        migration.migrate(self.env.cr, "18.0.2.5.28")
        self.env.invalidate_all()

    def test_the_update_holds_back_a_change_not_delivered_yet(self):
        self._controller_says("7f7f0000")
        self._input(2).with_context(rfid_only_queue=True).i_mask = False
        self._asked("DD").cmd_data = "7D000000"
        self.ctrl.input_mask_ids.filtered(lambda i: i.i_number > 7).with_context(
            from_controller=True
        ).write({"i_mask": False})

        self._update_from_the_old_reading()

        self.assertFalse(self._asked("DD"))
        self.assertEqual(len(self._asked("FB")), 1)
        self._controller_says("7f7b0000")
        # Input 2 as the person chose it, input 10 as the controller has it.
        self.assertEqual(self._sent(), "7D7B0000")

    def test_the_update_keeps_an_emergency_input_put_right(self):
        """Checked again by a person, and not delivered yet."""
        self._controller_says("7f000000")
        self._input(10).with_context(rfid_only_queue=True).i_mask = True

        self._update_from_the_old_reading()
        self._controller_says("7f000000")

        self.assertEqual(self._sent(), "7F040000")

    def test_the_update_asks_a_relay_controller_too(self):
        self.ctrl.with_context(from_controller=True).write(
            {"hw_version": "31", "inputs": 5}
        )
        self._controller_says("7f000000")

        self._update_from_the_old_reading()
        self._input(2).i_mask = False

        self.assertFalse(self._asked("DD"))
        self._controller_says("7f7f0000")
        self.assertEqual(self._sent(), "7D7F0000")

    def test_the_update_leaves_a_small_controller_alone(self):
        self.ctrl.with_context(from_controller=True).inputs = 5
        self._controller_says("1f000000")

        self._update_from_the_old_reading()

        self.assertTrue(self.ctrl.inputs_known)
        self.assertFalse(self._asked("FB"))

    def test_the_update_holds_back_a_change_to_one_that_never_answered(self):
        """A relay controller, its outputs switched before it was ever read."""
        self.ctrl.with_context(from_controller=True).write(
            {"hw_version": "31", "inputs": 5, "relay_output_mask": True}
        )
        self.ctrl.input_mask_ids.unlink()
        self.ctrl.with_context(rfid_only_queue=True)._base_command("DD", "00007F7F")

        self._update_from_the_old_reading()

        self.assertFalse(self._asked("DD"))
        self.assertEqual(len(self._asked("FB")), 1)
        self._controller_says("5f7f0000")
        self.assertEqual(self._sent(), "5F7F7F7F")

    def test_a_short_answer_changes_nothing(self):
        self.ctrl.input_mask_ids.unlink()
        self.ctrl.with_context(from_controller=True).inputs_known = False

        self._controller_says("7f")

        self.assertFalse(self.ctrl.inputs_known)
        self.ctrl.with_context(from_controller=True).inputs = 5
        self._controller_says("1f")
        self.assertEqual(self._checked(), [1, 2, 3, 4, 5])

    def test_a_change_made_while_the_answer_was_read_is_sent(self):
        self._controller_says("7f7f0000")
        self._input(2).with_context(from_controller=True).write(
            {"i_mask": False, "waits_to_be_sent": True}
        )

        self.Command.with_context(rfid_only_queue=True)._sync_clocks()

        self.assertEqual(self._sent(), "7D7F0000")
        self.assertFalse(self._input(2).waits_to_be_sent)


@tagged("standard", "at_install", "rfid", "rfid_inputs")
class TestAnotherFirmwareIsAskedAboutItsInputs(RFIDController, HttpCase):
    """Between two versions of a relay controller's firmware the second byte
    of its inputs went from unused to in use."""

    readonly_enabled = False

    def _reads_itself(self, f0):
        ctrl = self.c_130
        ctrl.read_controller_information_cmd()
        response = self._hearbeat(ctrl.webstack_id)
        self.assertEqual(response["cmd"]["c"], "F0")
        return self._send_cmd_response(response, f0)

    def test_only_when_the_firmware_is_another(self):
        self._add_iCon130()
        ctrl = self.c_130
        ctrl.with_context(from_controller=True).inputs_known = True
        described = self.default_F0[int(ctrl.hw_version)]

        self.assertEqual(self._reads_itself(described), {})
        self.assertTrue(ctrl.inputs_known)

        answer = self._reads_itself(described[:12] + "070909" + described[18:])
        self.assertEqual(answer["cmd"]["c"], "FB")
        self.assertFalse(ctrl.inputs_known)

    def test_another_device_does_not_take_the_outputs_of_the_old_one(self):
        self._add_iCon130()
        ctrl = self.c_130
        ctrl.with_context(from_controller=True).write(
            {"inputs_known": True, "outputs_turned": 4, "outputs_known": True}
        )
        described = self.default_F0[int(ctrl.hw_version)]
        serial = ctrl.serial_number

        self._reads_itself(described[:4] + "09080706" + described[12:])

        self.assertNotEqual(ctrl.serial_number, serial)
        self.assertFalse(ctrl.outputs_turned or ctrl.outputs_known)

    def test_an_input_unchecked_meanwhile_stays_unchecked(self):
        """The fire panel wired to a contact that opens, chosen on purpose."""
        self._add_iCon130()
        ctrl = self.c_130.with_context(rfid_only_queue=True)
        ctrl.with_context(from_controller=True).inputs_known = True
        ctrl.input_mask_ids.with_context(from_controller=True).unlink()
        ctrl.with_context(from_controller=True).inputs = 9
        ctrl.input_mask_ids._generate_input_masks(ctrl, 0x3FFF)
        described = self.default_F0[int(ctrl.hw_version)]
        ctrl.read_controller_information_cmd()
        asked = self._hearbeat(ctrl.webstack_id)
        self.assertEqual(asked["cmd"]["c"], "F0")

        ctrl.input_mask_ids.filtered(lambda i: i.i_number == 9).i_mask = False
        self._send_cmd_response(asked, described[:12] + "070909" + described[18:])

        ctrl.process_input_masks(0x3FFF, b"\x00\x00")
        self.assertEqual(
            self.env["hr.rfid.command"]
            .search(
                [("controller_id", "=", ctrl.id), ("cmd", "=", "DD")],
                order="id desc",
                limit=1,
            )
            .cmd_data[:4],
            "7F7D",
        )
