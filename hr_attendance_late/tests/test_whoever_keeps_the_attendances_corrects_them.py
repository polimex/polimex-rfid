# Copyright 2027 Polimex Holding Ltd.
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
"""Whoever keeps the attendances corrects them by hand, and the day is measured.

The daily figures read the schedule, the contract and the time off of the
person. Whoever only keeps the attendances may open none of them, and was
refused the correction itself.
"""

from itertools import product

from odoo.tests import new_test_user
from odoo.tests.common import tagged

from .shifts_common import (
    AROUND_THE_NIGHT,
    END_OF_THE_NIGHT,
    TONIGHT,
    ShiftsCase,
)

KEEPERS = (
    "hr_attendance.group_hr_attendance_officer",
    "hr_attendance.group_hr_attendance_user",
    "hr_attendance.group_hr_attendance_manager",
)


@tagged("post_install", "-at_install", "attendance_keepers")
class TestWhoeverKeepsTheAttendancesCorrectsThem(ShiftsCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.keepers = [
            new_test_user(
                cls.env,
                login=group,
                groups=f"base.group_user,{group}",
                tz="Europe/Sofia",
            )
            for group in KEEPERS
        ]
        cls.calendars = (
            cls.shifts,
            cls._weekly_calendar(
                "Nine to six",
                {"01234": (("morning", 9.0, 13.0), ("afternoon", 14.0, 18.0))},
                hours_per_day=8.0,
            ),
            cls._in_shifts(
                "Round the clock",
                {"6": TONIGHT, "01234": AROUND_THE_NIGHT, "5": END_OF_THE_NIGHT},
            ),
        )

    def _by(self, keeper, records):
        # What was read before with more rights would hide the refusal.
        self.env.flush_all()
        self.env.invalidate_all()
        return records.with_user(keeper)

    def _for_each(self, corrects):
        for keeper, calendar in product(self.keepers, self.calendars):
            with self.subTest(keeper=keeper.login, calendar=calendar.name):
                self.env["hr.attendance"].search([]).unlink()
                # An officer keeps the people they are the manager of.
                self.worker.attendance_manager_id = keeper
                self.worker.resource_calendar_id = calendar
                corrects(keeper)

    def test_a_stay_is_entered_corrected_and_removed(self):
        def corrects(keeper):
            stay = self._by(keeper, self.env["hr.attendance"]).create(
                {
                    "employee_id": self.worker.id,
                    "check_in": self._on(1, 9),
                    "check_out": self._on(1, 11),
                }
            )
            self.assertAlmostEqual(self._row(1).actual_work_time, 2.0)

            self._by(keeper, stay).check_out = self._on(1, 12)
            self.assertAlmostEqual(self._row(1).actual_work_time, 3.0)

            self._by(keeper, stay).unlink()
            self.assertFalse(self._row(1).actual_work_time)

        self._for_each(corrects)

    def test_a_shift_is_closed_by_hand(self):
        def corrects(keeper):
            stay = self._stay(self._on(1, 9))

            self._by(keeper, stay).check_out = self._on(1, 12)

            self.assertAlmostEqual(self._row(1).actual_work_time, 3.0)

        self._for_each(corrects)


@tagged("post_install", "-at_install", "attendance_keepers")
class TestWhoeverKeepsTheAttendancesCorrectsThemUnderAContract(
    TestWhoeverKeepsTheAttendancesCorrectsThem
):
    allow_inherited_tests_method = True
    with_a_contract = True
