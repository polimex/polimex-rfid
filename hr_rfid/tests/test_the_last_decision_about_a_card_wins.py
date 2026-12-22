# Part of Polimex Modules. See LICENSE file for full copyright and licensing details.
"""The last decision about a card wins, whatever still waits for the controller.

Changes wait: a module calls in every few seconds, a site without a connection
for days. Meanwhile a card is given, taken away, given back. The controller
carries out what it is handed in the order it is handed over, so what waits
must end where the people in the office ended: a card taken away last does not
open the door, a card given last does.

Each test looks at what the controller would hold after everything that waits
was carried out.
"""

import random
from datetime import timedelta
from pathlib import Path
from runpy import run_path
from unittest.mock import patch

from odoo import fields
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests.common import TransactionCase, tagged

CARD = "0012340001"
ICON50_HW = "12"
ICON110_HW = "6"
ICON115_HW = "11"
ICON130_HW = "17"
ICON180_HW = "10"
RF189_HW = "14"
RELAY_HW = "30"
READER_1 = 1
READER_2 = 2


@tagged("post_install", "-at_install", "rfid", "rfid_commands", "rfid_last_decision")
class TestTheLastDecisionAboutACardWins(TransactionCase):
    def setUp(self):
        super().setUp()
        self.Command = self.env["hr.rfid.command"]
        self.module = self.env["hr.rfid.webstack"].create(
            {
                "name": "Last word WS",
                "serial": "234798",
                "key": "A1B2",
                "tz": "Europe/Sofia",
            }
        )
        self.ctrl = self._ctrl(33, ICON115_HW)

    def _ctrl(self, number, hw_version):
        return self.env["hr.rfid.ctrl"].create(
            {
                "name": "Controller %s" % number,
                "ctrl_id": number,
                "webstack_id": self.module.id,
                "hw_version": hw_version,
                "mode": 1,
            }
        )

    def _waiting(self, ctrl=None, cmd="D1"):
        return self.Command.search(
            [
                ("controller_id", "=", (ctrl or self.ctrl).id),
                ("cmd", "=", cmd),
                ("status", "=", "Wait"),
            ],
            order="id",
        )

    def _give(self, reader, schedule=0, alarm=False):
        codes = ["00"] * 4
        codes[reader - 1] = "%02X" % schedule
        bit = 1 << (reader - 1)
        self.Command.add_remove_card(
            CARD, self.ctrl.id, "1234", "".join(codes), bit, bit, alarm
        )

    def _take(self, reader):
        """As remove_card queues it: with the alarm right, whatever the card had."""
        bit = 1 << (reader - 1)
        self.Command.add_remove_card(
            CARD, self.ctrl.id, "1234", "00000000", 0, bit, True
        )

    def _after_all_is_carried_out(self, doors=0, alarm=0, ctrl=None):
        """The rights the controller holds in the end, from those it holds now."""
        for command in self._waiting(ctrl):
            data, mask = int(command.rights_data), int(command.rights_mask)
            doors = doors & ~mask | data & mask
            if command.alarm_right:
                alarm = alarm & ~mask | data & mask
        return doors, alarm

    def test_a_card_taken_away_after_a_waiting_change_does_not_open(self):
        """The controller knows the card; its change waits; then it is taken away."""
        self._give(READER_1, alarm=True)
        self._take(READER_1)

        self.assertEqual(self._after_all_is_carried_out(doors=1, alarm=1), (0, 0))

    def test_taken_given_back_and_taken_again_does_not_open(self):
        self._take(READER_1)
        self._give(READER_1)
        self._take(READER_1)

        self.assertEqual(self._after_all_is_carried_out(doors=1), (0, 0))
        self.assertEqual(len(self._waiting()), 1, "Only the last word waits")

    def test_taken_away_and_given_back_opens(self):
        self._take(READER_1)
        self._give(READER_1)

        self.assertEqual(self._after_all_is_carried_out(doors=1)[0], READER_1)

    def test_one_reader_taken_leaves_the_other(self):
        self._give(READER_1)
        self._give(READER_2)
        self._take(READER_1)

        self.assertEqual(self._after_all_is_carried_out()[0], 2)

    def test_a_schedule_lifted_does_not_come_back(self):
        """From schedule 3 to no schedule on one reader; the other keeps its own."""
        self._give(READER_1, schedule=3)
        self._give(READER_2, schedule=5)
        self._give(READER_1, schedule=0)

        self.assertEqual(self._waiting().mapped("ts_code"), ["00050000"])

    def test_any_order_of_changes_ends_as_the_last_one_said(self):
        """Many random days in the office, against a plain account of each right."""
        dice = random.Random(20261222)
        for _day in range(60):
            self._waiting().unlink()
            held_doors, held_alarm = dice.randrange(4), 0
            doors, alarm = held_doors, held_alarm
            for _change in range(dice.randrange(1, 9)):
                reader = dice.choice((READER_1, READER_2))
                bit = 1 << (reader - 1)
                if dice.random() < 0.5:
                    self._take(reader)
                    doors, alarm = doors & ~bit, alarm & ~bit
                else:
                    with_alarm = dice.random() < 0.5
                    self._give(reader, alarm=with_alarm)
                    doors |= bit
                    alarm |= bit if with_alarm else 0
            self.assertEqual(
                self._after_all_is_carried_out(held_doors, held_alarm), (doors, alarm)
            )
            self.assertLessEqual(len(self._waiting()), 4, "Changes do not pile up")

    def test_a_relay_controller_is_told_of_a_card_taken_away(self):
        relay = self._ctrl(34, RELAY_HW)
        self.Command._add_remove_card_relay(CARD, relay.id, 4, 4)
        self.Command._add_remove_card_relay(CARD, relay.id, 0, 4)

        self.assertEqual(self._after_all_is_carried_out(doors=4, ctrl=relay)[0], 0)
        self.assertEqual(int(self._waiting(relay).rights_mask), 4)

    def test_reloading_the_cards_writes_what_waited_after_the_erasing(self):
        """What waited goes out first and is erased; what is asked now comes after."""
        self._give(READER_1)
        self._take(READER_2)

        self.ctrl.button_reload_cards()
        self._give(READER_1)

        erasing = self._waiting(cmd="DC")[:1]
        before = self._waiting().filtered(lambda c: c.id < erasing.id)
        after = self._waiting() - before
        self.assertEqual(before.mapped("rights_mask"), ["1", "2"])
        self.assertEqual((after.rights_data, after.rights_mask), ("1", "1"))

    def test_a_new_module_is_told_of_a_card_taken_away_at_the_old_one(self):
        self._take(READER_1)
        self.ctrl.with_context(rfid_output_once=True).change_output_state(1, 1, 3)
        self.ctrl.write_controller_mode(2)
        new = self.module.copy({"name": "Replacement", "serial": "234799"})

        self.env["hr.rfid.webstack.replace.wiz"].create(
            {
                "source_webstack_id": self.module.id,
                "destination_webstack_id": new.id,
                "source_controller_ids": [(6, 0, self.ctrl.ids)],
            }
        ).confirm_transfer()
        self._take(READER_2)

        self.assertEqual(self._waiting().webstack_id, new)
        self.assertEqual(self._after_all_is_carried_out(doors=3), (0, 0))
        self.assertEqual(
            self._waiting(cmd="DB").webstack_id, self.module, "The moment is over"
        )
        self.assertEqual(self._waiting(cmd="D5").webstack_id, new)

    def test_an_old_give_is_not_sent_again_after_the_card_was_taken_away(self):
        self._give(READER_1)
        given = self._waiting()
        given.status = "Failure"
        self._take(READER_1)
        self._waiting().status = "Success"

        given.resend_action()

        self.assertEqual(given.status, "Failure")

    def test_a_failed_change_with_nothing_newer_is_sent_again(self):
        self._give(READER_1)
        given = self._waiting()
        given.write({"status": "Failure", "retries": 5})
        self._take(READER_2)

        given.resend_action()

        self.assertEqual((given.status, given.retries), ("Wait", 0))

    def test_what_nothing_newer_settled_is_still_taken_away(self):
        """Both readers taken, that failed; then only reader 1 given back."""
        self._take(READER_1)
        self._take(READER_2)
        taken = self._waiting()
        taken.status = "Failure"
        self._give(READER_1)
        self._waiting().status = "Success"

        taken.resend_action()

        self.assertEqual(self._after_all_is_carried_out(doors=3), (1, 0))

    def test_an_old_erasing_does_not_take_the_cards_written_since(self):
        self.ctrl.button_reload_cards()
        erasing = self._waiting(cmd="DC").filtered(lambda c: c.cmd_data == "0303")
        erasing.status = "Failure"
        self._give(READER_1)

        erasing.resend_action()

        self.assertEqual(erasing.status, "Failure")

    def test_who_only_looks_gives_nobody_rights(self):
        viewer = self.env["res.users"].create(
            {
                "name": "Reception",
                "login": "rfid.reception",
                "group_ids": [
                    (6, 0, self.env.ref("hr_rfid.hr_rfid_group_officer").ids)
                ],
            }
        )
        with self.assertRaises(AccessError):
            self.Command.with_user(viewer).add_remove_card(
                CARD, self.ctrl.id, "1234", "00000000", 1, 1, True
            )

        self.assertFalse(self._waiting())

    def test_sending_again_keeps_the_new_pin(self):
        """A removal fails; the PIN is changed; then the removal is sent again."""
        for both in (True, False):
            with self.subTest(both_readers=both):
                self.Command.search([("controller_id", "=", self.ctrl.id)]).unlink()
                if both:
                    self._take(READER_1)
                self._take(READER_2)
                taken = self._waiting()
                taken.status = "Failure"
                self.Command.add_remove_card(
                    CARD, self.ctrl.id, "2222", "00000000", 1, 1, True
                )
                self._waiting().status = "Success"

                taken.resend_action()

                self.assertEqual(self._waiting().mapped("pin_code"), ["2222"])
                self.assertEqual(self._after_all_is_carried_out(doors=3)[0], READER_1)

    def test_a_door_given_by_number_is_not_read_as_bits(self):
        """Relay controller: a door asked for by number, then set up by bits."""
        relay = self._ctrl(34, RELAY_HW)
        self.Command._add_remove_card_relay(CARD, relay.id, 3, -1)
        by_number = self._waiting(relay)
        by_number.status = "Failure"
        self.Command._add_remove_card_relay(CARD, relay.id, 1, 1)

        by_number.resend_action()

        self.assertEqual(self._after_all_is_carried_out(ctrl=relay)[0], 1)

    def test_reception_changes_a_pin_and_takes_a_card_away(self):
        """Who runs the cards writes no commands, yet the controller is told."""
        owner = self.env["res.partner"].create(
            {"name": "Somebody", "hr_rfid_pin_code": "1111"}
        )
        door = self.env["hr.rfid.door"].create(
            {
                "name": "Office",
                "number": 1,
                "controller_id": self.ctrl.id,
                "card_type": self.env.ref("hr_rfid.hr_rfid_card_type_def").id,
            }
        )
        self.env["hr.rfid.reader"].create(
            {
                "name": "Office IN",
                "number": 1,
                "reader_type": "0",
                "controller_id": self.ctrl.id,
                "door_id": door.id,
            }
        )
        card = self.env["hr.rfid.card"].create({"number": CARD, "contact_id": owner.id})
        group = self.env["hr.rfid.access.group"].create({"name": "Office"})
        group.add_doors(door)
        self.env["hr.rfid.access.group.contact.rel"].create(
            {"access_group_id": group.id, "contact_id": owner.id}
        )
        self._waiting().status = "Success"
        reception = self.env["res.users"].create(
            {
                "name": "Reception",
                "login": "rfid.reception.pin",
                "group_ids": [
                    (4, self.env.ref("hr_rfid.hr_rfid_group_officer").id),
                    (4, self.env.ref("base.group_partner_manager").id),
                ],
            }
        )

        owner.with_user(reception).hr_rfid_pin_code = "2222"

        self.assertEqual(self._waiting().mapped("pin_code"), ["2222"])

        card.with_user(reception).door_rel_ids.unlink()

        self.assertEqual(self._after_all_is_carried_out(doors=1)[0], 0)

    def test_two_that_wait_after_sending_again_do_not_break_the_next(self):
        self._give(READER_1)
        given = self._waiting()
        given.status = "Failure"
        self._give(READER_2)
        given.resend_action()
        self.assertEqual(len(self._waiting()), 2)

        self._take(READER_1)
        self._take(READER_2)

        self.assertEqual(self._after_all_is_carried_out(doors=3), (0, 0))

    def test_the_second_reader_of_a_relay_controller_takes_back_what_it_gave(self):
        """In mode 2 the doors of reader 2 are numbered from 17."""
        relay = self._ctrl(34, RELAY_HW)
        relay.mode = 2
        door = self.env["hr.rfid.door"].create(
            {
                "name": "Floor 17",
                "number": 17,
                "controller_id": relay.id,
                "card_type": self.env.ref("hr_rfid.hr_rfid_card_type_def").id,
            }
        )
        self.env["hr.rfid.reader"].create(
            {
                "name": "Reader 2",
                "number": 2,
                "reader_type": "0",
                "controller_id": relay.id,
                "door_ids": [(4, door.id, 0)],
            }
        )

        self.Command._remove_card_from_relay(door.id, CARD)

        self.assertEqual(int(self._waiting(relay).rights_mask), 1 << 16)

    def test_anti_passback_opens_no_relay(self):
        relay = self._ctrl(34, RELAY_HW)
        door = self.env["hr.rfid.door"].create(
            {
                "name": "Relay 1",
                "number": 1,
                "controller_id": relay.id,
                "card_type": self.env.ref("hr_rfid.hr_rfid_card_type_def").id,
            }
        )
        owner = self.env["res.partner"].create({"name": "Somebody"})
        card = self.env["hr.rfid.card"].create({"number": CARD, "contact_id": owner.id})
        group = self.env["hr.rfid.access.group"].create({"name": "Relay group"})
        group.add_doors(door)
        self.env["hr.rfid.access.group.contact.rel"].create(
            {"access_group_id": group.id, "contact_id": owner.id}
        )
        self.assertEqual(self._after_all_is_carried_out(ctrl=relay)[0], 1)

        door.change_apb_flag(card)

        self.assertEqual(self._after_all_is_carried_out(ctrl=relay)[0], 1)

    def test_an_output_switched_back_and_forth_ends_as_switched_last(self):
        """An emergency called, called off and called again while the module is
        out of touch ends as an emergency."""
        for state in (1, 0, 1):
            self.ctrl.change_output_state(1, state, 0)
        self.ctrl.change_output_state(2, 0, 0)

        waiting = self._waiting(cmd="DB").mapped("cmd_data")
        self.assertEqual(waiting, ["010001", "010100", "020000"])

    def test_opening_for_a_moment_does_not_undo_what_is_to_last(self):
        self.ctrl.change_output_state(1, 1, 99)
        self.ctrl.with_context(rfid_output_once=True).change_output_state(1, 1, 3)

        waiting = self._waiting(cmd="DB").mapped("cmd_data")
        self.assertEqual(waiting, ["010001", "010100", "010103"])

    def test_the_same_state_asked_twice_waits_once(self):
        for _press in range(3):
            self.ctrl.change_output_state(1, 1, 0)

        self.assertEqual(
            self._waiting(cmd="DB").mapped("cmd_data"), ["010001", "010100"]
        )

    def test_a_mode_changed_and_put_back_ends_as_set_last(self):
        for mode in (1, 2, 1):
            self.ctrl.write_controller_mode(mode)

        self.assertEqual(self._waiting(cmd="D5").mapped("cmd_data"), ["01"])

    def test_a_schedule_set_changed_and_set_back_ends_as_set_last(self):
        first, second, other = "01" + "AA" * 8, "01" + "BB" * 8, "02" + "CC" * 8
        for data in (first, first, second, other, first):
            self.ctrl.write_ts(data)

        self.assertEqual(self._waiting(cmd="D3").mapped("cmd_data"), [other, first])

    def _upgraded_to(self, version):
        path = Path(__file__).parents[1] / "migrations" / version / "post-migrate.py"
        run_path(str(path))["migrate"](self.env.cr, "before")

    def _four_readers(self, takes_a_whole_table=False):
        """A controller with four doors. The older module (10.3) is handed the
        I/O table line by line, the newer one (100.1) at once - an iCON130; an
        iCON180 keeps alarm state in it and gets it by rows."""
        self.module.write(
            {"hw_version": "100.1", "version": "1.50"}
            if takes_a_whole_table
            else {"hw_version": "10.3", "version": "1.34"}
        )
        ctrl = self._ctrl(35, ICON130_HW if takes_a_whole_table else ICON180_HW)
        ctrl.write(
            {"mode": 4, "io_table_lines": 28, "io_table": "0000000000000003" * 28}
        )
        doors = self.env["hr.rfid.door"]
        for number in range(1, 5):
            door = self.env["hr.rfid.door"].create(
                {
                    "name": "Door %d" % number,
                    "number": number,
                    "controller_id": ctrl.id,
                    "card_type": self.env.ref("hr_rfid.hr_rfid_card_type_def").id,
                }
            )
            self.env["hr.rfid.reader"].create(
                {
                    "name": "Reader %d" % number,
                    "number": number,
                    "reader_type": "0",
                    "controller_id": ctrl.id,
                    "door_ids": [(6, 0, door.ids)],
                }
            )
            doors |= door
        return ctrl, doors

    def _line(self, seconds):
        return "%016X" % seconds

    def _saved_on_an_icon180(self):
        """A new table is saved while the controller's alarm lines are on."""
        ctrl, _doors = self._four_readers()
        self.module.write({"hw_version": "100.1", "version": "1.50"})
        table = [self._line(4)] * 26 + ["00000000" + "0000001E"] * 2
        ctrl.change_io_table("".join(table))
        return ctrl

    def _row_read(self, ctrl, line, row):
        """The controller answers the reading of one row."""
        command = self._waiting(ctrl, "F9").filtered(
            lambda c: c.cmd_data == "%02X" % line
        )
        self.assertEqual(len(command), 1)
        command.status = "Process"
        self.module.parse_response(
            {"response": {"id": ctrl.ctrl_id, "c": "F9", "d": row, "e": 0}},
            direct_cmd=True,
        )
        self.assertEqual(command.status, "Success")

    def test_a_saved_table_does_not_switch_the_alarm_lines_off(self):
        """Rows 27 and 28 of an iCON180 hold the state of its alarm lines: they
        are read first and written with the state they have then."""
        ctrl = self._saved_on_an_icon180()

        self.assertEqual(
            self._waiting(ctrl, "D9").mapped("cmd_data"),
            ["%02X" % line + self._line(4) for line in range(1, 27)],
        )
        self.assertEqual(self._waiting(ctrl, "F9").mapped("cmd_data"), ["1B", "1C"])

        self._row_read(ctrl, 27, "0F010000" + "00000005")
        self._row_read(ctrl, 28, "01010101" + "0000001E")

        self.assertEqual(
            self._waiting(ctrl, "D9")[26:].mapped("cmd_data"),
            ["1B" + "0F010000" + "0000001E"],
            "Row 28 has the delay already",
        )

    def test_the_rows_of_the_alarm_lines_not_read_are_not_written(self):
        ctrl = self._saved_on_an_icon180()
        self._waiting(ctrl, "F9").write({"status": "Failure"})
        # Read later for another reason: the old wish is not written then.
        ctrl._base_command("F9", "1B")
        self._row_read(ctrl, 27, "0F010000" + "00000005")

        self.assertFalse(
            self._waiting(ctrl, "D9").filtered(
                lambda c: c.cmd_data[:2] in ("00", "1B", "1C")
            )
        )

    def test_an_alarm_line_switched_meanwhile_is_read_after_that(self):
        ctrl = self._saved_on_an_icon180()
        switched = ctrl._base_command("B0", "00010100")

        self._row_read(ctrl, 27, "00000000" + "00000005")
        self.assertEqual(len(self._waiting(ctrl, "D9")), 26)
        switched.status = "Success"
        self._row_read(ctrl, 27, "0F010000" + "00000005")

        self.assertEqual(
            self._waiting(ctrl, "D9")[26:].mapped("cmd_data"),
            ["1B" + "0F010000" + "0000001E"],
        )

    def test_the_delays_saved_last_are_the_ones_written(self):
        """Saved twice before the controller answers, the second time as it is
        in the controller already."""
        ctrl = self._saved_on_an_icon180()
        ctrl.change_io_table(
            self._line(4) * 26 + "00000000" + "00000005" + "00000000" + "0000001E"
        )
        first, second = self._waiting(ctrl, "F9").filtered(lambda c: c.cmd_data == "1B")

        for command in (first, second):
            command.status = "Process"
            self.module.parse_response(
                {
                    "response": {
                        "id": ctrl.ctrl_id,
                        "c": "F9",
                        "d": "0F010000" + "00000005",
                        "e": 0,
                    }
                },
                direct_cmd=True,
            )

        self.assertFalse(
            self._waiting(ctrl, "D9").filtered(lambda c: c.cmd_data[:2] == "1B")
        )

    def test_a_failed_row_of_the_alarm_lines_is_read_again_first(self):
        ctrl = self._saved_on_an_icon180()
        self._row_read(ctrl, 27, "00000000" + "00000005")
        failed = self._waiting(ctrl, "D9")[26:]
        failed.status = "Failure"

        failed.resend_action()

        self.assertEqual(failed.status, "Failure")
        self.assertEqual(
            sorted(self._waiting(ctrl, "F9").mapped("cmd_data")), ["1B", "1C"]
        )

    def test_a_failed_whole_table_from_before_is_sent_again_by_rows(self):
        ctrl, _doors = self._four_readers()
        failed = self.Command.create(
            {
                "webstack_id": self.module.id,
                "controller_id": ctrl.id,
                "cmd": "D9",
                "cmd_data": "00" + self._line(4) * 28,
                "status": "Failure",
            }
        )

        failed.resend_action()

        self.assertEqual(failed.status, "Failure")
        self.assertEqual(
            self._waiting(ctrl, "D9").mapped("cmd_data"),
            ["%02X" % line + self._line(4) for line in range(1, 27)],
        )

    def test_alarm_lines_are_switched_after_the_row_with_their_state(self):
        """The module is reached directly: the switching would overtake a row
        read before it, and the row would then switch the line back."""
        ctrl = self._saved_on_an_icon180()
        self._row_read(ctrl, 27, "00000000" + "00000005")
        row = self._waiting(ctrl, "D9")[26:]

        switched = ctrl._base_command("B0", "00010100")
        self.assertTrue(switched._waits_behind_another())
        row.status = "Success"
        self._waiting(ctrl, "F9").write({"status": "Success"})
        self.assertFalse(switched._waits_behind_another())

    def test_the_rows_with_alarm_state_are_never_handed_over_at_once(self):
        """A module Odoo reaches by itself gets them in the order asked."""
        self.module.write({"behind_nat": False, "active": True})
        handed_over = []
        with (
            patch.object(
                type(self.module),
                "direct_execute",
                lambda module, data, command=None: handed_over.append(command.cmd),
            ),
            patch.object(
                type(self.module), "is_limit_executed_cmd_reached", lambda module: False
            ),
        ):
            ctrl = self._saved_on_an_icon180()
            ctrl.write_io_table_cmd("1B" + "00000000" + "00000005")
            self.assertEqual(handed_over, [])
            self.Command.search([("controller_id", "=", ctrl.id)]).write(
                {"status": "Success"}
            )
            ctrl._base_command("F9", "00")
            self.assertEqual(handed_over, ["F9"], "A plain reading still goes at once")

    def test_delays_saved_back_and_forth_end_as_saved_last(self):
        ctrl = self._saved_on_an_icon180()
        rest = self._line(4) * 26
        ctrl.change_io_table(rest + ("00000000" + "00000005") * 2)
        ctrl.change_io_table(rest + ("00000000" + "0000001E") * 2)

        self.assertEqual(
            self._waiting(ctrl, "F9")
            .filtered(lambda c: c.cmd_data == "1B")
            .mapped("alarm_delays_asked"),
            ["0000001E", "00000005", "0000001E"],
        )

    def test_delays_not_written_are_not_shown_and_can_be_saved_again(self):
        ctrl = self._saved_on_an_icon180()
        self.assertEqual(ctrl.io_table[16 * 26 :], self._line(3) * 2)
        self._waiting(ctrl, "F9").write({"status": "Failure"})

        ctrl.change_io_table(self._line(4) * 26 + ("00000000" + "0000001E") * 2)

        self.assertEqual(self._waiting(ctrl, "F9").mapped("cmd_data"), ["1B", "1C"])

    def test_delays_saved_back_while_others_wait_are_asked_too(self):
        ctrl = self._saved_on_an_icon180()

        ctrl.change_io_table(ctrl.io_table)

        self.assertEqual(
            self._waiting(ctrl, "F9")[-2:].mapped("alarm_delays_asked"),
            ["00000003"] * 2,
        )

    def test_delays_asked_follow_the_controller_to_a_new_module(self):
        ctrl = self._saved_on_an_icon180()
        new = self.module.copy({"serial": "919191", "name": "New module"})
        ctrl.webstack_id = new

        self.Command._follow_moved_controllers(ctrl)

        self.assertEqual(self._waiting(ctrl, "F9").webstack_id, new)

    def test_an_old_table_sent_again_keeps_the_delays_asked_since(self):
        ctrl, _doors = self._four_readers()
        old = self.Command.create(
            {
                "webstack_id": self.module.id,
                "controller_id": ctrl.id,
                "cmd": "D9",
                "cmd_data": "00" + self._line(5) * 28,
                "status": "Failure",
            }
        )
        ctrl._ask_alarm_delays(27, "0000001E")

        old.resend_action()

        asked = self._waiting(ctrl, "F9")
        self.assertEqual(
            asked.filtered(lambda c: c.cmd_data == "1B")[-1:].alarm_delays_asked,
            "0000001E",
        )
        self.assertEqual(
            asked.filtered(lambda c: c.cmd_data == "1C").alarm_delays_asked, "00000005"
        )

    def test_alarm_lines_switched_again_go_after_the_row_read_since(self):
        ctrl = self._saved_on_an_icon180()
        failed = ctrl._base_command("B0", "00010100")
        failed.status = "Failure"
        self._row_read(ctrl, 27, "00000000" + "00000005")
        row = self._waiting(ctrl, "D9")[26:]

        failed.resend_action()

        self.assertEqual(failed.status, "Failure")
        self.assertGreater(self._waiting(ctrl, "B0").id, row.id)

    def test_the_table_opened_again_shows_the_delays_still_waiting(self):
        """Saved again for another row, it must not take them back."""
        ctrl = self._saved_on_an_icon180()
        wizard = self.env["hr.rfid.ctrl.io.table.wiz"].with_context(
            active_ids=[ctrl.id], active_id=ctrl.id
        )
        rows = wizard._generate_io_table()
        self.assertEqual(rows[26].out1, 30)

        self._waiting(ctrl, "F9").write({"status": "Failure"})

        self.assertEqual(wizard._generate_io_table()[26].out1, 3)

    def test_the_state_is_read_after_alarm_lines_switched_twice(self):
        ctrl = self._saved_on_an_icon180()
        ctrl._base_command("B0", "00010100")
        ctrl.read_status()
        ctrl._base_command("B0", "00010300")

        ctrl.read_status()

        last = self._waiting(ctrl, "B3")[-1:]
        self.assertGreater(last.id, self._waiting(ctrl, "B0")[-1:].id)

    def test_a_row_changed_after_the_reading_was_asked_stays(self):
        for whole in (True, False):
            with self.subTest(whole=whole):
                ctrl, _doors = self._four_readers(takes_a_whole_table=whole)
                command = ctrl._base_command("F9", "00" if whole else "05")
                ctrl.change_io_table(self._line(9), line=5)
                command.status = "Process"
                answer = self._line(3) * (28 if whole else 1)
                self.module.parse_response(
                    {"response": {"id": ctrl.ctrl_id, "c": "F9", "d": answer, "e": 0}},
                    direct_cmd=True,
                )

                self.assertEqual(ctrl.io_table[16 * 4 : 16 * 5], self._line(9))
                self.assertEqual(ctrl.io_table[: 16 * 4], self._line(3) * 4)
                ctrl.unlink()

    def test_delays_not_saved_close_the_reading_even_without_the_line(self):
        ctrl = self._saved_on_an_icon180()
        with (
            patch.object(
                type(ctrl), "report_sys_ev", side_effect=ValueError("no line")
            ),
            self.assertLogs("odoo.addons.hr_rfid.models.hr_rfid_command", "WARNING"),
        ):
            self._waiting(ctrl, "F9")[:1].write({"status": "Failure"})

        self.assertEqual(self._waiting(ctrl, "F9").mapped("cmd_data"), ["1C"])

    def test_delays_not_saved_are_told(self):
        ctrl = self._saved_on_an_icon180()
        events = self.env["hr.rfid.event.system"]
        about = [("controller_id", "=", ctrl.id)]
        before = events.search_count(about)

        self._waiting(ctrl, "F9")[:1].write({"status": "Failure"})

        self.assertEqual(events.search_count(about), before + 1)

    def test_a_table_read_goes_after_the_table_still_waiting(self):
        """The module is reached directly: read ahead of the rows, the old
        table would be shown and saved back with the next change."""
        ctrl = self._saved_on_an_icon180()
        self.assertTrue(ctrl._base_command("F9", "00")._waits_behind_another())
        self._waiting(ctrl, "D9").write({"status": "Success"})
        self._waiting(ctrl, "F9")[:-1].write({"status": "Success"})
        self.assertFalse(self._waiting(ctrl, "F9")._waits_behind_another())

    def test_a_reading_replaced_by_newer_delays_is_not_sent_again(self):
        ctrl = self._saved_on_an_icon180()
        failed = self._waiting(ctrl, "F9")
        failed.write({"status": "Failure"})
        ctrl._ask_alarm_delays(27, "00000005")

        failed.resend_action()

        self.assertEqual(failed.mapped("status"), ["Failure", "Wait"])

    def test_a_table_waiting_at_the_upgrade_goes_out_by_rows(self):
        icon180, _doors = self._four_readers()
        icon115 = self._ctrl(36, ICON115_HW)
        waiting = [
            self.Command.create(
                {
                    "webstack_id": self.module.id,
                    "controller_id": ctrl.id,
                    "cmd": "D9",
                    "cmd_data": "00" + self._line(4) * 28,
                }
            )
            for ctrl in (icon180, icon115)
        ]

        waiting[0].status = "Process"

        self._upgraded_to("19.0.2.36.27")

        self.assertEqual([c.status for c in waiting], ["Failure", "Wait"])
        self.assertEqual(
            self._waiting(icon180, "D9").mapped("cmd_data"),
            ["%02X" % line + self._line(4) for line in range(1, 27)],
        )
        self.assertEqual(self._waiting(icon180, "F9").mapped("cmd_data"), ["1B", "1C"])

    def test_reading_the_table_writes_nothing_by_itself(self):
        ctrl, _doors = self._four_readers()
        ctrl.read_io_table_cmd()
        self._row_read(ctrl, 27, "0F010000" + "00000005")

        self.assertEqual(ctrl.io_table[16 * 26 : 16 * 27], "0F010000" + "00000005")

        self.assertFalse(self._waiting(ctrl, "D9"))

    def test_an_icon115_gets_its_table_at_once(self):
        ctrl = self._ctrl(36, ICON115_HW)
        self.module.write({"hw_version": "100.1", "version": "1.50"})
        ctrl.write({"io_table_lines": 28, "io_table": self._line(3) * 28})

        ctrl.change_io_table(self._line(4) * 28)

        self.assertEqual(
            self._waiting(ctrl, "D9").mapped("cmd_data"), ["00" + self._line(4) * 28]
        )

    def test_the_opening_time_of_each_door_goes_to_its_own_line(self):
        """Written as decimal, the time of door 3 landed on the line "reader 4,
        refused by schedule": who had no right at that hour opened door 4."""
        ctrl, doors = self._four_readers()
        for seconds, door in enumerate(doors, start=5):
            door.lock_time = seconds

        self.assertEqual(
            self._waiting(ctrl, "D9").mapped("cmd_data"),
            [
                "03" + self._line(5),
                "07" + self._line(6),
                "0B" + self._line(7),
                "0F" + self._line(8),
            ],
        )

    def test_a_line_changed_after_the_whole_table_goes_after_it(self):
        ctrl, _doors = self._four_readers(takes_a_whole_table=True)
        table = self._line(4) * 28
        ctrl.change_io_table(table)
        ctrl.change_io_table(self._line(9), line=11)

        self.assertEqual(
            self._waiting(ctrl, "D9").mapped("cmd_data"),
            ["00" + table, "0B" + self._line(9)],
        )

    def test_a_whole_table_put_back_is_the_last_word_on_its_lines(self):
        """The same table waits already, but a line was changed after it."""
        ctrl, _doors = self._four_readers(takes_a_whole_table=True)
        table = self._line(4) * 28
        ctrl.change_io_table(table)
        ctrl.change_io_table(self._line(9), line=11)
        ctrl.change_io_table(table)

        self.assertEqual(self._waiting(ctrl, "D9").mapped("cmd_data"), ["00" + table])

    def test_a_line_put_back_after_a_whole_table_is_sent(self):
        """The same line waits already, but a whole table was written after it."""
        ctrl, _doors = self._four_readers(takes_a_whole_table=True)
        table = self._line(4) * 28
        ctrl.change_io_table(self._line(9), line=11)
        ctrl.change_io_table(table)
        ctrl.change_io_table(self._line(9), line=11)

        self.assertEqual(
            self._waiting(ctrl, "D9").mapped("cmd_data"),
            ["00" + table, "0B" + self._line(9)],
        )

    def test_a_failed_table_sent_again_keeps_the_line_changed_since(self):
        ctrl, _doors = self._four_readers(takes_a_whole_table=True)
        ctrl.change_io_table(self._line(4) * 28)
        failed = self._waiting(ctrl, "D9")
        failed.status = "Failure"
        ctrl.change_io_table(self._line(9), line=11)
        self._waiting(ctrl, "D9").status = "Success"

        failed.resend_action()

        now = self._line(4) * 10 + self._line(9) + self._line(4) * 17
        self.assertEqual(self._waiting(ctrl, "D9").mapped("cmd_data"), ["00" + now])

    def test_a_failed_line_is_not_sent_over_a_newer_table(self):
        ctrl, _doors = self._four_readers(takes_a_whole_table=True)
        ctrl.change_io_table(self._line(9), line=11)
        failed = self._waiting(ctrl, "D9")
        failed.status = "Failure"
        ctrl.change_io_table(self._line(4) * 28)
        self._waiting(ctrl, "D9").status = "Success"

        failed.resend_action()

        self.assertEqual(failed.status, "Failure")
        self.assertFalse(self._waiting(ctrl, "D9"))

    def test_a_table_read_meanwhile_does_not_replace_the_one_sent_again(self):
        """The table failed; then the controller's own (the old one) was read."""
        ctrl, _doors = self._four_readers(takes_a_whole_table=True)
        ctrl.change_io_table(self._line(4) * 28)
        failed = self._waiting(ctrl, "D9")
        failed.status = "Failure"
        ctrl.io_table = self._line(3) * 28
        ctrl.change_io_table(self._line(9), line=11)
        self._waiting(ctrl, "D9").status = "Success"

        failed.resend_action()

        asked = self._line(4) * 10 + self._line(9) + self._line(4) * 17
        self.assertEqual(self._waiting(ctrl, "D9").mapped("cmd_data"), ["00" + asked])

    def test_a_reachable_module_gets_the_waiting_table_before_the_line(self):
        """Handed over after the line, the older table would undo it."""
        ctrl, _doors = self._four_readers(takes_a_whole_table=True)
        table = self._line(4) * 28
        ctrl.change_io_table(table)
        self.module.write({"behind_nat": False, "active": True})
        handed = []
        answers = [False, True, True]

        def direct_execute(module, cmd, command_id=None):
            handed.append(command_id.cmd_data)
            if answers.pop(0):
                command_id.status = "Success"

        self.patch(type(self.module), "direct_execute", direct_execute)
        ctrl.change_io_table(self._line(9), line=11)
        self.assertEqual(
            handed, ["00" + table], "Not answered: the line waits after it"
        )

        ctrl.change_io_table(self._line(8), line=11)
        self.assertEqual(handed[1:], ["00" + table, "0B" + self._line(8)])
        self.assertFalse(self._waiting(ctrl, "D9"))

    def _reached_directly(self, answers):
        """The module answers the first commands so; what it was handed."""
        self.module.write({"behind_nat": False, "active": True})
        handed = []

        def direct_execute(module, cmd, command_id=None):
            handed.append(command_id.cmd_data)
            if answers and answers.pop(0):
                command_id.status = "Success"

        self.patch(type(self.module), "direct_execute", direct_execute)
        return handed

    def test_the_door_is_not_kept_unlocked_before_the_off_is_taken(self):
        """The "off" got no answer: the "on" alone would leave the count running."""
        ctrl, doors = self._four_readers()
        handed = self._reached_directly([False, True])
        doors[0].lock_state = True

        self.assertEqual(handed, ["010001", "010001", "010100"])
        self.assertEqual(self._waiting(ctrl, "DB").mapped("cmd_data"), ["010100"])

    def test_kept_unlocked_opened_and_kept_unlocked_again_ends_unlocked(self):
        ctrl, doors = self._four_readers()
        doors[0].lock_state = True
        ctrl.with_context(rfid_output_once=True).change_output_state(1, 1, 5)
        doors[0].lock_state = True

        self.assertEqual(
            self._waiting(ctrl, "DB").mapped("cmd_data"), ["010105", "010001", "010100"]
        )

    def test_the_last_button_pressed_is_carried_out_last(self):
        once = self.ctrl.with_context(rfid_output_once=True)
        for state in (0, 1, 0):
            once.change_output_state(1, state, 3)
        self.assertEqual(self._waiting(cmd="DB")[-1].cmd_data[:4], "0100")

        for state in (1, 0, 1):
            once.change_output_state(2, state, 3)
        self.assertEqual(self._waiting(cmd="DB")[-1].cmd_data[:4], "0201")

    def test_a_failed_keep_unlocked_is_asked_again_with_its_off(self):
        ctrl, doors = self._four_readers()
        doors[0].lock_state = True
        pair = self._waiting(ctrl, "DB")
        pair.write({"status": "Failure"})

        pair[0].resend_action()
        self.assertFalse(self._waiting(ctrl, "DB"), "The off alone would lock the door")
        pair[1].resend_action()
        self.assertEqual(
            self._waiting(ctrl, "DB").mapped("cmd_data"), ["010001", "010100"]
        )

    def test_the_off_alone_is_not_sent_again_after_the_door_was_opened(self):
        """Opened from the screen without an end; the "off" got no answer."""
        ctrl, _doors = self._four_readers()
        ctrl.with_context(rfid_output_once=True).change_output_state(1, 1, 0)
        off, on = self._waiting(ctrl, "DB")
        off.status = "Failure"
        on.status = "Success"

        off.resend_action()

        self.assertEqual(off.status, "Failure")
        self.assertFalse(self._waiting(ctrl, "DB"))

    def test_the_on_keeps_its_moment_while_the_off_is_carried_out(self):
        ctrl, _doors = self._four_readers()
        ctrl.with_context(rfid_output_once=True).change_output_state(1, 1, 0)
        off, on = self._waiting(ctrl, "DB")
        (off + on).write({"asked_at": fields.Datetime.now() - timedelta(seconds=58)})

        off.send_command(200)

        self.assertGreater(on.asked_at, fields.Datetime.now() - timedelta(seconds=10))

    def test_opened_without_an_end_is_switched_off_first(self):
        """0 seconds in "Open / close doors" is open until closed."""
        ctrl, doors = self._four_readers()
        self.env["hr.rfid.door.open.close.wiz"].create(
            {"doors": [(6, 0, doors[:1].ids)], "time": 0}
        ).open_doors()

        self.assertEqual(
            self._waiting(ctrl, "DB").mapped("cmd_data"), ["010001", "010100"]
        )

    def test_opened_without_an_end_stops_a_running_opening_on_icon110(self):
        """There 0 leaves the opening of a card counting; 99 stops it."""
        for hw_version in (ICON110_HW, ICON50_HW):
            ctrl = self._ctrl(40 + int(hw_version), hw_version)
            ctrl.with_context(rfid_output_once=True).change_output_state(1, 1, 0)
            self.assertEqual(self._waiting(ctrl, "DB").mapped("cmd_data"), ["010163"])

    def test_only_output_3_of_a_turnstile_is_switched_off_first(self):
        ctrl = self._ctrl(39, "9")
        for output in (1, 2, 3):
            ctrl.change_output_state(output, 1, 99)

        self.assertEqual(
            self._waiting(ctrl, "DB").mapped("cmd_data"),
            ["010100", "020100", "030001", "030100"],
        )

    def test_the_siren_and_the_alarm_lines_are_not_switched_off_first(self):
        ctrl, _doors = self._four_readers()
        ctrl.alarm_lines = 4
        self.ctrl.alarm_lines = 1
        for output in (10, 11):
            ctrl.change_output_state(output, 1, 99)
        self.ctrl.change_output_state(4, 1, 99)

        self.assertEqual(
            self._waiting(ctrl, "DB").mapped("cmd_data"), ["0a0100", "0b0100"]
        )
        self.assertEqual(self._waiting(cmd="DB").mapped("cmd_data"), ["040100"])

    def test_an_output_not_known_yet_is_not_switched_off_first(self):
        """Before its I/O table is read, a door's output is 0."""
        ctrl, _doors = self._four_readers()
        ctrl.change_output_state(0, 1, 99)

        self.assertEqual(self._waiting(ctrl, "DB").mapped("cmd_data"), ["000100"])

    def test_a_door_is_closed_whatever_the_time(self):
        self.ctrl.with_context(rfid_output_once=True).change_output_state(1, 0, 300)

        self.assertEqual(self._waiting(cmd="DB").mapped("cmd_data"), ["010000"])

    def test_what_waited_through_the_upgrade_says_what_was_meant(self):
        ctrl, _doors = self._four_readers()
        icon110 = self._ctrl(36, ICON110_HW)
        batch = self._ctrl(37, ICON180_HW)
        left_over = self._ctrl(38, ICON180_HW)
        left_over.io_table = self._line(4) * 16 + self._line(7) + self._line(4) * 11

        def written(controller, cmd, *datas):
            return self.Command.create(
                [
                    {
                        "webstack_id": self.module.id,
                        "controller_id": controller.id,
                        "cmd": cmd,
                        "cmd_data": data,
                    }
                    for data in datas
                ]
            )

        rest = self._line(7)
        lines = written(ctrl, "D9", "03" + rest, "11" + rest, "15" + rest)
        table = written(batch, "D9", *("%02X" % n + rest for n in range(1, 29)))
        true_17 = written(left_over, "D9", "11" + rest)
        stays = written(ctrl, "DB", "010199") + written(icon110, "DB", "010199")
        closed = written(ctrl, "DB", "030099")
        done = written(ctrl, "DB", "020199") + written(icon110, "DB", "020199")
        done += written(self.ctrl, "D9", "11" + self._line(6))
        done.write({"status": "Success"})
        self.env.flush_all()

        self._upgraded_to("19.0.2.36.25")
        (lines + table + true_17 + stays + closed + done).invalidate_recordset()

        self.assertEqual(
            lines.mapped("cmd_data"), ["03" + rest, "0B" + rest, "0F" + rest]
        )
        self.assertEqual(table[16].cmd_data[:2] + table[20].cmd_data[:2], "1115")
        self.assertEqual(true_17.cmd_data, "11" + rest)
        self.assertEqual(
            stays.mapped("cmd_data"), ["010199"] * 2, "It may be 99 seconds"
        )
        self.assertEqual(closed.cmd_data, "030000")
        self.assertEqual(
            done.mapped("cmd_data"),
            ["020100", "020163", "0B" + self._line(6)],
            "Newer ones are seen",
        )

    def _opened_for(self, hw_version, seconds):
        ctrl = self._ctrl(40 + int(hw_version), hw_version)
        ctrl.with_context(rfid_output_once=True).change_output_state(1, 1, seconds)
        return int(self._waiting(ctrl, "DB").cmd_data[4:], 16)

    def test_a_door_opens_for_the_seconds_asked(self):
        """Written as decimal, 10 seconds were 16 and 99 were 153."""
        for hw_version in (ICON180_HW, ICON115_HW, ICON130_HW):
            for seconds in (3, 10, 99, 255):
                with self.subTest(hw_version=hw_version, seconds=seconds):
                    self.Command.search([("cmd", "=", "DB")]).unlink()
                    self.env["hr.rfid.ctrl"].search(
                        [("ctrl_id", "=", 40 + int(hw_version))]
                    ).unlink()
                    self.assertEqual(self._opened_for(hw_version, seconds), seconds)

    def test_a_long_opening_does_not_leave_the_door_open(self):
        """iCON110 and iCON50 keep the output on at 99 and turn it over at 98;
        every other number they count."""
        for hw_version in (ICON110_HW, ICON50_HW):
            ctrl = self._ctrl(40 + int(hw_version), hw_version)
            once = ctrl.with_context(rfid_output_once=True)
            for asked, counted in (
                (97, 97),
                (98, 97),
                (99, 97),
                (100, 100),
                (255, 255),
            ):
                with self.subTest(hw_version=hw_version, seconds=asked):
                    once.change_output_state(1, 1, asked)
                    said = self._waiting(ctrl, "DB")[-1].cmd_data
                    self.assertEqual(int(said[4:], 16), counted)

    def test_longer_than_the_controller_can_count_is_refused(self):
        for seconds in (-1, 256):
            with self.assertRaises(ValidationError):
                self._opened_for(ICON130_HW, seconds)
            self.env["hr.rfid.ctrl"].search(
                [("ctrl_id", "=", 40 + int(ICON130_HW))]
            ).unlink()

    def test_a_door_kept_unlocked_stays_so_after_a_running_opening(self):
        """The opening for 5 seconds would lock the door when it ends: the
        output is switched off first, which stops the count."""
        ctrl, doors = self._four_readers()
        ctrl.with_context(rfid_output_once=True).change_output_state(1, 1, 5)
        self.assertEqual(doors[0].lock_output, 1)

        for _press in range(2):
            doors[0].lock_state = True
        self.assertEqual(
            self._waiting(ctrl, "DB").mapped("cmd_data"), ["010105", "010001", "010100"]
        )

        doors[0].lock_state = False
        self.assertEqual(self._waiting(ctrl, "DB").mapped("cmd_data")[-1], "010000")

    def test_kept_unlocked_after_a_closing_that_waits_ends_unlocked(self):
        ctrl, doors = self._four_readers()
        doors[0].lock_state = True
        ctrl.with_context(rfid_output_once=True).change_output_state(1, 0, 3)
        doors[0].lock_state = True

        self.assertEqual(self._waiting(ctrl, "DB")[-1].cmd_data, "010100")

    def test_an_icon110_door_is_kept_unlocked_with_one_command(self):
        ctrl, doors = self._four_readers()
        ctrl.hw_version = ICON110_HW
        doors[0].lock_state = True

        self.assertEqual(self._waiting(ctrl, "DB").mapped("cmd_data"), ["010163"])

    def test_the_clean_room_light_follows_its_own_button(self):
        """It was sent the state of "do not disturb"."""
        ctrl, doors = self._four_readers()
        ctrl.hw_version = "13"  # the hotel iCON115 has the button
        doors[0].hb_clean = True

        self.assertEqual(self._waiting(ctrl, "DB").mapped("cmd_data"), ["150100"])

    def _hotel(self, state="05020000"):
        """A hotel RF189: its alarm lines are switched only in the I/O table."""
        ctrl, _doors = self._four_readers(takes_a_whole_table=True)
        ctrl.write(
            {
                "hw_version": RF189_HW,
                "io_table": self._line(3) * 26
                + (state + "00000003")
                + ("01000100" + "00000003"),
            }
        )
        return ctrl

    def _table_opened(self, ctrl):
        """The screen as the browser holds it from its opening to the save."""
        wizard = self.env["hr.rfid.ctrl.io.table.wiz"].with_context(
            active_ids=[ctrl.id], active_id=ctrl.id
        )
        view = self.env.ref("hr_rfid.hr_rfid_controller_io_table_wiz").arch_db
        names = [name for name in wizard._fields if 'name="%s"' % name in view]
        self.assertIn("alarm_lines_shown", names)
        return wizard, wizard.default_get(names)

    def _row(self, vals, line):
        ids = [
            record_id
            for command in vals["io_row_ids"]
            for record_id in (command[2] if command[0] == 6 else [command[1]])
        ]
        rows = self.env["hr.rfid.ctrl.io.table.row"].browse(ids)
        return rows.filtered(lambda row: row.event_number == str(line))

    def _rows_written(self, ctrl):
        return (
            self._waiting(ctrl, "D9")
            .filtered(lambda c: c.cmd_data[:2] in ("1B", "1C"))
            .mapped("cmd_data")
        )

    def test_the_table_of_a_hotel_controller_switches_its_alarm_lines(self):
        ctrl = self._hotel()
        wizard, vals = self._table_opened(ctrl)
        self.assertEqual(vals["alarm_lines_shown"], 5)
        self._row(vals, 27).out8 = 15
        wizard.create(vals).save_table()

        self._row_read(ctrl, 27, "05030000" + "00000003")
        self._row_read(ctrl, 28, "01010100" + "00000003")

        self.assertEqual(self._rows_written(ctrl), ["1B" + "0F030000" + "00000003"])

    def test_a_hotel_controller_of_older_firmware_is_known_by_its_readers(self):
        """It says it is an iCON180."""
        ctrl = self._hotel()
        ctrl.hw_version = "10"
        self.assertFalse(ctrl._switches_alarm_lines_in_io_table())
        ctrl.hotel_readers = 1
        wizard, vals = self._table_opened(ctrl)
        self._row(vals, 27).out8 = 15
        wizard.create(vals).save_table()

        self._row_read(ctrl, 27, "05020000" + "00000003")

        self.assertEqual(self._rows_written(ctrl), ["1B" + "0F020000" + "00000003"])

    def test_the_alarm_lines_of_a_hotel_controller_are_all_switched_off(self):
        ctrl = self._hotel()
        wizard, vals = self._table_opened(ctrl)
        self._row(vals, 27).out8 = 0
        wizard.create(vals).save_table()

        self._row_read(ctrl, 27, "05020000" + "00000003")

        self.assertEqual(self._rows_written(ctrl), ["1B" + "00020000" + "00000003"])

    def test_another_row_saved_keeps_the_alarm_lines_of_a_hotel_controller(self):
        """Even when they were switched while the table was open."""
        ctrl = self._hotel()
        wizard, vals = self._table_opened(ctrl)
        ctrl.change_io_table("0F020000" + "00000003", line=27, no_command=True)
        self._row(vals, 5).out1 = 7
        self._row(vals, 27).out1 = 9
        wizard.create(vals).save_table()

        self._row_read(ctrl, 27, "0F020000" + "00000003")

        self.assertEqual(self._rows_written(ctrl), ["1B" + "0F020000" + "00000009"])

    def test_alarm_lines_not_switched_yet_stay_wanted_after_another_save(self):
        ctrl = self._hotel()
        wizard, vals = self._table_opened(ctrl)
        self._row(vals, 27).out8 = 15
        wizard.create(vals).save_table()
        wizard, vals = self._table_opened(ctrl)
        self.assertEqual(self._row(vals, 27).out8, 15)
        self._row(vals, 27).out1 = 9
        wizard.create(vals).save_table()

        asked = self._waiting(ctrl, "F9").filtered(lambda c: c.cmd_data == "1B")

        self.assertEqual(
            asked.mapped("alarm_delays_asked"), ["0F00000003", "0F00000009"]
        )

    def test_alarm_lines_of_a_hotel_controller_are_switched_again(self):
        """The row was lost on the way: sent again, it still switches them."""
        ctrl = self._hotel()
        wizard, vals = self._table_opened(ctrl)
        self._row(vals, 27).out8 = 15
        wizard.create(vals).save_table()
        self._row_read(ctrl, 27, "05020000" + "00000003")
        failed = self._waiting(ctrl, "D9").filtered(lambda c: c.cmd_data[:2] == "1B")
        failed.status = "Failure"

        failed.resend_action()
        self._row_read(ctrl, 27, "05020000" + "00000003")

        self.assertEqual(self._rows_written(ctrl), ["1B" + "0F020000" + "00000003"])

    def test_the_table_of_an_icon180_never_switches_its_alarm_lines(self):
        """There they are switched from the alarm lines of the controller."""
        ctrl = self._hotel()
        ctrl.hw_version = ICON180_HW
        wizard, vals = self._table_opened(ctrl)
        self._row(vals, 27).write({"out8": 15, "out1": 9})
        wizard.create(vals).save_table()

        self._row_read(ctrl, 27, "05020000" + "00000003")

        self.assertEqual(self._rows_written(ctrl), ["1B" + "05020000" + "00000009"])

    def _answer_the_row(self, command, error=0):
        command.status = "Process"
        self.module.parse_response(
            {
                "response": {
                    "id": command.controller_id.ctrl_id,
                    "c": "D9",
                    "d": "",
                    "e": error,
                }
            },
            direct_cmd=True,
        )

    def _log(self, ctrl):
        return "\n".join(
            self.env["hr.rfid.event.system"]
            .search([("controller_id", "=", ctrl.id)])
            .mapped(lambda event: event.error_description or "")
        )

    def _switched_to(self, ctrl, out8):
        wizard, vals = self._table_opened(ctrl)
        self._row(vals, 27).out8 = out8
        wizard.create(vals).save_table()
        self._row_read(ctrl, 27, "05020000" + "00000003")
        return self._waiting(ctrl, "D9").filtered(lambda c: c.cmd_data[:2] == "1B")

    def test_alarm_lines_are_shown_as_switched_once_the_controller_took_it(self):
        ctrl = self._hotel()
        row = self._switched_to(ctrl, 15)
        self.assertEqual(ctrl.io_table[16 * 26 :][:2], "05")
        _wizard, vals = self._table_opened(ctrl)
        self.assertEqual(vals["alarm_lines_shown"], 15, "Asked and still waiting")

        self._answer_the_row(row)

        self.assertEqual(row.status, "Success")
        self.assertEqual(ctrl.io_table[16 * 26 :][:2], "0F")
        self.assertNotIn("not switched", self._log(ctrl))

    def test_alarm_lines_not_switched_are_said_and_can_be_switched_again(self):
        ctrl = self._hotel()
        row = self._switched_to(ctrl, 15)
        row.status = "Failure"

        self.assertIn("The alarm lines were not switched", self._log(ctrl))
        _wizard, vals = self._table_opened(ctrl)
        self.assertEqual(vals["alarm_lines_shown"], 5)
        again = self._switched_to(ctrl, 15)
        self.assertEqual(again.cmd_data, "1B" + "0F020000" + "00000003")

    def test_a_table_read_meanwhile_shows_the_alarm_lines_as_they_are(self):
        ctrl = self._hotel()
        self._switched_to(ctrl, 15)
        reading = ctrl._base_command("F9", "1B")
        reading.status = "Process"
        self.module.parse_response(
            {
                "response": {
                    "id": ctrl.ctrl_id,
                    "c": "F9",
                    "d": "05020000" + "00000003",
                    "e": 0,
                }
            },
            direct_cmd=True,
        )
        self.assertEqual(ctrl.io_table[16 * 26 :][:2], "05")

    def test_alarm_lines_not_read_are_said_not_switched(self):
        ctrl = self._hotel()
        wizard, vals = self._table_opened(ctrl)
        self._row(vals, 27).out8 = 15
        wizard.create(vals).save_table()

        self._waiting(ctrl, "F9").write({"status": "Failure"})

        self.assertIn("The alarm lines were not switched", self._log(ctrl))

    def test_alarm_lines_switched_back_before_the_row_left(self):
        """The first switching still waits and is already read: the second one
        is asked, though the table kept in Odoo looks the same."""
        ctrl = self._hotel()
        self._switched_to(ctrl, 15)
        wizard, vals = self._table_opened(ctrl)
        self._row(vals, 27).out8 = 5
        wizard.create(vals).save_table()

        asked = self._waiting(ctrl, "F9").filtered(lambda c: c.cmd_data == "1B")

        self.assertEqual(asked.mapped("alarm_delays_asked"), ["0500000003"])

    def test_a_number_that_is_no_alarm_line_is_refused(self):
        ctrl = self._hotel()
        wizard, vals = self._table_opened(ctrl)
        self._row(vals, 27).out8 = 99
        with self.assertRaises(ValidationError):
            wizard.create(vals).save_table()

    def test_no_factory_defaults_is_said(self):
        ctrl = self._hotel()
        wizard, vals = self._table_opened(ctrl)
        with self.assertRaises(UserError):
            wizard.create(vals).load_system_defaults()

    def test_factory_defaults_show_the_alarm_lines_as_they_are(self):
        ctrl = self._hotel()
        ctrl.hw_version = ICON180_HW
        wizard, vals = self._table_opened(ctrl)
        table = wizard.create(vals)
        table.load_system_defaults()
        row = table.io_row_ids.filtered(lambda r: r.event_number == "27")
        self.assertEqual((row.out8, row.out7, row.out1), (5, 2, 10))
