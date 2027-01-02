# Copyright 2027 Polimex Holding Ltd.
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
"""A duplicated camera is the same setup for ANOTHER device. With the readers or
the serial number of the first one, the passages of one are lost or written down
as passages through the door of the other."""

from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

from odoo.tests.common import TransactionCase, new_test_user, tagged

SERIAL = "COPYSUB0001"


@tagged("post_install", "-at_install", "polimex_ip_cam")
class TestACopiedCameraIsAnotherCamera(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.camera = cls.env["cctv.camera"].create(
            {
                "name": "Entrance",
                "ip_address": "10.0.0.61",
                "username": "admin",
                "password": "x",
                "tz": "Europe/Sofia",
                "serial_number": "MODEL " + SERIAL,
                "connection_status": "connected",
                "model": "CAM-1",
                "firmware": "V1",
                "last_heart_beat": "2027-01-01 10:00:00",
            }
        )
        cls.keeper = new_test_user(
            cls.env,
            login="keeps_the_cameras",
            # The menu of the cameras is in the RFID application.
            groups="hr_rfid.hr_rfid_group_officer,polimex_ip_cam.group_cctv_manager",
        )

    def _copy(self):
        # What was read with other rights must not answer for the person.
        self.env.flush_all()
        self.env.invalidate_all()
        return self.camera.with_user(self.keeper).copy().sudo()

    def test_the_copy_has_readers_of_its_own(self):
        readers = self.camera.reader_ids
        made = self._copy()
        self.assertEqual(made.ip_address, "10.0.0.61")
        self.assertEqual(len(made.reader_ids), 2)
        self.assertEqual(made.reader_ids.camera_id, made)
        self.assertEqual(self.camera.reader_ids, readers)

    def test_the_copy_is_not_taken_for_a_camera_that_has_answered(self):
        made = self._copy()
        self.assertFalse(made.serial_number)
        self.assertFalse(made.last_heart_beat)
        self.assertEqual(made.connection_status, "unknown")
        self.assertFalse(made.model)
        self.assertFalse(made.firmware)

    def _update(self):
        self.env.flush_all()
        path = (
            Path(__file__).parents[1]
            / "migrations"
            / "18.0.1.0.3"
            / "post-migration.py"
        )
        spec = spec_from_file_location("camera_readers_migration", path)
        script = module_from_spec(spec)
        spec.loader.exec_module(script)
        script.migrate(self.env.cr, "before")
        self.env.invalidate_all()

    def _duplicated_before(self):
        """The copy as it was made until now: with what is of the first camera."""
        made = self._copy()
        own = made.reader_ids
        made.reader_ids |= self.camera.reader_ids
        made.serial_number = self.camera.serial_number
        return made, own

    def test_a_camera_duplicated_before_lets_go_of_the_first(self):
        first = self.camera.reader_ids
        made, own = self._duplicated_before()
        made.connection_status = "connected"
        self._update()
        self.assertEqual(made.connection_status, "unknown")
        self.assertEqual(self.camera.connection_status, "connected")
        self.assertEqual(made.reader_ids, own)
        self.assertFalse(made.serial_number)
        self.assertEqual(self.camera.reader_ids, first)
        self.assertEqual(self.camera.serial_number, "MODEL " + SERIAL)

    def test_a_copy_checked_since_keeps_the_number_it_read(self):
        made, _own = self._duplicated_before()
        made.serial_number = "ITS OWN"
        self._update()
        self.assertEqual(made.serial_number, "ITS OWN")

    def test_a_copy_used_instead_of_the_first_keeps_its_number(self):
        made, own = self._duplicated_before()
        self.camera.active = False
        self._update()
        self.assertEqual(made.serial_number, "MODEL " + SERIAL)
        self.assertEqual(made.reader_ids, own)

    def test_a_copy_lets_go_of_the_readers_of_a_deleted_camera(self):
        made, own = self._duplicated_before()
        self.camera.unlink()
        self._update()
        self.assertEqual(made.reader_ids, own)

    def test_a_camera_keeps_the_only_readers_it_has(self):
        made, own = self._duplicated_before()
        made.reader_ids -= own
        kept = made.reader_ids
        self._update()
        self.assertTrue(kept)
        self.assertEqual(made.reader_ids, kept)
