# Copyright 2026 Polimex Holding Ltd.
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
"""The Holiday row of a time schedule.

A shop opens its staff door 08:00-18:00 on working days and 10:00-14:00 on
public holidays. The controllers hold the hours and the list of the days; the
days are the public holidays the company keeps in Odoo anyway.
"""

from datetime import datetime
from unittest.mock import patch

import freezegun
from freezegun import freeze_time

from odoo.tests.common import HttpCase, new_test_user, tagged

from .controller import RFIDController

WORKING_DAY = "0800180000000000" + "0" * 16
SHORT_DAY = "1000140000000000" + "0" * 16
CLOSED = "0" * 32
WEEK = WORKING_DAY * 5 + CLOSED * 2


@tagged("standard", "post_install", "-at_install", "rfid", "rfid_schedules")
@freeze_time("2026-03-01 09:00:00")
class TestPublicHolidaysHaveTheirOwnHours(RFIDController, HttpCase):
    _registry_readonly_enabled = False

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env = cls.env(context=dict(cls.env.context, rfid_only_queue=True))
        cls.company = cls.env["res.company"].browse(cls.test_company_id)
        cls.company.tz = "Europe/Sofia"
        cls.env["resource.calendar.leaves"].search(
            [("resource_id", "=", False)]
        ).unlink()
        cls.schedule = cls.env["hr.rfid.time.schedule"].search(
            [("company_id", "=", cls.company.id), ("number", "=", 2)]
        )
        cls.schedule.ts_data = "02" + WEEK + SHORT_DAY + "00"

    def setUp(self):
        super().setUp()
        self._add_iCon130()
        self.ctrl = self.c_130.with_context(rfid_only_queue=True)
        self.commands = self.env["hr.rfid.command"]
        self.commands.search([]).unlink()

    def _holiday(self, begins, company=None, ends=None, **more):
        """The whole day in Sofia (+2 in winter), as the screen fills it."""
        company = company or self.company
        holiday = (
            self.env["resource.calendar.leaves"]
            .with_company(company)
            .create(
                {
                    "name": "Holiday",
                    "company_id": company.id,
                    "date_from": f"{begins} 00:00:00",
                    "date_to": f"{ends or begins} 21:59:59",
                    **more,
                }
            )
        )
        # Without Time Off core works its company out again when it is saved,
        # by the company one works in then: saved here, as a screen saves it.
        holiday.flush_recordset()
        return holiday

    def _sent(self, cmd):
        return self.commands.search(
            [("controller_id", "=", self.ctrl.id), ("cmd", "=", cmd)], order="id"
        ).mapped("cmd_data")

    def _delivered(self):
        self.commands.search([]).write({"status": "Success"})

    def _hours_from_the_screen(self, hours):
        """Save in the window behind "Details", (day, number): (from, to)."""
        window = (
            self.env["hr.rfid.ctrl.ts.week.wiz"]
            .with_context(active_id=self.schedule.id)
            .create({})
        )
        for line in window.interval_ids:
            line.write(
                dict(
                    zip(
                        ("begin", "end"),
                        hours.get((line.day_number, line.number), (0, 0)),
                        strict=True,
                    )
                )
            )
        window.save_ts()

    def test_the_controller_gets_the_days_and_goes_by_them(self):
        self._holiday("2026-03-03")
        self._holiday("2026-12-24", ends="2026-12-26")
        self.ctrl.write_ts_id(self.schedule)
        self.assertEqual(self._sent("D3"), ["02" + WEEK + SHORT_DAY + "00"])
        self.assertFalse(self._sent("D4"), "nobody asked for hours on holidays")

        self.schedule.use_holidays = True

        # 3 March, 24, 25 and 26 December: day and month as plain numbers.
        self.assertEqual(self._sent("D4"), ["08" + "0303241225122612" + "0" * 112])
        self.assertEqual(self._sent("D3")[-1], "02" + WEEK + SHORT_DAY + "08")
        self.assertEqual(self.schedule.public_holidays_count, 4)

    def test_switched_off_a_holiday_is_a_day_like_any_other(self):
        self._holiday("2026-03-03")
        self.schedule.use_holidays = True
        self.ctrl.write_ts_id(self.schedule)
        self._delivered()

        self.schedule.use_holidays = False

        self.assertEqual(self._sent("D3")[-1], "02" + WEEK + SHORT_DAY + "00")
        self.assertTrue(self.schedule._lets_in_at(datetime(2026, 3, 3, 9, 0)))

    def test_the_answer_of_odoo_is_the_answer_of_the_controller(self):
        """An external database controller asks Odoo about every card."""
        self._holiday("2026-03-03")
        self.schedule.use_holidays = True

        for hour, on_a_holiday, on_a_tuesday in (
            (9, False, True),
            (11, True, True),
            (15, False, True),
        ):
            with self.subTest(hour=hour):
                self.assertEqual(
                    self.schedule._lets_in_at(datetime(2026, 3, 3, hour)), on_a_holiday
                )
                self.assertEqual(
                    self.schedule._lets_in_at(datetime(2026, 3, 10, hour)), on_a_tuesday
                )

    def _asked_to_run(self, change):
        """Whether ``change`` makes the job of the holidays run now."""
        job = self.env.ref("hr_rfid.hr_rfid_write_holidays_cron")
        # A copy made for tests has its jobs switched off.
        job.active = True
        triggers = self.env["ir.cron.trigger"]
        triggers.search([("cron_id", "=", job.id)]).unlink()
        change()
        return bool(triggers.search_count([("cron_id", "=", job.id)]))

    def _the_job_runs(self):
        self._delivered()
        before = len(self._sent("D4"))
        self.env["hr.rfid.ctrl"]._cron_write_holidays()
        return self._sent("D4")[before:]

    def test_a_holiday_entered_later_goes_out_by_itself(self):
        self.assertFalse(
            self._asked_to_run(lambda: self._holiday("2026-03-03")),
            "no schedule has its own hours on holidays",
        )
        self.schedule.use_holidays = True
        self.ctrl.write_ts_id(self.schedule)
        self._delivered()

        self.assertTrue(self._asked_to_run(lambda: self._holiday("2026-04-10")))
        self.assertEqual(self._the_job_runs(), ["08" + "03031004" + "0" * 120])
        self.assertFalse(self._the_job_runs(), "nothing changed")

    def test_a_holiday_moved_taken_from_everybody_or_deleted(self):
        moved = self._holiday("2026-04-10")
        personal = self._holiday("2026-05-06")
        deleted = self._holiday("2026-05-24")
        resource = self.env["resource.resource"].create(
            {"name": "One person", "company_id": self.company.id}
        )
        self.schedule.use_holidays = True
        self.ctrl.write_ts_id(self.schedule)

        for change, sent in (
            (
                lambda: moved.write(
                    {
                        "date_from": "2026-04-13 00:00:00",
                        "date_to": "2026-04-13 20:59:59",
                    }
                ),
                "130406052405",
            ),
            (lambda: personal.write({"resource_id": resource.id}), "13042405"),
            (deleted.unlink, "1304"),
        ):
            with self.subTest(sent=sent):
                self.assertTrue(self._asked_to_run(change))
                self.assertEqual(self._the_job_runs(), ["08" + sent.ljust(128, "0")])

    def test_days_that_did_not_reach_the_controller_go_again(self):
        self._holiday("2026-03-03")
        self.schedule.use_holidays = True
        self.ctrl.write_ts_id(self.schedule)
        self.commands.search([("cmd", "=", "D3")]).status = "Success"
        lost = self.commands.search([("cmd", "=", "D4")])

        lost.status = "Failure"

        self.assertEqual(self.schedule.controllers_that_did_not_take_it, self.ctrl.name)
        self.assertEqual(self._the_job_runs(), ["08" + "0303" + "0" * 124])
        self.assertFalse(self.schedule.controllers_that_did_not_take_it)

    def test_a_schedule_that_did_not_reach_the_controller_goes_again(self):
        self._holiday("2026-03-03")
        self.schedule.use_holidays = True
        self.ctrl.write_ts_id(self.schedule)
        self.commands.search([("cmd", "in", ("D3", "D4"))]).write({"status": "Failure"})
        before = len(self._sent("D3"))

        self.assertEqual(self._the_job_runs(), ["08" + "0303" + "0" * 124])

        self.assertEqual(self._sent("D3")[before:], ["02" + WEEK + SHORT_DAY + "08"])

    def test_a_switch_turned_off_that_did_not_reach_the_controller(self):
        """The controller still closes the door on the holidays it knows."""
        self._holiday("2026-03-03")
        self.schedule.use_holidays = True
        self.ctrl.write_ts_id(self.schedule)
        self._delivered()
        self.schedule.use_holidays = False
        self.commands.search(
            [("cmd", "=", "D3")], order="id desc", limit=1
        ).status = "Failure"
        before = len(self._sent("D3"))

        self._the_job_runs()

        self.assertEqual(self._sent("D3")[before:], ["02" + WEEK + SHORT_DAY + "00"])
        self._the_job_runs()
        self.assertEqual(len(self._sent("D3")), before + 1, "once is enough")

    def test_a_schedule_lost_where_nobody_uses_the_holidays(self):
        self.ctrl.write_ts_id(self.schedule)
        self.commands.search([("cmd", "=", "D3")]).status = "Failure"

        self.assertFalse(self._the_job_runs())
        self.assertFalse(self.schedule.controllers_that_did_not_take_it)

    def test_a_refusal_heard_at_once(self):
        """A module Odoo reaches itself: the answer comes within the call."""
        self._holiday("2026-03-03")
        webstack = self.ctrl.webstack_id
        webstack.write({"behind_nat": False, "last_ip": "10.0.0.5"})
        refused = []

        def refuse(module, cmd, retry=0):
            refused.append(cmd["cmd"]["c"])
            return {
                "convertor": webstack.serial,
                "response": {
                    "id": self.ctrl.ctrl_id,
                    "c": cmd["cmd"]["c"],
                    "e": 4 if cmd["cmd"]["c"] == "D4" else 0,
                    "d": "",
                },
            }

        self.schedule.use_holidays = True
        with patch.object(type(webstack), "_execute_direct_cmd", refuse):
            self.ctrl.with_context(rfid_only_queue=False).write_ts_id(self.schedule)

        self.assertEqual(refused, ["D4", "D3"])
        self.assertEqual(self.commands.search([("cmd", "=", "D4")]).status, "Failure")
        self.assertEqual(self.ctrl.holidays_written, "?")
        self.assertEqual(self._the_job_runs(), ["08" + "0303" + "0" * 124])

    def test_another_controller_in_its_place_gets_the_days(self):
        self._holiday("2026-03-03")
        self.schedule.use_holidays = True
        self.ctrl.write_ts_id(self.schedule)
        self._delivered()
        self.assertFalse(self._the_job_runs())

        self.ctrl.read_controller_information_cmd()
        command = self.commands.search(
            [("controller_id", "=", self.ctrl.id), ("cmd", "=", "F0")],
            order="id desc",
            limit=1,
        )
        information = self.default_F0[int(self.ctrl.hw_version)]
        command.parse_f0_response(
            {"response": {"d": information[:4] + "09090909" + information[12:]}}
        )

        self.assertEqual(self._the_job_runs(), ["08" + "0303" + "0" * 124])

    def test_a_controller_that_keeps_no_holidays(self):
        self._add_iCon50()
        small = self.c_50.with_context(rfid_only_queue=True)
        small.hw_version = "12"
        self._delivered()
        self._holiday("2026-03-03")
        self.schedule.use_holidays = True

        small.write_ts_id(self.schedule)
        self.env["hr.rfid.ctrl"]._cron_write_holidays()

        sent = self.commands.search(
            [("controller_id", "=", small.id), ("cmd", "in", ("D3", "D4"))]
        )
        self.assertEqual(sent.mapped("cmd_data"), ["02" + WEEK + SHORT_DAY + "00"])
        self.assertEqual(self.schedule.controllers_without_holidays, small.name)

    def test_each_company_has_its_own_days(self):
        self._add_iCon110()
        theirs = self.c_110.with_context(rfid_only_queue=True)
        another = self.env["res.company"].create({"name": "Another company"})
        module = self.ctrl.webstack_id.copy(
            {"serial": "777777", "company_id": another.id}
        )
        theirs.webstack_id = module
        schedule = self.env["hr.rfid.time.schedule"].search(
            [("company_id", "=", another.id), ("number", "=", 2)]
        )
        self._holiday("2026-03-03")
        self._holiday("2026-04-10", another)
        (self.schedule | schedule).use_holidays = True
        self.ctrl.write_ts_id(self.schedule)
        theirs.write_ts_id(schedule)
        self._delivered()
        self._holiday("2026-05-06")
        self._holiday("2026-06-08", another)
        before = self.commands.search([])

        self.env["hr.rfid.ctrl"]._cron_write_holidays()

        sent = self.commands.search([]) - before
        self.assertEqual(
            {command.controller_id.id: command.cmd_data for command in sent},
            {
                self.ctrl.id: "08" + "03030605" + "0" * 120,
                theirs.id: "08" + "10040806" + "0" * 120,
            },
        )

    def test_whoever_keeps_the_holidays_needs_no_access_to_the_doors(self):
        """The Time Off officer has nothing to do with access control."""
        officer = new_test_user(
            self.env,
            login="holiday_officer",
            groups="base.group_user,base.group_system,hr.group_hr_user",
            company_id=self.company.id,
            company_ids=[(6, 0, self.company.ids)],
        )
        self.assertFalse(officer.has_group("hr_rfid.hr_rfid_group_officer"))
        self.schedule.use_holidays = True
        holiday = self._holiday("2026-04-10").with_user(officer)

        for change in (
            lambda: holiday.copy(
                {"date_from": "2026-05-06 00:00:00", "date_to": "2026-05-06 20:59:59"}
            ),
            lambda: holiday.write({"date_to": "2026-04-13 20:59:59"}),
            holiday.unlink,
        ):
            self.assertTrue(self._asked_to_run(change))

    def test_the_manager_does_it_on_the_screen(self):
        # Time Off opens its list on the year of the browser, and no test can
        # stop the clock of the browser. Asked through the module: a name
        # imported from it is frozen too.
        year = freezegun.api.real_datetime.now().year
        clock = freeze_time(f"{year}-03-01 09:00:00")
        clock.start()
        self.addCleanup(clock.stop)
        self._holiday(f"{year}-12-24")
        self.env["res.lang"]._activate_lang("en_US")
        new_test_user(
            self.env,
            login="holiday_tour_manager",
            lang="en_US",
            groups="hr_rfid.hr_rfid_group_manager",
            company_id=self.company.id,
            company_ids=[(6, 0, self.company.ids)],
        )
        self.schedule.write(
            {"name": "HolidayTour", "ts_data": "02" + WEEK + CLOSED + "00"}
        )
        self.ctrl.write_ts_id(self.schedule)
        self._delivered()

        self.start_tour(
            f"/odoo/hr.rfid.time.schedule/{self.schedule.id}",
            "hr_rfid_public_holidays_tour",
            login="holiday_tour_manager",
        )

        self.env.invalidate_all()
        self.assertTrue(self.schedule.use_holidays)
        self.assertEqual(self._sent("D3")[-1], "02" + WEEK + SHORT_DAY + "08")
        self.assertEqual(self._sent("D4")[-1], "08" + "2412" + "0" * 124)

    def test_the_list_shows_the_days_the_button_counts(self):
        """In December the days of January are counted, and seen too."""
        another = self.env["res.company"].create({"name": "Another company"})
        part_time = self.env["resource.calendar"].create(
            {"name": "Part time", "company_id": self.company.id}
        )
        ahead = self._holiday("2026-12-24") | self._holiday("2027-01-01")
        not_counted = (
            self._holiday("2026-02-02")
            | self._holiday("2027-06-01")
            | self._holiday("2026-03-04", calendar_id=part_time.id)
            | self._holiday("2026-03-09", another)
        )

        action = self.schedule.action_public_holidays()

        listed = self.env["resource.calendar.leaves"].search(action["domain"])
        self.assertEqual(listed & (not_counted | ahead), ahead)
        self.assertFalse(action["context"], "no filter for one year is switched on")
        self.assertEqual(self.schedule.public_holidays_count, 2)

    def test_only_what_is_a_holiday_for_everybody(self):
        resource = self.env["resource.resource"].create(
            {"name": "One person", "company_id": self.company.id}
        )
        part_time = self.env["resource.calendar"].create(
            {"name": "Part time", "company_id": self.company.id}
        )
        self._holiday("2026-03-03", resource_id=resource.id)
        self._holiday("2026-03-04", calendar_id=part_time.id)
        self._holiday("2026-03-05", calendar_id=self.company.resource_calendar_id.id)
        self._holiday("2027-06-01")
        another = self.env["res.company"].create({"name": "Another company"})
        self._holiday(
            "2026-03-06",
            calendar_id=another.resource_calendar_id.id,
            company_id=another.id,
        )
        self._holiday("2026-03-09", another)

        days = self.env["hr.rfid.time.schedule"]._public_holidays(self.company)

        self.assertEqual([str(day) for day in days], ["2026-03-05"])

    def test_more_days_than_the_controller_holds(self):
        self._holiday("2026-07-01", ends="2026-08-15")
        self.schedule.use_holidays = True

        self.ctrl.write_ts_id(self.schedule)

        [data] = self._sent("D4")
        self.assertEqual(len(data), 130)
        self.assertTrue(data.startswith("080107") and data.endswith("0108"))

        with freeze_time("2026-07-20 09:00:00"):
            self._delivered()
            self.env["hr.rfid.ctrl"]._cron_write_holidays()
        self.assertTrue(self._sent("D4")[-1].startswith("081907"))
        self.assertIn("1508", self._sent("D4")[-1])

    def test_the_hours_saved_on_the_screen_are_sent_whole(self):
        """The window left out the last byte, the one about the holidays."""
        self.ctrl.write_ts_id(self.schedule)
        self._delivered()

        self._hours_from_the_screen({(0, 1): (8, 18), (7, 1): (10, 14)})

        self.assertEqual(
            self._sent("D3")[-1], "02" + WORKING_DAY + CLOSED * 6 + SHORT_DAY + "00"
        )
        self.schedule.use_holidays = True
        self._hours_from_the_screen({(0, 1): (8, 18)})
        self.assertEqual(self._sent("D3")[-1], "02" + WORKING_DAY + CLOSED * 7 + "08")
        self.assertTrue(self.schedule.holiday_row_is_empty)

    def test_a_schedule_emptied_closes_the_door(self):
        self.ctrl.write_ts_id(self.schedule)
        self._delivered()

        self._hours_from_the_screen({})

        self.assertTrue(self.schedule.is_empty)
        self.assertEqual(self._sent("D3")[-1], "02" + CLOSED * 8 + "00")

    def test_the_reset_button_closes_the_door(self):
        self.ctrl.write_ts_id(self.schedule)
        self.schedule.use_holidays = True
        self._delivered()

        self.schedule.reset_ts_data()

        self.assertEqual(self._sent("D3")[-1], "02" + CLOSED * 8 + "08")

    def test_an_empty_schedule_put_on_a_door_closes_it(self):
        """The controller may have hours under this number from before."""
        self.schedule.ts_data = "02" + CLOSED * 8 + "00"

        self.ctrl.write_ts_id(self.schedule)

        self.assertEqual(self._sent("D3"), ["02" + CLOSED * 8 + "00"])

    def test_hours_given_after_an_output_has_the_schedule(self):
        self.schedule.ts_data = "02" + CLOSED * 8 + "00"
        self.env["hr.rfid.ctrl.output.ts"].create(
            {
                "controller_id": self.ctrl.id,
                "output_number": 1,
                "time_schedule_id": self.schedule.id,
            }
        )
        self.assertFalse(self.schedule.controller_ids)

        self._hours_from_the_screen({(0, 1): (8, 18)})

        self.assertEqual(self._sent("D3")[-1], "02" + WORKING_DAY + CLOSED * 7 + "00")

    def test_hours_given_after_the_door_has_the_schedule(self):
        self.schedule.ts_data = "02" + CLOSED * 8 + "00"
        self.env["hr.rfid.access.group.door.rel"].create(
            {
                "access_group_id": self.test_ag_employee_1.id,
                "door_id": self.ctrl.door_ids[0].id,
                "time_schedule_id": self.schedule.id,
            }
        )
        self._delivered()

        self._hours_from_the_screen({(0, 1): (8, 18)})

        self.assertEqual(self._sent("D3")[-1], "02" + WORKING_DAY + CLOSED * 7 + "00")
        self.assertIn(self.ctrl, self.schedule.controller_ids)

    def test_a_schedule_brought_in_from_another_odoo_gets_the_days(self):
        """Nothing is sent while the data comes over; the daily job does."""
        self._holiday("2026-03-03")
        quiet = self.schedule.with_context(no_hardware_commands=True)
        quiet.use_holidays = True
        self.env["hr.rfid.access.group.door.rel"].with_context(
            no_hardware_commands=True
        ).create(
            {
                "access_group_id": self.test_ag_employee_1.id,
                "door_id": self.ctrl.door_ids[0].id,
                "time_schedule_id": self.schedule.id,
            }
        )
        self.assertFalse(self.schedule.controller_ids)
        self.assertFalse(self._sent("D4"))

        self.env["hr.rfid.ctrl"]._cron_write_holidays()

        self.assertEqual(self._sent("D4"), ["08" + "0303" + "0" * 124])
        self.assertEqual(self._sent("D3"), ["02" + WEEK + SHORT_DAY + "08"])
        self.assertEqual(self.schedule.controller_ids, self.ctrl)

    def test_a_list_brought_in_with_the_controller_stays(self):
        """Set up with other software, by its own list 2."""
        self.schedule.ts_data = "02" + WEEK + SHORT_DAY + "02"

        self.ctrl.write_ts_id(self.schedule)
        self._hours_from_the_screen({(0, 1): (8, 18), (7, 1): (10, 14)})

        self.assertEqual({data[-2:] for data in self._sent("D3")}, {"02"})
        self.assertFalse(self._sent("D4"))

        self.schedule.use_holidays = True
        self.schedule.use_holidays = False

        self.assertEqual(self._sent("D3")[-1][-2:], "00", "switched off is off")

    def test_read_back_from_a_controller_odoo_wrote_before(self):
        """The switch is off, and nobody keeps our list there up to date."""
        self.schedule.ts_data = "02" + WEEK + SHORT_DAY + "08"

        self.ctrl.write_ts_id(self.schedule)

        self.assertEqual(self._sent("D3"), ["02" + WEEK + SHORT_DAY + "00"])

    def test_the_first_list_rewrites_the_other_schedules(self):
        """One sent before without its last byte may go by any list."""
        other = self.env["hr.rfid.time.schedule"].search(
            [("company_id", "=", self.company.id), ("number", "=", 1)]
        )
        other.ts_data = "01" + WEEK + CLOSED
        self.ctrl.write_ts_id(other)
        self._delivered()
        self._holiday("2026-03-03")
        self.schedule.use_holidays = True

        self.ctrl.write_ts_id(self.schedule)

        self.assertIn("01" + WEEK + CLOSED + "00", self._sent("D3")[1:])
