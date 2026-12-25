# Part of Polimex Modules. See LICENSE file for full copyright and licensing details.
"""An emergency opens every door of a relay controller, and ends when it ends.

A relay controller switches tens of doors (an elevator, a wall of lockers) and
is told of an emergency in its own way. Read in the firmware of the relay
iCON115 (RL115_m123_747_1 to 752_4): "emergency" is a command of 14 bytes that
starts with 99, builds before 7.47 refuse it, and in mode 2 the end of a
hardware emergency is reported in the same words as its start.

What is promised:

- an emergency of a group reaches the relay controllers that know it, on and off;
- one that does not know it is named to the person, and is not shown as open;
- every other controller is told what it was told before;
- an emergency that may have ended is ended only when the controller says so.
"""

from odoo.tests.common import tagged

from odoo.addons.hr_rfid.tests.emergency import (
    ENDED,
    ENDED_FROM_ODOO,
    HARDWARE_INPUT,
    NOTHING_MORE,
    RELAY_HW,
    SOFTWARE_INPUT,
    STARTED,
    STARTED_FROM_ODOO,
    EmergencySite,
)


@tagged("post_install", "-at_install", "rfid", "rfid_relay_emergency")
class TestTheEmergencyOfARelayController(EmergencySite):
    # ------------------------------------------------------------------
    # Told from Odoo
    # ------------------------------------------------------------------
    def test_an_emergency_opens_every_door_of_a_relay_controller(self):
        for sw_version in ("747", "750", "752"):
            for mode in (1, 2, 3):
                with self.subTest(sw_version=sw_version, mode=mode):
                    relay = self._ctrl(
                        100 + int(sw_version) % 10 * 10 + mode,
                        RELAY_HW,
                        sw_version,
                        mode,
                    )
                    relay.emergency_state = "soft"
                    self.assertEqual(
                        self._asked(relay).mapped("cmd_data"), ["6301" + NOTHING_MORE]
                    )
                    self.assertEqual(relay.emergency_state, "soft")
                    self._asked(relay).status = "Success"

                    relay.emergency_state = "off"
                    self.assertEqual(
                        self._asked(relay)[-1].cmd_data, "6300" + NOTHING_MORE
                    )
                    self.assertEqual(relay.emergency_state, "off")

    def test_called_off_and_called_again_ends_as_an_emergency(self):
        """The module is out of touch: what waits must end as the last decision."""
        for state in ("soft", "off", "soft"):
            self.relay.emergency_state = state

        waiting = self._asked().filtered(lambda c: c.status == "Wait")
        self.assertEqual(waiting[-1:].cmd_data, "6301" + NOTHING_MORE)

    def test_the_answer_of_a_relay_controller_carries_no_output(self):
        self.relay.emergency_state = "soft"
        self._asked().status = "Process"

        self._answers("DB", "")

        self.assertEqual(self._asked().status, "Success")
        self.assertEqual(self.relay.emergency_state, "soft")

    def test_what_another_controller_answers_is_what_is_shown(self):
        """The rest answer with the output and its state, 99 being the emergency."""
        ctrl = self._ctrl(43, "11", "744")
        for number, on in ((99, 1), (99, 0), (3, 1), (3, 0)):
            with self.subTest(number=number, on=on):
                before = (ctrl.input_states, ctrl.output_states)
                ctrl._base_command("DB", "%02X%02X00" % (number, on))
                self._asked(ctrl)[-1:].status = "Process"
                self._answers("DB", "%02X%02X" % (number, on), ctrl)
                shown = (ctrl.input_states, ctrl.output_states)
                bits = (SOFTWARE_INPUT, 0) if number == 99 else (0, 1 << 2)
                self.assertEqual(shown, bits if on else (0, 0))
                self.assertNotEqual(shown, before)

    def test_an_output_opened_for_a_moment_is_not_shown_as_open(self):
        ctrl = self._ctrl(44, "11", "744")
        ctrl._base_command("DB", "030105")
        self._asked(ctrl).status = "Process"

        self._answers("DB", "030105", ctrl)

        self.assertEqual(ctrl.output_states, 0)

    def test_two_doors_of_a_relay_controller_do_not_wait_for_each_other(self):
        relay = self._ctrl(45, RELAY_HW, "752", mode=1)
        relay.change_output_state(1, 1, 3)
        relay.change_output_state(2, 1, 3)

        self.assertEqual(len(self._asked(relay)), 2)
        self.assertFalse(self._asked(relay)[-1]._waits_behind_another())

    def test_saving_a_hardware_emergency_sends_nothing(self):
        """Only the site ends what the site started."""
        self.relay.input_states = HARDWARE_INPUT

        self.relay.emergency_state = "hard"

        self.assertFalse(self._asked())
        self.assertEqual(self.relay.emergency_state, "hard")

    def test_door_99_of_a_relay_controller_is_a_door(self):
        """In mode 3 the relays are numbered up to 255: 99 is one of them."""
        relay = self._ctrl(42, RELAY_HW, "752", mode=3)
        relay.change_output_state(99, 1, 3)

        self.assertEqual(self._asked(relay).cmd_data, "1F01" + "000000" * 3 + "000909")

    def test_every_other_controller_is_told_what_it_was_told_before(self):
        """Byte for byte: output 99, on or off, and the time as each one reads it."""
        for number, (hw_version, stays_on) in enumerate(
            {
                "6": "63",
                "8": "63",
                "9": "00",
                "10": "00",
                "11": "00",
                "14": "00",
                "17": "00",
                "22": "00",
            }.items(),
            start=60,
        ):
            with self.subTest(hw_version=hw_version):
                ctrl = self._ctrl(number, hw_version)
                ctrl.emergency_state = "soft"
                self._asked(ctrl).status = "Success"
                ctrl.emergency_state = "off"
                self.assertEqual(
                    self._asked(ctrl).mapped("cmd_data"), ["6301" + stays_on, "630000"]
                )

    def test_an_icon50_is_named_among_those_to_open_on_site(self):
        """Its firmware knows outputs 1 and 64 and answers 99 with an error
        (RFL50_740_2.asm:5083, RFL50_741_3.asm:5104)."""
        small = self._ctrl(42, "12", "741", inputs=1)

        action = self.group.emergency_on()

        self.assertFalse(self._asked(small), "a command it refuses is not sent")
        self.assertEqual(small.emergency_state, "off")
        self.assertFalse(small.emergency_not_confirmed)
        self.assertIn("open them on site", self._log(small).error_description)
        self.assertEqual(action["params"]["type"], "warning")
        self.assertIn(small.name, action["params"]["message"])

        action = self.group.emergency_off()
        self.assertFalse(self._asked(small))
        self.assertEqual(action["params"]["type"], "success")

    def test_who_cannot_be_switched_is_named_and_not_shown_as_open(self):
        """The person must know which doors did not open, and go there."""
        old = self._ctrl(43, RELAY_HW, "746")
        lift = self._ctrl(44, RELAY_HW, "739")
        other_board = self._ctrl(45, "30", "752")
        door = self._ctrl(46, "11", "744")

        action = self.group.emergency_on()

        for ctrl in (old, lift, other_board):
            with self.subTest(ctrl=ctrl.name):
                self.assertFalse(self._asked(ctrl), "a command it refuses is not sent")
                self.assertEqual(ctrl.emergency_state, "off", "its doors are not open")
                self.assertIn("cannot be switched", self._log(ctrl).error_description)
                self.assertIn(ctrl.name, action["params"]["message"])
        self.assertEqual(action["params"]["type"], "warning")
        self.assertTrue(action["params"]["sticky"])
        self.assertNotIn(self.relay.name, action["params"]["message"])
        self.assertEqual(self._asked(door).cmd_data[:4], "6301", "the others open")
        self.assertEqual(self._asked().cmd_data[:4], "6301")

    def test_nothing_to_warn_of_is_a_success(self):
        self.assertEqual(self.group.emergency_on()["params"]["type"], "success")

    def test_calling_it_off_clears_what_was_shown_by_mistake(self):
        """Before, such a controller was shown in emergency though it was not."""
        old = self._ctrl(47, RELAY_HW, "741", input_states=SOFTWARE_INPUT)
        self.assertEqual(old.emergency_state, "soft")

        self.group.emergency_off()

        self.assertEqual(old.emergency_state, "off")
        self.assertFalse(self._asked(old))
        self.assertFalse(self._log(old), "nothing to tell: the doors were not open")

    # ------------------------------------------------------------------
    # Reported by the controller
    # ------------------------------------------------------------------
    def test_a_hardware_emergency_starts_the_group(self):
        door = self._ctrl(48, "11", "744")
        self._reports(STARTED)

        self.assertEqual(self.relay.emergency_state, "hard")
        self.assertEqual(self.group.state, "emergency")
        self.assertEqual(self._asked(door).cmd_data[:4], "6301")

    def test_the_end_that_looks_like_a_start_ends_it_when_the_controller_says_so(self):
        door = self._ctrl(49, "11", "744")
        self._reports(STARTED)
        self._says_its_state(HARDWARE_INPUT)
        self.assertEqual(door.emergency_state, "soft")

        self._reports(STARTED, second=30)

        self.assertEqual(
            self.group.state, "emergency", "until it answers the doors stay open"
        )
        self.assertEqual(door.emergency_state, "soft")
        self.assertIn("doors stay open", self._log()[-1].error_description)

        self._says_its_state(0)

        self.assertEqual(self.relay.emergency_state, "off")
        self.assertEqual(self.group.state, "normal")
        self.assertEqual(self._asked(door)[-1].cmd_data, "630000")
        self.assertIn("Deactivated", self._log()[-1].error_description)

    def test_a_start_delivered_twice_ends_nothing(self):
        door = self._ctrl(50, "11", "744")
        self._reports(STARTED)
        self._reports(STARTED)
        self._says_its_state(HARDWARE_INPUT)

        self.assertEqual(self.group.state, "emergency")
        self.assertEqual(door.emergency_state, "soft")
        # The question is settled: a later reading ends nothing by itself.
        self.assertFalse(self.relay.emergency_asked_from)

    def test_an_end_that_comes_after_a_reading_does_not_start_it_again_for_good(self):
        """The regular reading saw the end first; the report of it comes late."""
        door = self._ctrl(51, "11", "744")
        self._reports(STARTED)
        self._says_its_state(HARDWARE_INPUT)
        self.relay.read_status()
        self._says_its_state(0)

        self._reports(STARTED, second=30)
        self._says_its_state(0)

        self.assertEqual(self.group.state, "normal")
        self.assertEqual(door.emergency_state, "off")

    def test_an_answer_from_before_the_question_ends_nothing(self):
        """A reading already out may have been answered before the alarm."""
        self.relay.read_status()
        before = self._asked(cmd="B3")
        before.status = "Process"
        door = self._ctrl(52, "11", "744")
        self._reports(STARTED)

        self._says_its_state(0, command=before)

        self.assertEqual(door.emergency_state, "soft")
        self._says_its_state(HARDWARE_INPUT)
        self.assertEqual(self.group.state, "emergency")

    def test_the_controller_is_asked_again_until_it_answers(self):
        self._reports(STARTED)
        self._asked(cmd="B3").status = "Failure"

        self.Command._read_statuses()

        self.assertEqual(self._asked(cmd="B3")[-1].status, "Wait")
        self._says_its_state(HARDWARE_INPUT)
        asked = len(self._asked(cmd="B3"))
        self.relay.read_b3_cmd = False
        self.Command._read_statuses()
        self.assertEqual(
            len(self._asked(cmd="B3")), asked, "an answered question is closed"
        )

    def test_while_it_is_open_from_odoo_the_input_is_not_known(self):
        """The controller hides its emergency input while Odoo keeps it open
        (747:10734): "no hardware emergency" is not an answer then."""
        door = self._ctrl(53, "11", "744")
        self._reports(STARTED)

        self._says_its_state(SOFTWARE_INPUT)

        self.assertEqual(door.emergency_state, "soft")
        self.assertTrue(self.relay.emergency_asked_from, "still to be settled")

    def test_one_that_ended_does_not_close_the_doors_while_another_burns(self):
        other = self._ctrl(54, "11", "744", input_states=HARDWARE_INPUT)
        door = self._ctrl(55, "11", "744")
        self._reports(STARTED)
        self._says_its_state(0)

        self.assertEqual(other.emergency_state, "hard")
        self.assertEqual(self.group.state, "emergency")
        self.assertEqual(door.emergency_state, "soft")
        self.assertEqual(
            self.relay.emergency_state, "soft", "its doors open with the group"
        )

    def test_a_controller_without_a_group_is_settled_too(self):
        self.relay.emergency_group_id = False
        self._reports(STARTED)
        self._says_its_state(0)

        self.assertEqual(self.relay.emergency_state, "off")
        self.assertFalse(self.relay.emergency_asked_from)

    def test_modes_1_and_3_say_which_it_is(self):
        """There the data tells the end, and nothing has to be asked."""
        for number, mode in ((56, 1), (57, 3)):
            with self.subTest(mode=mode):
                relay = self._ctrl(number, RELAY_HW, "747", mode=mode)
                self._reports(STARTED, relay)
                self.assertEqual(relay.emergency_state, "hard")
                self.assertEqual(self.group.state, "emergency")
                self._reports(ENDED, relay)
                self.assertEqual(relay.emergency_state, "off")
                self.assertEqual(self.group.state, "normal")
                self.assertFalse(self._asked(relay, "B3"))

    def test_what_odoo_switched_is_not_a_hardware_emergency(self):
        """The controller reports the emergency Odoo asked for as well."""
        self.relay.emergency_state = "soft"
        self._reports(STARTED_FROM_ODOO)
        self.assertEqual(self.relay.emergency_state, "soft")
        self.assertIn("Software Activated", self._log()[-1].error_description)

        self.relay.emergency_state = "off"
        self._reports(ENDED_FROM_ODOO, second=30)
        self.assertEqual(self.relay.emergency_state, "off")
        self.assertIn("Software Deactivated", self._log()[-1].error_description)
        self.assertFalse(self._asked(cmd="B3"))

    def test_a_report_without_its_data_opens(self):
        """In doubt it is an emergency."""
        for dt in ("", "0000", "000000" + "ZZZZZZ"):
            with self.subTest(dt=dt):
                relay = self._ctrl(110 + len(dt), RELAY_HW, "752", mode=1)
                self._reports(dt, relay)
                self.assertEqual(relay.emergency_state, "hard")

    def test_every_other_controller_is_read_as_before(self):
        for number, (hw_version, sw_version) in enumerate(
            (
                ("11", "744"),
                ("10", "749"),
                (RELAY_HW, "741"),
                (RELAY_HW, "739"),  # iCON EL: reader 3 and no data at the start
                ("30", "752"),
            ),
            start=70,
        ):
            with self.subTest(hw_version=hw_version, sw_version=sw_version):
                ctrl = self._ctrl(number, hw_version, sw_version, mode=2)
                self._reports(ENDED, ctrl, reader=3)
                self.assertEqual(ctrl.emergency_state, "hard")
                self._reports(STARTED, ctrl, reader=0)
                self.assertEqual(ctrl.emergency_state, "off")
                self.assertFalse(self._asked(ctrl, "B3"))
