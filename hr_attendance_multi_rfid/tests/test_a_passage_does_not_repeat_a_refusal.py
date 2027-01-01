# Copyright 2026 Polimex Holding Ltd.
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
"""A refused change of department is told once, however often the person passes.

The one whose new access is refused keeps the old one and goes on using the
doors. Every entry and exit saves the employee (last_check_in, last_check_out),
and that is not somebody trying to put the refusal right.
"""

from datetime import timedelta
from unittest.mock import patch

from odoo import Command
from odoo.exceptions import ValidationError
from odoo.tests.common import tagged

from .test_a_new_entry_after_a_forgotten_badge import ForgottenBadgeCase


@tagged("post_install", "-at_install", "rfid_attendance_zone", "rfid_refused_once")
class TestAPassageDoesNotRepeatARefusal(ForgottenBadgeCase):
    def _check_that_refuses(self, moment):
        with (
            patch.object(self.env.cr, "_now", moment),
            patch.object(
                type(self.env["hr.employee"]),
                "add_acc_gr",
                # pylint: disable=translation-required
                side_effect=ValidationError("The schedules of the doors differ"),
            ),
            self.assertLogs("odoo.addons.hr_rfid.models.each_by_itself", "WARNING"),
        ):
            self.env["hr.employee"]._follow_planned_departments()
            self.env.flush_all()

    def test_in_and_out_between_two_checks(self):
        doors = self.env["hr.rfid.access.group"].create({"name": "Store doors"})
        store = self.env["hr.department"].create(
            {
                "name": "Store",
                "hr_rfid_allowed_access_groups": [Command.set(doors.ids)],
                "hr_rfid_default_access_group": doors.id,
            }
        )
        self.employee.current_version_id.department_id = store
        now = self.env.cr.now()
        self._check_that_refuses(now)

        for minutes, passes, hour in ((10, self._in, 8), (20, self._out, 17)):
            moment = now + timedelta(minutes=minutes)
            with patch.object(self.env.cr, "_now", moment):
                passes(self.at(self.monday, hour))
                self.env.flush_all()
            self.env.invalidate_all()
            self.assertEqual(self.employee.write_date, moment)
            self._check_that_refuses(moment + timedelta(minutes=1))

        notes = self.employee.message_ids.filtered(
            lambda note: "The schedules of the doors differ" in (note.body or "")
        )
        self.assertEqual(len(notes), 1)
