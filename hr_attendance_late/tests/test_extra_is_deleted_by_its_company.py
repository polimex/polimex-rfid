# Copyright 2026 Polimex Holding Ltd..
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
"""The daily figures of another company are not deleted by our manager."""

from odoo import fields
from odoo.exceptions import AccessError
from odoo.tests.common import TransactionCase, new_test_user, tagged
from odoo.tools import mute_logger


@tagged("standard", "post_install", "-at_install", "rfid_security")
class TestExtraIsDeletedByItsCompany(TransactionCase):
    def test_only_the_figures_of_the_company_are_deleted(self):
        ours, theirs = self.env["res.company"].create(
            [{"name": "Extra Ours"}, {"name": "Extra Theirs"}]
        )
        manager = new_test_user(
            self.env,
            login="extra_company_manager",
            groups="base.group_user,hr_attendance.group_hr_attendance_manager",
            company_id=ours.id,
            company_ids=[(6, 0, ours.ids)],
        )
        our_day, their_day = (
            self.env["hr.attendance.extra"].create(
                {
                    "employee_id": self.env["hr.employee"]
                    .create({"name": company.name, "company_id": company.id})
                    .id,
                    "for_date": fields.Date.today(),
                }
            )
            for company in (ours, theirs)
        )
        with mute_logger("odoo.addons.base.models.ir_rule"):
            with self.assertRaises(AccessError):
                their_day.with_user(manager).unlink()
        our_day.with_user(manager).unlink()
        self.assertFalse(our_day.exists())
        self.assertTrue(their_day.exists())
