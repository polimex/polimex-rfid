# Part of Polimex Modules. See LICENSE file for full copyright and licensing details.
"""A turnstile counts only the cards somebody really passed with.

A turnstile controller sets bit 6 (64) of the reader byte of an accepted card
only when its arms turned. Without it the card was accepted and nobody went
through. A turnstile that has never sent the bit may have no limit switch
wired, so there every accepted card still counts as a passage and the
operator is told so, once a day at most. A module that sends no reader byte
says nothing about the arms. A door controller is not touched.

The events are posted to the controllers' endpoint exactly as a module sends
them (RFIDAppCase._make_event).
"""

from datetime import timedelta

from odoo import fields
from odoo.tests.common import HttpCase, tagged

from odoo.addons.hr_rfid.tests.controller import RFIDController

GRANTED_READER_1 = 3
DENIED_READER_1 = 4
GRANTED_READER_2 = 7
NO_READER_BYTE = 0
IN_READER = 1
OUT_READER = 2
ARMS_TURNED = 64
NO_TURN_TEXT = "does not report whether its arms turned"

# What a new controller answers while it is being read, by hardware type.
TURNSTILE_HW = 9
ICON110_HW = 6
ANSWERS = {
    TURNSTILE_HW: {"F6": "010100010100010100010100", "FB": "0f000000", "FC": "00"},
    ICON110_HW: {"F6": "010402010100000000000000", "FB": "07000000"},
}


@tagged("standard", "at_install", "rfid", "rfid_events", "rfid_turnstile_passage")
class TestATurnstileCountsOnlyRealPassages(RFIDController, HttpCase):
    def setUp(self):
        super().setUp()
        self.seconds_ago = 600

    def _add_controller(self, name, hw_type):
        """A controller read to the end, whatever the order of the commands."""
        ctrl = self.env["hr.rfid.ctrl"].create(
            {
                "name": name,
                "ctrl_id": self._get_id_num(),
                "webstack_id": self.test_webstack_10_3_id.id,
            }
        )
        ctrl.read_controller_information_cmd()
        answers = dict(
            ANSWERS[hw_type], F0=self.default_F0[hw_type], B3=self.default_B3[hw_type]
        )
        response = self._hearbeat(ctrl.webstack_id)
        for _command in range(100):
            if not response:
                break
            command = response["cmd"]
            if command["c"] == "F9":
                line = int(command["d"], 16)
                data = ctrl.default_io_table[(line - 1) * 16 : line * 16]
            else:
                data = answers.get(command["c"], "")
            response = self._send_cmd_response(response, data)
        self.assertEqual(response, {}, "The controller is read to the end")
        self._check_added_controller(ctrl)
        return ctrl

    def _turnstile_in_a_zone(self):
        self.c_turnstile = self._add_controller("Turnstile", TURNSTILE_HW)
        door = self.c_turnstile.door_ids[:1]
        self.test_ag_partner_1.add_doors(door)
        self.zone = self.env["hr.rfid.zone"].create(
            {
                "name": "Turnstile zone",
                "door_ids": [(6, 0, door.ids)],
            }
        )
        return door

    def _reporting_turnstile(self):
        """A turnstile in a zone that has already reported a turn of its arms."""
        self._turnstile_in_a_zone()
        self._card_at(self.c_turnstile, IN_READER | ARMS_TURNED)
        self.assertTrue(self.c_turnstile.turnstile_reports_passage)
        self.zone.contact_ids = False

    def _card_at(self, ctrl, reader, event_code=GRANTED_READER_1, card=None):
        """The partner's card shown at a reader, a little later each time."""
        card = card or self.test_card_partner
        self.seconds_ago -= 10
        self._make_event(
            ctrl,
            card=card.number,
            reader=reader,
            event_code=event_code,
            time=self._time_10_3(self.seconds_ago),
        )
        self.env.cache.invalidate()
        return self.env["hr.rfid.event.user"].search(
            [("card_id", "=", card.id)], order="id desc", limit=1
        )

    def _no_turn_reports(self, ctrl):
        self.env.cache.invalidate()
        return (
            self.env["hr.rfid.event.system"]
            .sudo()
            .search(
                [
                    ("controller_id", "=", ctrl.id),
                    ("error_description", "like", NO_TURN_TEXT),
                ]
            )
        )

    def _times_told(self, ctrl):
        """How many times the operator was told. The same report repeated
        within minutes is one row with a counter
        (hr.rfid.event.system._check_duplicate_sys_ev)."""
        return sum(self._no_turn_reports(ctrl).mapped("occurrences"))

    def test_arms_turned_is_a_passage(self):
        self._turnstile_in_a_zone()
        visits = self.test_partner_ag_rel.visits_counter
        self.assertFalse(
            self.c_turnstile.turnstile_reports_passage,
            "A new turnstile is not yet known to report its arms",
        )

        event = self._card_at(self.c_turnstile, IN_READER | ARMS_TURNED)

        self.assertEqual(event.event_action, "1")
        self.assertTrue(
            self.c_turnstile.turnstile_reports_passage,
            "The first turn of the arms tells the turnstile reports them",
        )
        self.assertIn(self.test_partner, self.zone.contact_ids)
        self.assertEqual(self.test_partner_ag_rel.visits_counter, visits + 1)
        self.assertFalse(self._no_turn_reports(self.c_turnstile))

    def test_accepted_and_nobody_passed_is_no_passage(self):
        self._reporting_turnstile()
        visits = self.test_partner_ag_rel.visits_counter
        self.test_ag_partner_1.delay_between_events = 3600
        last_passage = self.test_ag_partner_1._calc_last_user_event_in_ag(
            partner_id=self.test_partner
        )

        event = self._card_at(self.c_turnstile, IN_READER)

        self.assertEqual(event.event_action, "6", "Card Granted (no entry)")
        self.assertNotIn(
            self.test_partner,
            self.zone.contact_ids,
            "Nobody went through, so nobody entered the zone",
        )
        self.assertEqual(
            self.test_partner_ag_rel.visits_counter,
            visits,
            "A card nobody passed with uses up no visit",
        )
        self.assertEqual(
            self.test_ag_partner_1._calc_last_user_event_in_ag(
                partner_id=self.test_partner
            ),
            last_passage,
            "The delay between passages runs from the last real passage",
        )
        self.assertFalse(self._no_turn_reports(self.c_turnstile))

    def test_a_refused_card_stays_refused(self):
        self._reporting_turnstile()

        event = self._card_at(self.c_turnstile, IN_READER, event_code=DENIED_READER_1)

        self.assertEqual(event.event_action, "2", "Card Denied")
        self.assertFalse(self._no_turn_reports(self.c_turnstile))

    def test_the_exit_reader_is_judged_the_same(self):
        self._reporting_turnstile()

        turned = self._card_at(
            self.c_turnstile, OUT_READER | ARMS_TURNED, event_code=GRANTED_READER_2
        )
        not_turned = self._card_at(
            self.c_turnstile, OUT_READER, event_code=GRANTED_READER_2
        )

        self.assertEqual((turned.event_action, not_turned.event_action), ("1", "6"))
        self.assertEqual(turned.reader_id.number, OUT_READER)
        self.assertFalse(self._no_turn_reports(self.c_turnstile))

    def test_a_module_without_the_reader_byte_says_nothing_about_the_arms(self):
        self._reporting_turnstile()

        event = self._card_at(self.c_turnstile, NO_READER_BYTE)

        self.assertEqual(
            event.event_action, "1", "Nothing is known, so it stays a passage"
        )
        self.assertEqual(event.reader_id.number, IN_READER)
        self.assertTrue(self.c_turnstile.turnstile_reports_passage)
        self.assertFalse(self._no_turn_reports(self.c_turnstile))

    def test_a_module_without_the_reader_byte_at_a_new_turnstile_is_not_reported(self):
        self._turnstile_in_a_zone()

        event = self._card_at(self.c_turnstile, NO_READER_BYTE)

        self.assertEqual(event.event_action, "1")
        self.assertFalse(self.c_turnstile.turnstile_reports_passage)
        self.assertFalse(self._no_turn_reports(self.c_turnstile))

    def test_a_turnstile_that_never_reported_its_arms_counts_every_card(self):
        self._turnstile_in_a_zone()
        visits = self.test_partner_ag_rel.visits_counter

        first = self._card_at(self.c_turnstile, IN_READER)
        second = self._card_at(self.c_turnstile, IN_READER)

        self.assertEqual((first.event_action, second.event_action), ("1", "1"))
        self.assertIn(self.test_partner, self.zone.contact_ids)
        self.assertEqual(self.test_partner_ag_rel.visits_counter, visits + 2)
        reports = self._no_turn_reports(self.c_turnstile)
        self.assertEqual(
            len(reports), 1, "The operator is told once, not on every card"
        )
        self.assertEqual(reports.occurrences, 1)
        self.assertEqual(reports.door_id, self.c_turnstile.door_ids[:1])
        self.assertTrue(self.c_turnstile.turnstile_no_turn_reported_at)

        # A day later the operator is told again.
        self.c_turnstile.turnstile_no_turn_reported_at = (
            fields.Datetime.now() - timedelta(hours=25)
        )
        self._card_at(self.c_turnstile, IN_READER)
        self.assertEqual(self._times_told(self.c_turnstile), 2)

        # The limit switch is wired: the first turn ticks the controller, and
        # from then on a card nobody passed with is no passage.
        self.assertEqual(
            self._card_at(self.c_turnstile, IN_READER | ARMS_TURNED).event_action, "1"
        )
        self.assertTrue(self.c_turnstile.turnstile_reports_passage)
        self.assertEqual(self._card_at(self.c_turnstile, IN_READER).event_action, "6")
        self.assertEqual(
            self._times_told(self.c_turnstile),
            2,
            "A turnstile that reports its arms is not reported any more",
        )

    def test_unticked_by_hand_every_card_counts_until_the_next_turn(self):
        self._reporting_turnstile()

        # The turnstile was replaced: the operator unticks it on the form.
        self.c_turnstile.turnstile_reports_passage = False

        event = self._card_at(self.c_turnstile, IN_READER)
        self.assertEqual(event.event_action, "1")
        self.assertEqual(self._times_told(self.c_turnstile), 1)
        self.assertEqual(self._card_at(self.c_turnstile, IN_READER).event_action, "1")
        self.assertEqual(self._times_told(self.c_turnstile), 1, "Still once a day")

        self.assertEqual(
            self._card_at(self.c_turnstile, IN_READER | ARMS_TURNED).event_action, "1"
        )
        self.assertTrue(
            self.c_turnstile.turnstile_reports_passage,
            "The next real turn ticks it again",
        )
        self.assertEqual(self._card_at(self.c_turnstile, IN_READER).event_action, "6")

    def test_a_door_controller_is_not_touched(self):
        self.c_110 = self._add_controller("iCON110", ICON110_HW)
        door = self.c_110.door_ids[:1]
        self.test_ag_partner_1.add_doors(door)
        visits = self.test_partner_ag_rel.visits_counter

        with_bit_6 = self._card_at(self.c_110, IN_READER | ARMS_TURNED)
        without = self._card_at(self.c_110, IN_READER)

        self.assertEqual((with_bit_6.event_action, without.event_action), ("1", "1"))
        self.assertEqual(self.test_partner_ag_rel.visits_counter, visits + 2)
        self.assertFalse(self.c_110.turnstile_reports_passage)
        self.assertFalse(self.c_110.turnstile_no_turn_reported_at)
        self.assertFalse(self._no_turn_reports(self.c_110))
