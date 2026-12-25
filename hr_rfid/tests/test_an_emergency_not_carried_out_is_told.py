# Part of Polimex Modules. See LICENSE file for full copyright and licensing details.
"""Whoever calls an emergency knows whether the doors opened.

The screen showed the emergency as soon as it was asked for. When a controller
refused it or did not answer, the doors stayed locked under "Emergency", and
the button to try again was gone; the other way round, open doors were shown as
"Normal" with nothing to close them.

What is promised, on every controller:

- an emergency that was not carried out is in the log of the controller, with
  what to do on site, and the controller is asked how it is;
- until that is known the group offers both "on" and "off";
- the doors are not closed while the fire alarm still holds them;
- a group ends with the last of its controllers that is still in emergency.
"""

from unittest.mock import patch

from lxml import etree

from odoo.tests.common import tagged
from odoo.tools import mute_logger
from odoo.tools.safe_eval import safe_eval

from odoo.addons.hr_rfid.tests.emergency import (
    ENDED,
    HARDWARE_INPUT,
    RELAY_HW,
    SOFTWARE_INPUT,
    STARTED,
    EmergencySite,
)

REFUSED, NO_ANSWER = 4, 30
BUTTONS = ("emergency_on", "emergency_off")


@tagged("post_install", "-at_install", "rfid", "rfid_emergency_told")
class TestAnEmergencyNotCarriedOutIsTold(EmergencySite):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.ctrl = cls._ctrl(42, "11", "744")

    def _offered(self, group=None):
        """The buttons the form of the group shows now."""
        group = group or self.group
        arch = etree.fromstring(
            self.env.ref("hr_rfid.emergency_group_form_view").get_combined_arch()
        )
        shown = set()
        for name in BUTTONS:
            hidden = arch.xpath("//button[@name='%s']" % name)[0].get("invisible")
            values = {
                field: group[field]
                for field in ("state", "can_switch_on", "can_switch_off")
            }
            if not safe_eval(hidden, values):
                shown.add(name)
        return shown

    def _fails(self, ctrl, error):
        command = self._asked(ctrl).filtered(lambda c: c.status == "Wait")
        command.status = "Process"
        if error == NO_ANSWER:
            command._close_unanswered()
        else:
            self._answers("DB", "", ctrl, command=command, error=error)
        self.assertEqual(command.status, "Failure")

    def _is_carried_out(self, ctrl):
        command = self._asked(ctrl).filtered(lambda c: c.status in ("Wait", "Process"))
        command.status = "Process"
        data = "" if ctrl.is_relay_ctrl() else command.cmd_data[:4]
        self._answers("DB", data, ctrl, command=command)

    def _switches(self, ctrl):
        return [c.cmd_data[:4] for c in self._asked(ctrl)]

    # ------------------------------------------------------------------
    # Not carried out
    # ------------------------------------------------------------------
    def test_doors_that_did_not_open_are_not_shown_as_open(self):
        for ctrl in (self.relay, self.ctrl):
            for error in (REFUSED, NO_ANSWER):
                with self.subTest(hw_version=ctrl.hw_version, error=error):
                    self._asked(ctrl).unlink()
                    self._log(ctrl).unlink()
                    self.group.controller_ids = ctrl
                    ctrl.input_states = 0
                    self.group.emergency_on()

                    self._fails(ctrl, error)

                    self.assertEqual(ctrl.emergency_state, "off")
                    told = self._log(ctrl)[-1].error_description
                    self.assertIn("was not switched on", told)
                    self.assertIn("open them on site", told)
                    self.assertEqual(self._offered(), set(BUTTONS), "not known yet")

                    self._says_its_state(0, ctrl=ctrl)
                    self.assertEqual(self._offered(), {"emergency_on"})

                    self.group.emergency_on()
                    self.assertEqual(self._switches(ctrl), ["6301", "6301"])

    def test_doors_that_did_not_close_are_still_shown_as_open(self):
        for ctrl in (self.relay, self.ctrl):
            for error in (REFUSED, NO_ANSWER):
                with self.subTest(hw_version=ctrl.hw_version, error=error):
                    self._asked(ctrl).unlink()
                    self._log(ctrl).unlink()
                    self.group.controller_ids = ctrl
                    ctrl.input_states = SOFTWARE_INPUT
                    self.group.emergency_off()

                    self._fails(ctrl, error)

                    self.assertEqual(ctrl.emergency_state, "soft")
                    told = self._log(ctrl)[-1].error_description
                    self.assertIn("was not switched off", told)
                    self.assertIn("doors may still be open", told)
                    self.assertEqual(self._offered(), set(BUTTONS))

                    self._says_its_state(SOFTWARE_INPUT, ctrl=ctrl)
                    self.assertEqual(self._offered(), {"emergency_off"})

                    self.group.emergency_off()
                    self.assertEqual(self._switches(ctrl), ["6300", "6300"])

    def test_pressed_twice_it_is_asked_once(self):
        for ctrl in (self.relay, self.ctrl):
            with self.subTest(hw_version=ctrl.hw_version):
                self.group.controller_ids = ctrl
                self.group.emergency_on()
                self.group.emergency_on()
                self._asked(ctrl).status = "Process"
                self.group.emergency_on()
                self.assertEqual(self._switches(ctrl), ["6301"])
                self._asked(ctrl).status = "Wait"
                self.group.emergency_off()
                self.group.emergency_off()
                self.assertEqual(self._switches(ctrl), ["6300"], "it never went out")

    def test_the_fire_alarm_is_not_ended_by_writing_what_is_there(self):
        self.ctrl.input_states = HARDWARE_INPUT
        self.assertEqual(self.ctrl.emergency_state, "hard")

        self.ctrl.emergency_state = "hard"

        self.assertFalse(self._asked(self.ctrl))
        self.assertFalse(self._asked(self.ctrl, "B3"))

    def test_a_controller_switched_without_the_queue_has_nothing_to_confirm(self):
        """Another make takes its commands its own way: change_output_state is
        overridden for it and leaves no command here."""
        with patch.object(type(self.ctrl), "change_output_state", lambda *a, **k: None):
            self.ctrl.emergency_state = "soft"

        self.assertEqual(self.ctrl.emergency_state, "soft")
        self.assertFalse(self.ctrl.emergency_not_confirmed)

    def test_an_emergency_meant_for_the_moment_is_shown_when_it_is_taken(self):
        self.ctrl.with_context(rfid_output_once=True).change_output_state(99, 1)

        self._is_carried_out(self.ctrl)

        self.assertEqual(self.ctrl.emergency_state, "soft")

    def test_a_reading_from_before_the_end_does_not_end_it(self):
        """Read before the last command is carried out, it says how it was."""
        self.ctrl.emergency_asked_from = 1
        self.ctrl.read_status()
        self.ctrl.emergency_state = "soft"

        self._says_its_state(0, ctrl=self.ctrl)

        self.assertEqual(self.ctrl.emergency_asked_from, 1, "asked again later")
        self.assertTrue(self.ctrl.emergency_not_confirmed)

    def test_while_it_is_being_ended_a_reading_does_not_say_whether_it_burns(self):
        """Opened from Odoo, the controller does not show its fire alarm."""
        self.ctrl.emergency_state = "soft"
        self._is_carried_out(self.ctrl)
        self.ctrl.emergency_asked_from = 1
        self.ctrl.read_status()
        self.ctrl.emergency_state = "off"

        self._says_its_state(SOFTWARE_INPUT, ctrl=self.ctrl)

        self.assertEqual(self.ctrl.emergency_asked_from, 1, "asked again later")

    def test_no_answer_and_it_opened_after_all(self):
        """Only the answer was lost: the doors are open and can be closed."""
        self.relay.emergency_state = "soft"
        self._fails(self.relay, NO_ANSWER)

        self._says_its_state(SOFTWARE_INPUT)

        self.assertEqual(self.relay.emergency_state, "soft")
        self.assertIn("emergency_off", self._offered())

    def test_what_was_changed_since_is_not_told(self):
        """The first call failed, but the person has already called it off."""
        self.ctrl.emergency_state = "soft"
        out = self._asked(self.ctrl)
        out.status = "Process"
        self.ctrl.emergency_state = "off"

        self._answers("DB", "", self.ctrl, command=out, error=REFUSED)

        self.assertFalse(self._log(self.ctrl))
        self.assertEqual(self.ctrl.emergency_state, "off")

    def test_an_answer_to_the_first_does_not_undo_the_second(self):
        for ctrl in (self.relay, self.ctrl):
            with self.subTest(hw_version=ctrl.hw_version):
                ctrl.emergency_state = "soft"
                out = self._asked(ctrl)
                out.status = "Process"
                ctrl.emergency_state = "off"

                self._answers("DB", out.cmd_data[:4], ctrl, command=out)

                self.assertEqual(ctrl.emergency_state, "off")
                self.assertTrue(ctrl.emergency_not_confirmed)
                self._is_carried_out(ctrl)
                self.assertFalse(ctrl.emergency_not_confirmed)

    def test_another_output_refused_is_no_emergency(self):
        self.ctrl._base_command("DB", "030100")
        self._fails(self.ctrl, REFUSED)

        self.assertFalse(self._log(self.ctrl))
        self.assertFalse(self._asked(self.ctrl, "B3"))

    # ------------------------------------------------------------------
    # Not known yet
    # ------------------------------------------------------------------
    def test_a_reading_from_before_does_not_take_the_emergency_off_the_screen(self):
        """The status was asked for earlier; its answer comes after the button."""
        for ctrl in (self.relay, self.ctrl):
            with self.subTest(hw_version=ctrl.hw_version):
                self.group.controller_ids = ctrl
                ctrl.read_status()
                before = self._asked(ctrl, "B3")
                before.status = "Process"
                self.group.emergency_on()

                self._says_its_state(0, command=before, ctrl=ctrl)
                self.assertEqual(self.group.state, "emergency")
                self._is_carried_out(ctrl)

                self.assertEqual(ctrl.emergency_state, "soft")
                self.assertEqual(self._offered(), {"emergency_off"})

    def test_until_the_controller_answers_both_buttons_are_there(self):
        self.group.controller_ids = self.relay
        self.assertEqual(self._offered(), {"emergency_on"})
        self.group.emergency_on()
        self.assertEqual(self._offered(), set(BUTTONS))
        self._is_carried_out(self.relay)
        self.assertEqual(self._offered(), {"emergency_off"})
        self.group.emergency_off()
        self.assertEqual(self._offered(), set(BUTTONS))
        self._is_carried_out(self.relay)
        self.assertEqual(self._offered(), {"emergency_on"})

    def test_a_group_with_one_controller_left_shut_offers_to_open_it(self):
        self.group.emergency_on()
        self._is_carried_out(self.ctrl)
        self._fails(self.relay, REFUSED)
        self._says_its_state(0)
        self.assertEqual(self.group.state, "emergency", "the other one is open")

        self.assertEqual(self._offered(), set(BUTTONS))
        self.group.emergency_on()

        self.assertEqual(self._switches(self.relay), ["6301", "6301"])
        self.assertEqual(self._switches(self.ctrl), ["6301"], "it is open already")

    def test_one_that_cannot_be_switched_does_not_keep_the_button(self):
        self._ctrl(43, RELAY_HW, "746")
        self.group.emergency_on()
        self._is_carried_out(self.ctrl)
        self._is_carried_out(self.relay)

        self.assertEqual(self._offered(), {"emergency_off"})

    def test_it_is_asked_until_it_answers(self):
        self.relay.emergency_state = "soft"
        self._fails(self.relay, NO_ANSWER)
        self._asked(cmd="B3").status = "Failure"

        self.Command._read_statuses()

        self.assertEqual(self._asked(cmd="B3")[-1].status, "Wait")

    # ------------------------------------------------------------------
    # The fire alarm still holds the doors
    # ------------------------------------------------------------------
    def test_doors_held_by_the_fire_alarm_are_not_closed(self):
        """Every controller closes its doors for a moment at "off", also with
        the fire alarm on (RL115_m123_747_1_DC.asm:8687, RF115_747_2.asm:9805)."""
        for ctrl in (self.relay, self.ctrl):
            with self.subTest(hw_version=ctrl.hw_version):
                self._asked(ctrl).unlink()
                self.group.controller_ids = ctrl
                ctrl.input_states = SOFTWARE_INPUT | HARDWARE_INPUT

                action = self.group.emergency_off()

                self.assertFalse(self._asked(ctrl))
                self.assertEqual(action["params"]["type"], "warning")
                self.assertTrue(action["params"]["sticky"])
                self.assertIn(ctrl.name, action["params"]["message"])
                self.assertEqual(self.group.state, "emergency")

                # Opened from Odoo it no longer tells its input: the person,
                # told what holds the doors, decides.
                self._says_its_state(SOFTWARE_INPUT, ctrl=ctrl)
                action = self.group.emergency_off()
                self.assertEqual(self._switches(ctrl), ["6300"])
                self.assertEqual(action["params"]["type"], "success")

    def test_an_emergency_of_the_fire_alarm_is_not_reported_as_ended(self):
        self.relay.input_states = HARDWARE_INPUT

        action = self.group.emergency_off()

        self.assertEqual(action["params"]["type"], "warning")
        self.assertIn(self.relay.name, action["params"]["message"])
        self.assertNotIn(self.ctrl.name, action["params"]["message"])
        self.assertEqual(self.relay.emergency_state, "hard")

    def test_doors_left_open_for_the_fire_alarm_are_told_in_the_log(self):
        """Ended from the form of the controller there is no message to read."""
        for ctrl in (self.relay, self.ctrl):
            with self.subTest(hw_version=ctrl.hw_version):
                ctrl.input_states = SOFTWARE_INPUT | HARDWARE_INPUT

                ctrl.emergency_state = "off"

                self.assertFalse(self._asked(ctrl))
                told = self._log(ctrl).error_description
                self.assertIn("its doors stay open", told)
                self.assertIn("switch the emergency off again", told)

    def test_an_ordinary_input_is_no_fire_alarm(self):
        """The iCON50 has one input and no emergency input
        (RFL50_741_3.asm:169): a button held there keeps no door open."""
        small = self._ctrl(43, "12", "741", inputs=1, input_states=1)
        self.group.controller_ids = self.ctrl | small
        self.ctrl.input_states = SOFTWARE_INPUT
        self.assertEqual(small.emergency_state, "off")

        action = self.group.emergency_off()

        self.assertEqual(action["params"]["type"], "success")
        self.assertEqual(self.group.state, "normal")

    # ------------------------------------------------------------------
    # The line for the log cannot be written
    # ------------------------------------------------------------------
    def test_a_line_that_cannot_be_written_does_not_keep_the_command_open(self):
        """Open, it would hold the only place of its module."""
        self.ctrl.emergency_state = "soft"

        with (
            patch.object(type(self.ctrl), "report_sys_ev", side_effect=ValueError),
            mute_logger("odoo.addons.hr_rfid.models.hr_rfid_command"),
        ):
            self._fails(self.ctrl, NO_ANSWER)

        self.assertEqual(self.ctrl.emergency_state, "off")
        self.assertTrue(self.ctrl.emergency_not_confirmed)

    # ------------------------------------------------------------------
    # The end of the group
    # ------------------------------------------------------------------
    def test_a_turnstile_that_reported_after_the_first_closes_with_the_group(self):
        """One fire alarm is connected to both. The turnstile reports it while
        the emergency of the group is on its way to it, and never says that it
        is over: it has to be told, as before."""
        turnstile = self._ctrl(80, "9", "749")
        self.group.controller_ids = self.ctrl | turnstile
        self._reports("", self.ctrl)
        self._reports("", turnstile, second=1)
        self._is_carried_out(turnstile)

        self._reports("", self.ctrl, reader=0, second=20)

        self.assertEqual(self._switches(turnstile), ["6301", "6300"])
        self._is_carried_out(turnstile)
        self._says_its_state(0, ctrl=turnstile)
        self.assertEqual(self.group.state, "normal")

    def test_a_turnstile_told_to_close_is_not_named_as_left_open(self):
        turnstile = self._ctrl(81, "9", "749")
        self.group.controller_ids = turnstile
        for states, kind, asked in (
            (SOFTWARE_INPUT | HARDWARE_INPUT, "success", ["6300"]),
            (HARDWARE_INPUT, "warning", []),  # opened by its fire alarm alone
        ):
            with self.subTest(states=states):
                self._asked(turnstile).unlink()
                turnstile.write(
                    {"input_states": states, "emergency_not_confirmed": False}
                )

                action = self.group.emergency_off()

                self.assertEqual(action["params"]["type"], kind)
                self.assertEqual(self._switches(turnstile), asked)
                self.assertTrue(self._asked(turnstile, cmd="B3"), "it is asked")

    def test_a_group_ends_with_the_last_one_still_burning(self):
        """Every controller that reports the end of an emergency, not only the
        relay one: iCON110 and iCON111 from 7.41, iCON115, iCON130 and iCON180
        from 7.42, iCON-TEMP from 7.44, the relay iCON115 from 7.47."""
        for number, (hw_version, sw_version) in enumerate(
            (
                ("6", "741"),
                ("8", "741"),
                ("10", "742"),
                ("11", "742"),
                ("17", "744"),
                ("22", "744"),
            ),
            start=60,
        ):
            with self.subTest(hw_version=hw_version):
                burning = self._ctrl(number, hw_version, sw_version)
                self.group.controller_ids = self.ctrl | burning
                self._reports("0" * 8, burning)
                self._reports("", self.ctrl)

                self._reports("", self.ctrl, reader=0, second=20)
                self.assertEqual(self.group.state, "emergency")
                self.assertEqual(self.ctrl.emergency_state, "soft", "with the group")

                self._reports("0" * 8, burning, reader=0, second=30)
                self.assertEqual(self.group.state, "normal")
                self.assertEqual(self._asked(self.ctrl)[-1].cmd_data[:4], "6300")

    def test_a_relay_controller_still_burning_keeps_the_group(self):
        burning = self._ctrl(70, RELAY_HW, "747", mode=1)
        self._reports(STARTED, burning)
        self._reports("", self.ctrl)
        self._reports("", self.ctrl, reader=0, second=20)
        self.assertEqual(self.group.state, "emergency")

        self._reports(ENDED, burning, second=30)

        self.assertEqual(self.group.state, "normal")

    def test_one_that_never_tells_the_end_does_not_hold_the_group(self):
        """Older builds and the turnstile report the start only. As before, the
        group ends with the one that does report."""
        for number, (hw_version, sw_version) in enumerate(
            (
                ("6", "740"),
                ("9", "749"),
                ("10", "741"),
                ("11", "740"),
                ("14", "741"),
                ("17", "741"),
                (RELAY_HW, "739"),
            ),
            start=71,
        ):
            with self.subTest(hw_version=hw_version):
                silent = self._ctrl(number, hw_version, sw_version)
                self.group.controller_ids = self.ctrl | self.relay | silent
                self._reports("", silent)
                self._reports("", self.ctrl)
                self._asked(self.relay).status = "Success"

                self._reports("", self.ctrl, reader=0, second=20)

                self.assertEqual(self._asked(self.relay)[-1].cmd_data[:4], "6300")
                self.assertEqual(self.relay.emergency_state, "off")
