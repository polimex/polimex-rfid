# Part of Polimex Modules. See LICENSE file for full copyright and licensing details.
"""A system event is read by the company it happened in, and by no other.

This module has the rule of the system events ask for the camera too. A module
that was refused has neither a camera nor a controller in its event, and with
cameras installed nobody could see why it was silent.
"""

from odoo import fields
from odoo.tests.common import TransactionCase, new_test_user, tagged


@tagged("standard", "post_install", "-at_install", "rfid_security")
class TestEventsAreSeenByTheirCompany(TransactionCase):
    def setUp(self):
        super().setUp()
        self.ours, self.theirs = self.env["res.company"].create(
            [{"name": "Events Ours"}, {"name": "Events Theirs"}]
        )
        self.module, self.their_module = self.env["hr.rfid.webstack"].create(
            [
                {"name": "Module", "serial": serial, "company_id": company.id}
                for serial, company in (("470401", self.ours), ("470402", self.theirs))
            ]
        )

    def _seen_by(self, event):
        """Which of the two companies has a guard who sees the event."""
        seen = self.env["res.company"]
        for company in self.ours | self.theirs:
            login = f"events_guard_{company.id}"
            guard = self.env["res.users"].search([("login", "=", login)]) or (
                new_test_user(
                    self.env,
                    login,
                    "base.group_user,hr_rfid.hr_rfid_group_viewer",
                    company_id=company.id,
                    company_ids=[(6, 0, company.ids)],
                )
            )
            events = self.env["hr.rfid.event.system"].with_user(guard)
            if events.search([("id", "=", event.id)]):
                seen |= company
        return seen

    def _event(self, **where):
        return self.env["hr.rfid.event.system"].create(
            {
                "timestamp": fields.Datetime.now(),
                "event_action": "99",
                "error_description": "Something happened",
                **where,
            }
        )

    def test_a_refused_module_is_seen_by_its_company(self):
        for module in (self.module, self.their_module):
            with self.subTest(company=module.company_id.name):
                event = self._event(webstack_id=module.id)
                self.assertEqual(self._seen_by(event), module.company_id)

    def test_an_event_of_a_controller_is_seen_as_before(self):
        controller = self.env["hr.rfid.ctrl"].create(
            {"name": "Yard", "ctrl_id": 9, "webstack_id": self.module.id}
        )
        event = self._event(webstack_id=self.module.id, controller_id=controller.id)
        self.assertEqual(self._seen_by(event), self.ours)

    def test_an_event_of_a_camera_is_seen_as_before(self):
        camera = self.env["cctv.camera"].create(
            {
                "name": "Yard",
                "company_id": self.theirs.id,
                "ip_address": "10.0.0.71",
                "port": 80,
                "username": "admin",
                "password": "x",
                "tz": "Europe/Sofia",
            }
        )
        self.assertEqual(self._seen_by(self._event(camera_id=camera.id)), self.theirs)
