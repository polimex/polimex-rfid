# Copyright 2027 Polimex Holding Ltd.
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
"""Whoever keeps the employees duplicates one, also without any right over the
vending machines."""

from odoo.tests.common import TransactionCase, new_test_user, tagged

MONEY = {"hr_rfid_vending_limit": 30, "hr_rfid_vending_daily_limit": 40}


@tagged("post_install", "-at_install", "rfid_vending")
class TestAnEmployeeIsDuplicated(TransactionCase):
    def _copied_by(self, *groups):
        person = self.env["hr.employee"].create(dict(MONEY, name="Buyer"))
        user = new_test_user(
            self.env,
            login="copies_people",
            groups=",".join(
                (
                    "base.group_user",
                    "hr.group_hr_manager",
                    "hr_attendance.group_hr_attendance_user",
                    *groups,
                )
            ),
        )
        self.env["base"].flush()
        self.env["base"].invalidate_cache()
        made = person.with_user(user).copy().sudo()
        return {name: made[name] for name in MONEY}

    def test_without_the_machines_it_starts_as_a_new_one(self):
        new = self.env["hr.employee"].create({"name": "New"})
        self.assertEqual(self._copied_by(), {name: new[name] for name in MONEY})

    def test_with_the_machines_the_limits_go_along(self):
        self.assertEqual(self._copied_by("hr_rfid_vending.group_customer"), MONEY)
