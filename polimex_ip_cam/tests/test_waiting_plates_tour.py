# Copyright 2026 Polimex Holding Ltd..
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
"""On the form of the camera a person sees which plates it does not have yet."""

from unittest.mock import patch

from odoo.tests.common import HttpCase, new_test_user, tagged
from odoo.tests.test_cursor import TestCursor
from odoo.tools import mute_logger

from odoo.addons.polimex_ip_cam.helpers.camera_api import HikvisionCamera

from .fake_camera import Answer, CameraCase


@tagged("post_install", "-at_install", "polimex_ip_cam", "ipcam_plates")
class TestWaitingPlatesTour(CameraCase, HttpCase):
    def _stop_a_plate_while_the_camera_is_off(self, how="silent"):
        """
        :param how: silent - it does not answer; refuses - it does not agree
        """
        with self._saved():
            rel = self._on_list(self._card("CB1001AA"))
        setattr(self.device, how, True)
        with (
            mute_logger(
                "odoo.addons.polimex_ip_cam.helpers.camera_api",
                "odoo.addons.polimex_ip_cam.models.cctv_camera_command",
            ),
            self._saved(),
        ):
            rel.unlink()
        self.assertIn("CB1001AA", self.device.plates)
        self.device.silent = False

    def _tour_as(self, group, name):
        user = new_test_user(
            self.env,
            login="waiting_plates",
            # The menu of the cameras is in the RFID application.
            groups="hr_rfid.hr_rfid_group_officer,polimex_ip_cam.%s" % group,
            company_id=self.env.company.id,
            lang="en_US",
        )
        commit = TestCursor.commit

        def commit_and_send(cursor):
            # A test cursor forgets what was to follow the save.
            hooks = list(cursor.postcommit._funcs)
            commit(cursor)
            for hook in hooks:
                hook()

        with patch.object(TestCursor, "commit", commit_and_send):
            self.start_tour(
                "/odoo/action-polimex_ip_cam.action_cctv_camera/%s" % self.camera.id,
                name,
                login=user.login,
            )

    def test_the_manager_sends_what_the_camera_does_not_have_tour(self):
        self._stop_a_plate_while_the_camera_is_off()

        self._tour_as("group_cctv_manager", "ipcam_waiting_plates_tour")

        self.assertFalse(self.device.plates)

    def test_the_manager_corrects_the_address_and_sends_tour(self):
        with self._saved():
            rel = self._on_list(self._card("CB1001AA"))
        self.camera.ip_address = "192.168..10"
        with (
            mute_logger(
                "odoo.addons.polimex_ip_cam.helpers.camera_api",
                "odoo.addons.polimex_ip_cam.models.cctv_camera_command",
            ),
            self._saved(),
        ):
            rel.unlink()

        self._tour_as("group_cctv_manager", "ipcam_wrong_address_tour")

        self.assertFalse(self.device.plates)

    def test_the_manager_sends_when_the_camera_is_ready_tour(self):
        with self._saved():
            rel = self._on_list(self._card("CB1001AA"))
        answers = [Answer(503, "still starting")]
        self.device.instead = lambda what, plates: (
            what == "remove" and answers and answers.pop()
        )
        with (
            mute_logger(
                "odoo.addons.polimex_ip_cam.helpers.camera_api",
                "odoo.addons.polimex_ip_cam.models.cctv_camera_command",
            ),
            self._saved(),
        ):
            rel.unlink()

        self._tour_as("group_cctv_manager", "ipcam_not_ready_tour")

        self.assertFalse(self.device.plates)

    def test_a_user_sees_it_and_does_not_send_tour(self):
        self._stop_a_plate_while_the_camera_is_off()

        self._tour_as("group_cctv_user", "ipcam_waiting_plates_look_tour")

        self.assertIn("CB1001AA", self.device.plates)

    def _refused_for_the_last_time(self):
        self._stop_a_plate_while_the_camera_is_off("refuses")
        command = self._commands()[-1]
        self.assertEqual(command.state, "error")
        command.write({"retry_count": 5, "retry_on": False})

    def test_the_manager_reads_why_a_plate_was_refused_tour(self):
        self._refused_for_the_last_time()

        self._tour_as("group_cctv_manager", "ipcam_refused_plate_tour")

    def test_a_user_reads_why_a_plate_was_refused_tour(self):
        self._refused_for_the_last_time()
        self._order("remove_plate", "CB2002BB")
        self.env.cr.postcommit.clear()

        self._tour_as("group_cctv_user", "ipcam_refused_plate_look_tour")

    def test_the_manager_is_told_that_the_list_was_not_read_tour(self):
        self.device.plates = {"CB5%03dBB" % number: {} for number in range(150)}
        self.device.odd_pages = {2: "not a list"}

        with patch.object(
            HikvisionCamera, "check_connection", return_value={"status": "connected"}
        ):
            self._tour_as("group_cctv_manager", "ipcam_reload_whitelist_tour")

        self.assertEqual(len(self.device.plates), 150)


@tagged("post_install", "-at_install", "polimex_ip_cam", "ipcam_plates")
class TestWaitingPlatesTourPhone(TestWaitingPlatesTour):
    browser_size = "375x667"
    touch_enabled = True
    allow_inherited_tests_method = True


@tagged("post_install", "-at_install", "polimex_ip_cam", "ipcam_plates")
class TestWaitingPlatesTourTablet(TestWaitingPlatesTour):
    browser_size = "820x1180"
    touch_enabled = True
    allow_inherited_tests_method = True
