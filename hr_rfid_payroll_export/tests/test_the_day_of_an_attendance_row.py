# Copyright 2026 Polimex Holding Ltd.
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
"""A row of attendance is a day of work, the one the rest of the system says.

In at 23:50 on Monday for the shift from midnight: with the daily figures
installed the stay is Tuesday's, and payroll must not read it on Monday.
Without them it stays on the day it began.
"""

from datetime import date, datetime, timedelta
from unittest.mock import patch

from odoo import Command
from odoo.tests.common import TransactionCase, tagged

from odoo.addons.hr_attendance_multi_rfid.models.hr_employee import (
    HrEmployee as EmployeeOfTheDoors,
)
from odoo.addons.hr_attendance_multi_rfid.tests.common import (
    in_sofia,
    let_core_cut_long_stays,
    set_core_extra_hours_aside,
    set_public_holidays_aside,
)

MONDAY = date(2026, 11, 9)
TUESDAY = date(2026, 11, 10)
WEDNESDAY = date(2026, 11, 11)


@tagged("post_install", "-at_install", "rfid_payroll_export")
class TestTheDayOfAnAttendanceRow(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        set_public_holidays_aside(cls.env)
        set_core_extra_hours_aside(cls.env)
        cls.person = cls.env["hr.employee"].create(
            {
                "name": "Early Person",
                "tz": "Europe/Sofia",
                "resource_calendar_id": cls.env["resource.calendar"]
                .create(
                    {
                        "name": "From midnight",
                        "attendance_ids": [
                            Command.clear(),
                            *(
                                Command.create(
                                    {
                                        "dayofweek": day,
                                        "hour_from": 0,
                                        "hour_to": 8,
                                    }
                                )
                                for day in "01234"
                            ),
                        ],
                    }
                )
                .id,
            }
        )
        cls.profile = cls.env["hr.rfid.payroll.export"].new(
            {"company_id": cls.env.company.id, "source": "attendance"}
        )
        for day in (MONDAY, TUESDAY):
            cls.env["hr.attendance"].create(
                {
                    "employee_id": cls.person.id,
                    "check_in": in_sofia(day, 23, 50),
                    "check_out": in_sofia(day + timedelta(days=1), 8),
                }
            )

    def _days(self, first=MONDAY, last=WEDNESDAY):
        return [
            (row["day"], row["check_in"])
            for row in self.profile._rows_attendance(first, last)
            if row["employee"] == self.person
        ]

    def test_the_row_is_of_the_day_the_stay_belongs_to(self):
        """Whatever says it: here a rule that gives every stay to the next day."""
        with patch.object(
            type(self.person),
            "_day_of_a_stay",
            lambda person, check_in: person._local_day(check_in) + timedelta(days=1),
        ):
            self.assertEqual(
                self._days(),
                [
                    (TUESDAY, datetime(2026, 11, 9, 23, 50)),
                    (WEDNESDAY, datetime(2026, 11, 10, 23, 50)),
                ],
            )
            # A file of one day holds the shift of that day, whole and alone.
            self.assertEqual(
                self._days(TUESDAY, TUESDAY),
                [(TUESDAY, datetime(2026, 11, 9, 23, 50))],
            )
            self.assertEqual(self._days(MONDAY, MONDAY), [])

    def test_without_the_daily_figures_it_is_the_day_it_began(self):
        """NEGATIVE: the attendance of the doors alone changes nothing in the file."""
        with patch.object(
            type(self.person), "_day_of_a_stay", EmployeeOfTheDoors._day_of_a_stay
        ):
            self.assertEqual([day for day, _in in self._days()], [MONDAY, TUESDAY])

    def test_a_schedule_entered_by_mistake_does_not_move_the_row(self):
        """The archived version of the contract says eight to four; nobody is on it."""
        start = MONDAY - timedelta(days=60)
        self.person.contract_date_start = start
        self.person.version_id.date_version = start
        office = self.env["resource.calendar"].create({"name": "Office"})
        self.person.create_version(
            {
                "date_version": MONDAY - timedelta(days=7),
                "resource_calendar_id": office.id,
            }
        ).active = False
        asked = []
        day_of_a_stay = type(self.person)._day_of_a_stay

        def spy(person, check_in):
            asked.append(person._calendar_in_force(MONDAY))
            return day_of_a_stay(person, check_in)

        with patch.object(type(self.person), "_day_of_a_stay", spy):
            days = [day for day, _in in self._days()]
        self.assertTrue(asked)
        self.assertNotIn(office, asked)
        self.assertEqual(
            days,
            [
                self.person._day_of_a_stay(in_sofia(day, 23, 50))
                for day in (MONDAY, TUESDAY)
            ],
        )

    def test_two_stays_of_one_shift_are_one_row(self):
        """In at 23:50, out from four to half past: one arrival, one departure."""
        self.env["hr.attendance"].search(
            [("employee_id", "=", self.person.id)]
        ).unlink()
        stays = self.env["hr.attendance"].create(
            [
                {
                    "employee_id": self.person.id,
                    "check_in": in_sofia(MONDAY, 23, 50),
                    "check_out": in_sofia(TUESDAY, 4),
                },
                {
                    "employee_id": self.person.id,
                    "check_in": in_sofia(TUESDAY, 4, 30),
                    "check_out": in_sofia(TUESDAY, 8),
                },
            ]
        )
        with patch.object(type(self.person), "_day_of_a_stay", lambda *_: TUESDAY):
            rows = [
                row
                for row in self.profile._rows_attendance(MONDAY, WEDNESDAY)
                if row["employee"] == self.person
            ]
        self.assertEqual(
            [(row["day"], row["check_in"], row["check_out"]) for row in rows],
            [
                (
                    TUESDAY,
                    datetime(2026, 11, 9, 23, 50),
                    datetime(2026, 11, 10, 8),
                )
            ],
        )
        self.assertAlmostEqual(
            rows[0]["worked_hours"], sum(stays.mapped("worked_hours")), 2
        )
        self.assertAlmostEqual(rows[0]["worked_hours"], 7 + 40 / 60, 2)

    def test_hours_cut_off_by_the_time_rules_stay_on_the_day_it_began(self):
        """From eight to two at night: core writes the hours past the schedule
        as another attendance. Payroll reads one day, as with one record."""
        self.env["hr.attendance"].search(
            [("employee_id", "=", self.person.id)]
        ).unlink()
        self.person.contract_date_start = date(2026, 1, 1)
        let_core_cut_long_stays(self.env)
        stay = self.env["hr.attendance"].create(
            {
                "employee_id": self.person.id,
                "check_in": in_sofia(MONDAY, 1),
                "check_out": in_sofia(TUESDAY, 2),
            }
        )
        parts = stay._parts_of_the_stay()
        self.assertGreater(len(parts), 1, "the starting point: core cut the stay")

        with patch.object(
            type(self.person), "_day_of_a_stay", EmployeeOfTheDoors._day_of_a_stay
        ):
            rows = [
                row
                for row in self.profile._rows_attendance(MONDAY, WEDNESDAY)
                if row["employee"] == self.person
            ]
        self.assertEqual(
            [(row["day"], row["check_in"], row["check_out"]) for row in rows],
            [(MONDAY, datetime(2026, 11, 9, 1), datetime(2026, 11, 10, 2))],
        )
        self.assertAlmostEqual(
            rows[0]["worked_hours"], sum(parts.mapped("worked_hours")), 2
        )

    def test_the_file_and_the_daily_figures_name_the_same_day(self):
        if "attendance_extra_ids" not in self.person._fields:
            self.skipTest("the daily figures (hr_attendance_late) are not installed")
        worked = (
            self.env["hr.attendance.extra"]
            .search([("employee_id", "=", self.person.id)], order="for_date")
            .filtered("actual_work_time")
        )
        self.assertEqual(worked.mapped("for_date"), [TUESDAY, WEDNESDAY])
        self.assertEqual([day for day, _in in self._days()], [TUESDAY, WEDNESDAY])

    def test_a_refused_attendance_is_not_paid(self):
        """NEGATIVE: and it comes back once the manager takes the refusal back."""
        before = self._days()
        stays = self.env["hr.attendance"].search([("employee_id", "=", self.person.id)])
        self.assertEqual(len(before), 2)

        stays.action_refuse()
        self.assertFalse(self._days())

        stays.action_reset_to_draft()
        self.assertEqual(self._days(), before)
