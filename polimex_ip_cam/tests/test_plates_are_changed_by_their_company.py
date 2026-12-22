# Copyright 2026 Polimex Holding Ltd..
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
"""An unknown plate is changed by the company of the camera only."""

from odoo import fields
from odoo.exceptions import AccessError
from odoo.tests.common import TransactionCase, new_test_user, tagged
from odoo.tools import mute_logger


@tagged("standard", "post_install", "-at_install", "rfid_security")
class TestPlatesAreChangedByTheirCompany(TransactionCase):
    def test_an_unknown_plate_belongs_to_the_company_of_the_camera(self):
        ours, theirs = self.env["res.company"].create(
            [{"name": "Plates Ours"}, {"name": "Plates Theirs"}]
        )
        nobody = self.env["res.company"]
        manager = new_test_user(
            self.env,
            login="plates_manager",
            groups="base.group_user,hr_rfid.hr_rfid_group_manager",
            company_id=ours.id,
            company_ids=[(6, 0, ours.ids)],
        )
        our_plate, their_plate, shared_plate = (
            self.env["hr.rfid.event.user"].create(
                {
                    "event_time": fields.Datetime.now(),
                    "event_action": "1",
                    "ctrl_addr": 0,
                    "camera_id": camera.id,
                    "reader_id": camera.reader_ids[:1].id,
                }
            )
            for camera in self.env["cctv.camera"].create(
                [
                    {
                        "name": company.name or "Shared camera",
                        "company_id": company.id,
                        "ip_address": "10.0.0.%s" % number,
                        "port": 80,
                        "username": "admin",
                        "password": "x",
                        "tz": "Europe/Sofia",
                    }
                    for number, company in (
                        (61, ours),
                        (62, theirs),
                        (63, nobody),
                    )
                ]
            )
        )
        for plate in (our_plate, shared_plate):
            plate.with_user(manager).write({"event_action": "2"})
            self.assertEqual(plate.event_action, "2")
            seen = plate.with_user(manager).search([("id", "=", plate.id)])
            self.assertEqual(seen, plate)
        hidden = their_plate.with_user(manager).search([("id", "=", their_plate.id)])
        self.assertFalse(hidden)
        with mute_logger("odoo.addons.base.models.ir_rule"):
            with self.assertRaises(AccessError):
                their_plate.with_user(manager).write({"event_action": "2"})
