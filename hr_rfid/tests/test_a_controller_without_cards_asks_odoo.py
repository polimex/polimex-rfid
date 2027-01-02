from datetime import datetime, time, timedelta
from unittest.mock import patch

from odoo import fields
from odoo.tests import HttpCase, tagged

from .controller import RFIDController

GRANTED = "400300"
DENIED = "400400"
UNUSED_INTERVALS = "0" * 24


def _schedule_data(number, day_rows):
    """The schedule as the editor saves it: the number, eight day rows
    (Monday first, then the holiday row) of four HHMMHHMM intervals, and the
    holiday byte."""
    rows = [day_rows.get(day, "0" * 32) for day in range(8)]
    return "%02X" % number + "".join(rows) + "00"


def _group(case, name, **vals):
    """An access group of the test company."""
    return case.env["hr.rfid.access.group"].create(
        {"name": name, "company_id": case.test_company_id, **vals}
    )


@tagged("standard", "post_install", "-at_install", "rfid", "rfid_events")
class TestAControllerWithoutCardsAsksOdoo(RFIDController, HttpCase):
    """A controller that keeps no cards (external database) asks Odoo about
    every card shown to it. The owner's need (gap analysis of 09.11.2026,
    D1): the answer must follow the same rights Odoo writes to the
    controllers that keep their cards, or a card passes on one door where it
    is stopped on another - after its access has expired, outside its
    working hours, or after its paid visits are used up."""

    _registry_readonly_enabled = False

    def setUp(self):
        super().setUp()
        self._add_iCon110()
        self.ctrl = self.c_110
        self._switch_to_external_db(self.ctrl)
        self.employee_place = self.test_employee_id.hr_rfid_access_group_ids.filtered(
            lambda rel: rel.access_group_id == self.test_ag_employee_1
        )
        self.assertTrue(
            self.employee_place, "the employee is in the group through the department"
        )

    def _asks(self, card):
        """Show the card on reader 1 and return what Odoo told the controller."""
        response = self._make_event(
            self.ctrl, card=card.number, reader=1, event_code=64
        )
        answer = response["cmd"]["d"]
        self.assertEqual(response["cmd"]["c"], "DB")
        self.assertEqual(self._send_cmd_response(response, answer), {})
        return answer

    def _passes(self, card):
        """The controller opened the door for the card and reports the pass."""
        self.assertEqual(
            self._make_event(self.ctrl, card=card.number, reader=1, event_code=3), {}
        )

    def test_a_card_with_its_access_running_passes(self):
        """The employee's group has the door: the card passes."""
        self.test_ag_employee_1.add_doors(self.ctrl.door_ids)
        self.assertEqual(self._asks(self.test_card_employee), GRANTED)

    def test_a_card_with_no_door_in_its_groups_is_stopped(self):
        """No group of the owner holds the door: the card is stopped."""
        self.assertEqual(self._asks(self.test_card_employee), DENIED)

    def test_access_that_has_expired_no_longer_opens(self):
        """The employee's access in the group ended an hour ago: the card is
        stopped, as it is on a controller that keeps cards."""
        self.test_ag_employee_1.add_doors(self.ctrl.door_ids)
        self.employee_place.expiration = fields.Datetime.now() - timedelta(hours=1)
        self.assertEqual(self._asks(self.test_card_employee), DENIED)

    def test_access_that_starts_tomorrow_does_not_open_yet(self):
        """Access given from tomorrow does not open the door today."""
        self.test_ag_employee_1.add_doors(self.ctrl.door_ids)
        self.employee_place.activate_on = fields.Datetime.now() + timedelta(days=1)
        self.assertEqual(self._asks(self.test_card_employee), DENIED)

    def test_a_card_that_was_switched_off_is_stopped(self):
        """A card past its end date is stopped even when its group is valid."""
        self.test_ag_employee_1.add_doors(self.ctrl.door_ids)
        self.test_card_employee.deactivate_on = fields.Datetime.now() - timedelta(
            minutes=5
        )
        self.assertEqual(self._asks(self.test_card_employee), DENIED)

    def test_a_door_of_an_inherited_group_opens(self):
        """The employee's group has no doors of its own but includes a group
        that has this door: the card passes, as the written rights allow."""
        lobby = _group(self, "Lobby")
        lobby.add_doors(self.ctrl.door_ids)
        self.test_ag_employee_1.inherited_ids = [(4, lobby.id)]
        self.assertEqual(self._asks(self.test_card_employee), GRANTED)

    def test_a_card_of_another_type_than_the_door_is_stopped(self):
        """The door takes only visitor badges: an employee card in a group
        that holds the door is stopped, as the written rights never give it
        that door."""
        self.test_ag_employee_1.add_doors(self.ctrl.door_ids)
        badges = self.env["hr.rfid.card.type"].create({"name": "Visitor badge"})
        self.ctrl.door_ids.card_type = badges
        self.assertEqual(self._asks(self.test_card_employee), DENIED)

    def test_the_wait_between_passes_of_an_inherited_group_holds(self):
        """The lobby group asks for a minute between two passes. A member of
        a group that includes the lobby passes once and is stopped right
        after, like a member of the lobby group itself."""
        lobby = _group(self, "Lobby", delay_between_events=60)
        lobby.add_doors(self.ctrl.door_ids)
        self.test_ag_employee_1.inherited_ids = [(4, lobby.id)]
        self.assertEqual(self._asks(self.test_card_employee), GRANTED)
        self._passes(self.test_card_employee)
        self.assertEqual(self._asks(self.test_card_employee), DENIED)

    def test_a_visitor_with_no_visits_left_is_stopped(self):
        """A visitor bought two visits: with one left the card passes, with
        none left it is stopped."""
        self.test_ag_partner_1.add_doors(self.ctrl.door_ids)
        self.test_partner_ag_rel.write(
            {
                "visits_counting": True,
                "permitted_visits": 2,
                "visits_counter": 1,
            }
        )
        self.assertEqual(self._asks(self.test_card_partner), GRANTED)
        self.test_partner_ag_rel.visits_counter = 2
        self.assertEqual(self._asks(self.test_card_partner), DENIED)

    def test_a_day_pass_through_an_included_door_is_used_up(self):
        """A visitor's day pass gives one visit; its group has no doors of its
        own and includes the gym, which holds this door. The first pass is
        let through and counted, the second is stopped."""
        gym = _group(self, "Gym")
        gym.add_doors(self.ctrl.door_ids)
        self.test_ag_partner_1.inherited_ids = [(4, gym.id)]
        self.test_partner_ag_rel.write({"visits_counting": True, "permitted_visits": 1})
        self.assertEqual(self._asks(self.test_card_partner), GRANTED)
        self._passes(self.test_card_partner)
        self.assertEqual(self.test_partner_ag_rel.visits_counter, 1)
        self.assertEqual(self._asks(self.test_card_partner), DENIED)

    def test_a_card_of_someone_who_left_is_stopped(self):
        """The employee's card passes; once the employee is archived on
        leaving, the same card is stopped."""
        self.test_ag_employee_1.add_doors(self.ctrl.door_ids)
        self.assertEqual(self._asks(self.test_card_employee), GRANTED)
        self.test_employee_id.action_archive()
        self.assertEqual(self._asks(self.test_card_employee), DENIED)

    def test_a_visitor_waits_the_time_between_passes(self):
        """The visitors' group asks for a minute between passes: a visitor
        passes, is stopped right after, and passes again once the minute is
        over."""
        self.test_ag_partner_1.delay_between_events = 60
        self.test_ag_partner_1.add_doors(self.ctrl.door_ids)
        self.assertEqual(self._asks(self.test_card_partner), GRANTED)
        self._passes(self.test_card_partner)
        self.assertEqual(self._asks(self.test_card_partner), DENIED)
        later = fields.Datetime.now() + timedelta(seconds=61)
        with patch.object(fields.Datetime, "now", return_value=later):
            self.assertEqual(self._asks(self.test_card_partner), GRANTED)

    def test_the_working_hours_are_those_of_the_controllers_place(self):
        """A controller in Tokyo, working hours Monday 06:00-08:00. When it is
        Monday 07:00 in Tokyo (Sunday 22:00 UTC) the card passes; on Tuesday
        07:00 in Tokyo it is stopped."""
        self.ctrl.webstack_id.tz = "Asia/Tokyo"
        # the new zone sets the controller's clock first
        response = self._hearbeat(self.ctrl.webstack_id)
        self.assertEqual(response["cmd"]["c"], "D7")
        self.assertEqual(self._send_cmd_response(response), {})
        schedule = self._schedule(1)
        schedule.ts_data = _schedule_data(1, {0: "06000800" + UNUSED_INTERVALS})
        self.test_ag_employee_1.with_context(no_hardware_commands=True).add_doors(
            self.ctrl.door_ids, schedule
        )
        # The first Sunday at least two days ahead, so the card and its access
        # have long started: Sunday 22:00 UTC is Monday 07:00 in Tokyo.
        ahead = (fields.Datetime.now() + timedelta(days=2)).date()
        sunday = ahead + timedelta(days=(6 - ahead.weekday()) % 7)
        monday_in_tokyo = datetime.combine(sunday, time(22, 0))
        for utc, expected in [
            (monday_in_tokyo, GRANTED),
            (monday_in_tokyo + timedelta(days=1), DENIED),
        ]:
            with patch.object(fields.Datetime, "now", return_value=utc):
                self.assertEqual(
                    self._asks(self.test_card_employee), expected, "UTC %s" % utc
                )

    def test_the_card_passes_only_inside_its_working_hours(self):
        """The door is given with working hours 08:00-18:00 every day. At the
        controller's local time the card is stopped at 07:59 and 18:01 and
        passes at 08:00 and at 18:00, the last minute included, as the
        controller itself decides."""
        schedule = self._schedule(1)
        schedule.ts_data = _schedule_data(
            1, {day: "08001800" + UNUSED_INTERVALS for day in range(7)}
        )
        self.test_ag_employee_1.with_context(no_hardware_commands=True).add_doors(
            self.ctrl.door_ids, schedule
        )

        # A day ahead, so the card and its access have long started.
        day = (fields.Datetime.now() + timedelta(days=2)).date()
        module = self.ctrl.webstack_id
        for local, expected in [
            (time(7, 59), DENIED),
            (time(8, 0), GRANTED),
            (time(18, 0), GRANTED),
            (time(18, 1), DENIED),
        ]:
            server_now = module._utc_of_the_clock(datetime.combine(day, local))
            with patch.object(fields.Datetime, "now", return_value=server_now):
                self.assertEqual(
                    self._asks(self.test_card_employee),
                    expected,
                    "local time %s" % local,
                )


@tagged("standard", "post_install", "-at_install", "rfid", "rfid_events")
class TestARelayControllerOpensOnlyTheDoorsGivenNow(RFIDController, HttpCase):
    """A relay controller answers one card with several doors at once. It
    must release only the doors the card opens now, not every door the
    owner was ever given."""

    _registry_readonly_enabled = False

    def test_a_door_from_expired_access_stays_closed(self):
        """The employee has two doors through a valid group and a third
        through access that ended yesterday: only the first two open.

        Known limit: the controller here is hardware 30 (an iCON110 relay,
        out of production). No firmware source for it is kept, so its answer
        keeps the reader byte 00 it always had; hardware 31 is checked in
        TestARelayICON115OpensByTheReaderItAsked."""
        self._add_RelayController()
        ctrl = self.c_Relay
        self._switch_to_external_db(ctrl)
        reader = ctrl.reader_ids.filtered(lambda r: r.number == 1)
        doors = reader.door_ids.sorted("number")
        self.assertGreaterEqual(len(doors), 3, "the reader serves several relay doors")
        given, expired = doors[:2], doors[2]

        self.test_ag_employee_1.add_doors(given)
        storage = _group(self, "Storage")
        storage.add_doors(expired)
        self.test_department_id.hr_rfid_allowed_access_groups = [(4, storage.id)]
        now = fields.Datetime.now()
        self.env["hr.rfid.access.group.employee.rel"].create(
            {
                "access_group_id": storage.id,
                "employee_id": self.test_employee_id.id,
                "activate_on": now - timedelta(days=10),
                "expiration": now - timedelta(days=1),
            }
        )

        response = self._make_event(
            ctrl, card=self.test_card_employee.number, reader=1, event_code=64
        )
        opened = sum(1 << (door.number - 1) for door in given)
        self.assertEqual(
            response["cmd"]["d"],
            "4000" + ctrl.convert_int_to_cmd_data_for_output_control(opened),
        )
        self.assertEqual(self._send_cmd_response(response, response["cmd"]["d"]), {})

    def test_a_relay_opened_from_the_screen_does_not_move_other_outputs(self):
        """The operator releases relay 1 from the screen. The controller's
        answer names the reader and the relays, not an output number, so the
        outputs shown on the controller stay as they were."""
        self._add_RelayController()
        ctrl = self.c_Relay
        ctrl.output_states = 5
        ctrl.change_output_state(1, 1, 3)
        response = self._hearbeat(ctrl.webstack_id)
        self.assertEqual(response["cmd"]["c"], "DB")
        self.assertTrue(response["cmd"]["d"].startswith("1F"))
        self.assertEqual(self._send_cmd_response(response, response["cmd"]["d"]), {})
        self.assertEqual(ctrl.output_states, 5)


@tagged("standard", "post_install", "-at_install", "rfid", "rfid_events")
class TestARelayICON115OpensByTheReaderItAsked(RFIDController, HttpCase):
    """A relay iCON115 (or an iCON EL elevator, hardware 31) that keeps no
    cards asks Odoo about each card. Its firmware (command_db, builds 7.39 -
    7.51) acts on the answer only when it names the reader and the verdict:
    3 / 7 open by reader 1 / 2, 4 / 8 refuse by reader 1 / 2. Any other value
    opens nothing, so a person given access would stand at a closed door."""

    _registry_readonly_enabled = False

    def _relay(self, hw=31, f0=None):
        self._add_RelayController(hw=hw, f0=f0)
        ctrl = self.c_Relay
        self.assertEqual(ctrl.hw_version, str(hw))
        self._switch_to_external_db(ctrl)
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


@tagged("standard", "post_install", "-at_install", "rfid", "rfid_events")
class TestTheSirenShowsWhatWasSwitched(RFIDController, HttpCase):
    """The operator switches the siren from the controller's screen; the
    screen shows it the way it was switched, and other outputs keep theirs."""

    _registry_readonly_enabled = False

    def test_the_siren_switched_on_shows_on_and_off_shows_off(self):
        self._add_iCon110()
        ctrl = self.c_110.with_context(no_output=True)
        siren_bit = 1 << ((ctrl.alarm_lines == 1 and 4 or 10) - 1)
        ctrl.output_states = 0
        ctrl.siren_state = True
        self.assertEqual(
            ctrl.output_states, siren_bit, "the siren goes on on a quiet controller"
        )
        ctrl.siren_state = False
        ctrl.output_states = 1  # output 1 is on
        ctrl.siren_state = True
        self.assertTrue(ctrl.siren_state)
        self.assertEqual(ctrl.output_states, 1 | siren_bit)
        ctrl.siren_state = False
        self.assertFalse(ctrl.siren_state)
        self.assertEqual(ctrl.output_states, 1, "the other output keeps its state")
        ctrl.siren_state = False
        self.assertEqual(
            ctrl.output_states, 1, "switching off again takes nothing more away"
        )


@tagged("standard", "post_install", "-at_install", "rfid", "rfid_time_schedules")
class TestAWorkingTimeIsReadAsWritten(RFIDController):
    """The working time the operator saves is what the doors follow."""

    def setUp(self):
        super().setUp()
        self.schedule = self._schedule(2)

    def test_the_fourth_period_of_a_day_keeps_its_end(self):
        """A day with four periods, the last one 20:00-22:30: the editor
        reads 22:30 back, not 22:03."""
        self.schedule.ts_data = _schedule_data(
            2,
            {
                0: "0700080009001000110012002000" + "2230",
            },
        )
        self.assertEqual(self.schedule._get_interval_from_day_tuple(0, 3), (20.0, 22.5))

    def test_a_weekday_schedule_does_not_open_on_sunday(self):
        """Working hours set for Monday only: Monday 09:00 passes, Sunday
        09:00 and Tuesday 09:00 do not."""
        self.schedule.ts_data = _schedule_data(2, {0: "08001800" + UNUSED_INTERVALS})
        monday = datetime(2026, 11, 16, 9, 0)
        self.assertEqual(monday.weekday(), 0)
        self.assertTrue(self.schedule._lets_in_at(monday))
        self.assertFalse(self.schedule._lets_in_at(monday + timedelta(days=1)))
        self.assertFalse(self.schedule._lets_in_at(monday + timedelta(days=6)))

    def test_no_working_time_means_any_time(self):
        """A door given with "Not using TS" opens at any hour."""
        no_schedule = self._schedule(0)
        self.assertTrue(no_schedule._lets_in_at(datetime(2026, 11, 22, 3, 0)))

    def test_an_empty_working_time_never_opens(self):
        """A working time with no periods at all lets nobody in."""
        self.schedule.ts_data = _schedule_data(2, {})
        self.assertFalse(self.schedule._lets_in_at(datetime(2026, 11, 16, 0, 0)))
        self.assertFalse(self.schedule._lets_in_at(datetime(2026, 11, 16, 12, 0)))

    def test_saving_the_working_time_unchanged_keeps_every_minute(self):
        """The operator opens the working time with 07:05-12:10 and
        13:20-17:20 on Monday and 22:30 as the end of a fourth period, and
        saves it without a change: every minute stays as it was."""
        self.schedule.ts_data = _schedule_data(
            2, {0: "07051210" + "13201720" + "00000000" + "20002230"}
        )
        before = self.schedule.ts_data
        wizard = (
            self.env["hr.rfid.ctrl.ts.week.wiz"]
            .with_context(active_id=self.schedule.id)
            .create({"ts_id": self.schedule.id})
        )
        wizard.save_ts()
        self.assertEqual(self.schedule.ts_data, before)
