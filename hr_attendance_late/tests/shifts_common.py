# Copyright 2026 Polimex Holding Ltd.
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
"""A worker in Sofia on a schedule of shifts, and the clock on their wall."""

from contextlib import contextmanager
from datetime import date, timedelta
from unittest.mock import patch

from freezegun import freeze_time

from odoo.addons.hr_attendance_multi_rfid.models.hr_attendance import (
    HrAttendance as AttendanceOfTheDoors,
)
from odoo.addons.hr_attendance_multi_rfid.models.hr_employee import (
    HrEmployee as EmployeeOfTheDoors,
)
from odoo.addons.hr_attendance_multi_rfid.tests.common import (
    in_sofia,
    set_public_holidays_aside,
)
from odoo.addons.hr_attendance_multi_rfid.tests.test_a_new_entry_after_a_forgotten_badge import (
    ForgottenBadgeCase,
)

MONDAY = date(2026, 11, 9)
FROM_MIDNIGHT = (("morning", 0.0, 8.0),)
EVENING = (("afternoon", 16.0, 24.0),)
THREE_SHIFTS = (*FROM_MIDNIGHT, ("afternoon", 8.0, 16.0), *EVENING)
END_OF_THE_NIGHT = (("morning", 0.0, 6.0),)
TONIGHT = (("afternoon", 22.0, 24.0),)
# Ten at night to six on two rows, with the morning and the afternoon between.
AROUND_THE_NIGHT = (
    *END_OF_THE_NIGHT,
    ("morning", 6.0, 14.0),
    ("afternoon", 14.0, 22.0),
    *TONIGHT,
)
# What the daily figures answer for the attendance of the doors.
JUDGING = (
    "_allowed_and_earlier_hours",
    "_credit_within_the_schedule",
    "_earlier_stays_of_the_day",
    "_end_of_the_schedule_ahead",
    "_is_for_tonight",
    "_is_left_behind_by",
    "_is_on_last_night",
    "_max_allowed_stay_hours",
    "_settled_check_out",
    "stay_is_not_credible",
)


class ShiftsCase(ForgottenBadgeCase):
    time_zone = "Europe/Sofia"
    # Core reads the hours of a person with a contract another way.
    with_a_contract = False

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        set_public_holidays_aside(cls.env)
        cls.env["hr.attendance"].search([]).unlink()
        cls.shifts = cls._in_shifts("Three shifts", {"01234": THREE_SHIFTS})
        cls.worker = cls._person("Shift Worker", cls.shifts)
        if cls.with_a_contract:
            cls.worker.contract_date_start = MONDAY - timedelta(days=60)
            cls.worker.version_id.date_version = MONDAY - timedelta(days=60)

    @classmethod
    def _in_shifts(cls, name, days):
        """:param days: as _weekly_calendar takes them"""
        return cls._weekly_calendar(
            name, days, hours_per_day=8.0, daily_ranges_are_shifts=True
        )

    def _on(self, day, hour, minute=0):
        """That hour on the wall in Sofia, the day counted from Monday."""
        return in_sofia(MONDAY + timedelta(days=day), hour, minute)

    def _stay(self, start, stop=False):
        return self._machine_stay(start, stop, employee=self.worker)

    def _checked_at(self, *moment):
        with freeze_time(self._on(*moment)):
            self.env["hr.attendance"].check_for_incomplete_attendances()

    @contextmanager
    def _judged_by_the_clock(self):
        """As the attendance of the doors answers with no daily figures installed."""
        with (
            patch.multiple(
                type(self.env["hr.attendance"]),
                **{name: getattr(AttendanceOfTheDoors, name) for name in JUDGING},
            ),
            patch.multiple(
                type(self.env["hr.employee"]),
                _day_of_a_stay=EmployeeOfTheDoors._day_of_a_stay,
                _shift_running_at_the_start_of=EmployeeOfTheDoors._shift_running_at_the_start_of,
            ),
        ):
            yield

    def _row(self, day):
        return self.env["hr.attendance.extra"].search(
            [
                ("employee_id", "=", self.worker.id),
                ("for_date", "=", MONDAY + timedelta(days=day)),
            ]
        )
