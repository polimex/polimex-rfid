# Copyright 2027 Polimex Holding Ltd.
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
"""The cameras of one company, and what passed in front of them, are not for
another one: neither to read nor to change. A camera of no company is for all.

The rules of hr_rfid for the events do not know of cameras. The ones of this
module stand in their place, and a mistake there is not seen on any screen: a
person simply sees too much."""

from odoo import fields
from odoo.exceptions import AccessError
from odoo.tests.common import TransactionCase, new_test_user, tagged
from odoo.tools import mute_logger

EVENTS = ("hr.rfid.event.user", "hr.rfid.event.system")
CHANGE = {
    "cctv.camera": {"description": "Changed"},
    "hr.rfid.event.user": {"license_plate": "CHANGED"},
    "hr.rfid.event.system": {"license_plate": "CHANGED"},
}


@tagged("standard", "post_install", "-at_install", "rfid_security")
class TestEachCompanySeesItsOwnCameras(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.ours, cls.theirs = cls.env["res.company"].create(
            [{"name": "Cameras Ours"}, {"name": "Cameras Theirs"}]
        )
        nobody = cls.env["res.company"]
        cls.records = {
            owner: cls._camera_and_its_events(company, number)
            for number, (owner, company) in enumerate(
                (("ours", cls.ours), ("theirs", cls.theirs), ("nobody", nobody)), 71
            )
        }
        cls.groups = "hr_rfid.hr_rfid_group_manager,polimex_ip_cam.group_cctv_manager"
        cls.works_in_one = cls._person("cameras_of_one", cls.ours)
        cls.works_in_both = cls._person("cameras_of_both", cls.ours + cls.theirs)

    @classmethod
    def _person(cls, login, companies):
        return new_test_user(
            cls.env,
            login=login,
            groups=cls.groups,
            company_id=cls.ours.id,
            company_ids=[(6, 0, companies.ids)],
        )

    @classmethod
    def _camera_and_its_events(cls, company, number):
        """{model: record} - the camera, a passage and an unknown plate."""
        camera = cls.env["cctv.camera"].create(
            {
                "name": "Camera %s" % number,
                "company_id": company.id,
                "ip_address": "192.0.2.%s" % number,
                "username": "operator",
                "password": "x",
                "tz": "Europe/Sofia",
            }
        )
        reader = camera.reader_ids[:1]
        passage = cls.env["hr.rfid.event.user"].create(
            {
                "event_time": fields.Datetime.now(),
                "event_action": "1",
                "ctrl_addr": 0,
                "camera_id": camera.id,
                "reader_id": reader.id,
            }
        )
        unknown = cls.env["hr.rfid.event.system"].create(
            {
                "timestamp": fields.Datetime.now(),
                "event_action": "39",
                "error_description": "Unknown plate",
                "camera_id": camera.id,
                "door_id": reader.door_ids[:1].id,
            }
        )
        return {
            "cctv.camera": camera,
            "hr.rfid.event.user": passage,
            "hr.rfid.event.system": unknown,
        }

    def _seen(self, model, user, companies):
        """Whose records of this model the person sees with these companies on."""
        whose = {records[model].id: owner for owner, records in self.records.items()}
        found = (
            self.env[model]
            .with_user(user)
            .with_context(allowed_company_ids=companies.ids)
            .search([("id", "in", list(whose))])
        )
        return {whose[record.id] for record in found}

    def test_a_person_of_one_company_sees_its_cameras_and_the_shared_ones(self):
        for model in CHANGE:
            with self.subTest(model=model):
                self.assertEqual(
                    self._seen(model, self.works_in_one, self.ours), {"ours", "nobody"}
                )

    def test_a_person_of_two_companies_sees_those_that_are_switched_on(self):
        for model in CHANGE:
            for companies, seen in (
                (self.ours, {"ours", "nobody"}),
                (self.theirs, {"theirs", "nobody"}),
                (self.ours + self.theirs, {"ours", "theirs", "nobody"}),
            ):
                with self.subTest(model=model, companies=companies.mapped("name")):
                    self.assertEqual(
                        self._seen(model, self.works_in_both, companies), seen
                    )

    @mute_logger("odoo.addons.base.models.ir_access")
    def test_what_is_of_another_company_is_neither_opened_nor_changed(self):
        for model, change in CHANGE.items():
            for user in (self.works_in_one, self.works_in_both):
                theirs = (
                    self.records["theirs"][model]
                    .with_user(user)
                    .with_context(allowed_company_ids=self.ours.ids)
                )
                with self.subTest(model=model, user=user.login):
                    self.env.invalidate_all()
                    with self.assertRaises(AccessError):
                        theirs.read(["display_name"])
                    with self.assertRaises(AccessError):
                        theirs.write(change)
                    for operation in ("read", "write", "unlink"):
                        self.assertFalse(theirs.has_access(operation), operation)

    def test_ones_own_and_the_shared_are_changed(self):
        for model, change in CHANGE.items():
            for owner in ("ours", "nobody"):
                with self.subTest(model=model, owner=owner):
                    record = self.records[owner][model].with_user(self.works_in_one)
                    record.write(change)
                    self.env.flush_all()
                    self.env.invalidate_all()
                    self.assertEqual(
                        record.read(list(change)), [{"id": record.id, **change}]
                    )

    @mute_logger("odoo.addons.base.models.ir_access")
    def test_an_event_is_not_written_down_for_a_camera_of_another_company(self):
        for model in EVENTS:
            with self.subTest(model=model), self.assertRaises(AccessError):
                values = self.records["theirs"][model].copy_data()[0]
                self.env[model].with_user(self.works_in_one).create(values)
