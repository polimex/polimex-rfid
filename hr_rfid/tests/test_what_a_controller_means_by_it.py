# Copyright 2026 Polimex Holding Ltd.
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
"""One code of a controller means different things on different models.

- a card asked about gets its answer although the clock of the controller is
  wrong: the person waits at the door;
- a refusal because another door is open is not called anti-passback;
- a hotel controller does not carry out anti-passback, and is not told to;
- a schedule of an output is one the controller has;
- a controller that is not managed from here is called by its name.
"""

from datetime import timedelta
from unittest.mock import patch

from lxml import etree

from odoo import Command, fields
from odoo.exceptions import ValidationError
from odoo.tests import Form
from odoo.tests.common import HttpCase, TransactionCase, new_test_user, tagged

from odoo.addons.hr_rfid.controllers import polimex
from odoo.addons.hr_rfid.tests.controller import RFIDController

from .hardware import one_door, run_post_migration
from .test_a_module_reports_and_is_answered import ConversationCase


@tagged("post_install", "-at_install", "rfid", "rfid_meaning")
class TestTheAnswerAtTheDoor(ConversationCase):
    def _asked_with_a_wrong_clock(self, card):
        return self.say(
            self.new,
            {
                "event": {
                    "id": self.new_ctrl.ctrl_id,
                    "cmd": "FA",
                    "tos": 9,
                    "bos": 8,
                    "err": 0,
                    "event_n": 64,
                    "reader": 1,
                    "card": card,
                    "dt": "0000",
                    "date": "00.00.00",
                    "time": "45:85:85",
                    "day": 1,
                }
            },
        )

    def test_a_card_is_answered_whatever_the_clock_says(self):
        group = self.env["hr.rfid.access.group"].create(
            {
                "name": "Doors",
                "door_ids": [Command.create({"door_id": self.new_door.id})],
            }
        )
        self.employee.department_id = self.env["hr.department"].create(
            {
                "name": "Office",
                "hr_rfid_allowed_access_groups": [Command.link(group.id)],
            }
        )
        group.employee_ids = [Command.create({"employee_id": self.employee.id})]
        reply = self._asked_with_a_wrong_clock(self.card.number)
        self.assertEqual(reply.command["c"], "DB")
        self.assertEqual(reply.command["d"], "400300")
        asked = self.UserEvent.search(
            [("card_id", "=", self.card.id)], limit=1, order="id desc"
        )
        self.assertEqual(asked.event_action, "64")

    def test_a_wrong_clock_is_told_of_once_a_day(self):
        def told():
            return self.SystemEvent.search(
                [
                    ("controller_id", "=", self.new_ctrl.id),
                    ("error_description", "ilike", "clock of the controller"),
                ]
            )

        self._asked_with_a_wrong_clock(self.card.number)
        self._asked_with_a_wrong_clock(self.card.number)
        self.assertEqual(len(told()), 1)
        self.assertIn("45:85:85", told().input_js)
        told().last_occurrence -= timedelta(days=2)
        self._asked_with_a_wrong_clock(self.card.number)
        self.assertEqual(len(told()), 2)

    def test_a_report_of_the_module_itself_needs_no_clock(self):
        before = self.SystemEvent.search([])
        self.new.report_sys_ev(
            "Something of the module",
            post_data={
                "event": {"event_n": 30, "date": "00.00.00", "time": "45:85:85"}
            },
        )
        told = self.SystemEvent.search([]) - before
        self.assertEqual(told.error_description, "Something of the module")
        self.assertTrue(told.timestamp)

    def test_without_a_right_the_answer_is_a_refusal(self):
        reply = self._asked_with_a_wrong_clock(self.card.number)
        self.assertEqual(reply.command["d"], "400400")

    def _refused(self, ctrl, event_n=6, reader=1, minutes_ago=0):
        when = fields.Datetime.subtract(fields.Datetime.now(), minutes=minutes_ago)
        self.event(ctrl, event_n, card=self.card.number, reader=reader, when=when)
        return self.UserEvent.search(
            [("card_id", "=", self.card.id)], limit=1, order="id desc"
        )

    def test_a_refusal_for_an_open_door_is_not_anti_passback(self):
        cases = (
            ("11", 2, True, "16"),
            ("10", 4, True, "16"),
            ("17", 4, True, "16"),
            # There another door open is no reason to refuse.
            ("11", 2, False, "4"),
            ("10", 2, True, "4"),
            ("11", 1, True, "4"),
            ("9", 1, True, "4"),
        )
        for minutes_ago, (hw_version, mode, interlocking, action) in enumerate(cases):
            with self.subTest(hw_version=hw_version, mode=mode, on=interlocking):
                self.new_ctrl.with_context(from_controller=True).write(
                    {
                        "hw_version": hw_version,
                        "mode": mode,
                        "interlocking_mode": interlocking,
                    }
                )
                event = self._refused(self.new_ctrl, minutes_ago=minutes_ago)
                self.assertEqual(event.event_action, action)
                self.assertTrue(event.is_denied)
                event.unlink()

    def test_reader_four_is_told_by_the_code_alone(self):
        """An older module sends no number of the reader."""
        fourth = (
            self.env["hr.rfid.reader"]
            .with_context(no_hardware_commands=True)
            .create(
                {
                    "name": "Fourth",
                    "number": 4,
                    "reader_type": "0",
                    "controller_id": self.old_ctrl.id,
                    "door_ids": [Command.link(self.old_door.id)],
                }
            )
        )
        event = self._refused(self.old_ctrl, event_n=18, reader=0)
        self.assertEqual(event.reader_id, fourth)
        self.assertEqual(event.event_action, "4")


@tagged("post_install", "-at_install", "rfid", "rfid_meaning")
class TestWhatAControllerCarriesOut(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        # Without the context of the helper, which sends nothing.
        cls.door = one_door(cls.env, "Room", 8476, 7)[0].with_env(cls.env)
        cls.ctrl = cls.door.controller_id
        cls.officer = new_test_user(
            cls.env, "meaning_officer", "hr_rfid.hr_rfid_group_officer", lang="en_US"
        )

    def _is(self, **values):
        self.ctrl.with_context(from_controller=True).write(values)

    def _sent(self, cmd):
        return (
            self.env["hr.rfid.command"]
            .search([("controller_id", "=", self.ctrl.id), ("cmd", "=", cmd)])
            .mapped("cmd_data")
        )

    def _zone(self, door):
        return self.env["hr.rfid.zone"].create(
            {
                "name": "Rooms",
                "anti_pass_back": True,
                "door_ids": [Command.set(door.ids)],
            }
        )

    def test_a_hotel_is_not_told_to_check_anti_passback(self):
        for hotel in (
            {"hw_version": "13"},
            {"hw_version": "14"},
            {"hw_version": "11", "hotel_readers": 1},
            {"hw_version": "10", "hotel_readers": 1},
        ):
            with self.subTest(hotel):
                self._is(**hotel)
                self.assertFalse(
                    self.door.with_user(self.officer).anti_passback_offered
                )
                self._zone(self.door).unlink()
                self.assertFalse(self.door.apb_mode)
                self.assertEqual(self._sent("DE"), [])

    def test_where_it_is_on_it_can_be_switched_off(self):
        self._is(hw_version="13")
        self._has_it_on(self.door)
        self.door.apb_mode = False
        self.assertEqual(self._sent("DE"), ["00"])

    def test_a_hotel_door_added_later_is_not_told_either(self):
        self._is(hw_version="13")
        zone = self.env["hr.rfid.zone"].create({"name": "Rooms"})
        zone.door_ids = self.door
        zone.anti_pass_back = True
        self.assertFalse(self.door.apb_mode)
        self.assertEqual(self._sent("DE"), [])
        self.assertEqual(zone.doors_without_anti_passback, self.door.display_name)
        with Form(zone) as form:
            self.assertFalse(
                form._get_modifier("doors_without_anti_passback", "invisible")
            )

    def test_one_that_is_on_still_lets_the_guest_in_again(self):
        """Switched on before: until somebody switches it off the controller
        refuses the second entry, so the card has to be marked as out."""
        self._is(hw_version="13")
        guest = self.env["res.partner"].create({"name": "Guest"})
        card = self.env["hr.rfid.card"].create(
            {"number": "0012345678", "contact_id": guest.id}
        )
        self.env["hr.rfid.access.group"].create(
            {
                "name": "Rooms",
                "door_ids": [Command.create({"door_id": self.door.id})],
                "contact_ids": [Command.create({"contact_id": guest.id})],
            }
        )

        def marked_out():
            """The bit of anti-passback in what waits for this card."""
            waiting = self.env["hr.rfid.command"].search(
                [("controller_id", "=", self.ctrl.id), ("cmd", "=", "D1")]
            )
            return [bool(int(cmd.rights_mask) & 0x40) for cmd in waiting]

        self.door.change_apb_flag(card, can_exit=True)
        self.assertEqual(marked_out(), [False])
        self._has_it_on(self.door)
        self.door.change_apb_flag(card, can_exit=True)
        self.assertEqual(marked_out(), [True])

    def _has_it_on(self, door):
        door.with_context(no_hardware_commands=True).write({"apb_mode": True})
        door.invalidate_recordset()

    def test_the_form_offers_it_where_it_works(self):
        def hidden():
            with Form(self.door) as form:
                return bool(form._get_modifier("apb_mode", "invisible"))

        self.assertFalse(hidden())
        self._is(hw_version="13")
        self.assertTrue(hidden())
        self._has_it_on(self.door)
        self.assertFalse(hidden())

    def test_one_of_two_doors_is_switched_off(self):
        """The other one goes on as its form shows it."""
        self._is(hw_version="13", mode=2, readers=4)
        second = (
            self.env["hr.rfid.door"]
            .with_context(no_hardware_commands=True)
            .create(
                {
                    "name": "Second",
                    "number": 2,
                    "controller_id": self.ctrl.id,
                    "card_type": self.door.card_type.id,
                }
            )
        )
        self.env["hr.rfid.reader"].with_context(no_hardware_commands=True).create(
            [
                {
                    "name": f"Second {number}",
                    "number": number,
                    "reader_type": reader_type,
                    "controller_id": self.ctrl.id,
                    "door_ids": [Command.link(second.id)],
                }
                for number, reader_type in ((3, "0"), (4, "1"))
            ]
        )
        self._has_it_on(self.door | second)
        self.door.apb_mode = False
        self.assertEqual(self._sent("DE"), ["02"])

    def test_the_zone_warns_only_of_doors_that_cannot(self):
        def hidden(zone):
            with Form(zone) as form:
                return bool(
                    form._get_modifier("doors_without_anti_passback", "invisible")
                )

        zone = self._zone(self.door)
        self.assertTrue(hidden(zone))
        self._is(hw_version="13")
        self.assertFalse(hidden(zone))
        zone.anti_pass_back = False
        self.assertTrue(hidden(zone))

    def test_a_door_that_carries_it_out_is_told(self):
        self.assertTrue(self.door.anti_passback_offered)
        self._zone(self.door)
        self.assertTrue(self.door.apb_mode)
        self.assertEqual(self._sent("DE"), ["01"])

    def _schedule(self, number):
        return self.env["hr.rfid.time.schedule"].search(
            [("number", "=", number)], limit=1
        ) or self.env["hr.rfid.time.schedule"].create(
            {"name": "Schedule", "number": number}
        )

    def _choose(self, output, number):
        self.ctrl.output_ts_ids = [
            Command.clear(),
            Command.create(
                {
                    "output_number": output,
                    "time_schedule_id": self._schedule(number).id,
                }
            ),
        ]

    def test_an_output_gets_a_schedule_the_controller_has(self):
        self._is(outputs=9, time_schedules=3)
        for output, number in ((0, 1), (9, 1), (1, 4), (8, 4)):
            with (
                self.subTest(output=output, number=number),
                self.assertRaises(ValidationError),
                self.cr.savepoint(),
            ):
                self._choose(output, number)
        self._choose(8, 3)
        self.assertEqual(self._sent("DF")[:1], ["0000000000000003"])

    def test_a_controller_without_schedules_is_not_asked_for_them(self):
        self.assertTrue(self.ctrl.keeps_output_schedules)
        self._is(hw_version="12")
        self.assertFalse(self.ctrl.keeps_output_schedules)
        arch = etree.fromstring(
            self.env.ref("hr_rfid.hr_rfid_controller_view_form").get_combined_arch()
        )
        self.assertEqual(
            arch.xpath("//field[@name='output_ts_ids']/ancestor::group[1]/@invisible"),
            ["not keeps_output_schedules"],
        )

    def test_one_not_managed_is_no_success(self):
        """Its emergency is not switched and its cards are not written, and
        whoever asks for it is told so."""
        self.ctrl.not_managed = True
        self.ctrl.inputs = 4
        group = self.env["hr.rfid.ctrl.emergency.group"].create(
            {"name": "Building", "controller_ids": [Command.link(self.ctrl.id)]}
        )
        group.emergency_on()
        self.assertFalse(
            self.env["hr.rfid.command"].search([("controller_id", "=", self.ctrl.id)])
        )
        self.assertTrue(
            self.env["hr.rfid.event.system"].search(
                [("controller_id", "=", self.ctrl.id)]
            )
        )
        self.assertNotEqual(self.ctrl.emergency_state, "soft")
        said = self.ctrl.button_reload_cards()
        self.assertEqual(said["params"]["type"], "warning")

    def test_whoever_is_told_of_anti_passback_is_told_of_interlocking(self):
        zone = self.env["hr.rfid.zone"].create({"name": "Hall"})
        rules = self.env["hr.rfid.notification"]
        before = rules.create(
            [
                {
                    "zone_id": zone.id,
                    "user_event": action,
                    "notification_type": "email",
                    "notify_partner_ids": [Command.set(self.officer.partner_id.ids)],
                }
                for action in ("4", "2")
            ]
        )
        run_post_migration(self.env, "19.0.2.38.15", "19.0.2.38.14")
        added = rules.search([("zone_id", "=", zone.id)]) - before
        self.assertEqual(added.mapped("user_event"), ["16"])
        self.assertEqual(added.notification_type, "email")
        self.assertEqual(added.notify_partner_ids, self.officer.partner_id)

    def test_the_calendar_of_events_names_every_kind(self):
        kinds = self.env["hr.rfid.event.user"]._fields["event_action"]
        for action in kinds.get_values(self.env):
            with self.subTest(action):
                event = self.env["hr.rfid.event.user"].new({"event_action": action})
                self.assertTrue(event.action_string)
        for action, text in (
            ("15", "Zone Disarm Denied"),
            ("16", "Card Denied Interlock"),
            ("64", "Request Instructions"),
        ):
            event = self.env["hr.rfid.event.user"].new({"event_action": action})
            self.assertEqual(event.action_string, text)


@tagged("standard", "post_install", "-at_install", "rfid", "rfid_meaning")
class TestAControllerNotManagedFromHere(RFIDController, HttpCase):
    _registry_readonly_enabled = False

    def _answers(self, ctrl, **what):
        """It is asked what it is, and answers."""
        return self._answers_to(self._asked(ctrl), **what)

    def _asked(self, ctrl):
        ctrl.read_controller_information_cmd()
        asked = self._hearbeat(ctrl.webstack_id)
        self.assertEqual(asked["cmd"]["c"], "F0")
        return asked

    def _answers_to(self, asked, **what):
        described = {
            "hw_version": "26",
            "serial_number": 1234,
            "sw_version": 720,
            "mode": 0,
            "inputs": 4,
            "outputs": 4,
            "readers": 0,
            "time_schedules": 0,
            "io_table_lines": 0,
            "alarm_lines": 0,
            "max_cards_count": 0,
            "max_events_count": 0,
        }
        return self._send_cmd_response(asked, self._make_F0(**{**described, **what}))

    def _new_ctrl(self, number, **more):
        return (
            self.env["hr.rfid.ctrl"]
            .with_context(no_hardware_commands=True)
            .create(
                {
                    "name": "Controller",
                    "ctrl_id": number,
                    "webstack_id": self.test_webstack_10_3_id.id,
                    **more,
                }
            )
            .with_env(self.env)
        )

    def _told(self, ctrl):
        return self.env["hr.rfid.event.system"].search(
            [("controller_id", "=", ctrl.id)]
        )

    def test_another_device_at_the_address_of_a_working_one_is_told_of(self):
        ctrl = self._new_ctrl(
            70, hw_version="11", serial_number="77", inputs_known=True
        )
        for _twice in range(2):
            self._answers(ctrl)
        self.assertEqual((ctrl.name, ctrl.hw_version), ("Controller", "11"))
        self.assertTrue(ctrl.another_one_answers)
        self.assertFalse(ctrl.not_managed or ctrl.inputs_known)
        self.assertEqual(len(self._told(ctrl)), 1)
        self.assertIn("Another device", self._told(ctrl).error_description)

    def test_one_brought_in_with_its_type_keeps_its_name(self):
        ctrl = self._new_ctrl(71, name="Boiler", hw_version="26", serial_number="1234")
        self._answers(ctrl)
        self.assertEqual(ctrl.name, "Boiler")
        self.assertTrue(ctrl.not_managed)

    def _reports(self, ctrl, number, reader, dt, clock="10:00:00", again=False):
        """What is written down for a report of the controller, sent by the wire.
        An old module (10.3) reads the answer as delivered, whatever is in it."""
        module = ctrl.webstack_id
        rows = self.env["hr.rfid.event.system"]
        before = rows.search([])
        self.reply = self._send_cmd(
            {
                "convertor": module.serial,
                "key": module.key,
                "event": {
                    "bos": 1,
                    "tos": 1,
                    "card": "0000000000",
                    "cmd": "FA",
                    "date": self.test_date_10_3,
                    "day": self.test_dow_10_3,
                    "time": clock,
                    "dt": dt,
                    "err": 0,
                    "event_n": number,
                    "id": ctrl.ctrl_id,
                    "reader": reader,
                },
            },
            system_event=not again,
        )
        return rows.search([]) - before

    def test_a_fire_panel_that_said_what_it_is_reports_a_fire(self):
        ctrl = self._new_ctrl(82)
        self._answers(ctrl, hw_version="18")
        self.assertTrue(ctrl.not_managed)
        row = self._reports(ctrl, 20, 2, "0042000000")
        self.assertEqual(
            (row.event_action, row.error_description, row.siren),
            ("fire", "Fire alarm on line 2", True),
        )

    def test_a_fire_before_the_panel_said_what_it_is_becomes_one(self):
        """The old module does not send it again, so what was written down is read
        when the panel says what it is."""
        ctrl = self._new_ctrl(83)
        asked = self._asked(ctrl)
        row = self._reports(ctrl, 20, 3, "0042000000")
        self.assertIn("look at the panel", row.error_description)
        self._answers_to(asked, hw_version="18")
        self.assertEqual(
            (row.event_action, row.error_description, row.siren),
            ("fire", "Fire alarm on line 3", True),
        )
        # A module that was told to keep it sends it again: one fire, one row.
        self.assertFalse(self._reports(ctrl, 20, 3, "0042000000", again=True))

    def test_the_very_first_report_may_be_a_fire(self):
        """Nobody has added the controller: the report itself adds it."""
        absent = self.env["hr.rfid.ctrl"].new(
            {"ctrl_id": 84, "webstack_id": self.test_webstack_10_3_id.id}
        )
        row = self._reports(absent, 20, 1, "0042000000")
        self.assertEqual(row.controller_id.ctrl_id, 84)
        self.assertIn("look at the panel", row.error_description)

    def test_one_that_does_not_say_what_it_is_is_read_as_before(self):
        ctrl = self._new_ctrl(85)
        ctrl.read_controller_information_cmd().write({"status": "Failure"})
        self.assertEqual(self._reports(ctrl, 20, 1, "0042000000").event_action, "20")

    def test_a_fire_before_an_answer_is_read_when_there_is_one(self):
        """Its line was silent when it was asked. The module is not held back,
        and no fire is left as a siren once the panel says what it is."""
        ctrl = self._new_ctrl(89)
        ctrl.read_controller_information_cmd().write({"status": "Failure"})
        self.env["ir.config_parameter"].sudo().set_bool(
            "hr_rfid.save_webstack_communications", False
        )
        row = self._reports(ctrl, 20, 2, "0042000000")
        self._answers(ctrl, hw_version="18")
        self.assertEqual(row.event_action, "fire")

    def test_one_not_managed_of_no_type_is_asked_again(self):
        ctrl = self._new_ctrl(90, not_managed=True)
        ctrl.read_controller_information_cmd().write({"status": "Failure"})
        row = self._reports(ctrl, 20, 2, "0042000000")
        self._answers_to(self.reply, hw_version="18")
        self.assertEqual(row.event_action, "fire")

    def test_a_module_that_answers_at_once_loses_no_fire(self):
        """Odoo reaches it: what the panel is comes while its first report is
        still being handled."""
        ctrl = self._new_ctrl(91)

        def says_at_once(asked):
            asked._recognised_as("18")
            return self.env["hr.rfid.command"]

        with patch.object(type(ctrl), "read_controller_information_cmd", says_at_once):
            row = self._reports(ctrl, 20, 2, "0042000000")
        self.assertEqual(
            (row.event_action, row.error_description), ("fire", "Fire alarm on line 2")
        )

    def test_the_start_of_a_new_panel_is_kept(self):
        """By it the first test of its battery is not judged."""
        absent = self.env["hr.rfid.ctrl"].new(
            {"ctrl_id": 92, "webstack_id": self.test_webstack_10_3_id.id}
        )
        ctrl = self._reports(absent, 30, 0, "0000000000").controller_id
        asked = self.reply
        row = self._reports(ctrl, 39, 3, "0000000000", clock="10:00:20")
        self._answers_to(asked, hw_version="18")
        self.assertEqual(
            row.error_description, "The battery was tested at the start of the panel"
        )

    def test_the_controller_that_is_back_is_not_a_fire_panel(self):
        """A panel answered at its address for a while. Its siren is not called a
        fire: who is there now is asked first."""
        ctrl = self._new_ctrl(93, hw_version="11", serial_number="77")
        self._answers(ctrl, hw_version="18")
        self.assertTrue(ctrl.another_one_answers)
        row = self._reports(ctrl, 20, 1, "0042000000")
        self.assertEqual((row.event_action, row.siren), ("20", False))
        self._answers_to(
            self._waiting(ctrl),
            hw_version="11",
            serial_number=77,
            readers=4,
            mode=4,
        )
        self.assertEqual(row.event_action, "20")
        self.assertIn("not a fire panel", row.error_description)
        self.assertFalse(row.waits_for_type or ctrl.not_managed_type)

    def _waiting(self, ctrl):
        """The question that waits for the controller, as the module gets it."""
        asked = self.env["hr.rfid.command"].search(
            [
                ("controller_id", "=", ctrl.id),
                ("cmd", "=", "F0"),
                ("status", "in", ("Wait", "Process")),
            ]
        )
        self.assertEqual(len(asked), 1)
        return {"cmd": {"id": ctrl.ctrl_id, "c": "F0"}}

    def test_the_fires_stay_when_a_controller_of_another_module_comes(self):
        ctrl = self._new_ctrl(95)
        self._answers(ctrl, hw_version="18")
        fire = self._reports(ctrl, 20, 1, "0042000000")
        with patch.object(
            self.env.registry["hr.rfid.command"],
            "_is_a_controller_of_another_module",
            lambda *args: True,
        ):
            self._answers(ctrl, hw_version="6", serial_number=4321, readers=2, mode=1)
        self.assertEqual(fire.exists().event_action, "fire")

    def test_a_fire_by_a_wrong_clock_is_a_fire(self):
        ctrl = self._new_ctrl(94, hw_version="18")
        rows = self._reports(ctrl, 20, 1, "0042000000", clock="99:99:99")
        self.assertIn("fire", rows.mapped("event_action"))
        self.assertTrue(
            rows.filtered(lambda row: "clock" in (row.error_description or ""))
        )

    def test_the_siren_of_a_controller_whose_place_it_took_stays_a_siren(self):
        ctrl = self._new_ctrl(86, hw_version="11", serial_number="77")
        row = self._reports(ctrl, 20, 1, "0000000000")
        self._answers(ctrl, hw_version="18")
        self.assertEqual(row.event_action, "20")
        fire = self._reports(ctrl, 20, 1, "0042000000", clock="10:20:00")
        self._answers_to(self._waiting(ctrl), hw_version="18")
        self.assertEqual(fire.event_action, "fire")
        self.assertEqual(row.event_action, "20")

    def test_the_ones_of_before_are_asked_what_they_are(self):
        nameless = self._new_ctrl(87, not_managed=True)
        surveyed = self._new_ctrl(88, not_managed=True, hw_version="18")
        run_post_migration(self.env, "19.0.2.38.34", "19.0.2.38.33")
        waits = self.env["hr.rfid.command"].search(
            [("status", "=", "Wait"), ("cmd", "=", "F0")]
        )
        self.assertIn(nameless, waits.controller_id)
        self.assertNotIn(surveyed, waits.controller_id)

    def test_one_with_doors_in_its_place_is_managed(self):
        ctrl = self._new_ctrl(74)
        self._answers(ctrl)
        self.assertTrue(ctrl.not_managed)
        self._answers(
            ctrl,
            hw_version="6",
            serial_number=4321,
            readers=2,
            mode=1,
            time_schedules=15,
            io_table_lines=28,
            max_cards_count=1526,
            max_events_count=3056,
        )
        self.assertFalse(ctrl.not_managed or ctrl.not_managed_type)
        self.assertTrue(ctrl.door_ids)
        self.assertEqual(ctrl.synchronize_clock_cmd().cmd, "D7")

    def test_what_waited_for_it_does_not_go_out(self):
        ctrl = self._new_ctrl(75)
        ctrl.read_controller_information_cmd()
        waits = ctrl.synchronize_clock_cmd()
        self._answers(ctrl)
        self.assertFalse(waits.exists())
        self.assertEqual(self._hearbeat(ctrl.webstack_id), {})

    def test_an_emergency_that_waited_for_it_is_told_of(self):
        """Nobody goes on believing that its doors are open."""
        ctrl = self._new_ctrl(79)
        group = self.env["hr.rfid.ctrl.emergency.group"].create(
            {"name": "Building", "controller_ids": [Command.link(ctrl.id)]}
        )
        asked = self._asked(ctrl)
        group.emergency_on()
        self.assertTrue(ctrl.emergency_not_confirmed)
        self.assertEqual(self._answers_to(asked), {})
        self.assertFalse(ctrl.emergency_not_confirmed)
        self.assertFalse(ctrl._emergency_on_its_way())
        self.assertFalse(group.can_switch_off)
        self.assertTrue(
            self._told(ctrl).filtered(
                lambda told: "open them on site" in (told.error_description or "")
            )
        )

    def test_an_emergency_that_fails_after_that_does_not_stay_waiting(self):
        ctrl = self._new_ctrl(82)
        ctrl._switch_the_emergency(1)
        order = ctrl._emergency_on_its_way()
        order.status = "Process"
        ctrl._stop_managing()
        ctrl._emergency_was_not_switched(order)
        self.assertFalse(ctrl.emergency_not_confirmed)
        self.assertFalse(
            ctrl._get_input_state(polimex.EMERGENCY_FROM_ODOO_INPUT),
        )

    def test_the_nameless_of_before_are_asked_once_more(self):
        refused, silent, managed = (
            self._new_ctrl(76),
            self._new_ctrl(77),
            self._new_ctrl(78, hw_version="11", serial_number="79"),
        )
        Commands = self.env["hr.rfid.command"].with_context(ws_no_publish=True)
        for ctrl, error in ((refused, "31"), (silent, "20"), (managed, "31")):
            Commands.create(
                {
                    "webstack_id": ctrl.webstack_id.id,
                    "controller_id": ctrl.id,
                    "cmd": "F0",
                    "status": "Failure",
                    "error": error,
                }
            )
        # Asked more than two weeks ago: its command is not kept any more.
        long_ago = self._new_ctrl(80)
        surveyed = self._new_ctrl(81, hw_version="18", serial_number="80")
        waits_for_it = Commands.create(
            {
                "webstack_id": surveyed.webstack_id.id,
                "controller_id": surveyed.id,
                "cmd": "D7",
            }
        )
        run_post_migration(self.env, "19.0.2.38.15", "19.0.2.38.14")
        waits = Commands.search([("status", "=", "Wait"), ("cmd", "=", "F0")])
        self.assertIn(refused, waits.controller_id)
        self.assertIn(long_ago, waits.controller_id)
        self.assertFalse((silent | managed | surveyed) & waits.controller_id)
        self.assertTrue(surveyed.not_managed)
        self.assertFalse(waits_for_it.exists())
        self.assertFalse(
            (managed | refused | silent | long_ago).filtered("not_managed")
        )

    def test_one_of_these_types_with_readers_is_set_up_as_before(self):
        ctrl = self._new_ctrl(72)
        self._answers(ctrl, hw_version="23", readers=2, mode=1)
        self.assertEqual(ctrl.hw_version, "23")
        self.assertFalse(ctrl.not_managed)

    def test_it_is_called_by_its_name_and_left_alone(self):
        for number, hw_version in enumerate(("18", "23", "24", "26", "34", "35"), 60):
            with self.subTest(hw_version):
                ctrl = self._new_ctrl(number)
                self.assertEqual(self._answers(ctrl, hw_version=hw_version), {})
                self.assertIn(ctrl.get_ctrl_model_name(hw_version), ctrl.name)
                self.assertIn("1234", ctrl.name)
                ctrl.name = "Boiler room"
                self.assertEqual(self._answers(ctrl, hw_version=hw_version), {})
                self.assertEqual(ctrl.name, "Boiler room")
                # What goes to every controller by itself passes it by.
                self.env["hr.rfid.command"]._sync_clocks()
                ctrl.webstack_id.tz = (
                    "Europe/Rome"
                    if ctrl.webstack_id.tz != "Europe/Rome"
                    else "Europe/Sofia"
                )
                self.assertFalse(ctrl.door_ids | ctrl.reader_ids.door_ids)
                self.assertFalse(ctrl.hw_version)
                told = self._told(ctrl)
                self.assertEqual(len(told), 1)
                self.assertIn("720", told.error_description)
                command = self.env["hr.rfid.command"].search(
                    [("controller_id", "=", ctrl.id)]
                )
                self.assertEqual(set(command.mapped("cmd")), {"F0"})
                self.assertEqual(set(command.mapped("status")), {"Success"})

    def test_a_schedule_it_reports_is_never_refused(self):
        """It says it has three, and works by the fifth: that is what it does."""
        ctrl = self._new_ctrl(
            73,
            hw_version="11",
            serial_number="78",
            mode=1,
            outputs=8,
            time_schedules=3,
        )
        fifth = self.env["hr.rfid.time.schedule"].search([("number", "=", 5)], limit=1)
        if not fifth:
            fifth = fifth.create({"name": "Fifth", "number": 5})
        ctrl.read_outputs_ts_cmd()
        asked = self._hearbeat(ctrl.webstack_id)
        self.assertEqual(asked["cmd"]["c"], "FF")
        self._send_cmd_response(asked, "0500000000000000")
        self.assertEqual(ctrl.output_ts_ids.time_schedule_id, fifth)
        commands = self.env["hr.rfid.command"].search([("controller_id", "=", ctrl.id)])
        self.assertEqual(commands.mapped("cmd"), ["FF"])
        self.assertEqual(commands.status, "Success")
