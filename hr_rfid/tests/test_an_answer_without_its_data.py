# Copyright 2026 Polimex Holding Ltd..
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
"""A module keeps the answers to the last commands of the real-time channel by
their number. One too long to keep comes back without its data when the same
command reaches the module again."""

from unittest.mock import patch

from odoo.tests.common import tagged

from odoo.addons.hr_rfid.controllers import polimex
from odoo.addons.hr_rfid.tests.common import RFIDAppCase


@tagged("standard", "at_install", "rfid", "rfid_ws")
class TestAnAnswerWithoutItsData(RFIDAppCase):
    def setUp(self):
        super().setUp()
        self.env["ir.config_parameter"].sudo().set_param("hr_rfid.ws_fw_secret", "")
        self.module = self.test_webstack_10_3_id
        self.module.action_ws_enable()
        self._from_the_module({"t": "hello", "ctrl": [5]})
        self.controller = self.module.controllers.filtered(lambda c: c.ctrl_id == 5)
        self.Command = self.env["hr.rfid.command"].sudo()
        self.Command.search([("webstack_id", "=", self.module.id)]).write(
            {"status": "Success"}
        )
        self.table = "0102030405060708" * 18
        self.controller.write({"io_table_lines": 18, "io_table": self.table})

    def _from_the_module(self, message):
        """What the module says over the channel; returns the numbers of the commands it is handed."""
        with patch.object(type(self.env["bus.bus"]), "_sendone") as sendone:
            self.env["ir.websocket"]._serve_ir_websocket(
                "hr_rfid",
                {
                    "v": 3,
                    "s": self.module.serial,
                    "k": self.module.sudo().key,
                    **message,
                },
            )
        return [
            c.args[2]["cid"]
            for c in sendone.call_args_list
            if c.args[1] == "hr_rfid.cmd"
        ]

    def _ask(self, cmd, cmd_data="", **vals):
        with patch.object(type(self.env["bus.bus"]), "_sendone"):
            command = self.Command.create(
                {
                    "webstack_id": self.module.id,
                    "controller_id": self.controller.id,
                    "cmd": cmd,
                    "cmd_data": cmd_data,
                    **vals,
                }
            )
        self.assertEqual(command.status, "Process")
        return command

    def _answer(self, command, data, error=0):
        return self._from_the_module(
            {
                "t": "rsp",
                "cid": command.id,
                "r": {"id": 5, "c": command.cmd[:2], "e": error, "d": data},
            }
        )

    def _last_line_in_the_log(self):
        return (
            self.env["hr.rfid.event.system"]
            .sudo()
            .search(
                [("controller_id", "=", self.controller.id)], order="id desc", limit=1
            )
            .error_description
        )

    def _lines_in_the_log(self):
        return (
            self.env["hr.rfid.event.system"]
            .sudo()
            .search_count([("controller_id", "=", self.controller.id)])
        )

    def test_the_io_table_stays_and_is_read_again_under_a_new_number(self):
        for error in (0, int(polimex.ERROR_ANSWER_NOT_KEPT)):
            with self.subTest(error=error):
                self.controller.io_table = self.table
                command = self._ask("F9", "00")
                before = self._lines_in_the_log()

                handed = self._answer(command, "", error)

                self.assertEqual(
                    self.controller.io_table,
                    self.table,
                    "nothing was read, nothing changes",
                )
                self.assertEqual(
                    (command.status, command.error),
                    ("Failure", polimex.ERROR_ANSWER_NOT_KEPT),
                )
                again = self.Command.browse(handed)
                self.assertEqual(len(again), 1)
                self.assertGreater(
                    again.id,
                    command.id,
                    "under its old number the module would not read again",
                )
                self.assertEqual(
                    (again.cmd, again.cmd_data, again.retries), ("F9", "00", 1)
                )
                self.assertEqual(
                    self._lines_in_the_log(),
                    before,
                    "it is still being read: nothing to report",
                )

                read = "1112131415161718" * 18
                self._answer(again, read)

                self.assertEqual(again.status, "Success")
                self.assertEqual(self.controller.io_table, read)

    def test_it_is_given_up_after_its_attempts(self):
        command = self._ask("F9", "00", retries=polimex.CMD_MAX_RETRIES)
        before = self._lines_in_the_log()

        handed = self._answer(command, "")

        self.assertEqual(handed, [])
        self.assertEqual(
            (command.status, command.error), ("Failure", polimex.ERROR_ANSWER_NOT_KEPT)
        )
        self.assertEqual(self.controller.io_table, self.table)
        self.assertEqual(self._lines_in_the_log(), before + 1, "the operator is told")
        self.assertIn("without the data after 6 attempts", self._last_line_in_the_log())

    def test_newer_alarm_delays_are_not_written_over_by_older_ones(self):
        """NEGATIVE: the older row is not read again behind the newer one, and its delays are not written."""
        older = self._ask("F9", "1B", alarm_delays_asked="00000101")
        with patch.object(type(self.env["bus.bus"]), "_sendone"):
            newer = older.copy({"alarm_delays_asked": "00000202", "status": "Wait"})

        handed = self._answer(older, "")

        self.assertEqual(
            (older.status, older.error), ("Failure", polimex.ERROR_ANSWER_NOT_KEPT)
        )
        self.assertEqual(handed, [newer.id])
        self.assertFalse(
            self.Command.search([("id", ">", newer.id), ("cmd", "=", "F9")])
        )

    def test_alarm_delays_go_on_with_the_new_reading(self):
        command = self._ask("F9", "1B", alarm_delays_asked="00000101")

        again = self.Command.browse(self._answer(command, ""))

        self.assertEqual((again.cmd_data, again.alarm_delays_asked), ("1B", "00000101"))

    def test_other_reads_without_data_are_asked_again_too(self):
        for cmd, cmd_data in (
            ("F0", ""),
            ("F2", "000000000105"),
            ("F6", ""),
            ("FB", ""),
            ("FF", ""),
        ):
            with self.subTest(cmd=cmd):
                command = self._ask(cmd, cmd_data)

                handed = self._answer(command, "")

                again = self.Command.browse(handed)
                self.assertEqual(
                    (command.status, again.cmd, again.cmd_data or ""),
                    ("Failure", cmd, cmd_data),
                )
                again.status = "Success"

    def test_the_status_reading_is_left_to_its_schedule(self):
        """NEGATIVE: routine upkeep goes out once, with or without data in the answer."""
        command = self._ask("B3")

        handed = self._answer(command, "")

        self.assertEqual(handed, [])
        self.assertEqual(command.status, "Failure")
        self.assertIn("without the data", self._last_line_in_the_log())

        # The next one like it says nothing new; going silent after it does.
        reported = self._lines_in_the_log()
        self._answer(self._ask("B3"), "")
        self.assertEqual(self._lines_in_the_log(), reported)
        self._ask("B3")._close_unanswered()
        self.assertEqual(self._lines_in_the_log(), reported + 1)

    def test_a_write_answers_without_data(self):
        """NEGATIVE: a write is done when it says so; sent again it would be carried out twice."""
        for cmd, cmd_data in (("D7", ""), ("D9", "01" + "0" * 16), ("DB", "010103")):
            with self.subTest(cmd=cmd):
                command = self._ask(cmd, cmd_data)

                handed = self._answer(command, "0101" if cmd == "DB" else "")

                self.assertEqual(handed, [])
                self.assertEqual(command.status, "Success")

    def test_a_write_whose_answer_was_not_kept_is_not_sent_again(self):
        """NEGATIVE: "the answer was not kept" about a write does not repeat the write."""
        command = self._ask("D9", "01" + "0" * 16)

        handed = self._answer(command, "", int(polimex.ERROR_ANSWER_NOT_KEPT))

        self.assertEqual(handed, [])
        self.assertEqual(
            (command.status, command.error), ("Failure", polimex.ERROR_ANSWER_NOT_KEPT)
        )

    def test_a_module_that_reports_gets_the_new_command_in_the_reply(self):
        """Without the channel the table stays too, and the reading goes out again at once."""
        command = self._ask("F9", "00")

        reply = self.module.parse_response(
            {"response": {"id": 5, "c": "F9", "e": 0, "d": ""}}
        )

        self.assertEqual(command.status, "Failure")
        self.assertEqual(self.controller.io_table, self.table)
        self.assertEqual(reply["cmd"], {"id": 5, "c": "F9", "d": "00"})
