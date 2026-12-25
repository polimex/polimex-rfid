# Part of Polimex Modules. See LICENSE file for full copyright and licensing details.
"""Whoever calls an emergency learns within a minute that it did not go out.

The guard switches the emergency on, the group shows "Emergency", and the
module has no connection or a program holds its line. The doors stay locked and
nobody was told: only a refusal or a lost answer had its line.

What is promised, on and off alike:

- an emergency not confirmed within a minute is told once in the system events
  of each controller, with what to do at the doors;
- it stays in the queue and goes out by itself later;
- what was answered meanwhile, or replaced by a newer word, is not told;
- one controller whose line cannot be written does not keep the others quiet.
"""

from datetime import timedelta
from unittest.mock import patch

from odoo.exceptions import ConcurrencyError
from odoo.tests.common import tagged
from odoo.tools import mute_logger

from odoo.addons.hr_rfid.controllers import polimex
from odoo.addons.hr_rfid.tests.emergency import EmergencySite

NOT_OUT = "has not confirmed"


@tagged("post_install", "-at_install", "rfid", "rfid_emergency_told")
class TestAnEmergencyThatWaitsIsTold(EmergencySite):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.ctrl = cls._ctrl(42, "11", "744")

    def _later(self, seconds=61):
        """The time passes and the job of every minute runs."""
        for command in self._asked(self.ctrl) | self._asked(self.relay):
            command.asked_at -= timedelta(seconds=seconds)
        self.Command._ws_republish_cron()

    def _told(self, ctrl):
        return [
            line
            for line in self._log(ctrl).mapped("error_description")
            if NOT_OUT in (line or "")
        ]

    def test_a_module_without_a_connection_is_told_once(self):
        self.group.emergency_on()

        self._later(30)
        self.assertFalse(self._told(self.ctrl), "it may still be on its way")
        for _minute in range(3):
            self._later()

        for ctrl in (self.ctrl, self.relay):
            with self.subTest(hw_version=ctrl.hw_version):
                (told,) = self._told(ctrl)
                self.assertIn("may still be locked", told)
                self.assertIn("Open them on site", told)
                self.assertEqual(self._asked(ctrl).status, "Wait", "it still goes out")

    def test_doors_that_wait_to_be_closed_are_told_too(self):
        self.group.emergency_on()
        self._later()
        self.group.emergency_off()
        self._later()
        self._later()

        on, off = self._told(self.ctrl)
        self.assertIn("may still be locked", on)
        self.assertIn("may still be open", off)

    def test_a_module_odoo_cannot_reach_is_told(self):
        self.module.write({"active": True, "behind_nat": False})
        with patch.object(
            type(self.module), "_execute_direct_cmd", return_value=None
        ) as sent:
            self.group.emergency_on()
        self.assertTrue(sent.called)
        self.assertEqual(self._asked(self.ctrl).status, "Wait")

        self._later()

        self.assertEqual(len(self._told(self.ctrl)), 1)

    def test_a_line_taken_by_a_program_is_told(self):
        """The line about the program speaks of cards and settings only."""
        self.module.write({"active": True, "behind_nat": False})
        taken = {"response": {"id": self.ctrl.ctrl_id, "c": "DB", "d": "", "e": 23}}
        with patch.object(
            type(self.module), "_execute_direct_cmd", return_value=taken
        ) as sent:
            self.ctrl.emergency_state = "soft"
        self.assertTrue(sent.called)
        self.assertEqual(self._asked(self.ctrl).status, "Wait")

        self._later()

        self.assertEqual(len(self._told(self.ctrl)), 1)

    def test_one_out_without_an_answer_is_told(self):
        self.ctrl.emergency_state = "soft"
        self._asked(self.ctrl).status = "Process"

        self._later()

        self.assertEqual(len(self._told(self.ctrl)), 1)

    def test_only_the_last_word_is_told(self):
        self.ctrl.emergency_state = "soft"
        self._asked(self.ctrl).status = "Process"
        self.ctrl.emergency_state = "off"

        self._later()

        (told,) = self._told(self.ctrl)
        self.assertIn("may still be open", told)

    def test_one_sent_again_from_the_list_shows_and_can_be_ended(self):
        """Refused, then sent again while the module is away: it will open the
        doors whenever it goes out, so the controller says so."""
        self.ctrl.emergency_state = "soft"
        command = self._asked(self.ctrl)
        command.status = "Failure"
        self.ctrl.sudo()._update_input_state(polimex.EMERGENCY_FROM_ODOO_INPUT, 0)
        self.ctrl.emergency_not_confirmed = False
        self.assertEqual(self.ctrl.emergency_state, "off")

        command.resend_action()

        self.assertEqual(command.status, "Wait")
        self.assertEqual(self.ctrl.emergency_state, "soft")
        self.assertTrue(self.ctrl.emergency_not_confirmed)
        self.ctrl.emergency_state = "off"
        self.assertTrue(
            self._asked(self.ctrl)[-1].cmd_data.startswith("6300"), "the end"
        )

    def test_one_that_waits_is_shown_when_it_is_asked_for_again(self):
        """The report of the controller hid it; Switch On shows it, once sent."""
        self.ctrl.emergency_state = "soft"
        self.ctrl.sudo()._update_input_state(polimex.EMERGENCY_FROM_ODOO_INPUT, 0)
        self.ctrl.emergency_not_confirmed = False

        self.ctrl.emergency_state = "soft"

        self.assertEqual(len(self._asked(self.ctrl)), 1)
        self.assertEqual(self.ctrl.emergency_state, "soft")
        self.assertTrue(self.ctrl.emergency_not_confirmed)

    def test_a_module_that_reports_in_that_moment_does_not_stop_the_job(self):
        """A command gives way to the emergency, and the module writes the same
        rows: that one waits a minute, the others are told all the same."""
        self.module.ws_enabled = True
        self.ctrl._base_command("DB", "010100")
        other = self._asked(self.ctrl)[-1]
        self.group.emergency_on()
        other.write({"status": "Process", "retries": 0})
        self.env.flush_all()
        self.env.cr.execute(
            "UPDATE hr_rfid_command SET write_date = write_date - interval '1 hour', "
            "asked_at = asked_at - interval '1 hour' WHERE controller_id IN %s",
            [tuple((self.ctrl | self.relay).ids)],
        )
        self.env.invalidate_all()
        Module = type(self.module)

        for may_be_sent_again in (True, False):
            with (
                self.subTest(may_be_sent_again=may_be_sent_again),
                patch.object(Module, "ws_online", True),
                patch.object(
                    type(self.Command),
                    "_may_be_sent_again",
                    lambda command, answer=may_be_sent_again: answer,
                ),
                patch.object(
                    Module,
                    "_ws_publish_next_command",
                    side_effect=ConcurrencyError("again"),
                ) as asked,
            ):
                self.Command._ws_republish_cron()
                self.assertTrue(asked.called)
                self.assertEqual(other.status, "Process", "as it was")

        self.assertEqual(len(self._told(self.relay)), 1)

    def test_what_was_answered_is_not_told(self):
        for status in ("Success", "Failure"):
            with self.subTest(status=status):
                self.ctrl.emergency_state = "soft"
                self._asked(self.ctrl)[-1].status = status
                self._later()
                self.assertFalse(self._told(self.ctrl))

    def test_a_door_left_open_is_no_emergency(self):
        self.ctrl._base_command("DB", "010100")

        self._later()

        self.assertFalse(self._told(self.ctrl))

    def test_one_that_cannot_be_told_does_not_keep_the_others_quiet(self):
        """And it is told at the next minute."""
        report = type(self.ctrl).report_sys_ev

        def broken(ctrl, *args, **kwargs):
            if ctrl == self.relay:
                # pylint: disable=translation-required
                raise ValueError("broken")
            return report(ctrl, *args, **kwargs)

        self.group.emergency_on()
        with (
            patch.object(type(self.ctrl), "report_sys_ev", broken),
            mute_logger("odoo.addons.hr_rfid.models.hr_rfid_command"),
        ):
            self._later()
        self.assertEqual(len(self._told(self.ctrl)), 1)
        self.assertFalse(self._told(self.relay))

        self._later()

        self.assertEqual(len(self._told(self.ctrl)), 1)
        self.assertEqual(len(self._told(self.relay)), 1)
