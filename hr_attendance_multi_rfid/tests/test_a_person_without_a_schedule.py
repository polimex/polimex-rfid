# Copyright 2026 Polimex Holding Ltd.
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
"""Whoever has no fixed hours now, and came on a day off when they still had.

Nothing says how long an ordinary day of theirs is, so that stay is left for a
person to judge. It must cost nobody else anything either.
"""

from datetime import timedelta

from odoo import Command, fields
from odoo.tests.common import tagged

from .test_why_not_counted import AZoneThatCountsAttendance


@tagged("post_install", "-at_install", "rfid_attendance_reason", "rfid_forgotten_day")
class TestAPersonWithoutASchedule(AZoneThatCountsAttendance):
    def test_the_check_settles_the_others_and_leaves_theirs(self):
        self.company.write({"auto_check_out": True, "auto_check_out_tolerance": 2.0})
        today = fields.Date.today()
        came = self.morning - timedelta(days=3)
        # The next day is a working one, so the day they came is off.
        hours = {
            "dayofweek": str((came.weekday() + 1) % 7),
            "hour_from": 8,
            "hour_to": 16,
        }
        no_fixed_hours = self.env["resource.calendar"].create(
            {
                "name": "No fixed hours",
                "calendar_type": "undefined",
                "hours_per_week": 0.0,
                "hours_per_day": 0.0,
            }
        )
        now = self.employee.version_id
        self.employee.create_version(
            {
                "date_version": today - timedelta(days=60),
                "contract_date_start": today - timedelta(days=60),
                "contract_date_end": today - timedelta(days=1),
                "resource_calendar_id": self.env["resource.calendar"]
                .create(
                    {
                        "name": "One day a week",
                        "attendance_ids": [
                            Command.clear(),
                            Command.create(hours),
                        ],
                    }
                )
                .id,
            }
        )
        now.resource_calendar_id = no_fixed_hours
        self.assertTrue(self.employee.resource_calendar_id._is_fully_flexible())
        other = self.env["hr.employee"].create(
            {"name": "At fixed hours", "company_id": self.company.id}
        )
        for employee in (self.employee, other):
            self._passage(self.reader_in, came, employee)

        self.env["hr.attendance"].check_for_incomplete_attendances()

        self.assertFalse(self._attendance_of().check_out)
        self.assertTrue(self._attendance_of(other).check_out)
