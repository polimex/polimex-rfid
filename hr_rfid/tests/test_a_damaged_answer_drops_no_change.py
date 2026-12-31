# Part of Polimex Modules. See LICENSE file for full copyright and licensing details.
"""A change of access is not lost when its answer comes damaged, or not at all.

The module says who stayed silent (e=20) or whose answer came damaged (e=22,
noise on the line, a loose cable), but "00" for the command. The change is sent
again. A door is not opened a second time.
"""

from unittest.mock import patch

from odoo.tests.common import TransactionCase, tagged

DAMAGED = 22
SILENT = 20
# The first time and the five after it.
ATTEMPTS = 6


@tagged("post_install", "-at_install", "rfid", "rfid_damaged")
class TestADamagedAnswerDropsNoChange(TransactionCase):
    def setUp(self):
        super().setUp()
        self.env = self.env(context=dict(self.env.context, lang="en_US"))
        self.module = self.env["hr.rfid.webstack"].create(
            {
                "name": "Damaged Answer Module",
                "serial": "470401",
                "key": "A1B2",
                "hw_version": "10.3",
                "version": "1.35",
                "active": True,
                "behind_nat": True,
            }
        )
        self.ctrl, self.other = self.env["hr.rfid.ctrl"].create(
            [
                {
                    "name": "Controller %s" % ctrl_id,
                    "ctrl_id": ctrl_id,
                    "webstack_id": self.module.id,
                }
                for ctrl_id in (36, 37)
            ]
        )
        self.env["hr.rfid.command"].search(
            [("webstack_id", "=", self.module.id)]
        ).unlink()

    def _handed(self, cmd, ctrl=None, **vals):
        """A command that was given to the module and is not answered yet."""
        command = self.env["hr.rfid.command"].create(
            {
                "webstack_id": self.module.id,
                "controller_id": (ctrl or self.ctrl).id,
                "cmd": cmd,
                **vals,
            }
        )
        command.status = "Process"
        return command

    def _change(self, ctrl=None):
        return self._handed(
            "D1",
            ctrl,
            card_number="0012340001",
            pin_code="0000",
            ts_code="00000000",
            rights_data=3,
            rights_mask=3,
        )

    def _answer(self, error, ctrl=None, code="00"):
        return self.module.parse_response(
            {
                "convertor": self.module.serial,
                "response": {
                    "id": (ctrl or self.ctrl).ctrl_id,
                    "c": code,
                    "e": error,
                    # A good answer to a change says how many cards there are.
                    "d": "" if error else "0000000001",
                },
            }
        )

    def _never_sent(self):
        return self.env["hr.rfid.event.system"].search_count(
            [
                ("webstack_id", "=", self.module.id),
                ("error_description", "like", "never sent"),
            ]
        )

    def test_the_change_is_sent_again_and_goes_through(self):
        for error in (SILENT, DAMAGED):
            for code in ("00", "D1"):
                with self.subTest(error=error, code=code):
                    change = self._change()
                    again = self._answer(error, code=code)
                    self.assertEqual(again["cmd"]["c"], "D1")
                    self.assertEqual((change.status, change.retries), ("Process", 1))
                    self._answer(0, code="D1")
                    self.assertEqual(change.status, "Success")
        self.assertFalse(self._never_sent())

    def test_it_is_not_sent_for_ever(self):
        for error in (SILENT, DAMAGED):
            with self.subTest(error=error):
                change = self._change()
                for _attempt in range(ATTEMPTS):
                    self.assertEqual(change.status, "Process")
                    self._answer(error)
                self.assertEqual(change.status, "Failure")

    def test_a_door_is_not_opened_a_second_time(self):
        """Its answer came damaged: what it did is not known."""
        for cmd in ("DB", "DB2"):
            for code in ("00", "DB"):
                with self.subTest(cmd=cmd, code=code):
                    door = self._handed(cmd, cmd_data="010103")
                    told = self._answer(DAMAGED, code=code)
                    self.assertNotIn("cmd", told)
                    self.assertEqual((door.status, door.error), ("Failure", "22"))

    def test_the_command_of_another_controller_is_not_touched(self):
        """NEGATIVE: the module says who stayed silent."""
        change, change_there = self._change(), self._change(self.other)
        self._answer(SILENT)
        self.assertEqual((change.retries, change_there.retries), (1, 0))
        self._answer(SILENT, self.other)
        self.assertEqual((change.retries, change_there.retries), (1, 1))

    def test_of_two_commands_out_it_is_about_the_first_sent(self):
        """A door answered at once goes out next to a command of the queue."""
        change = self._change()
        asked = self._handed("F6")
        self.env["base"].flush()
        for command, second in ((change, 2), (asked, 1)):
            self.env.cr.execute(
                "UPDATE hr_rfid_command SET write_date = %s WHERE id = %s",
                ("2026-12-31 10:00:0%s" % second, command.id),
            )
        self.env["base"].invalidate_cache()
        self._answer(SILENT)
        self.assertEqual((change.retries, asked.retries), (0, 1))

    def _called_by_odoo(self, command, error):
        self.module.write({"behind_nat": False, "last_ip": "192.0.2.14"})
        answer = {"response": {"id": 36, "c": "00", "e": error, "d": ""}}
        with patch.object(
            type(self.module), "_execute_direct_cmd", return_value=answer
        ):
            self.module.direct_execute({}, command)

    def test_a_module_odoo_calls_itself_answers_about_that_call(self):
        """An older change is out as well: the answer in the same conversation
        is about the command that was just given."""
        change = self._change()
        asked = self._handed("F6")
        self._called_by_odoo(asked, 4)
        self.assertEqual((change.status, asked.status), ("Process", "Failure"))
        self.assertFalse(self._never_sent())

    def test_only_what_was_sent_is_counted_after_a_call_of_odoo(self):
        """A module that Odoo calls gets nothing with its answer: the command
        goes again with its next report, as many times as any other."""
        for error in (SILENT, DAMAGED):
            with self.subTest(error=error):
                change = self._change()
                self._called_by_odoo(change, error)
                self.assertEqual((change.status, change.retries), ("Process", 0))
                sent = 1
                while self.module.check_for_unsent_cmd(200).get("cmd"):
                    sent += 1
                    self.assertLess(sent, 20)
                self.assertEqual((change.status, sent), ("Failure", ATTEMPTS))

    def test_an_answer_to_nothing_is_still_said(self):
        """NEGATIVE: nothing was sent to that controller."""
        self.assertEqual(self._answer(SILENT), {"status": 200})
        self.assertEqual(self._never_sent(), 1)

    def test_a_good_answer_without_a_command_closes_nothing(self):
        """NEGATIVE: only a refusal may come without saying to what."""
        change = self._change()
        self._answer(0)
        self.assertEqual(change.status, "Process")
        self.assertEqual(self._never_sent(), 1)

    def test_an_error_about_another_command_is_still_an_answer_to_nothing(self):
        """NEGATIVE: an error with a code of its own is about that code."""
        change = self._change()
        self._answer(SILENT, code="F9")
        self.assertEqual((change.status, self._never_sent()), ("Process", 1))
