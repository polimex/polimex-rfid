# Part of Polimex Modules. See LICENSE file for full copyright and licensing details.
"""What a hotel controller says about its readers, and what Odoo keeps of it.

The status names the readers that answer at this moment, not the ones the
controller has: with a cut line it names none. The card in a reader and the two
buttons beside the door come with the status and with an event each.
"""

from unittest.mock import patch

from odoo.tests.common import HttpCase, tagged

from odoo.addons.hr_rfid.tests.controller import RFIDController

ICON180_HW = "10"
ICON115_HOTEL_HW = "13"
INSERTED, EJECTED, BUTTON = 36, 37, 38
DO_NOT_DISTURB, CLEAN = 1, 2
NO_CARD = "0000000000"


@tagged("post_install", "-at_install", "rfid", "rfid_hotel")
class TestHotelReaders(RFIDController, HttpCase):
    # The module writes over its own request (19, and 18).
    _registry_readonly_enabled = False
    readonly_enabled = False

    def setUp(self):
        super().setUp()
        self.ctrl = self.env["hr.rfid.ctrl"].create(
            {
                "name": "Hotel floor",
                "ctrl_id": 7,
                "webstack_id": self.test_webstack_10_3_id.id,
                "hw_version": ICON180_HW,
                "serial_number": "6107",
                "sw_version": "741",
                "mode": 4,
                "inputs": 14,
                "outputs": 14,
                "readers": 4,
                "time_schedules": 15,
                "io_table_lines": 28,
                "alarm_lines": 4,
                "max_cards_count": 1000,
                "max_events_count": 1000,
            }
        )
        for number in range(1, 5):
            door = self.env["hr.rfid.door"].create(
                {
                    "name": "Room %d" % number,
                    "number": number,
                    "controller_id": self.ctrl.id,
                    "card_type": self.env.ref("hr_rfid.hr_rfid_card_type_def").id,
                }
            )
            self.env["hr.rfid.reader"].create(
                {
                    "name": "Room %d reader" % number,
                    "number": number,
                    "reader_type": "0",
                    "controller_id": self.ctrl.id,
                    "door_ids": [(6, 0, door.ids)],
                }
            )

    def _asked(self, cmd):
        """The question went out and waits for its answer."""
        command = self.env["hr.rfid.command"].search(
            [
                ("controller_id", "=", self.ctrl.id),
                ("cmd", "=", cmd),
                ("status", "in", ("Wait", "Process")),
            ],
            limit=1,
        )
        self.assertTrue(command)
        command.status = "Process"
        return command

    def _status(self, readers, cards=0, buttons=0):
        """The controller answers the reading of its status."""
        self.ctrl.read_status()
        command = self._asked("B3")
        status = "00006E01075207920000000000000000000000000" + "0"
        self.ctrl.webstack_id.parse_response(
            {
                "response": {
                    "id": self.ctrl.ctrl_id,
                    "c": "B3",
                    "d": status + "%02X%02X%02X" % (readers, cards, buttons),
                    "e": 0,
                }
            },
            direct_cmd=True,
        )
        self.assertEqual(command.status, "Success")

    def _describes_itself(self, **changed):
        """The controller answers the reading of what it is."""
        self.ctrl.read_controller_information_cmd()
        self._asked("F0")
        described = {
            name: self.ctrl[name]
            for name in (
                "hw_version",
                "serial_number",
                "sw_version",
                "mode",
                "inputs",
                "outputs",
                "readers",
                "time_schedules",
                "io_table_lines",
                "alarm_lines",
                "max_cards_count",
                "max_events_count",
            )
        }
        self.ctrl.webstack_id.parse_response(
            {
                "response": {
                    "id": self.ctrl.ctrl_id,
                    "c": "F0",
                    "d": self._make_F0(**dict(described, **changed)),
                    "e": 0,
                }
            },
            direct_cmd=True,
        )

    def _event(self, code, number, state=1, card=None, time=None):
        """The module reports it, as from the site."""
        self._send_cmd(
            {
                "convertor": self.ctrl.webstack_id.serial,
                "key": self.ctrl.webstack_id.key,
                "event": {
                    "bos": 1,
                    "tos": 1,
                    "card": card or self.test_card_employee.number,
                    "cmd": "FA",
                    "time": time or self.test_time_10_3,
                    "date": self.test_date_10_3,
                    "day": self.test_dow_10_3,
                    "dt": "%d" % state,
                    "err": 0,
                    "event_n": code,
                    "id": self.ctrl.ctrl_id,
                    "reader": number,
                },
            }
        )

    def test_readers_that_stop_answering_do_not_make_it_a_plain_icon180(self):
        self.assertFalse(self.ctrl._switches_alarm_lines_in_io_table())
        self._status(readers=0x0F)
        self.assertTrue(self.ctrl._switches_alarm_lines_in_io_table())

        self._status(readers=0)

        self.assertTrue(self.ctrl._switches_alarm_lines_in_io_table())

    def test_fewer_readers_that_answer_are_shown_as_fewer(self):
        self._status(readers=0x0F)
        self._status(readers=0x07)
        self.assertEqual(self.ctrl.hotel_readers, 0x07)

    def test_a_plain_icon180_stays_plain(self):
        """NEGATIVE: it always answers with zeros."""
        self._status(readers=0)
        self.assertEqual(self.ctrl.hotel_readers, 0)
        self.assertFalse(self.ctrl._switches_alarm_lines_in_io_table())

    def test_the_same_controller_read_again_stays_a_hotel_one(self):
        self._status(readers=0x0F, cards=0x02)
        self._describes_itself()
        self.assertEqual(self.ctrl.hotel_readers, 0x0F)
        self.assertEqual(self.ctrl.hotel_readers_card_presence, 0x02)

    def test_a_plain_controller_put_in_its_place_is_not_a_hotel_one(self):
        self._status(readers=0x0F, cards=0x02)

        self._describes_itself(serial_number="4321")

        self.assertEqual(self.ctrl.serial_number, "4321")
        self.assertEqual(self.ctrl.hotel_readers, 0)
        self.assertEqual(self.ctrl.hotel_readers_card_presence, 0)
        self._status(readers=0)
        self.assertFalse(self.ctrl._switches_alarm_lines_in_io_table())

    def test_a_card_is_shown_in_the_reader_it_is_in(self):
        self._status(readers=0x0F)
        for number in range(1, 5):
            self._event(INSERTED, number)
            self.assertEqual(
                self.ctrl.hotel_readers_card_presence, 1 << (number - 1), number
            )
            self._event(EJECTED, number)
            self.assertEqual(self.ctrl.hotel_readers_card_presence, 0, number)

    def test_a_card_without_the_right_is_in_the_reader_too(self):
        """The status counts it, so the event does as well."""
        self._status(readers=0x0F)
        self._event(INSERTED, 3, state=0)
        self.assertEqual(self.ctrl.hotel_readers_card_presence, 0b0100)

    def test_a_card_nobody_knows_is_in_the_reader_too(self):
        self._status(readers=0x0F)
        self._event(INSERTED, 2, state=0, card="0099999991")
        self.assertEqual(self.ctrl.hotel_readers_card_presence, 0b0010)
        self._event(EJECTED, 2, card="0099999991")
        self.assertEqual(self.ctrl.hotel_readers_card_presence, 0)

    def test_a_reader_that_drops_off_the_line_has_no_card(self):
        """It reports a card without a number as taken out."""
        self._status(readers=0x0F)
        self._event(INSERTED, 2)
        self._event(EJECTED, 2, card=NO_CARD)
        self.assertEqual(self.ctrl.hotel_readers_card_presence, 0)

    def test_the_same_card_in_out_and_in_again_at_once(self):
        """The second passage in is dropped as a repetition; the card is there."""
        self._status(readers=0x0F)
        self._event(INSERTED, 1, time="10:00:01")
        self._event(EJECTED, 1, time="10:00:02")
        self._event(INSERTED, 1, time="10:00:04")
        self.assertEqual(self.ctrl.hotel_readers_card_presence, 0b0001)

    def test_a_card_that_was_not_there_leaves_nothing_behind(self):
        self._status(readers=0x0F, cards=0b0001)
        self._event(EJECTED, 2)
        self.assertEqual(self.ctrl.hotel_readers_card_presence, 0b0001)

    def test_the_buttons_of_a_hotel_icon115(self):
        self.ctrl.hw_version = ICON115_HOTEL_HW
        door = self.ctrl.door_ids[0]
        self._status(readers=0x03)

        self._event(BUTTON, DO_NOT_DISTURB)
        self.assertTrue(door.hb_dnd)
        self.assertFalse(door.hb_clean)

        # One goes off by itself when the other is pressed.
        self._event(BUTTON, DO_NOT_DISTURB, state=0)
        self._event(BUTTON, CLEAN)
        self.assertFalse(door.hb_dnd)
        self.assertTrue(door.hb_clean)

        self._event(BUTTON, DO_NOT_DISTURB, state=0)
        self.assertFalse(door.hb_dnd)
        self.assertTrue(door.hb_clean)

        self._status(readers=0x03, buttons=DO_NOT_DISTURB)
        self.assertTrue(door.hb_dnd)
        self.assertFalse(door.hb_clean)

    def test_a_button_that_is_off_is_switched_off_again(self):
        """It went below zero, and both buttons were shown as pressed."""
        self.ctrl.hw_version = ICON115_HOTEL_HW
        door = self.ctrl.door_ids[0]
        self.ctrl.hotel_readers_buttons_pressed = 0

        door._set_hb_dnd()
        door._set_hb_clean()

        self.assertEqual(self.ctrl.hotel_readers_buttons_pressed, 0)

    def test_a_button_whose_command_waits_or_fails_is_told(self):
        self.ctrl.hw_version = ICON115_HOTEL_HW
        door = self.ctrl.door_ids[0]
        with patch.object(type(self.env.user), "_bus_send") as sent:
            door.hb_dnd = True
        self.assertEqual(sent.call_args.args[1]["title"], "The command waits")
        self.assertTrue(door.hb_dnd)

        with (
            patch.object(type(self.env.user), "_bus_send") as sent,
            patch.object(type(door), "_why_it_failed", return_value="refused"),
        ):
            door.hb_clean = True
        self.assertEqual(
            sent.call_args.args[1]["title"], "The command was not carried out"
        )
        self.assertFalse(door.hb_clean)
        self.assertTrue(door.hb_dnd)

    def test_the_hotel_icon180_has_no_buttons_to_switch(self):
        """It refuses their outputs, and the room was shown as not to disturb."""
        door = self.ctrl.door_ids[0]
        self._status(readers=0x0F)
        commands = self.env["hr.rfid.command"].search_count([])

        door.hb_dnd = True
        door.hb_clean = True

        self.assertEqual(self.ctrl.hotel_readers_buttons_pressed, 0)
        self.assertEqual(self.env["hr.rfid.command"].search_count([]), commands)

    def test_a_door_without_a_controller_has_no_buttons_either(self):
        """NEGATIVE: a camera opens it. Pressing a button was an error."""
        door = self.env["hr.rfid.door"].create({"name": "Camera door", "number": 1})
        commands = self.env["hr.rfid.command"].search_count([])

        door.hb_dnd = True
        door.hb_clean = True

        self.env.invalidate_all()
        self.assertFalse(door.hb_dnd or door.hb_clean)
        self.assertEqual(self.env["hr.rfid.command"].search_count([]), commands)

    def test_a_reader_that_does_not_answer_has_no_card(self):
        self._status(readers=0b1110, cards=0b0001)
        self.assertEqual(self.ctrl.hotel_readers_card_presence, 0)
        self._status(readers=0b0001, cards=0b0001)
        self.assertEqual(self.ctrl.hotel_readers_card_presence, 0b0001)
