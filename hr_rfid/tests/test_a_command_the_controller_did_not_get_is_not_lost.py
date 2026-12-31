# Copyright 2026 Polimex Holding Ltd..
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
"""A change of access that did not reach the controller is not dropped in silence.

Two things that pass by themselves used to close a command for good:

- the controller's answer came damaged (noise on the line). The command is
  handed over again, as when the controller stays silent, and after the last
  attempt the controller's log says so. A door opened from the screen is not
  repeated.
- the module did not take the command, because its line to the controllers is
  in use: firmware is being written to a controller, or a program talks to
  them through the module. The commands wait and go out by themselves, in
  their order. A door is refused at once, with the reason in the log.
"""

from datetime import timedelta
from unittest.mock import Mock, patch

from psycopg2.errors import SerializationFailure

from odoo import fields
from odoo.tests.common import tagged

from odoo.addons.hr_rfid.controllers.polimex import (
    CMD_MAX_RETRIES,
    LINE_TAKEN_PAUSE_S,
)

from .common import RFIDAppCase
from .test_a_module_reports_and_is_answered import ConversationCase

DAMAGED = 22
SILENT = 20
WRITES_FIRMWARE = 15
BRIDGED = 23
NO_ROOM = 24


class LostCommandCase(ConversationCase):
    def lines_with(self, text):
        return self.log_of(self.new_ctrl).filtered(
            lambda line: text in (line.error_description or "")
        )

    def the_pause_is_over(self):
        self.assertTrue(self.new.line_taken_until, "the queue does not rest")
        self.new.line_taken_until = fields.Datetime.now() - timedelta(seconds=1)

    def the_module_says(self, error):
        """The module answers for itself: no controller, no command in it."""
        return self.say(
            self.new, {"response": {"id": 255, "c": "FF", "e": error, "d": ""}}
        )

    def a_refused_change(self, error):
        """A change of access handed over and answered with this error."""
        change = self.a_change_of_access(self.new_ctrl)
        handed = self.heartbeat(self.new).command
        reply = self.answer(self.new_ctrl, handed, error=error)
        return change, reply

    def the_door_command(self):
        return self.Command.search(
            [("controller_id", "=", self.new_ctrl.id), ("cmd", "=", "DB")],
            order="id desc",
            limit=1,
        )


@tagged("post_install", "-at_install", "rfid", "rfid_conversation", "rfid_lost")
class TestADamagedAnswer(LostCommandCase):
    def test_the_change_is_handed_over_again_and_goes_through(self):
        change, reply = self.a_refused_change(DAMAGED)

        self.assertEqual(reply.command["c"], "D1")
        self.assertEqual((change.status, change.retries), ("Process", 1))

        self.answer(self.new_ctrl, reply.command)
        self.assertEqual(change.status, "Success")

    def test_after_the_last_attempt_the_log_says_so(self):
        change = self.a_change_of_access(self.new_ctrl)
        handed = self.heartbeat(self.new).command
        for _attempt in range(CMD_MAX_RETRIES):
            handed = self.answer(self.new_ctrl, handed, error=DAMAGED).command
            self.assertEqual(change.status, "Process")

        self.answer(self.new_ctrl, handed, error=DAMAGED)

        self.assertEqual((change.status, change.error), ("Failure", str(DAMAGED)))
        said = self.lines_with("came damaged")
        self.assertEqual(len(said), 1)
        self.assertIn("0012340001", said.error_description)

    def test_a_door_is_not_opened_a_second_time(self):
        self.new_door.open_door()
        handed = self.heartbeat(self.new).command

        reply = self.answer(self.new_ctrl, handed, error=DAMAGED)

        self.assertEqual(reply.told, {"status": 200})
        door = self.the_door_command()
        self.assertEqual((door.status, door.error), ("Failure", str(DAMAGED)))
        self.assertEqual(len(self.lines_with("came damaged")), 1)


@tagged("post_install", "-at_install", "rfid", "rfid_conversation", "rfid_lost")
class TestASilentControllerIsNotNamed(LostCommandCase):
    """The module says who stayed silent (e=20), but "00" for the command."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.other_ctrl = cls.new_ctrl.copy(
            {"name": "Next to it", "ctrl_id": 35, "serial_number": "7713"}
        )

    def silence(self, controller, error=SILENT):
        return self.say(
            controller.webstack_id,
            {"response": {"id": controller.ctrl_id, "c": "00", "e": error, "d": ""}},
        )

    def test_the_command_is_handed_over_again_at_once(self):
        for error in (SILENT, DAMAGED):
            with self.subTest(error=error):
                change = self.a_change_of_access(self.new_ctrl)
                self.heartbeat(self.new)

                reply = self.silence(self.new_ctrl, error)

                self.assertEqual(reply.command["c"], "D1")
                self.assertEqual((change.status, change.retries), ("Process", 1))
                self.assertFalse(self.lines_with("never sent"))
                self.answer(self.new_ctrl, reply.command)
                self.assertEqual(change.status, "Success")

    def test_the_controllers_next_to_it_do_not_wait(self):
        lost = self.a_change_of_access(self.new_ctrl)
        waiting = self.a_change_of_access(self.other_ctrl)
        self.heartbeat(self.new)
        for _attempt in range(CMD_MAX_RETRIES):
            self.silence(self.new_ctrl)

        reply = self.silence(self.new_ctrl)

        self.assertEqual((lost.status, waiting.status), ("Failure", "Process"))
        self.assertEqual(reply.command["id"], self.other_ctrl.ctrl_id)

    def test_the_command_of_another_controller_is_not_touched(self):
        """NEGATIVE: the module says who stayed silent."""
        change = self.a_change_of_access(self.other_ctrl)
        self.heartbeat(self.new)

        self.silence(self.new_ctrl)

        self.assertEqual((change.status, change.retries), ("Process", 0))

    def test_of_two_commands_out_it_is_about_the_first_sent(self):
        """A door opened from the screen went out, and a command of the queue
        after it although it was written down earlier. The door is not opened
        a second time, and the change is still waited for."""
        change = self.a_change_of_access(self.new_ctrl)
        self.new_door.open_door()
        door = self.the_door_command()
        self.assertTrue(door.single_attempt)
        now = fields.Datetime.now()
        door.write({"status": "Process", "sent_at": now - timedelta(seconds=2)})
        change.write({"status": "Process", "sent_at": now})

        reply = self.silence(self.new_ctrl)

        self.assertEqual(reply.told, {"status": 200})
        self.assertEqual((door.status, door.error), ("Failure", str(SILENT)))
        self.assertEqual((change.status, change.retries), ("Process", 0))

    def test_after_the_last_attempt_the_queue_moves_on(self):
        change = self.a_change_of_access(self.new_ctrl)
        after = self.a_change_of_access(self.new_ctrl, card_number="0012340002")
        self.heartbeat(self.new)
        for _attempt in range(CMD_MAX_RETRIES):
            self.silence(self.new_ctrl)
        self.assertEqual((change.status, after.status), ("Process", "Wait"))

        self.silence(self.new_ctrl)

        self.assertEqual((change.status, change.error), ("Failure", str(SILENT)))
        self.assertEqual(after.status, "Process")

    def test_an_answer_to_nothing_is_still_said(self):
        """NEGATIVE: nothing was sent to that controller."""
        reply = self.silence(self.new_ctrl)
        self.assertEqual(reply.told, {"status": 200})
        self.assertEqual(len(self.lines_with("never sent")), 1)

    def test_a_good_answer_without_a_command_closes_nothing(self):
        """NEGATIVE: only a refusal may come without saying to what."""
        change = self.a_change_of_access(self.new_ctrl)
        self.heartbeat(self.new)
        self.say(
            self.new,
            {"response": {"id": self.new_ctrl.ctrl_id, "c": "00", "e": 0, "d": ""}},
        )
        self.assertEqual(change.status, "Process")


@tagged("post_install", "-at_install", "rfid", "rfid_conversation", "rfid_lost")
class TestTheLineIsTaken(LostCommandCase):
    def test_the_change_waits_and_goes_out_by_itself(self):
        for error in (WRITES_FIRMWARE, BRIDGED):
            with self.subTest(error=error):
                change, reply = self.a_refused_change(error)

                self.assertEqual(reply.told, {"status": 200}, "not at once")
                self.assertEqual((change.status, change.retries), ("Wait", 0))
                self.assertEqual(self.heartbeat(self.new).told, {"status": 200})

                self.the_pause_is_over()
                handed = self.heartbeat(self.new).command
                self.assertEqual(handed["c"], "D1")
                self.answer(self.new_ctrl, handed)
                self.assertEqual(change.status, "Success")
                self.assertFalse(self.new.line_taken_until)

    def test_a_long_bridge_uses_no_attempts_and_says_it_once(self):
        change, _reply = self.a_refused_change(BRIDGED)
        for _minute in range(CMD_MAX_RETRIES + 3):
            self.the_pause_is_over()
            self.answer(self.new_ctrl, self.heartbeat(self.new).command, error=BRIDGED)

        self.assertEqual((change.status, change.retries), ("Wait", 0))
        self.assertEqual(len(self.lines_with("A program is connected")), 1)

    def test_changes_keep_their_order(self):
        first, _reply = self.a_refused_change(WRITES_FIRMWARE)
        second = self.a_change_of_access(self.new_ctrl, card_number="0012340002")
        self.the_pause_is_over()

        reply = self.answer(self.new_ctrl, self.heartbeat(self.new).command)

        self.assertEqual((first.status, second.status), ("Success", "Process"))
        self.assertEqual(reply.command["c"], "D1")

    def test_a_door_is_refused_at_once_with_the_reason(self):
        self.new_door.open_door()
        handed = self.heartbeat(self.new).command

        self.answer(self.new_ctrl, handed, error=WRITES_FIRMWARE)

        door = self.the_door_command()
        self.assertEqual((door.status, door.error), ("Failure", str(WRITES_FIRMWARE)))
        self.assertEqual(len(self.lines_with("was not carried out")), 1)
        self.the_pause_is_over()
        self.assertEqual(self.heartbeat(self.new).told, {"status": 200})

    def test_a_door_is_still_tried_while_the_changes_rest(self):
        change, _reply = self.a_refused_change(WRITES_FIRMWARE)
        self.new_door.open_door()

        handed = self.heartbeat(self.new).command

        self.assertEqual(handed["c"], "DB")
        self.answer(self.new_ctrl, handed, data=handed["d"])
        self.assertEqual(self.the_door_command().status, "Success")
        self.assertFalse(self.new.line_taken_until, "the line is free again")
        self.assertEqual(change.status, "Process", "and the change goes out")

    def test_an_answer_of_the_module_itself_is_about_the_command_out(self):
        change = self.a_change_of_access(self.new_ctrl)
        self.heartbeat(self.new)

        self.the_module_says(BRIDGED)

        self.assertEqual((change.status, change.retries), ("Wait", 0))
        self.assertEqual(len(self.lines_with("A program is connected")), 1)

    def test_a_door_does_not_overtake_an_older_state_of_the_same_output(self):
        """Kept unlocked, then closed: the older one, sent last, would open it."""
        self.new_door.lock_state = True
        handed = self.heartbeat(self.new).command
        self.answer(self.new_ctrl, handed, error=WRITES_FIRMWARE)
        kept = self.the_door_command()
        self.new_door.close_door()

        self.assertEqual(self.heartbeat(self.new).told, {"status": 200})

        self.the_pause_is_over()
        handed = self.heartbeat(self.new).command
        reply = self.answer(self.new_ctrl, handed, data=handed["d"])
        self.assertEqual(kept.status, "Success", "in the order they were asked")
        self.assertEqual(reply.command["c"], "DB")

    def test_the_next_time_the_line_is_taken_is_said_again(self):
        self.new_door.open_door()
        self.answer(self.new_ctrl, self.heartbeat(self.new).command, error=BRIDGED)
        self.the_pause_is_over()
        self.heartbeat(self.new)
        self.assertFalse(self.new.line_taken_until, "nothing waits for the line")

        self.a_refused_change(BRIDGED)

        self.assertEqual(len(self.lines_with("A program is connected")), 2)

    def test_after_no_room_the_change_has_all_its_attempts(self):
        change = self.a_change_of_access(self.new_ctrl)
        handed = self.heartbeat(self.new).command
        for _attempt in range(CMD_MAX_RETRIES + 1):
            handed = self.answer(self.new_ctrl, handed, error=NO_ROOM).command or handed
        self.the_pause_is_over()

        handed = self.heartbeat(self.new).command
        reply = self.answer(self.new_ctrl, handed, error=SILENT)

        self.assertEqual(reply.command["c"], "D1")
        self.assertEqual(change.status, "Process")

    def test_a_module_with_no_room_time_after_time_keeps_the_change(self):
        """The code a 100.1 of today gives while a bridge is open."""
        change = self.a_change_of_access(self.new_ctrl)
        handed = self.heartbeat(self.new).command
        for _attempt in range(CMD_MAX_RETRIES):
            handed = self.answer(self.new_ctrl, handed, error=NO_ROOM).command

        reply = self.answer(self.new_ctrl, handed, error=NO_ROOM)

        self.assertEqual(reply.told, {"status": 200})
        self.assertEqual(change.status, "Wait")
        self.assertEqual(len(self.lines_with("does not take commands")), 1)
        self.the_pause_is_over()
        self.assertEqual(self.heartbeat(self.new).command["c"], "D1")


@tagged("post_install", "-at_install", "rfid", "rfid_conversation", "rfid_lost")
class TestAModuleOdooCallsItself(LostCommandCase):
    def setUp(self):
        super().setUp()
        self.new.write({"behind_nat": False, "last_ip": "10.0.0.5"})

    def the_module_answers(self, http_status, error):
        body = {
            "convertor": self.new.serial,
            "response": {
                # What the firmware sends: the module speaks, not a controller.
                "id": 255,
                "c": "FF",
                "e": error,
                "d": "",
            },
        }
        return patch(
            "odoo.addons.hr_rfid.models.hr_rfid_webstack.requests.post",
            return_value=Mock(
                status_code=http_status, json=lambda: body, content=b"refused"
            ),
        )

    def test_a_refusal_with_503_is_asked_once_and_said(self):
        with self.the_module_answers(503, WRITES_FIRMWARE) as call:
            self.new_door.open_door()

        self.assertEqual(call.call_count, 1)
        door = self.the_door_command()
        self.assertEqual((door.status, door.error), ("Failure", str(WRITES_FIRMWARE)))
        self.assertEqual(len(self.lines_with("was not carried out")), 1)

    def test_while_the_line_is_taken_changes_are_not_pushed(self):
        with self.the_module_answers(200, BRIDGED):
            self.new_door.open_door()
        with self.the_module_answers(200, BRIDGED) as call:
            change = self.a_change_of_access(self.new_ctrl)

        self.assertEqual(call.call_count, 0)
        self.assertEqual(change.status, "Wait")


@tagged("standard", "at_install", "rfid", "rfid_ws", "rfid_lost")
class TestOverTheRealTimeChannel(RFIDAppCase):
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

    def _published(self, act):
        """The numbers of the commands the module is handed meanwhile."""
        with patch.object(type(self.env["bus.bus"]), "_sendone") as sendone:
            act()
        return [
            call.args[2]["cid"]
            for call in sendone.call_args_list
            if call.args[1] == "hr_rfid.cmd"
        ]

    def _from_the_module(self, message):
        frame = {
            "v": 3,
            "s": self.module.serial,
            "k": self.module.sudo().key,
            **message,
        }
        return self._published(
            lambda: self.env["ir.websocket"]._serve_ir_websocket("hr_rfid", frame)
        )

    def _change(self):
        with patch.object(type(self.env["bus.bus"]), "_sendone"):
            return self.Command.create_d1_cmd(
                self.module.id,
                self.controller.id,
                "0012340001",
                "0000",
                "00000000",
                3,
                3,
                False,
            )

    def _answer(self, command, error, data=""):
        return self._from_the_module(
            {
                "t": "rsp",
                "cid": command.id,
                "r": {"id": 5, "c": command.cmd, "e": error, "d": data},
            }
        )

    def _refused(self, command, error):
        """The module's own answer: no controller and no command in it."""
        return self._from_the_module(
            {
                "t": "rsp",
                "cid": command.id,
                "r": {"id": 255, "c": "FF", "e": error, "d": ""},
            }
        )

    def _open_the_door(self):
        with patch.object(type(self.env["bus.bus"]), "_sendone"):
            return self.Command.create(
                {
                    "webstack_id": self.module.id,
                    "controller_id": self.controller.id,
                    "cmd": "DB",
                    "cmd_data": "010103",
                    "single_attempt": True,
                    "status": "Process",
                }
            )

    def _lines_with(self, text):
        return (
            self.env["hr.rfid.event.system"]
            .search([("controller_id", "=", self.controller.id)])
            .filtered(lambda line: text in (line.error_description or ""))
        )

    def test_a_refusal_that_came_again_closes_no_other_command(self):
        change = self._change()
        self._refused(change, WRITES_FIRMWARE)
        self.assertEqual((change.status, change.retries), ("Wait", 0))
        door = self._open_the_door()

        self._refused(change, WRITES_FIRMWARE)

        self.assertEqual(door.status, "Process")
        self._answer(door, 0, data=door.cmd_data)
        self.assertEqual(door.status, "Success")
        self.assertFalse(self._lines_with("was not carried out"))

    def test_a_door_the_module_had_no_room_for_is_told_about(self):
        door = self._open_the_door()

        self._refused(door, NO_ROOM)

        self.assertEqual((door.status, door.error), ("Failure", str(NO_ROOM)))
        self.assertEqual(len(self._lines_with("was not carried out")), 1)

    def test_what_comes_through_ends_the_rest(self):
        change = self._change()
        self._refused(change, WRITES_FIRMWARE)
        self.module.line_taken_until -= timedelta(seconds=LINE_TAKEN_PAUSE_S + 1)
        self._published(self.Command._ws_republish_cron)

        self._answer(change, 0)

        self.assertEqual(change.status, "Success")
        self.assertFalse(self.module.line_taken_until)

    def test_a_conflict_about_one_module_stops_no_other(self):
        change = self._change()
        self._refused(change, WRITES_FIRMWARE)
        self.module.line_taken_until -= timedelta(seconds=LINE_TAKEN_PAUSE_S + 1)
        other = self.module.copy({"serial": "773699", "name": "Other Module"})
        other.write(
            {"ws_enabled": True, "line_taken_until": self.module.line_taken_until}
        )
        asked = []

        def publish(module):
            asked.append(module.id)
            raise SerializationFailure()

        with patch.object(type(self.module), "_ws_publish_next_command", publish):
            self.Command._ws_republish_cron()

        self.assertEqual(set(asked) & {self.module.id, other.id}, set(asked))
        self.assertEqual(len(set(asked)), 2)

    def test_a_damaged_answer_brings_the_same_command_again(self):
        change = self._change()

        self.assertEqual(self._answer(change, DAMAGED), [change.id])

        self.assertEqual((change.status, change.retries), ("Process", 1))

    def test_a_taken_line_is_asked_again_by_the_scheduler(self):
        change = self._change()
        self.assertEqual(self._answer(change, WRITES_FIRMWARE), [])
        self.assertEqual((change.status, change.retries), ("Wait", 0))
        self.assertEqual(self._published(self.Command._ws_republish_cron), [])

        self.module.line_taken_until -= timedelta(seconds=LINE_TAKEN_PAUSE_S + 1)

        self.assertEqual(self._published(self.Command._ws_republish_cron), [change.id])
