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

from odoo.exceptions import AccessError
from odoo.tests.common import TransactionCase, tagged

CARD = "0012340001"
ICON110_HW = "11"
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
        self.ctrl = self._ctrl(33, ICON110_HW)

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
        self.assertEqual(waiting, ["010100", "020000"])

    def test_opening_for_a_moment_does_not_undo_what_is_to_last(self):
        self.ctrl.change_output_state(1, 1, 99)
        self.ctrl.with_context(rfid_output_once=True).change_output_state(1, 1, 3)

        waiting = self._waiting(cmd="DB").mapped("cmd_data")
        self.assertEqual(waiting, ["010199", "010103"])

    def test_the_same_state_asked_twice_waits_once(self):
        for _press in range(3):
            self.ctrl.change_output_state(1, 1, 0)

        self.assertEqual(len(self._waiting(cmd="DB")), 1)

    def test_a_mode_changed_and_put_back_ends_as_set_last(self):
        for mode in (1, 2, 1):
            self.ctrl.write_controller_mode(mode)

        self.assertEqual(self._waiting(cmd="D5").mapped("cmd_data"), ["01"])

    def test_a_schedule_set_changed_and_set_back_ends_as_set_last(self):
        first, second, other = "01" + "AA" * 8, "01" + "BB" * 8, "02" + "CC" * 8
        for data in (first, first, second, other, first):
            self.ctrl.write_ts(data)

        self.assertEqual(self._waiting(cmd="D3").mapped("cmd_data"), [other, first])
