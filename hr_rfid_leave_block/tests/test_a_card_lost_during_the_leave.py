# Part of Polimex Modules. See LICENSE file for full copyright and licensing details.
"""The leave stopped the card, then the person lost it: the end of the leave
gives back the other cards, not this one."""

from datetime import timedelta

from odoo import fields
from odoo.tests import HttpCase, new_test_user, tagged


@tagged("post_install", "-at_install", "rfid_leave_block", "rfid_tour")
class TestACardLostDuringTheLeave(HttpCase):
    _registry_readonly_enabled = False

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env["res.lang"]._activate_lang("en_US")
        cls.officer = new_test_user(
            cls.env,
            login="leave_lost_officer",
            groups="base.group_user,hr.group_hr_user,hr_rfid.hr_rfid_group_officer",
            lang="en_US",
            tz="UTC",
        )
        employee = cls.env["hr.employee"].create(
            {"name": "Leave Lost Guard", "tz": "UTC"}
        )
        cls.lost, cls.other = cls.env["hr.rfid.card"].create(
            [
                {"number": number, "employee_id": employee.id}
                for number in ("0718400001", "0718400002")
            ]
        )
        today = fields.Date.today()
        cls.leave = cls.env["hr.leave"].create(
            {
                "employee_id": employee.id,
                "work_entry_type_id": cls.env["hr.work.entry.type"]
                .search(
                    [("requires_allocation", "=", False), ("count_as", "=", "absence")],
                    limit=1,
                )
                .id,
                "request_date_from": today - timedelta(days=7),
                "request_date_to": today + timedelta(days=7),
            }
        )
        cls.leave.write({"state": "validate"})

    def _report_lost(self):
        self.start_tour(
            f"/odoo/action-hr_rfid.hr_rfid_card_action/{self.lost.id}",
            "hr_rfid_report_lost_tour",
            login="leave_lost_officer",
        )
        self.env.invalidate_all()

    def test_only_the_other_card_works_after_the_leave(self):
        self.assertEqual(
            self.leave.rfid_block_ids.blocked_card_ids, self.lost | self.other
        )
        self._report_lost()

        self.leave.action_refuse()

        self.assertEqual(self.leave.rfid_block_ids.state, "restored")
        self.assertTrue(self.other.active)
        self.assertFalse(self.lost.active)
        self.assertTrue(self.lost.lost)

        self.lost.action_found()
        self.assertTrue(self.lost.active)

    def _history(self):
        return "".join(self.lost.message_ids.mapped("body"))

    def test_found_during_the_leave_it_waits_for_the_end_of_the_leave(self):
        self.lost.action_report_lost()

        self.lost.with_user(self.officer).action_found()

        self.assertFalse(self.lost.active)
        self.assertIn("its owner is on leave", self._history())
        self.assertNotIn("Switch it on", self._history())
        self.leave.action_refuse()
        self.assertTrue(self.lost.active)

    def test_found_when_the_person_on_leave_is_archived(self):
        self.lost.action_report_lost()
        self.lost.employee_id.active = False

        self.lost.action_found()

        self.assertIn("its owner is on leave and archived", self._history())
        self.leave.action_refuse()
        self.assertFalse(self.lost.active)
        self.lost.employee_id.active = True
        self.assertTrue(self.lost.active)

    def test_lost_before_the_leave_and_found_during_it_waits_too(self):
        """The leave did not stop it, so the check of every minute starts it."""
        self.leave.action_refuse()
        self.lost.action_report_lost()
        self.leave.write({"state": "validate"})

        self.lost.action_found()

        self.assertFalse(self.lost.active)
        self.assertNotIn(
            self.lost,
            self.leave.rfid_block_ids.filtered(
                lambda block: block.state == "active"
            ).blocked_card_ids,
        )
        self.assertIn("its owner may not use it now", self._history())

        self.leave.action_refuse()
        self.lost._update_cards()
        self.assertTrue(self.lost.active)

    def test_the_person_is_back_and_the_leave_goes_on(self):
        self.leave.action_refuse()
        self.lost.action_report_lost()
        self.leave.write({"state": "validate"})
        self.lost.employee_id.active = False
        self.lost.action_found()
        self.assertEqual(self.lost.stopped_by, "owner")

        self.lost.employee_id.active = True

        self.assertEqual(self.leave.state, "validate")
        self.assertFalse(self.lost.active)
        self.assertFalse(self.lost.stopped_by)
        self.leave.action_refuse()
        self.lost._update_cards()
        self.assertTrue(self.lost.active)
