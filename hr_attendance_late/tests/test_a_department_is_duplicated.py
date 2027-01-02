# Copyright 2027 Polimex Holding Ltd.
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
"""Whoever keeps the departments duplicates one, also without any right over
the attendances. The limits of the day go along for whoever may see them."""

from odoo.tests.common import TransactionCase, new_test_user, tagged

LIMITS = {
    "ignore_early_come_time": 0.5,
    "ignore_late_time": 0.5,
    "ignore_early_leave_time": 0.5,
    "ignore_overtime": 0.5,
    "ignore_extra_time": 0.5,
}


@tagged("post_install", "-at_install", "attendance_late")
class TestADepartmentIsDuplicated(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.department = cls.env["hr.department"].create(dict(LIMITS, name="Lab"))

    def _copied_by(self, *groups):
        user = new_test_user(
            self.env,
            login="copies_departments",
            groups=",".join(("base.group_user", "hr.group_hr_user", *groups)),
        )
        self.env["base"].flush()
        self.env["base"].invalidate_cache()
        made = self.department.with_user(user).copy().sudo()
        return {name: made[name] for name in LIMITS}

    def test_without_the_attendances_it_starts_as_a_new_one(self):
        new = self.env["hr.department"].create({"name": "New"})
        self.assertEqual(self._copied_by(), {name: new[name] for name in LIMITS})
        self.assertNotEqual(new.ignore_late_time, LIMITS["ignore_late_time"])

    def test_with_the_attendances_the_limits_go_along(self):
        self.assertEqual(
            self._copied_by("hr_attendance.group_hr_attendance_user"), LIMITS
        )
