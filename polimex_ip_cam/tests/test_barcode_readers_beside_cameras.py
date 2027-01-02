# Copyright 2026 Polimex Holding Ltd.
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
"""Cameras and barcode readers on one database, two companies.

Both kinds of reader have no controller. This module replaces the record rules
of hr_rfid with its own: what they keep apart there stays apart here, and what a
camera or a controller shows is seen by its company as before."""

from odoo.tests.common import TransactionCase, new_test_user, tagged

from odoo.addons.hr_rfid.tests.hardware import one_door


@tagged("post_install", "-at_install", "polimex_ip_cam", "ipcam_barcode")
class TestBarcodeReadersBesideCameras(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        Company = cls.env["res.company"]
        cls.ours = Company.create({"name": "Camera Company A"})
        cls.theirs = Company.create({"name": "Camera Company B"})
        cls.equipment = {
            company: cls._equipment_of(company, number)
            for number, company in enumerate((cls.ours, cls.theirs), start=1)
        }
        cls.manager = new_test_user(
            cls.env,
            login="camera_and_barcode_manager",
            groups="hr_rfid.hr_rfid_group_manager",
            company_id=cls.ours.id,
            company_ids=[(6, 0, cls.ours.ids)],
        )

    @classmethod
    def _equipment_of(cls, company, number):
        """What the company has at its doors, and what was recorded there:
        records by the kind of equipment."""
        env = cls.env["res.company"].with_company(company).env
        module = env["hr.rfid.webstack"].create(
            {
                "name": "Barcode %s" % number,
                "serial": "48150%s" % number,
                "key": "1A2B",
                "company_id": company.id,
                "available": "a",
                "active": True,
            }
        )
        barcode_reader = module._bc_reader(1)
        camera = env["cctv.camera"].create(
            {
                "name": "Camera %s" % number,
                "company_id": company.id,
                "ip_address": "192.0.2.%s" % number,
                "port": 80,
                "username": "operator",
                "password": "x",
                "tz": "Europe/Sofia",
            }
        )
        camera_event = env["hr.rfid.event.system"].create(
            {
                "camera_id": camera.id,
                "timestamp": "2026-11-11 10:00:00",
                "error_description": "Unknown plate",
            }
        )
        door, reader, _reader_out = one_door(env, "Door %s" % number, 7300 + number, 5)
        return {
            "barcode": {
                "reader": barcode_reader,
                "door": barcode_reader.door_ids,
                "said": cls._said(barcode_reader.door_ids, module),
                "nobody": cls._nobody_at(barcode_reader, barcode_reader.door_ids),
            },
            "camera": {
                "said": camera_event,
                "nobody": cls._nobody_at_a_camera(camera),
            },
            "controller": {
                "reader": reader,
                "door": door,
                "said": env["hr.rfid.event.system"].create(
                    {
                        "webstack_id": reader.webstack_id.id,
                        "controller_id": reader.controller_id.id,
                        "door_id": door.id,
                        "timestamp": "2026-11-11 10:00:00",
                        "error_description": "Forced",
                    }
                ),
                "nobody": cls._nobody_at(reader, door),
            },
        }

    @classmethod
    def _said(cls, door, module):
        return cls.env["hr.rfid.event.system"].create(
            {
                "webstack_id": module.id,
                "door_id": door.id,
                "timestamp": "2026-11-11 10:00:00",
                "error_description": "Unknown code",
            }
        )

    @classmethod
    def _nobody_at(cls, reader, door):
        """A pass nobody is known for."""
        return cls.env["hr.rfid.event.user"].create(
            {
                "reader_id": reader.id,
                "door_id": door.id,
                "event_action": "1",
                "event_time": "2026-11-11 10:00:00",
            }
        )

    @classmethod
    def _nobody_at_a_camera(cls, camera):
        """As the camera records a plate: with the camera itself."""
        passed = cls._nobody_at(
            camera.reader_ids[:1], camera.reader_ids[:1].door_ids[:1]
        )
        passed.camera_id = camera
        return passed

    def _sees(self, records, right="read"):
        # The records come from the environment they were made in.
        seen = self.env[records._name].with_user(self.manager).browse(records.ids)
        return seen._filtered_access(right)

    def test_each_company_sees_its_own_equipment_and_what_happened_there(self):
        for kind in ("barcode", "camera", "controller"):
            for what, record in self.equipment[self.ours][kind].items():
                with self.subTest(kind=kind, what=what, whose="ours"):
                    self.assertTrue(self._sees(record))
                    if what in ("said", "nobody"):
                        self.assertTrue(self._sees(record, "write"))
        for kind in ("barcode", "camera", "controller"):
            for what, record in self.equipment[self.theirs][kind].items():
                with self.subTest(kind=kind, what=what, whose="theirs"):
                    self.assertFalse(self._sees(record))
                    if what in ("said", "nobody"):
                        self.assertFalse(self._sees(record, "write"))

    def test_a_guest_of_no_company_is_seen_where_the_equipment_is_ours(self):
        guest = self.env["res.partner"].create({"name": "Guest", "company_id": False})
        for company, kind, seen in (
            (self.ours, "barcode", True),
            (self.theirs, "barcode", False),
            (self.ours, "controller", True),
            (self.theirs, "controller", False),
            (self.ours, "camera", True),
            (self.theirs, "camera", False),
        ):
            passed = self.equipment[company][kind]["nobody"]
            passed.contact_id = guest
            with self.subTest(kind=kind, company=company.name):
                self.assertEqual(bool(self._sees(passed)), seen)

    def test_a_guest_is_seen_by_who_shares_the_module_and_where_nobody_owns_it(self):
        guest = self.env["res.partner"].create({"name": "Guest", "company_id": False})
        theirs = self.equipment[self.theirs]
        at_the_door = theirs["controller"]["nobody"]
        at_the_camera = theirs["camera"]["nobody"]
        (at_the_door | at_the_camera).contact_id = guest
        self.assertFalse(self._sees(at_the_door | at_the_camera))

        at_the_door.reader_id.controller_id.webstack_id.shared_company_ids = self.ours
        at_the_camera.camera_id.company_id = False

        self.assertTrue(self._sees(at_the_door))
        self.assertTrue(self._sees(at_the_camera))

    def test_what_a_plain_module_says_is_for_its_company(self):
        """The rule of hr_rfid, carried by the one that takes its place."""
        events = self.env["hr.rfid.event.system"]
        for number, company in enumerate((self.ours, self.theirs), start=1):
            module = self.env["hr.rfid.webstack"].create(
                {
                    "name": "Plain %s" % number,
                    "serial": "48160%s" % number,
                    "key": "1A2B",
                    "company_id": company.id,
                }
            )
            events |= self._said(self.env["hr.rfid.door"], module)

        for right in ("read", "write"):
            self.assertEqual(self._sees(events, right).ids, events[0].ids)

    def test_an_event_of_nobodys_equipment_is_for_everybody(self):
        """NEGATIVE: a camera of no company, and an event that names nothing."""
        camera = self.equipment[self.theirs]["camera"]["said"].camera_id
        camera.company_id = False
        nothing = self._said(self.env["hr.rfid.door"], self.env["hr.rfid.webstack"])

        for right in ("read", "write"):
            self.assertTrue(
                self._sees(self.equipment[self.theirs]["camera"]["said"], right)
            )
            self.assertTrue(self._sees(nothing, right))

    def test_a_shared_module_shows_its_door_and_not_what_happened_there(self):
        """The company it is shared with may give access to the door; the codes
        nobody is known for are the owner's."""
        barcode = self.equipment[self.theirs]["barcode"]
        barcode["reader"].barcode_webstack_id.shared_company_ids = [(4, self.ours.id)]

        self.assertTrue(self._sees(barcode["reader"]))
        self.assertTrue(self._sees(barcode["door"]))
        self.assertFalse(self._sees(barcode["reader"], "write"))
        self.assertFalse(self._sees(barcode["said"]))
        self.assertFalse(self._sees(barcode["nobody"]))
        self.assertFalse(self._sees(barcode["nobody"], "write"))

    def test_a_camera_takes_no_place_at_the_barcode_door_of_another_company(self):
        """What the user's screen suggests as a default does not reach the readers
        and the door the camera makes for itself with all rights."""
        theirs = self.equipment[self.theirs]["barcode"]
        module = theirs["reader"].barcode_webstack_id
        self.manager.group_ids += self.env.ref("polimex_ip_cam.group_cctv_manager")

        camera = (
            self.env["cctv.camera"]
            .with_user(self.manager)
            .with_context(
                default_barcode_webstack_id=module.id,
                default_door_ids=[(4, theirs["door"].id)],
                default_controller_id=self.equipment[self.theirs]["controller"][
                    "reader"
                ].controller_id.id,
            )
            .create(
                {
                    "name": "Camera 3",
                    "ip_address": "192.0.2.3",
                    "port": 80,
                    "username": "operator",
                    "password": "x",
                    "tz": "Europe/Sofia",
                }
            )
            .sudo()
        )

        self.assertEqual(camera.company_id, self.ours)
        self.assertEqual(len(camera.reader_ids), 2)
        self.assertFalse(camera.reader_ids.barcode_webstack_id)
        self.assertFalse(camera.reader_ids.controller_id)
        self.assertEqual(len(camera.reader_ids.door_ids), 1)
        self.assertEqual(camera.reader_ids.door_ids.reader_ids, camera.reader_ids)
        self.assertEqual(module.barcode_reader_ids, theirs["reader"])
        self.assertEqual(theirs["door"].reader_ids, theirs["reader"])

    def test_the_buttons_of_a_camera_door_say_how_it_is_opened(self):
        camera = self.equipment[self.ours]["camera"]["said"].camera_id
        self.manager.group_ids += self.env.ref("hr_rfid.hr_rfid_view_door_open_close")
        self.manager.group_ids += self.env.ref("hr_rfid.hr_rfid_view_door_arm_disarm")
        # The camera comes from an environment of more companies than they have.
        door = (
            self.env["hr.rfid.door"]
            .with_user(self.manager)
            .browse(camera.reader_ids.door_ids.ids)
        )
        for button in ("open_door", "close_door", "arm_door", "disarm_door"):
            with self.subTest(button=button):
                said = getattr(door, button)()["params"]
                self.assertEqual(said["type"], "danger")
                self.assertIn("camera", said["message"])
                self.assertIn("plate", said["message"])

    def test_a_shared_controller_module_shows_everything_as_before(self):
        """NEGATIVE: the stricter rule is for barcode doors only."""
        controller = self.equipment[self.theirs]["controller"]
        controller["reader"].webstack_id.shared_company_ids = [(4, self.ours.id)]

        for what, record in controller.items():
            with self.subTest(what=what):
                self.assertTrue(self._sees(record))
