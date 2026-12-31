# Copyright 2026 Polimex Holding Ltd..
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
from unittest.mock import patch

from odoo.tests.common import TransactionCase, tagged

DAMAGED = 22
SILENT = 20
ATTEMPTS = 6


@tagged("post_install", "-at_install", "rfid", "rfid_damaged")
class TestADamagedAnswerDropsNoChange(TransactionCase):
    """The controller's answer came damaged (noise on the line, a loose cable).

    One such answer used to close a change of access for good, without a word
    in the controller's log. It is sent again, like a command the controller
    did not answer, and after the last attempt the log says so. A door is not
    opened a second time.
    """

    def setUp(self):
        super().setUp()
        self.module = self.env["hr.rfid.webstack"].create(
            {
                "name": "Damaged Answer Module",
                "serial": "470398",
                "key": "A1B2",
                "hw_version": "10.3",
                "version": "1.35",
                "active": True,
                "behind_nat": True,
                "company_id": self.env.company.id,
            }
        )
        self.ctrl = self.env["hr.rfid.ctrl"].create(
            {
                "name": "Damaged Answer Ctrl",
                "ctrl_id": 36,
                "serial_number": "7736",
                "webstack_id": self.module.id,
                "hw_version": "12",
                "sw_version": "030",
                "mode": 1,
                "inputs": 1,
                "outputs": 1,
                "readers": 2,
            }
        )
        self.env["hr.rfid.command"].search(
            [("webstack_id", "=", self.module.id)]
        ).unlink()

    def _handed(self, cmd, **vals):
        command = self.env["hr.rfid.command"].create(
            dict(vals, webstack_id=self.module.id, controller_id=self.ctrl.id, cmd=cmd)
        )
        command.status = "Process"
        return command

    def _change(self):
        return self._handed(
            "D1",
            card_number="0012340001",
            pin_code="0000",
            ts_code="00000000",
            rights_data=3,
            rights_mask=3,
        )

    def _answer(self, command, error):
        return self.module.parse_response(
            {
                "convertor": self.module.serial,
                "response": {"id": 36, "c": command.cmd, "e": error, "d": ""},
            }
        )

    def _lines(self):
        return (
            self.env["hr.rfid.event.system"]
            .search([("controller_id", "=", self.ctrl.id)])
            .filtered(lambda e: "No valid answer" in (e.error_description or ""))
        )

    def test_the_change_is_sent_again_and_goes_through(self):
        change = self._change()

        again = self._answer(change, DAMAGED)

        self.assertEqual(again["cmd"]["c"], "D1")
        self.assertEqual((change.status, change.retries), ("Process", 1))
        self._answer(change, 0)
        self.assertEqual(change.status, "Success")

    def test_after_the_last_attempt_the_log_says_so(self):
        for error in (DAMAGED, SILENT):
            with self.subTest(error=error):
                before = self._lines()
                change = self._change()
                for _attempt in range(ATTEMPTS):
                    self._answer(change, error)
                self.assertEqual((change.status, change.error), ("Failure", str(error)))
                said = self._lines() - before
                self.assertEqual(len(said), 1)
                self.assertIn("0012340001", said.error_description)

    def test_routine_upkeep_fills_no_log(self):
        clock = self._handed("D7")
        for _attempt in range(ATTEMPTS):
            self._answer(clock, SILENT)

        self.assertEqual(clock.status, "Failure")
        self.assertFalse(self._lines())

    def test_a_door_is_not_opened_a_second_time(self):
        door = self._handed("DB", cmd_data="010103")

        told = self._answer(door, DAMAGED)

        self.assertNotIn("cmd", told or {})
        self.assertEqual((door.status, door.error), ("Failure", str(DAMAGED)))


@tagged("post_install", "-at_install", "rfid", "rfid_damaged")
class TestASilentControllerIsNotNamed(TestADamagedAnswerDropsNoChange):
    """The module says who stayed silent (e=20), but "00" for the command."""

    def setUp(self):
        super().setUp()
        self.other = self.ctrl.copy(
            {"name": "Next to it", "ctrl_id": 37, "serial_number": "7737"}
        )
        self.env["hr.rfid.command"].search(
            [("webstack_id", "=", self.module.id)]
        ).unlink()

    def _answer(self, command, error, **how):
        """As in the tests above, but the answer does not name the command."""
        return (
            self._silence(command.controller_id, error, **how)
            if error
            else (super()._answer(command, error))
        )

    def _silence(self, ctrl, error=SILENT, **how):
        return self.module.parse_response(
            {
                "convertor": self.module.serial,
                "response": {"id": ctrl.ctrl_id, "c": "00", "e": error, "d": ""},
            },
            **how,
        )

    def _never_sent(self):
        return self.env["hr.rfid.event.system"].search_count(
            [
                ("webstack_id", "=", self.module.id),
                ("error_description", "like", "never sent"),
            ]
        )

    def test_it_is_not_called_an_answer_to_nothing(self):
        change = self._change()
        again = self._silence(self.ctrl)
        self.assertEqual(again["cmd"]["c"], "D1")
        self.assertEqual((change.status, change.retries), ("Process", 1))
        self.assertFalse(self._never_sent())

    def test_the_command_of_another_controller_is_not_touched(self):
        """NEGATIVE: the module says who stayed silent."""
        change = self._change()
        change_there = change.copy({"controller_id": self.other.id})
        change_there.status = "Process"
        self._silence(self.ctrl)
        self.assertEqual((change.retries, change_there.retries), (1, 0))
        self._silence(self.other)
        self.assertEqual((change.retries, change_there.retries), (1, 1))

    def test_of_two_commands_out_it_is_about_the_first_sent(self):
        """A door answered at once goes out next to a command of the queue."""
        change = self._change()
        door = self._handed("F6")
        self.env.flush_all()
        for command, second in ((change, 2), (door, 1)):
            self.env.cr.execute(
                "UPDATE hr_rfid_command SET write_date = %s WHERE id = %s",
                (f"2026-12-31 10:00:0{second}", command.id),
            )
        self.env.invalidate_all()
        self._silence(self.ctrl)
        self.assertEqual((change.retries, door.retries), (0, 1))

    def test_a_module_odoo_calls_itself_answers_about_that_call(self):
        """An older change is out as well: the answer in the same conversation
        is about the command that was just given."""
        change = self._change()
        asked = self._handed("F6")
        self._called_by_odoo(asked, 4)
        self.assertEqual((change.status, asked.status), ("Process", "Failure"))
        self.assertFalse(self._never_sent())

    def _called_by_odoo(self, command, error):
        self.module.write({"behind_nat": False, "last_ip": "192.0.2.14"})
        answer = {"response": {"id": 36, "c": "00", "e": error, "d": ""}}
        with patch.object(
            type(self.module), "_execute_direct_cmd", return_value=answer
        ):
            self.module.direct_execute({}, command)

    def test_only_what_was_sent_is_counted_after_a_call_of_odoo(self):
        """A module that Odoo calls gets nothing with its answer: the command
        goes again with its next report, and the log says how often it went."""
        for error in (SILENT, DAMAGED):
            with self.subTest(error=error):
                change = self._change()
                self._called_by_odoo(change, error)
                self.assertEqual((change.status, change.retries), ("Process", 0))
                sent = 1
                while self.module.check_for_unsent_cmd(200).get("cmd"):
                    sent += 1
                    self.assertLess(sent, 20)
                self.assertEqual(change.status, "Failure")
                told = self.env["hr.rfid.event.system"].search(
                    [
                        ("webstack_id", "=", self.module.id),
                        ("error_description", "like", "No valid answer came"),
                    ]
                )
                self.assertIn(f"after {sent} attempts", told.error_description)
                told.unlink()

    def test_an_answer_to_nothing_is_still_said(self):
        """NEGATIVE: nothing was sent to that controller."""
        self.assertEqual(self._silence(self.ctrl), {"status": 200})
        self.assertEqual(self._never_sent(), 1)

    def test_a_good_answer_without_a_command_closes_nothing(self):
        """NEGATIVE: only a refusal may come without saying to what."""
        change = self._change()
        self._silence(self.ctrl, 0)
        self.assertEqual(change.status, "Process")
        self.assertEqual(self._never_sent(), 1)

    def test_an_unknown_code_is_still_an_answer_to_nothing(self):
        """NEGATIVE: an error with a code of its own is about that code."""
        self._change()
        self.module.parse_response(
            {"response": {"id": 36, "c": "F9", "e": SILENT, "d": ""}}
        )
        self.assertEqual(self._never_sent(), 1)
