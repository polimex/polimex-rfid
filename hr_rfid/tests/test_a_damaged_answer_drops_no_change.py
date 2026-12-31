# Part of Polimex Modules. See LICENSE file for full copyright and licensing details.
"""A controller that stayed silent, or was heard damaged, loses no change.

A 100.1 writes "00" for the command then. The answer was taken for one to a
command nobody sent, and an answer in a call of Odoo was counted as a try,
though the module gets no command with it.
"""

from unittest.mock import patch

from odoo.tests.common import TransactionCase, tagged

DAMAGED = 22
SILENT = 20
ATTEMPTS = 6


@tagged("post_install", "-at_install", "rfid", "rfid_damaged")
class TestASilentControllerIsNotNamed(TransactionCase):
    """The module says who stayed silent (e=20), but "00" for the command."""

    def setUp(self):
        super().setUp()
        self.env["res.lang"]._activate_lang("en_US")
        self.env = self.env(context=dict(self.env.context, lang="en_US"))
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
        self.other = self.ctrl.copy(
            {"name": "Next to it", "ctrl_id": 37, "serial_number": "7737"}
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

    def _silence(self, ctrl, error=SILENT, code="00"):
        return self.module.parse_response(
            {
                "convertor": self.module.serial,
                "response": {"id": ctrl.ctrl_id, "c": code, "e": error, "d": ""},
            }
        )

    def _never_sent(self):
        return self.env["hr.rfid.event.system"].search_count(
            [
                ("webstack_id", "=", self.module.id),
                ("error_description", "like", "never sent"),
            ]
        )

    def test_it_is_not_called_an_answer_to_nothing(self):
        """The change goes again, and nothing false is written about it."""
        for error in (SILENT, DAMAGED):
            with self.subTest(error=error):
                change = self._change()
                again = self._silence(self.ctrl, error)
                self.assertEqual(again["cmd"]["c"], "D1")
                self.assertEqual((change.status, change.retries), ("Process", 1))
                self.assertFalse(self._never_sent())
                change.unlink()

    def test_after_the_last_attempt_it_has_failed(self):
        for error in (SILENT, DAMAGED):
            with self.subTest(error=error):
                change = self._change()
                for _attempt in range(ATTEMPTS):
                    self.assertEqual(change.status, "Process")
                    self._silence(self.ctrl, error)
                self.assertEqual(change.status, "Failure")

    def test_what_may_be_done_already_is_not_done_a_second_time(self):
        """The answer came damaged: the door may have opened, or the vending
        machine may have taken the balance. The module that reports itself and
        the one Odoo calls are the same in this."""
        for cmd, data in (("DB", "010103"), ("DB2", "40000000010203040506070809")):
            for answered in (self._silence, self._called_by_odoo):
                with self.subTest(cmd=cmd, answered=answered.__name__):
                    given = self._handed(cmd, cmd_data=data)
                    about = self.ctrl if answered == self._silence else given
                    told = answered(about, DAMAGED)
                    self.assertNotIn("cmd", told or {})
                    self.assertEqual(
                        (given.status, given.error), ("Failure", str(DAMAGED))
                    )
                    again = self.module.check_for_unsent_cmd(200)
                    self.assertNotIn("cmd", again)

    def test_an_answer_that_names_its_command_ends_as_before(self):
        """NEGATIVE: silence is asked again, another error is the end of it."""
        for error, status in ((SILENT, "Process"), (DAMAGED, "Failure")):
            with self.subTest(error=error):
                change = self._change()
                self._silence(self.ctrl, error, "D1")
                self.assertEqual(change.status, status)
                change.unlink()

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
        asked = self._handed("F6")
        self.env.flush_all()
        for command, second in ((change, 2), (asked, 1)):
            self.env.cr.execute(
                "UPDATE hr_rfid_command SET write_date = %s WHERE id = %s",
                (f"2026-12-31 10:00:0{second}", command.id),
            )
        self.env.invalidate_all()
        self._silence(self.ctrl)
        self.assertEqual((change.retries, asked.retries), (0, 1))

    def test_a_module_odoo_calls_itself_answers_about_that_call(self):
        """An older change is out as well: the answer in the same conversation
        is about the command that was just given."""
        change = self._change()
        asked = self._handed("F6")
        self._called_by_odoo(asked, 4)
        self.assertEqual((change.status, asked.status), ("Process", "Failure"))
        self.assertFalse(self._never_sent())

    def _called_by_odoo(self, command, error, code="00"):
        self.module.write({"behind_nat": False, "last_ip": "192.0.2.14"})
        answer = {"response": {"id": 36, "c": code, "e": error, "d": ""}}
        with patch.object(
            type(self.module), "_execute_direct_cmd", return_value=answer
        ):
            self.module.direct_execute({}, command)

    def test_only_what_was_sent_is_counted_after_a_call_of_odoo(self):
        """A module that Odoo calls gets nothing with its answer: the command
        goes again with its next report, all the times it should."""
        for error, code in ((SILENT, "00"), (DAMAGED, "00"), (SILENT, "D1")):
            with self.subTest(error=error, code=code):
                change = self._change()
                self._called_by_odoo(change, error, code)
                self.assertEqual((change.status, change.retries), ("Process", 0))
                sent = 1
                while self.module.check_for_unsent_cmd(200).get("cmd"):
                    sent += 1
                    self.assertLess(sent, 20)
                self.assertEqual((change.status, sent), ("Failure", ATTEMPTS))

    def test_an_answer_to_nothing_is_still_said(self):
        """NEGATIVE: nothing was sent to that controller."""
        self.assertEqual(self._silence(self.ctrl), {"status": 200})
        self.assertEqual(self._never_sent(), 1)

    def test_a_good_answer_without_a_command_closes_nothing(self):
        """NEGATIVE: only a refusal may come without saying to what."""
        change = self._change()
        self._silence(self.ctrl, 0)
        self.assertNotEqual(change.status, "Success")
        self.assertEqual(self._never_sent(), 1)

    def test_an_unknown_code_is_still_an_answer_to_nothing(self):
        """NEGATIVE: an error with a code of its own is about that code."""
        self._change()
        self._silence(self.ctrl, SILENT, "F9")
        self.assertEqual(self._never_sent(), 1)
