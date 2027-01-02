# Copyright 2027 Polimex Holding Ltd.
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
"""A duplicated camera is the same setup for ANOTHER device. With the readers or
the serial number of the first one, the passages of one are lost or written down
as passages through the door of the other."""

from odoo.tests.common import TransactionCase, new_test_user, tagged

from odoo.addons.hr_rfid.tests.hardware import run_post_migration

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
                "sub_serial_number": SERIAL,
                "connection_status": "connected",
                "model": "CAM-1",
                "firmware": "V1",
                "lp_record_shape": "no_card",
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
        self.assertFalse(made.sub_serial_number)
        self.assertFalse(made.last_seen)
        self.assertFalse(made.last_heart_beat)
        self.assertEqual(made.connection_status, "unknown")
        self.assertFalse(made.model)
        self.assertFalse(made.firmware)
        self.assertEqual(made.lp_record_shape, "full")

    def test_the_events_of_the_first_camera_still_find_it(self):
        self._copy()
        for told in (SERIAL, "MODEL " + SERIAL):
            with self.subTest(told):
                self.assertEqual(
                    self.env["cctv.camera"]._resolve_anpr_camera(told, False, False),
                    self.camera,
                )

    def _update(self):
        run_post_migration(self.env, "19.0.1.21.7", "before", module="polimex_ip_cam")

    def _duplicated_before(self):
        """The copy as it was made until now: with what is of the first camera."""
        made = self._copy()
        own = made.reader_ids
        made.reader_ids |= self.camera.reader_ids
        made.serial_number = self.camera.serial_number
        made.sub_serial_number = self.camera.sub_serial_number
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
        self.assertFalse(made.sub_serial_number)
        self.assertEqual(self.camera.reader_ids, first)
        self.assertEqual(self.camera.serial_number, "MODEL " + SERIAL)

    def test_a_copy_checked_since_keeps_the_number_it_read(self):
        made, _own = self._duplicated_before()
        made.serial_number = "ITS OWN"
        made.sub_serial_number = "ITS OWN"
        self._update()
        self.assertEqual(made.serial_number, "ITS OWN")
        self.assertEqual(made.sub_serial_number, "ITS OWN")

    def test_only_the_number_of_the_first_camera_is_cleared(self):
        made, _own = self._duplicated_before()
        made.sub_serial_number = "ITS OWN"
        self._update()
        self.assertFalse(made.serial_number)
        self.assertEqual(made.sub_serial_number, "ITS OWN")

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
