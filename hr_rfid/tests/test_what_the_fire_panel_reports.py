# Copyright 2026 Polimex Holding Ltd.
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
"""The fire panel gives the numbers of the events a meaning of its own: a fire
is not a siren and a lost mains power is not an unknown plate."""

from odoo.tests import Form, TransactionCase, tagged

from odoo.addons.hr_rfid.tests.hardware import one_door


@tagged("post_install", "-at_install", "rfid", "rfid_events")
class TestWhatTheFirePanelReports(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        door = one_door(cls.env, "Hall", 7341, 1)[0]
        cls.door_controller = door.controller_id
        cls.module = cls.door_controller.webstack_id
        cls.panel = cls.env["hr.rfid.ctrl"].create(
            {
                "name": "Fire panel",
                "ctrl_id": 9,
                "webstack_id": cls.module.id,
                "hw_version": "18",
            }
        )

    def _reports(
        self, number, reader, state, controller=None, clock="10:00:00", status=200
    ):
        """The rows this report of the panel adds."""
        rows = self.env["hr.rfid.event.system"]
        before = rows.search([])
        event = {
            "bos": 1,
            "tos": 1,
            "card": "0000000000",
            "cmd": "FA",
            "date": "12.15.26",  # month first, as this module writes it
            "day": 2,
            "dt": "" if state is None else f"00{state:02X}0000000000",
            "err": 0,
            "event_n": number,
            "id": (controller or self.panel).ctrl_id,
            "reader": reader,
            "time": clock,
        }
        reply = self.module._hw_parse_event(
            {"convertor": self.module.serial, "event": event}
        )
        self.assertEqual(reply["status"], status)
        return rows.search([]) - before

    def test_each_report_says_what_happened(self):
        for number, reader, state, kind, said in (
            (20, 2, 0x42, "fire", "Fire alarm on line 2"),
            (
                20,
                3,
                0x50,
                "fire",
                "Fire alarm on line 3: a short circuit to the shield of the cable",
            ),
            (40, 2, 0x42, "fire_line", "Line 2: fire alarm"),
            (40, 2, 0x44, "fire_line", "Line 2: normal"),
            (40, 4, 0x48, "fire_fault", "Line 4: broken wire"),
            (40, 1, 0x41, "fire_fault", "Line 1: short circuit"),
            (
                40,
                1,
                0x50,
                "fire_fault",
                "Line 1: short circuit to the shield of the cable",
            ),
            (40, 1, 0x40, "fire_line", "Line 1: 0x40"),
            (31, 1, 5, "fire_command", "Switched on by a command: Siren"),
            (
                31,
                4,
                0,
                "fire_command",
                "Switched off by a command: Muting of the siren",
            ),
            (31, 2, 1, "fire_command", "Switched on by a command: Relay"),
            (31, 3, 1, "fire_command", "Switched on by a command: Programmable output"),
            (
                31,
                5,
                1,
                "fire_command",
                "Switched on by a command: Muting of the buzzer",
            ),
            (31, 7, 0, "fire_command", "Switched off by a command: 0x07"),
            (39, 1, 0, "fire_fault", "The mains power is lost"),
            (39, 1, 1, "fire_supply", "The mains power is back"),
            (39, 2, 0, "fire_fault", "The battery is disconnected or discharged"),
            (39, 3, 0, "fire_fault", "The battery failed the test"),
            (39, 3, 1, "fire_supply", "The battery passed the test"),
            (39, 4, 0, "fire_fault", "The 24 V supply is low"),
            (39, 2, 1, "fire_supply", "The battery is connected"),
            (39, 4, 1, "fire_supply", "The 24 V supply is normal"),
            (39, 6, 0, "fire_fault", "The internal supply is lost"),
            (39, 5, 2, "fire_supply", "The line of the siren changed: 0x02"),
            (39, 6, 1, "fire_supply", "The internal supply is back"),
            (39, 7, 1, "fire_supply", "The power supply changed: 7, 0x01"),
        ):
            with self.subTest(number=number, reader=reader, state=state):
                row = self._reports(number, reader, state)
                self.assertEqual(
                    (row.event_action, row.error_description), (kind, said)
                )
                self.assertEqual(row.controller_id, self.panel)
                self.assertEqual(row.siren, kind == "fire")
        self.assertFalse(self.panel.siren_state)

    def test_the_battery_test_at_the_start_is_not_judged(self):
        """The firmware writes that one result the other way round."""
        self.assertEqual(self._reports(30, 0, 0, clock="09:59:30").event_action, "30")
        self.assertEqual(
            self._reports(39, 3, 0).error_description,
            "The battery was tested at the start of the panel",
        )
        self.assertEqual(
            self._reports(39, 2, 1).error_description,
            "The battery is not measured yet: the panel has just started",
        )
        self.assertEqual(
            self._reports(39, 3, 0, clock="10:00:31").error_description,
            "The battery failed the test",
        )

    def test_the_other_controllers_mean_what_they_meant(self):
        for number, kind in ((20, "20"), (31, "31"), (39, "39"), (40, "0")):
            with self.subTest(number=number):
                row = self._reports(number, 1, 0, controller=self.door_controller)
                self.assertEqual(row.event_action, kind)

    def test_a_fire_is_read_by_its_name(self):
        row = self._reports(20, 2, 0x42)
        self.assertEqual(
            row.with_context(lang="en_US").name, "Fire Alarm on Hall WS/Fire panel"
        )
        with Form(row) as form:
            self.assertEqual(form.event_action, "fire")
            self.assertEqual(form.error_description, "Fire alarm on line 2")

    def test_the_power_lost_twice_in_a_minute_is_two_rows(self):
        """What stands on top is how it is now. Also when the reports themselves
        are not kept and the rows differ by their time only."""
        self.env["ir.config_parameter"].sudo().set_param(
            "hr_rfid.save_webstack_communications", False
        )
        for state, clock in ((0, "10:00:00"), (1, "10:00:20"), (0, "10:00:40")):
            row = self._reports(39, 1, state, clock=clock)
            self.assertEqual(len(row), 1)
        self.assertEqual(row.error_description, "The mains power is lost")

    def test_a_fire_whose_state_is_not_readable_is_a_fire(self):
        """Nor is a lost supply an unknown plate. An old module does not send the
        reader byte, which comes as 0. The report is kept to be looked at."""
        self.env["ir.config_parameter"].sudo().set_param(
            "hr_rfid.save_webstack_communications", False
        )
        for number, reader, state, kind, said in (
            (20, 2, None, "fire", "Fire alarm, the module does not say on which line"),
            (20, 0, 0x42, "fire", "Fire alarm, the module does not say on which line"),
            (31, 1, None, "fire_fault", "does not say of what"),
            (39, 0, 0, "fire_fault", "does not say of what"),
            (40, 1, None, "fire_fault", "does not say of what"),
        ):
            with (
                self.subTest(number=number, reader=reader),
                self.assertLogs("odoo.addons.hr_rfid.models.hr_rfid_ctrl", "WARNING"),
            ):
                row = self._reports(number, reader, state)
                self.assertEqual((row.event_action, row.siren), (kind, kind == "fire"))
                self.assertIn(said, row.error_description)
                self.assertIn(f'"event_n": {number}', row.input_js)

    def test_the_first_report_of_an_unknown_controller_waits(self):
        """Read before the panel says what it is, a fire was kept as a siren."""
        self.panel.hw_version = False
        self.module.version = "2.00"
        row = self._reports(20, 2, 0x42, status=400)
        self.assertIn("It is not known yet", row.error_description)

    def test_a_report_of_no_controller_is_not_asked_for_again(self):
        """Address 0 is nobody: told to keep it, the module would repeat it for ever."""
        nobody = self.env["hr.rfid.ctrl"].new({"ctrl_id": 0})
        self._reports(20, 1, 0x42, controller=nobody)

    def test_a_zone_does_not_offer_what_it_cannot_notify_about(self):
        offered = dict(
            self.env["hr.rfid.notification"]._fields["system_event"].selection
        )
        self.assertFalse([kind for kind in offered if kind.startswith("fire")])
        self.assertLessEqual({"19", "20", "25", "26", "30", "99"}, offered.keys())
