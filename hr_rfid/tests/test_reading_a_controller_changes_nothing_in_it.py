# Part of Polimex Modules. See LICENSE file for full copyright and licensing details.
"""What is read from a controller is shown, and nothing is written back.

The settings of the alarm lines (B0) and the schedules of the outputs (FF) are
read from the controller. The reading used to be answered with a writing: the
controller that kept a record of every sensor had it switched off by Odoo
looking at it.

What is promised:

- the value in the controller is the value on the screen;
- a reading sends nothing, and a change made meanwhile is not lost to it;
- a change of one setting sends the others as they are;
- an output has one schedule, of the company that owns the module.
"""

from odoo.tests.common import TransactionCase, tagged
from odoo.tools import mute_logger

ICON115_HW = "11"
ICON180_HW = "10"
SENSOR_EVENTS = 0x10


@tagged("post_install", "-at_install", "rfid", "rfid_reading")
class TestReadingAControllerChangesNothingInIt(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.Command = cls.env["hr.rfid.command"]
        cls.module = cls.env["hr.rfid.webstack"].create(
            {
                "name": "Reading WS",
                "serial": "234812",
                "key": "A1B2",
                "tz": "Europe/Sofia",
            }
        )
        cls.ctrl = cls._ctrl(21, ICON180_HW, 4)

    @classmethod
    def _ctrl(cls, number, hw_version, alarm_lines):
        ctrl = cls.env["hr.rfid.ctrl"].create(
            {
                "name": "Controller %s" % number,
                "ctrl_id": number,
                "webstack_id": cls.module.id,
                "hw_version": hw_version,
                "sw_version": "746",
                "mode": 1,
                "outputs": 8,
                "time_schedules": 15,
                "alarm_lines": alarm_lines,
            }
        )
        cls.env["hr.rfid.ctrl.alarm"].create(
            [
                {
                    "name": "Line %s" % (i + 1),
                    "line_number": i + 1,
                    "controller_id": ctrl.id,
                    "control_output": 11 + i,
                }
                for i in range(alarm_lines)
            ]
        )
        return ctrl

    def _reads(self, cmd, data, ctrl=None, cmd_data="01"):
        """The controller answers the reading that was asked."""
        ctrl = ctrl or self.ctrl
        command = self.Command.search(
            [
                ("controller_id", "=", ctrl.id),
                ("cmd", "=", cmd),
                ("cmd_data", "=", cmd_data),
                ("status", "=", "Wait"),
            ]
        ) or self.Command.create(
            {
                "webstack_id": self.module.id,
                "controller_id": ctrl.id,
                "cmd": cmd,
                "cmd_data": cmd_data,
            }
        )
        command.status = "Process"
        self.module.parse_response(
            {"response": {"id": ctrl.ctrl_id, "c": cmd, "d": data, "e": 0}},
            direct_cmd=True,
            command=command,
        )
        self.assertEqual(command.status, "Success")

    def _waiting(self, cmd, ctrl=None):
        return self.Command.search(
            [
                ("controller_id", "=", (ctrl or self.ctrl).id),
                ("cmd", "=", cmd),
                ("status", "=", "Wait"),
            ],
            order="id",
        ).mapped("cmd_data")

    # ------------------------------------------------------------------
    # Alarm lines
    # ------------------------------------------------------------------
    def test_a_controller_that_records_every_sensor_is_shown_so_and_stays_so(self):
        self._reads("B0", "0100001F")

        self.assertTrue(self.ctrl.alarm_sensor_events)
        self.assertFalse(self._waiting("B0"), "a reading writes nothing")
        self.assertFalse(self._waiting("B3"))

        self._reads("B0", "0100000F")
        self.assertFalse(self.ctrl.alarm_sensor_events)
        self.assertFalse(self._waiting("B0"))

    def test_every_line_is_shown_as_the_controller_keeps_it(self):
        """Bits of the readers and the door contacts say "not used" (RF180_749_1:18205)."""
        self._reads("B0", "0101020C")

        lines = self.ctrl.alarm_line_ids
        self.assertEqual(lines.mapped("enableAC"), [False, True, True, True])
        self.assertEqual(lines.mapped("enableDC"), [True, False, True, True])
        self.assertEqual(lines.mapped("enabled"), [False, False, True, True])

    def test_what_was_read_before_is_shown_again(self):
        """The same answer as the last one is an answer too: the screen may have
        been changed since by a writing the controller refused."""
        self._reads("B0", "0100000F")
        self.ctrl.alarm_line_ids[0].enabled = False
        self.Command.search([("controller_id", "=", self.ctrl.id)]).status = "Failure"

        self._reads("B0", "0100000F")

        self.assertTrue(self.ctrl.alarm_line_ids[0].enabled)

    def test_a_controller_never_read_with_all_in_use_is_shown_so(self):
        self._reads("B0", "01000000")

        self.assertEqual(self.ctrl.alarm_line_ids.mapped("enableAC"), [True] * 4)
        self.assertEqual(self.ctrl.alarm_line_ids.mapped("enabled"), [False] * 4)

    def test_a_change_still_on_its_way_is_not_lost_to_the_reading(self):
        self.ctrl.read_alarm_lines_setup()
        self.ctrl.alarm_line_ids[0].enabled = True
        asked = self._waiting("B0")[-1]

        self._reads("B0", "01000000")

        self.assertTrue(self.ctrl.alarm_line_ids[0].enabled)
        self.assertEqual(self._waiting("B0"), [asked])

    def test_a_change_of_one_line_leaves_the_record_of_every_sensor_on(self):
        self._reads("B0", "0100001F")

        self.ctrl.alarm_line_ids[3].enabled = False

        self.assertEqual(self._waiting("B0"), ["00000017"])

    def test_the_person_switches_the_record_of_every_sensor(self):
        self._reads("B0", "0100000F")
        self.ctrl.alarm_sensor_events = True
        self.assertEqual(self._waiting("B0"), ["0000001F"])

        self.ctrl.alarm_sensor_events = False
        self.assertEqual(self._waiting("B0")[-1], "0000000F")

    def test_two_controllers_are_shown_each_with_its_own_lines(self):
        one_line = self._ctrl(22, ICON115_HW, 1)
        both = one_line | self.ctrl
        both.with_context(from_controller=True).write({"alarm_lines_setup": "00000F"})

        both.update_alarm_lines_setup()

        self.assertEqual(one_line.alarm_line_ids.mapped("enabled"), [True])
        self.assertEqual(self.ctrl.alarm_line_ids.mapped("enabled"), [True] * 4)

    # ------------------------------------------------------------------
    # Schedules of the outputs
    # ------------------------------------------------------------------
    def _schedule(self, company, number):
        found = self.env["hr.rfid.time.schedule"].search(
            [("number", "=", number), ("company_id", "=", company.id)], limit=1
        )
        return found or self.env["hr.rfid.time.schedule"].create(
            {"name": "Schedule", "number": number, "company_id": company.id}
        )

    def _outputs(self):
        return {
            row.output_number: row.time_schedule_id for row in self.ctrl.output_ts_ids
        }

    def test_the_schedule_of_an_output_is_of_the_company_of_the_module(self):
        """Every company has a schedule number 3."""
        second = self.env["res.company"].create({"name": "Second Company"})
        self.module.company_id = second
        own = self._schedule(second, 3)
        self._schedule(self.env.company, 3)

        self._reads("FF", "0003000000000000", cmd_data="")

        self.assertEqual(self._outputs(), {2: own})
        self.assertFalse(self._waiting("DF"), "a reading writes nothing")

    def test_a_schedule_shared_by_all_companies_is_found(self):
        self._schedule(self.module.company_id, 9).number = 90  # none may be deleted
        shared = self.env["hr.rfid.time.schedule"].create(
            {"name": "Shared", "number": 9, "company_id": False}
        )

        self._reads("FF", "0900000000000000", cmd_data="")

        self.assertEqual(self._outputs(), {1: shared})

    def test_its_own_schedule_goes_before_a_shared_one(self):
        own = self._schedule(self.module.company_id, 3)
        self.env["hr.rfid.time.schedule"].create(
            {"name": "Shared", "number": 3, "company_id": False}
        )

        self._reads("FF", "0300000000000000", cmd_data="")

        self.assertEqual(self._outputs(), {1: own})

    def test_read_again_an_output_still_has_one_schedule(self):
        company = self.module.company_id
        self._reads("FF", "0003000000000000", cmd_data="")
        self._reads("FF", "0003000000000000", cmd_data="")
        self.assertEqual(self._outputs(), {2: self._schedule(company, 3)})

        self._reads("FF", "0004050000000000", cmd_data="")

        self.assertEqual(
            self._outputs(),
            {2: self._schedule(company, 4), 3: self._schedule(company, 5)},
        )
        self.assertEqual(len(self.ctrl.output_ts_ids), 2)
        self.assertFalse(self._waiting("DF"))

    def test_an_output_without_a_schedule_in_the_controller_is_shown_so(self):
        """0 is "by no schedule": the row that names one is not true any more."""
        self._reads("FF", "0003050000000000", cmd_data="")
        self._reads("FF", "0000050000000000", cmd_data="")

        self.assertEqual(
            self._outputs(), {3: self._schedule(self.module.company_id, 5)}
        )
        self.assertFalse(self._waiting("DF"))

    def test_a_schedule_just_chosen_is_not_lost_to_the_reading(self):
        company = self.module.company_id
        self._reads("FF", "0003000000000000", cmd_data="")
        self.ctrl.output_ts_ids = [
            (
                1,
                self.ctrl.output_ts_ids.id,
                {"time_schedule_id": self._schedule(company, 4).id},
            )
        ]
        self.assertEqual(self._waiting("DF"), ["0004000000000000"])

        self._reads("FF", "0003000000000000", cmd_data="")

        self.assertEqual(self._outputs(), {2: self._schedule(company, 4)})

    def test_a_schedule_odoo_does_not_have_leaves_the_others_read(self):
        company = self.module.company_id
        self._schedule(company, 6).number = 90

        with self.assertLogs("odoo.addons.hr_rfid.models.hr_rfid_webstack", "ERROR"):
            self._reads("FF", "0603000000000000", cmd_data="")

        self.assertEqual(self._outputs(), {2: self._schedule(company, 3)})

    def test_a_schedule_odoo_does_not_have_is_told_where_the_operator_looks(self):
        """The output goes by schedule 5 and the screen still shows number 2."""
        company = self.module.company_id
        self._schedule(company, 5).number = 90
        self._reads("FF", "0200000000000000", cmd_data="")
        events = self.env["hr.rfid.event.system"]
        about = [("controller_id", "=", self.ctrl.id)]
        before = events.search(about)

        with mute_logger("odoo.addons.hr_rfid.models.hr_rfid_webstack"):
            self._reads("FF", "0500000000000000", cmd_data="")

        told = (events.search(about) - before).error_description
        self.assertIn("Output 1", told)
        self.assertIn("number 5", told)
        self.assertIn("Create", told)
        self.assertFalse(self._waiting("DF"), "a reading writes nothing")
