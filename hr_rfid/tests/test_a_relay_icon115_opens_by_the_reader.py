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

    def _show_card(self, ctrl, reader_number):
        return self._make_event(
            ctrl,
            card=self.test_card_employee.number,
            reader=reader_number,
            event_code=64,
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
