# Copyright 2026 Polimex Holding Ltd..
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
from odoo.tests.common import HttpCase, tagged

from odoo.addons.hr_rfid.tests.controller import RFIDController


@tagged("standard", "at_install", "rfid", "rfid_events")
class TestARelayICON115OpensByTheReaderItAsked(RFIDController, HttpCase):
    """A relay iCON115 (or an iCON EL elevator, hardware 31) that keeps no
    cards asks Odoo about each card. Its firmware (command_db, builds 7.39 -
    7.51) acts on the answer only when it names the reader and the verdict:
    3 / 7 open by reader 1 / 2, 4 / 8 refuse by reader 1 / 2. Any other value
    opens nothing, so a person given access would stand at a closed door."""

    readonly_enabled = False

    def _relay(self, hw=31, f0=None):
        self._add_RelayController(hw=hw, f0=f0)
        ctrl = self.c_Relay
        self.assertEqual(ctrl.hw_version, str(hw))
        ctrl.external_db = True
        response = self._hearbeat(ctrl.webstack_id)
        self.assertEqual(
            response, {"cmd": {"id": ctrl.ctrl_id, "c": "D5", "d": "2%d" % ctrl.mode}}
        )
        response = self._send_cmd_response(response)
        self.assertEqual(response, {"cmd": {"id": ctrl.ctrl_id, "c": "F0", "d": ""}})
        response = self._send_cmd_response(
            response, self._make_F0(mode=2 + ctrl.mode, ctrl=ctrl)
        )
        self.assertEqual(response, {})
        return ctrl

    def _show_card(self, ctrl, reader_number, data_first=False):
        """The report as the firmware builds it (save_event64_r1 / _r2 and
        command_fa): the reader is the second of four numbers of three digits
        in "dt", while the "reader" byte is the same for both. The relay
        iCON115 sends the reader byte before the four numbers; the iCON EL
        elevator (7.39) and the first relay iCON115 (7.40) send it after them,
        so everything arrives one byte earlier."""
        sent = "000000" + "0000%02d" % reader_number + "000000" * 2
        if data_first:
            reader, dt = 0, sent[2:] + "01"
        else:
            reader, dt = 1, sent
        return self._make_event(
            ctrl,
            card=self.test_card_employee.number,
            reader=reader,
            event_code=64,
            dt=dt,
        )

    def _relays_of(self, ctrl, reader_number):
        reader = ctrl.reader_ids.filtered(lambda r: r.number == reader_number)
        return reader.door_ids.sorted("number")

    def _expect(self, ctrl, response, verdict, relays):
        mask = sum(1 << (door.number - 1) for door in relays)
        self.assertEqual(
            response["cmd"]["d"],
            verdict + ctrl.convert_int_to_cmd_data_for_output_control(mask),
        )
        self.assertEqual(self._send_cmd_response(response, response["cmd"]["d"]), {})

    def test_a_card_given_the_relays_of_reader_1_opens_them(self):
        ctrl = self._relay()
        given = self._relays_of(ctrl, 1)[:2]
        self.assertTrue(given, "the controller has relays on reader 1")
        self.test_ag_employee_1.add_doors(given)
        self._expect(ctrl, self._show_card(ctrl, 1), "4003", given)

    def test_a_card_with_no_relay_is_refused_by_reader_1(self):
        ctrl = self._relay()
        self._expect(ctrl, self._show_card(ctrl, 1), "4004", ctrl.door_ids.browse())

    def test_relays_of_reader_1_do_not_open_at_reader_2(self):
        """The person may open every relay of reader 1; shown at reader 2,
        the card is refused there and no relay of reader 1 opens."""
        ctrl = self._relay()
        self.test_ag_employee_1.add_doors(self._relays_of(ctrl, 1))
        self._expect(ctrl, self._show_card(ctrl, 2), "4008", ctrl.door_ids.browse())

    def test_a_card_given_a_relay_of_reader_2_opens_it(self):
        """An elevator with 20 relays in two groups (mode 2): the second ten
        belong to reader 2, and a card given one of them opens it there."""
        f0 = self.default_F0[31]
        ctrl = self._relay(f0=f0[:24] + "000200" + f0[30:])
        given = self._relays_of(ctrl, 2)[:1]
        self.assertTrue(given, "the controller has relays on reader 2")
        self.test_ag_employee_1.add_doors(given)
        self._expect(ctrl, self._show_card(ctrl, 2), "4007", given)

    def _in_mode(self, mode, hw=31):
        """The same controller set to another way of using its relays."""
        f0 = self.default_F0[hw]
        f0 = f0[:24] + "000200" + f0[30:42] + "%02d" % mode + f0[44:]
        ctrl = self._relay(hw=hw, f0=f0)
        self.assertEqual(ctrl.mode, mode)
        return ctrl

    def _expect_relay_number(self, ctrl, response, verdict, number):
        self.assertEqual(
            response["cmd"]["d"],
            verdict + ctrl.convert_int_to_cmd_data_for_output_control(number),
        )
        self.assertEqual(self._send_cmd_response(response, response["cmd"]["d"]), {})

    def test_the_elevator_names_its_readers_one_byte_earlier(self):
        f0 = self.default_F0[31]
        ctrl = self._relay(f0=f0[:24] + "000200" + f0[30:])
        given = self._relays_of(ctrl, 2)[:1]
        self.test_ag_employee_1.add_doors(given)
        self._expect(ctrl, self._show_card(ctrl, 2, data_first=True), "4007", given)
        self._expect(
            ctrl,
            self._show_card(ctrl, 1, data_first=True),
            "4004",
            ctrl.door_ids.browse(),
        )

    def test_the_event_says_which_reader_the_card_was_shown_at(self):
        ctrl = self._relay()
        self._show_card(ctrl, 2)
        event = self.env["hr.rfid.event.user"].search(
            [("event_action", "=", "64")], order="id desc", limit=1
        )
        self.assertEqual(event.reader_id.controller_id, ctrl)
        self.assertEqual(event.reader_id.number, 2)

    def test_relays_common_to_both_readers_open_from_either(self):
        """In mode 1 every relay answers to both readers, while Odoo keeps
        them all under reader 1. A card shown at reader 2 has to go on
        opening them."""
        ctrl = self._in_mode(1)
        given = ctrl.door_ids.sorted("number")[1:3]
        self.test_ag_employee_1.add_doors(given)
        self._expect(ctrl, self._show_card(ctrl, 1), "4003", given)
        self._expect(ctrl, self._show_card(ctrl, 2), "4007", given)

    def test_an_elevator_opens_the_floor_the_card_was_given(self):
        """In mode 3 (send_1w_m3) the controller reads the number of one
        relay, not a bit for each: bits for relay 3 would open relay 4."""
        ctrl = self._in_mode(3)
        given = ctrl.door_ids.filtered(lambda door: door.number == 3)
        self.test_ag_employee_1.add_doors(given)
        for data_first in (False, True):
            self._expect_relay_number(
                ctrl, self._show_card(ctrl, 1, data_first), "4003", 3
            )
            self._expect_relay_number(
                ctrl, self._show_card(ctrl, 2, data_first), "4007", 3
            )

    def test_an_elevator_refuses_a_card_given_no_floor(self):
        """Never "open" without a relay: in mode 3 the controller takes
        number 0 for relay 2."""
        ctrl = self._in_mode(3)
        self._expect_relay_number(ctrl, self._show_card(ctrl, 1), "4004", 0)
        self._expect_relay_number(ctrl, self._show_card(ctrl, 2), "4008", 0)

    def test_each_reader_opens_only_its_own_relays(self):
        """A person with relays at both readers: the answer has the one of
        the reader the card was shown at. Written out in full, as the
        controller reads it."""
        f0 = self.default_F0[31]
        ctrl = self._relay(f0=f0[:24] + "000200" + f0[30:])
        self.test_ag_employee_1.add_doors(
            self._relays_of(ctrl, 1)[1:2] | self._relays_of(ctrl, 2)[:1]
        )
        for reader_number, answer in (
            (1, "4003" + "000000000000000000000002"),
            (2, "4007" + "000000000001000000000000"),
        ):
            response = self._show_card(ctrl, reader_number)
            self.assertEqual(response["cmd"]["d"], answer)
            self.assertEqual(self._send_cmd_response(response, answer), {})

    def test_a_stopped_card_is_refused_by_the_reader_it_was_shown_at(self):
        """The relays are still in the person's group, but the card is
        switched off."""
        ctrl = self._in_mode(3)
        self.test_ag_employee_1.add_doors(
            ctrl.door_ids.filtered(lambda door: door.number == 3)
        )
        self.test_card_employee.active = False
        for reader_number, answer in ((1, "4004" + "0" * 24), (2, "4008" + "0" * 24)):
            response = self._show_card(ctrl, reader_number)
            self.assertEqual(response["cmd"]["d"], answer)
            self.assertEqual(self._send_cmd_response(response, answer), {})

    def test_an_elevator_gets_one_floor_the_one_of_the_cards_type(self):
        ctrl = self._in_mode(3)
        reader = ctrl.reader_ids.filtered(lambda r: r.number == 1)
        floors = ctrl.door_ids.filtered(lambda door: door.number in (3, 5))
        card = self.test_card_employee
        for backwards in (False, True):
            in_order = floors.sorted("number", reverse=backwards)
            self.assertEqual(
                ctrl._relay_answer_to_event_64(reader, card, in_order),
                "4003" + "000000000000000000000003",
            )
        floors.filtered(lambda door: door.number == 3).card_type = self.env[
            "hr.rfid.card.type"
        ].create({"name": "Another type"})
        self.assertEqual(
            ctrl._relay_answer_to_event_64(reader, card, floors),
            "4003" + "000000000000000000000005",
        )

    def test_without_a_named_reader_the_reported_one_counts(self):
        ctrl = self._relay()
        for dt in ("", "0" * 24, "000000000009" + "0" * 12):
            for reported in (0, 1, 2):
                self.assertEqual(
                    ctrl._reader_asking_in_event_64(reported, dt), reported
                )

    def _is_understood_as_before(self, hw):
        """The reader is the reported one, the relays are those kept under
        it, a bit for each."""
        ctrl = self._in_mode(3, hw=hw)
        given = ctrl.door_ids.filtered(lambda door: door.number == 3)
        self.test_ag_employee_1.add_doors(given)
        self._expect(ctrl, self._show_card(ctrl, 2), "4000", given)
        response = self._make_event(
            ctrl, card=self.test_card_employee.number, reader=2, event_code=64
        )
        self._expect(ctrl, response, "4000", ctrl.door_ids.browse())

    def test_hardware_30_is_understood_as_before(self):
        self._is_understood_as_before(30)

    def test_hardware_32_is_understood_as_before(self):
        self._is_understood_as_before(32)

    def _passes(self, ctrl, reader_number, number, data_first=False):
        """The report of a passage, with the number the relays were opened
        by, and the event Odoo kept of it."""
        kept = self.env["hr.rfid.event.user"].search(
            [("event_action", "=", "1"), ("reader_id", "in", ctrl.reader_ids.ids)]
        )
        kept.unlink()  # the same passage at the same time is kept once
        sent = ctrl.convert_int_to_cmd_data_for_output_control(number)
        reader = reader_number
        if data_first:
            reader, sent = 0, sent[2:] + "%02d" % reader_number
        self._make_event(
            ctrl,
            card=self.test_card_employee.number,
            reader=reader,
            event_code=3 if reader_number == 1 else 7,
            dt=sent,
        )
        event = self.env["hr.rfid.event.user"].search(
            [("event_action", "=", "1"), ("reader_id", "in", ctrl.reader_ids.ids)]
        )
        self.assertEqual(len(event), 1)
        return event

    def test_a_passage_in_the_elevator_is_kept_for_its_floor(self):
        """The builds that send the numbers first report floor 10 as 2, what
        is left after the first board of 8 relays."""
        ctrl = self._in_mode(3)
        self.test_ag_employee_1.add_doors(
            ctrl.door_ids.filtered(lambda door: door.number == 10)
        )
        for data_first, reader_number, number in (
            (False, 1, 10),
            (False, 2, 10),
            (True, 1, 2),
            (True, 2, 2),
        ):
            event = self._passes(ctrl, reader_number, number, data_first)
            self.assertEqual(event.reader_id.number, reader_number)
            self.assertEqual(event.door_id.number, 10)

    def test_bits_of_relays_are_not_the_number_of_one(self):
        """In mode 1 the passage carries a bit for each relay: the bit of
        relay 3 is not relay 4."""
        ctrl = self._in_mode(1)
        self.assertEqual(self._passes(ctrl, 1, 4).door_id.number, 3)
        self.assertFalse(
            self._passes(ctrl, 2, 6).door_id, "two relays do not name one door"
        )
        self.assertFalse(
            self._passes(ctrl, 1, 4, data_first=True).door_id,
            "the bits of these builds are moved by the boards",
        )

    def test_a_passage_is_kept_for_a_relay_of_its_own_reader(self):
        """In mode 2 the passage carries the card's bits for both readers."""
        ctrl = self._in_mode(2)
        both = (1 << 2) | (1 << 16)
        self.assertEqual(self._passes(ctrl, 1, both).door_id.number, 3)
        self.assertEqual(self._passes(ctrl, 2, both).door_id.number, 17)
        self.assertFalse(self._passes(ctrl, 1, 1 << 16).door_id)

    def test_the_number_of_a_high_floor_is_read_as_it_is_written(self):
        ctrl = self._relay()
        for number in (1, 10, 255, 256, 300):
            sent = ctrl.convert_int_to_cmd_data_for_output_control(number)
            self.assertEqual(ctrl.decode_door_number_for_relay(sent), number)

    def _keeps_the_old_answer(self, hw):
        """Known limit: there is no firmware source for hardware 30 (iCON110
        relay, out of production) or 32 (a firmware update label), so they
        keep the reader byte 00 they always got - refused and granted."""
        ctrl = self._relay(hw=hw)
        self._expect(ctrl, self._show_card(ctrl, 1), "4000", ctrl.door_ids.browse())
        given = self._relays_of(ctrl, 1)[:2]
        self.test_ag_employee_1.add_doors(given)
        self._expect(ctrl, self._show_card(ctrl, 1), "4000", given)

    def test_hardware_30_keeps_the_answer_it_always_had(self):
        self._keeps_the_old_answer(30)

    def test_hardware_32_keeps_the_answer_it_always_had(self):
        self._keeps_the_old_answer(32)
