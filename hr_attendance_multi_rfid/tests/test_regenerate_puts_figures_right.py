# Part of Polimex Modules. See LICENSE file for full copyright and licensing details.
"""Every day's figures are right, also those of a day a transfer wrote.

Customer case, 12.10.2026: after a transfer from an older system more than half
of the closed attendances read 0 hours worked, and about a third showed regular
hours that were not worked minus overtime. In Odoo 19 the button "Regenerate
overtimes" put both right. Odoo 20 has no such button and keeps no second count:
the extra hours are attendance of their own, cut from the day (hr.time.rule).
What the person reads has to be the same, and the days that come from Odoo 19
are put right by the upgrade.

The figures come from the standard schedule, not from the code: 08:00-12:00
and 13:00-17:00, so 08:00-17:00 is 8 hours worked and 08:00-18:00 is 9 worked,
1 extra and 8 regular under the daily rule over the scheduled day.
"""

from datetime import datetime

from odoo.tests import tagged
from odoo.tests.common import TransactionCase
from odoo.tools.sql import column_exists

from odoo.addons.hr_rfid.tests.hardware import run_post_migration

from .common import (
    let_core_cut_long_stays,
    set_core_extra_hours_aside,
    set_public_holidays_aside,
    work_rows,
)

OFFICE = (("morning", 8.0, 12.0), ("lunch", 12.0, 13.0), ("afternoon", 13.0, 17.0))


@tagged("post_install", "-at_install", "rfid_attendance_figures")
class TestRegeneratePutsFiguresRight(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        # The days below are ordinary working days; 22 September is
        # Independence Day wherever the Bulgarian holidays are filled in.
        set_public_holidays_aside(cls.env)
        # One rule, core's own: what is over the schedule of the day is extra.
        set_core_extra_hours_aside(cls.env)
        let_core_cut_long_stays(cls.env)
        calendar = cls.env["resource.calendar"].create(
            {
                "name": "Standard schedule (test)",
                "attendance_ids": work_rows(range(5), OFFICE),
            }
        )
        cls.employee = cls.env["hr.employee"].create(
            {
                "name": "Figures Person (test)",
                "resource_calendar_id": calendar.id,
                "tz": "UTC",
            }
        )
        cls.employee.version_ids.write({"date_version": "2026-01-01"})

    def _attendance(self, day, start_hour, end_hour):
        attendance = self.env["hr.attendance"].create(
            {
                "employee_id": self.employee.id,
                "check_in": datetime(2026, 9, day, start_hour, 0, 0),
                "check_out": datetime(2026, 9, day, end_hour, 0, 0),
            }
        )
        self.env.flush_all()
        return attendance

    def _left_by_19(self, day, start_hour, end_hour, worked_hours=None):
        """A row as the update from Odoo 19 finds it: no state given, no break.

        Without `worked_hours` it is one a transfer wrote past Odoo 19.
        """
        self.env.flush_all()
        if not column_exists(self.env.cr, "hr_attendance", "expected_hours"):
            # Still there while the modules are updated.
            self.env.cr.execute(
                "ALTER TABLE hr_attendance ADD COLUMN expected_hours double precision"
            )
        self.env.cr.execute(
            "INSERT INTO hr_attendance (employee_id, check_in, check_out, in_mode, date,"
            " state, worked_hours, expected_hours, work_entry_type_id)"
            " VALUES (%s, %s, %s, 'rfid', %s, 'draft', %s, %s, %s) RETURNING id",
            (
                self.employee.id,
                datetime(2026, 9, day, start_hour),
                datetime(2026, 9, day, end_hour),
                f"2026-09-{day:02d}",
                worked_hours,
                worked_hours,
                self.env.company.attendance_work_entry_type_id.id,
            ),
        )
        return self.env["hr.attendance"].browse(self.env.cr.fetchone()[0])

    def _update_from_19(self):
        run_post_migration(
            self.env,
            "20.0.1.6.16",
            "19.0.1.6.16",
            module="hr_attendance_multi_rfid",
        )

    def _figures(self, attendance):
        """(worked, extra, regular) of the whole stay, as the report sums them."""
        self.env.flush_all()
        parts = attendance._parts_of_the_stay()
        extra = sum(parts.filtered("time_rule_id").mapped("worked_hours"))
        worked = sum(parts.mapped("worked_hours"))
        return tuple(round(hours, 4) for hours in (worked, extra, worked - extra))

    def test_the_update_gives_a_transferred_day_the_hours_worked(self):
        """The payroll clerk sees the hours the person worked, not 0.

        08:00-17:00 on the standard schedule is eight hours worked, the break of
        the schedule left out.
        """
        attendance = self._left_by_19(8, 8, 17)

        self._update_from_19()

        self.assertEqual(self._figures(attendance), (8.0, 0.0, 8.0))
        self.assertEqual(attendance.state, "validated")
        self.assertEqual(attendance.break_duration, 1.0)

    def test_a_day_openupgrade_settled_first_has_its_hours_too(self):
        """It validates every day and, with no hours to go by, writes no break."""
        whole, half = self._left_by_19(8, 8, 17), self._left_by_19(9, 8, 11)
        self.env.cr.execute(
            "UPDATE hr_attendance SET state = 'validated', break_duration = 0 WHERE id IN %s",
            ((whole.id, half.id),),
        )

        self._update_from_19()

        self.assertEqual(self._figures(whole), (8.0, 0.0, 8.0))
        self.assertEqual(whole.break_duration, 1.0)
        self.assertEqual(self._figures(half), (3.0, 0.0, 3.0))

    def test_a_long_day_has_its_extra_hour(self):
        """A ten-hour day reads 9 worked, 1 extra and 8 regular."""
        self.assertEqual(self._figures(self._attendance(9, 8, 18)), (9.0, 1.0, 8.0))

    def test_a_transferred_long_day_keeps_all_its_hours(self):
        """Nine worked. The extra hour of a past month is not cut out again: that
        month is closed and paid (the same as hr_work_entry_attendance does)."""
        attendance = self._left_by_19(9, 8, 18)

        self._update_from_19()

        self.assertEqual(self._figures(attendance), (9.0, 0.0, 9.0))

    def test_the_update_keeps_the_hours_19_counted(self):
        """A day Odoo 19 counted keeps its number, whatever the schedule says now.

        Seven and a half hours out of ten: the break was two and a half then.
        """
        attendance = self._left_by_19(10, 8, 18, worked_hours=7.5)

        self._update_from_19()

        self.assertEqual(self._figures(attendance), (7.5, 0.0, 7.5))
        self.assertEqual(attendance.break_duration, 2.5)
        # And the next correction counts by the formula of Odoo 20.
        attendance.break_duration = 2.0
        self.assertEqual(attendance.worked_hours, 8.0)

    def test_the_update_does_not_move_a_day_that_is_already_right(self):
        """A day settled by another module first, or made in Odoo 20, stays."""
        made_in_20 = self._attendance(11, 8, 18)
        settled = self._left_by_19(14, 8, 17, worked_hours=8.0)
        settled.with_context(skip_time_rules=True).write(
            {"state": "refused", "break_duration": 0.5}
        )
        before = [self._figures(made_in_20), self._figures(settled)]

        self._update_from_19()

        self.assertEqual([self._figures(made_in_20), self._figures(settled)], before)
        self.assertEqual(settled.state, "refused")

    def test_the_update_reaches_days_before_the_first_version(self):
        """On a transferred database the versions begin at the transfer; the
        history before it gets its hours all the same."""
        self.employee.version_ids.write({"date_version": "2026-09-15"})
        before_version = self._left_by_19(8, 8, 17)
        after_version = self._left_by_19(23, 8, 17)

        self._update_from_19()

        self.assertEqual(self._figures(after_version), (8.0, 0.0, 8.0))
        self.assertEqual(self._figures(before_version), (8.0, 0.0, 8.0))

    def test_whoever_is_at_work_during_the_update_stays_at_work(self):
        self.env.company.attendance_validation = "no_validation"
        attendance = self._left_by_19(24, 8, 9, worked_hours=0.0)
        self.env.cr.execute(
            "UPDATE hr_attendance SET check_out = NULL WHERE id = %s", [attendance.id]
        )

        self._update_from_19()

        self.assertFalse(attendance.check_out)
        self.assertEqual(attendance.state, "validated")
        self.assertEqual(attendance.break_duration, 0.0)
