# Copyright 2026 Polimex Holding Ltd.
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
"""The alarm of a site is armed and disarmed by who may do it with a group."""

from odoo.exceptions import AccessError
from odoo.fields import Command
from odoo.tests import TransactionCase, new_test_user, tagged

RIGHT = "hr_rfid.hr_rfid_view_door_arm_disarm"


@tagged("post_install", "-at_install", "rfid_site_manager", "rfid_command_right")
class TestWhoMayArmASite(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.site = cls.env["hr.rfid.site"].create({"name": "Armed Site"})
        module = cls.env["hr.rfid.webstack"].create(
            {
                "name": "Armed Module",
                "serial": "911041",
                "tz": "Europe/Sofia",
                "company_id": cls.env.company.id,
            }
        )
        cls.controller = cls.env["hr.rfid.ctrl"].create(
            {
                "name": "Armed Controller",
                "ctrl_id": 1,
                "hw_version": "6",
                "webstack_id": module.id,
                "inputs": 14,
                "outputs": 12,
                "alarm_lines": 4,
            }
        )
        cls.env["hr.rfid.ctrl.alarm.group"].create(
            {
                "name": "Armed Group",
                "site_id": cls.site.id,
                "company_id": cls.env.company.id,
                "alarm_line_ids": [
                    Command.create(
                        {
                            "name": "Armed Line",
                            "line_number": 1,
                            "control_output": 11,
                            "controller_id": cls.controller.id,
                        }
                    )
                ],
            }
        )

    def _user(self, *rights):
        return new_test_user(
            self.env,
            login=f"site_guard_{len(rights)}",
            groups=",".join(
                [
                    "hr_rfid_site_manager.group_guard",
                    "hr_rfid.hr_rfid_group_officer",
                    *rights,
                ]
            ),
        )

    def _asked(self):
        return (
            self.env["hr.rfid.command"]
            .search(
                [("controller_id", "=", self.controller.id), ("cmd", "=", "DB")],
                order="id",
            )
            .mapped("cmd_data")
        )

    def test_who_has_the_right_arms_and_disarms_the_site(self):
        site = self.site.with_user(self._user(RIGHT))
        site.arm()
        self.assertEqual(self._asked(), ["0b0163"])
        # The later wish for the same output takes the place of a waiting one.
        site.disarm()
        self.assertEqual(self._asked(), ["0b0000"])

    def test_who_has_it_not_is_refused_and_is_shown_no_button(self):
        user = self._user()
        for command in ("arm", "disarm"):
            with self.subTest(command=command), self.assertRaises(AccessError):
                getattr(self.site.with_user(user), command)()
        for guard, shown in ((user, False), (self._user(RIGHT), True)):
            arch = self.site.with_user(guard).get_view(
                self.env.ref("hr_rfid_site_manager.hr_rfid_site_hierarchy_view").id,
                "hierarchy",
            )["arch"]
            for command in ("arm", "disarm"):
                self.assertEqual(f'name="{command}"' in arch, shown)
