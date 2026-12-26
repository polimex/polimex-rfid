"""What a controller says is shown as it is meant.

A cold store below zero, an output switched from the screen, a relay controller
that lets two persons in only together: in each of these the bytes mean
something else than the same bytes from another model.
"""

from odoo.tests.common import TransactionCase, tagged

from odoo.addons.hr_rfid.controllers import polimex

from .hardware import one_door

# The status answer (B3) up to the temperature, and after the humidity.
STATUS = "0000000000000000%s0000000000000000000000000000"


@tagged("post_install", "-at_install", "rfid", "rfid_said_right")
class TestWhatTheControllerSays(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.door, _reader_in, _reader_out = one_door(cls.env, "Said", 4711, 9)
        cls.ctrl = cls.door.controller_id

    def _answer(self, cmd, data, cmd_data=""):
        command = self.env["hr.rfid.command"].create(
            {
                "webstack_id": self.ctrl.webstack_id.id,
                "controller_id": self.ctrl.id,
                "cmd": cmd,
                "cmd_data": cmd_data,
                "status": "Process",
            }
        )
        self.ctrl.webstack_id.parse_response(
            {
                "convertor": int(self.ctrl.webstack_id.serial),
                "key": self.ctrl.webstack_id.key,
                "response": {"id": self.ctrl.ctrl_id, "c": cmd, "d": data, "e": 0},
            }
        )
        self.assertEqual(command.status, "Success")

    def test_below_zero_is_shown_below_zero(self):
        """-5.0 from a temperature controller 7.45 was shown as -705.0."""
        self.ctrl.hw_version = "22"
        for said, temperature in (
            ("8050", -5),
            ("1050", -5),
            ("0215", 21.5),
            ("8180", -18),
        ):
            with self.subTest(said=said):
                self._answer("B3", STATUS % said)
                sensor = self.env["hr.rfid.ctrl.th"].search(
                    [("controller_id", "=", self.ctrl.id)]
                )
                self.assertAlmostEqual(sensor.temperature, temperature, 1)

    def test_a_controller_that_has_just_started_has_no_temperature(self):
        """NEGATIVE: what it holds before it asks its sensor is no reading."""
        for said in ("a87f", "4021", "9999"):
            self.assertEqual(polimex.get_status_temperature(said), 0, said)

    def test_the_output_switched_is_the_one_shown(self):
        """An iCON130 answers 11 for output 1 switched on; that was shown as
        output 17, and output 1 stayed as it was until the next status."""
        self.ctrl.write({"hw_version": "17", "output_states": 0})
        self._answer("DB", "1101", cmd_data="010100")
        self.assertEqual(self.ctrl.output_states, 0b1)
        self._answer("DB", "1201", cmd_data="020100")
        self.assertEqual(self.ctrl.output_states, 0b11)
        self._answer("DB", "0100", cmd_data="010000")
        self.assertEqual(self.ctrl.output_states, 0b10)

    def test_a_card_written_says_nothing_about_the_number_of_cards(self):
        """NEGATIVE: the answer is only that it was taken."""
        self.ctrl.cards_count = 7
        events = [("controller_id", "=", self.ctrl.id)]
        before = self.env["hr.rfid.event.system"].search_count(events)
        self._answer("D1", "")
        self.assertEqual(self.ctrl.cards_count, 7)
        self.assertEqual(self.env["hr.rfid.event.system"].search_count(events), before)

    def test_a_door_opened_for_seconds_is_not_shown_as_left_open(self):
        """The guard opens a door for 3 seconds: it locks itself again, and
        nobody tells Odoo so. The time is in what was sent, not in the answer."""
        self.ctrl.write({"hw_version": "17", "output_states": 0})
        self._answer("DB", "1101", cmd_data="010103")
        self.assertEqual(self.ctrl.output_states, 0)

    def test_a_door_kept_unlocked_and_then_opened_for_seconds_is_locked(self):
        """The time ends the first command too: the output goes off after it."""
        self.ctrl.write({"hw_version": "17", "output_states": 0})
        self._answer("DB", "1101", cmd_data="010100")
        self.assertEqual(self.ctrl.output_states, 1)
        self._answer("DB", "1101", cmd_data="010103")
        self.assertEqual(self.ctrl.output_states, 0)

    def test_a_door_left_open_at_99_is_shown_so_where_99_means_that(self):
        """An iCON110 keeps the output on at 99; an iCON115 counts 99 seconds."""
        for hw_version, shown in (("6", 1), ("11", 0)):
            with self.subTest(hw_version=hw_version):
                self.ctrl.write({"hw_version": hw_version, "output_states": 0})
                self._answer("DB", "0101", cmd_data="010163")
                self.assertEqual(self.ctrl.output_states, shown)

    def test_an_answer_to_a_command_without_its_data_is_read_itself(self):
        self.ctrl.write({"hw_version": "11", "output_states": 0})
        self._answer("DB", "0201")
        self.assertEqual(self.ctrl.output_states, 0b10)

    def test_a_relay_controller_asks_for_two_persons_from_its_firmware_7_52(self):
        """Older ones refuse the whole setting, so it is not offered."""
        for hw_version, firmware, offered in (
            ("31", "752", True),
            ("31", "751", False),
            ("31", False, False),
            ("17", "746", True),
            ("11", "752", False),
        ):
            with self.subTest(hw_version=hw_version, firmware=firmware):
                self.ctrl.write({"hw_version": hw_version, "sw_version": firmware})
                self.assertEqual(self.ctrl.can_dual_person_mode, offered)

    def test_a_refused_card_signals_at_its_own_reader(self):
        """The owner, 25.12.2026: in every mode the refusal is shown by the
        reader the card was refused at, output 4 + its number."""
        for hw_version in (10, 17):
            for mode in (2, 3, 4):
                table = polimex.get_default_io_table(hw_version, mode)
                for reader, refusals in enumerate(
                    ((4, 5, 6), (8, 9, 10), (12, 13, 14), (16, 17, 18)), start=1
                ):
                    for row in refusals:
                        cells = table[(row - 1) * 16 : row * 16]
                        # The first number is output 8, the last one output 1.
                        lit = [
                            8 - i for i in range(8) if cells[i * 2 : i * 2 + 2] != "00"
                        ]
                        self.assertEqual(
                            lit, [4 + reader], f"{hw_version}, mode {mode}, row {row}"
                        )
