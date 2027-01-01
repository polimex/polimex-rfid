# Part of Polimex Modules. See LICENSE file for full copyright and licensing details.
"""In an emergency the doors open before anything else the module has to do.

A module takes one command at a time. An emergency used to wait behind all the
cards of a large change, minutes long, with people at the doors.

What is promised, on every controller:

- the emergency, on and off, goes before everything that waits for the module,
  and so does the reading that tells whether it has ended;
- it never goes past an older command about the same emergency;
- a controller that does not answer does not keep the emergency from the rest;
- the order of everything else is what it was.
"""

from datetime import timedelta
from unittest.mock import patch

from odoo import fields
from odoo.tests.common import tagged

from odoo.addons.hr_rfid.controllers import polimex
from odoo.addons.hr_rfid.tests.emergency import (
    HARDWARE_INPUT,
    NOTHING_MORE,
    RELAY_HW,
    STARTED,
    EmergencySite,
)

ON, OFF = "6301", "6300"


@tagged("post_install", "-at_install", "rfid", "rfid_emergency_first")
class TestAnEmergencyGoesBeforeEverything(EmergencySite):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.ctrl = cls._ctrl(42, "11", "744", readers=2)

    def _a_long_queue(self, ctrl=None):
        """The clock, cards, a schedule, a door opened from the screen, more cards."""
        ctrl = ctrl or self.ctrl
        ctrl.synchronize_clock_cmd()
        for number in range(3):
            self.Command.create_d1_cmd(
                self.module.id, ctrl.id, "001234%04d" % number, "0000", "0" * 8, 1, 1, 0
            )
        ctrl._base_command("D3", "01" + "0" * 128)
        ctrl.with_context(rfid_output_once=True).change_output_state(1, 1, 3)
        ctrl._base_command("DC", "0404")

    def _next(self):
        return self.Command._next_waiting(self.module)

    def _taken_one_by_one(self):
        """What the module is given, report after report, until nothing waits."""
        taken = []
        while command := self._next():
            taken.append((command.cmd, command.cmd_data))
            command.status = "Success"
            self.assertLess(len(taken), 50)
        return taken

    # ------------------------------------------------------------------
    # The place in the queue
    # ------------------------------------------------------------------
    def test_the_doors_open_before_the_cards_are_written(self):
        for ctrl, told in (
            (self.ctrl, ON + "00"),
            (self.relay, ON + NOTHING_MORE),
            (self._ctrl(43, "6", "741"), ON + "63"),
        ):
            with self.subTest(ctrl=ctrl.hw_version):
                self.Command.search([("webstack_id", "=", self.module.id)]).unlink()
                self._a_long_queue()
                self.group.controller_ids = ctrl

                self.group.emergency_on()

                self.assertEqual(self._next().cmd_data, told)
                self._next().status = "Success"
                self.group.emergency_off()
                self.assertEqual(self._next().cmd_data[:4], OFF)
                self.assertEqual(self._next().controller_id, ctrl)

    def test_everything_else_keeps_its_order(self):
        """The door somebody stands at, then the oldest."""
        self._a_long_queue()
        self._a_long_queue(self.relay)
        order = [
            (c.cmd, c.cmd_data)
            for c in self.Command.search(
                [("webstack_id", "=", self.module.id)], order="id"
            )
        ]
        doors = [c for c in order if c[0] == "DB"]
        self.assertEqual(len(doors), 2)

        self.group.emergency_on()

        self.assertEqual(
            self._taken_one_by_one(),
            [("DB", ON + NOTHING_MORE), ("DB", ON + "00")]
            + doors
            + [c for c in order if c[0] != "DB"],
        )

    def test_without_an_emergency_the_queue_is_what_it_was(self):
        for number, hw_version in enumerate(("6", "9", "10", "11", "17", "16"), 50):
            with self.subTest(hw_version=hw_version):
                ctrl = self._ctrl(number, hw_version, emergency_group_id=False)
                self._a_long_queue(ctrl)
                ctrl.read_status()
                self.assertEqual(
                    [cmd for cmd, _data in self._taken_one_by_one()],
                    ["DB", "D7", "D1", "D1", "D1", "D3", "DC", "B3"],
                )

    def test_the_last_word_is_the_one_carried_out(self):
        """Called while the calling on is out without an answer, "off" does not
        go before it: the doors would open again after it."""
        self.ctrl.emergency_state = "soft"
        on = self._next()
        on.write({"status": "Process", "sent_at": fields.Datetime.now()})
        self.ctrl.emergency_state = "off"
        on.write({"status": "Wait", "retries": 3})

        self.assertEqual(self._next(), on)
        on.status = "Success"
        self.assertEqual(self._next().cmd_data, "630000")

    def test_whether_it_has_ended_is_asked_before_the_cards(self):
        self._a_long_queue()
        self.ctrl.read_status()
        self._reports(STARTED)

        # The answer to the report itself carries it.
        first = self.Command.search(
            [("webstack_id", "=", self.module.id), ("status", "=", "Process")]
        )
        self.assertEqual((first.cmd, first.cmd_data[:4]), ("DB", ON), "the others")
        self._answers("DB", "", ctrl=self.ctrl, command=first)
        question = self._next()
        self.assertEqual((question.cmd, question.controller_id), ("B3", self.relay))
        self._says_its_state(HARDWARE_INPUT, command=question)
        self.assertEqual(self._next().cmd, "DB", "the door at the screen")
        self._next().status = "Success"
        self.assertEqual(self._next().cmd, "D7", "then the oldest")

    def test_an_answer_that_decides_nothing_waits_its_turn(self):
        self._a_long_queue()
        self.relay.read_status()

        self.assertEqual([c[0] for c in self._taken_one_by_one()][-1], "B3")

    # ------------------------------------------------------------------
    # A command already out
    # ------------------------------------------------------------------
    def _out_without_an_answer(self, command):
        command.write(
            {
                "status": "Process",
                "sent_at": fields.Datetime.now()
                - timedelta(seconds=polimex.CMD_ANSWER_TIMEOUT_S + 1),
            }
        )
        return command

    def _reply(self):
        return self.module.check_for_unsent_cmd(200).get("cmd", {})

    def test_a_silent_controller_does_not_keep_the_others_shut(self):
        silent, other = self.relay, self.ctrl
        self.group.emergency_on()
        self.assertEqual(self._reply()["id"], silent.ctrl_id)
        self._out_without_an_answer(self._asked(silent))

        self.assertEqual(self._reply()["id"], other.ctrl_id)

        self._asked(other).status = "Success"
        self.assertEqual(self._reply()["id"], silent.ctrl_id, "asked again after them")
        self.assertEqual(self._asked(silent).retries, 1)

    def test_the_module_that_says_so_itself_moves_on_as_well(self):
        self.group.emergency_on()
        self._asked(self.relay).status = "Process"

        reply = self.module.parse_response(
            {"response": {"id": self.relay.ctrl_id, "c": "DB", "d": "", "e": 20}}
        )

        self.assertEqual(reply["cmd"]["id"], self.ctrl.ctrl_id)

    def test_a_card_sent_again_lets_the_emergency_go_first(self):
        self._a_long_queue()
        card = self._out_without_an_answer(self._asked(self.ctrl, "D1")[0])
        self.group.emergency_on()

        self.assertEqual(self._reply()["d"][:4], ON)

        self.assertEqual((card.status, card.retries), ("Wait", 1), "it is not lost")

    def test_a_card_is_sent_again_at_once_when_nothing_is_wrong(self):
        self._a_long_queue()
        card = self._out_without_an_answer(self._asked(self.ctrl, "D1")[0])

        self.assertEqual(self._reply()["c"], "D1")
        self.assertEqual((card.status, card.retries), ("Process", 1))

    def test_an_emergency_is_given_up_after_as_many_attempts_as_a_card(self):
        self.ctrl.emergency_state = "soft"
        asked = self._asked(self.ctrl)
        sent = 0
        while self._reply().get("c") == "DB":
            sent += 1
            self._out_without_an_answer(asked)
            self.assertLess(sent, 20)

        self.assertEqual(asked.status, "Failure")
        self.assertEqual(sent, polimex.CMD_MAX_RETRIES + 1)

    def test_a_report_with_an_answer_of_its_own_brings_the_emergency_first(self):
        """A controller that has just powered up is told the time."""
        self.group.emergency_on()
        clock = self.ctrl.synchronize_clock_cmd()

        reply = self.module._reply_with_command(clock, 200)

        self.assertEqual(reply["cmd"]["d"][:4], ON)
        self.assertEqual(clock.status, "Wait")

    # ------------------------------------------------------------------
    # The line is in use, the real-time channel
    # ------------------------------------------------------------------
    def test_a_line_in_use_is_tried_for_an_emergency_but_not_without_a_pause(self):
        self._a_long_queue()
        self.group.emergency_on()
        self._asked(self.relay).status = "Success"
        self.module.line_taken_until = fields.Datetime.now() + timedelta(seconds=50)
        emergency = self._asked(self.ctrl).filtered(lambda c: c.cmd_data[:4] == ON)
        door = self._asked(self.ctrl) - emergency
        door.status = "Success"

        self.assertEqual(self._next(), emergency)

        emergency.sent_at = fields.Datetime.now()
        self.assertFalse(self._next(), "refused a moment ago")
        emergency.sent_at -= timedelta(seconds=polimex.CMD_ANSWER_TIMEOUT_S + 1)
        self.assertEqual(self._next(), emergency)

    def test_a_line_in_use_is_not_asked_for_the_state(self):
        """Reading it again and again would only take the line back."""
        self.ctrl.emergency_state = "soft"
        self._asked(self.ctrl).status = "Failure"
        question = self._next()
        self.assertEqual((question.cmd, question.controller_id), ("B3", self.ctrl))
        self.module.line_taken_until = fields.Datetime.now() + timedelta(seconds=50)

        self.assertFalse(self._next())

    def test_a_report_with_an_answer_of_its_own_gets_it(self):
        self.ctrl._base_command("DC", "0404")
        clock = self.ctrl.synchronize_clock_cmd()

        reply = self.module._reply_with_command(clock, 200)

        self.assertEqual(reply["cmd"]["c"], "D7")

    def test_it_goes_first_over_the_real_time_channel(self):
        """What was out without an answer lets it pass, at the minute of the
        scheduler and when the module connects again."""
        self.module.write({"ws_enabled": True, "ws_last_seen": fields.Datetime.now()})
        published = []

        def publish(_module, command):
            published.append(command.cmd_data and command.cmd_data[:4] or command.cmd)
            command.write({"status": "Process", "sent_at": fields.Datetime.now()})
            return True

        with patch.object(type(self.module), "_ws_publish_command", publish):
            for again in (
                self.Command._ws_republish_cron,
                self.module._ws_on_connect_sync,
            ):
                with self.subTest(again=again.__name__):
                    self.Command.search([("webstack_id", "=", self.module.id)]).unlink()
                    self._a_long_queue()
                    out = self.Command.search(
                        [
                            ("webstack_id", "=", self.module.id),
                            ("status", "=", "Process"),
                        ]
                    )
                    out.status = "Success"
                    card = self._out_without_an_answer(self._asked(self.ctrl, "D1")[0])
                    self.group.emergency_on()
                    self.env.flush_all()
                    self.env.cr.execute(
                        "UPDATE hr_rfid_command SET write_date = write_date"
                        " - interval '1 minute' WHERE id = %s",
                        [card.id],
                    )
                    self.env.invalidate_all()
                    published.clear()

                    again()

                    self.assertEqual(published, [ON])
                    self.assertEqual(card.status, "Wait")


@tagged("post_install", "-at_install", "rfid", "rfid_emergency_first")
class TestAControllerWithAlarmStateInItsTable(EmergencySite):
    def test_the_question_waits_for_the_alarm_lines_switched_before_it(self):
        """Read before they are switched, the state shown would be the old one."""
        ctrl = self._ctrl(
            44, sorted(polimex.ALARM_STATE_IN_IO_TABLE_HW_VERSIONS)[0], "749"
        )
        ctrl._base_command("B0", "00010100")
        ctrl._ask_whether_the_emergency_lasts()

        self.assertEqual(self.Command._next_waiting(self.module).cmd, "B0")
        self.assertNotEqual(ctrl.hw_version, RELAY_HW)
