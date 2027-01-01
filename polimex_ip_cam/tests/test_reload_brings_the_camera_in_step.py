# Copyright 2026 Polimex Holding Ltd..
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
"""Reload Whitelist makes the camera hold what Odoo says: it lets nobody back in
who was stopped, and says so when it could not look at the whole list."""

from datetime import timedelta
from unittest.mock import patch

import requests

from odoo.tests.common import new_test_user, tagged

from odoo.addons.polimex_ip_cam.helpers.camera_api import HikvisionCamera
from odoo.addons.polimex_ip_cam.models.cctv_camera_command import CctvCameraCommand

from .fake_camera import Answer, WaitingCase


@tagged("post_install", "-at_install", "polimex_ip_cam", "ipcam_plates")
class TestReloadBringsTheCameraInStep(WaitingCase):
    def setUp(self):
        super().setUp()
        answers = patch.object(
            HikvisionCamera, "check_connection", return_value={"status": "connected"}
        )
        answers.start()
        self.addCleanup(answers.stop)

    def _row(self, card, camera=None, category="whitelist"):
        """A row the camera was not told of."""
        rels = self.env["cctv.camera.rfid.rel"].with_context(no_hardware_commands=True)
        return rels.create(
            {
                "camera_id": (camera or self.camera).id,
                "card_id": card.id,
                "list_category": category,
            }
        )

    def test_reload_leaves_only_what_is_allowed_and_what_is_refused(self):
        quiet = {"no_hardware_commands": True}
        allowed = self._card("CB1001AA")
        archived = self._card("CB1002AA")
        expired = self._card("CB1003AA", deactivate_on=self.start + timedelta(days=1))
        on_both = self._card("CB1004AA")
        refused_first = self._card("CB1006AA")
        self._row(refused_first, category="blacklist")
        for card in allowed + archived + expired + on_both + refused_first:
            self._row(card)
        self._row(on_both, category="blacklist")
        archived.with_context(**quiet).action_archive()
        expired.with_context(**quiet).write(
            {"deactivate_on": self.start - timedelta(days=1), "active": True}
        )
        self.assertTrue(expired.active, "only its term keeps it out")
        # What the camera holds from before, a plate nobody here knows as well.
        self.device.plates = {"CB100%dAA" % number: {} for number in range(1, 6)}

        with self._saved():
            self.camera.action_reload_whitelist()

        self.assertEqual(
            {plate: row["listType"] for plate, row in self.device.plates.items()},
            {
                "CB1001AA": "allowList",
                "CB1004AA": "blockList",
                "CB1006AA": "blockList",
            },
        )

    def test_reload_sends_a_long_list_in_batches(self):
        for number in range(5):
            self._row(self._card("CB100%dAA" % number))
        self.device.plates = {"CB200%dBB" % number: {} for number in range(5)}

        with (
            patch(
                "odoo.addons.polimex_ip_cam.models.cctv_camera_command"
                ".PLATE_SYNC_BATCH",
                2,
            ),
            self._saved(),
        ):
            said = self.camera.action_reload_whitelist()["params"]

        self.assertEqual(
            set(self.device.plates), {"CB100%dAA" % number for number in range(5)}
        )
        self.assertEqual(len(self._commands()), 6)
        self.assertIn("5 plate(s) queued for sending; 5 foreign", said["message"])

    def test_reload_says_that_the_list_was_not_read_to_its_end(self):
        """Then nothing is taken off by a guess, and the person knows it."""
        self._row(self._card("CB1001AA"))
        self.device.plates = {"CB5%03dBB" % number: {} for number in range(150)}
        self.device.odd_pages = {2: "not a list"}

        said = self._reload_as_a_person_does()

        self.assertEqual(len(self.device.plates), 151)
        self.assertEqual(said["type"], "warning")
        self.assertIn(self.camera.name, said["message"])
        self.assertIn("could not be read to its end", said["message"])
        self.assertIn("reload the list again later", said["message"])

    def test_reload_says_that_the_camera_was_cut_off_while_it_was_read(self):
        self._row(self._card("CB1001AA"))

        def lose(what, plates):
            if what == "read":
                raise requests.exceptions.ReadTimeout("read timed out")

        self.device.meanwhile = lose

        said = self._reload_as_a_person_does()

        self.assertIn("reload the list again later", said["message"])

    def test_reload_says_that_the_camera_was_busy_while_it_was_read(self):
        """It shows its list a little later: nobody goes to clean it by hand."""
        self._row(self._card("CB1001AA"))
        self.device.instead = lambda what, plates: (
            what == "read" and Answer(403, '{"subStatusCode":"deviceBusy"}')
        )

        said = self._reload_as_a_person_does()

        self.assertIn("reload the list again later", said["message"])
        self.assertNotIn("in the camera itself", said["message"])

    def test_reload_says_when_the_camera_does_not_give_its_list(self):
        """Reloading again would never help: the person reads what the camera
        answered and looks at the list in the camera itself."""
        self._row(self._card("CB1001AA"))
        self.device.plates = {"CB9009AA": {}}
        secret = self.camera.event_secret
        self.device.refuses_reading = "notSupport %s" % secret

        said = self._reload_as_a_person_does()

        self.assertEqual(set(self.device.plates), {"CB1001AA", "CB9009AA"})
        self.assertEqual(said["type"], "warning")
        self.assertIn(self.camera.name, said["message"])
        self.assertIn("notSupport", said["message"])
        self.assertNotIn(secret, said["message"])
        self.assertIn("in the camera itself", said["message"])
        self.assertNotIn("again later", said["message"])

    def test_the_person_sees_what_the_reload_says(self):
        """The screen shows it and the numbers on the form are read anew."""
        self._row(self._card("CB1001AA"))
        self.device.plates = {"CB9009AA": {}}

        self._reload_as_a_person_does(kind="success")

        self.assertEqual(set(self.device.plates), {"CB1001AA"})

    def _reload_as_a_person_does(self, kind="warning"):
        """Action > Reload Whitelist, by a manager of the cameras."""
        manager = new_test_user(
            self.env,
            login="reloads",
            groups="polimex_ip_cam.group_cctv_manager",
            company_id=self.env.company.id,
        )
        action = self.env.ref("polimex_ip_cam.action_server_reload_whitelist")
        with self._saved():
            shown = (
                action.with_user(manager)
                .with_context(
                    active_model="cctv.camera",
                    active_id=self.camera.id,
                    active_ids=self.camera.ids,
                )
                .run()
            )
        self.assertEqual(shown["tag"], "display_notification")
        self.assertEqual(shown["params"]["type"], kind)
        self.assertEqual(shown["params"]["next"]["tag"], "soft_reload")
        return shown["params"]

    def test_a_mistake_at_one_camera_does_not_stop_the_reload_of_another(self):
        other = self._new_camera("192.0.2.12")
        self._row(self._card("CB1001AA"))
        self._row(self._card("CB2002BB"), other)
        self.devices["192.0.2.12"].plates = {"CB9009AA": {}}
        real = CctvCameraCommand._create_for_plates

        def broken(commands, camera, *args, **kwargs):
            if camera == self.camera:
                raise ValueError("odd")
            return real(commands, camera, *args, **kwargs)

        with (
            patch.object(CctvCameraCommand, "_create_for_plates", broken),
            self._saved(),
        ):
            said = (self.camera + other).action_reload_whitelist()["params"]

        self.assertEqual(set(self.devices["192.0.2.12"].plates), {"CB2002BB"})
        self.assertEqual(said["type"], "warning")
        self.assertIn(f"not all plates of {self.camera.name} are", said["message"])

    def _self_test(self):
        ok = {"status": "success", "response": {}}
        with patch.multiple(
            HikvisionCamera,
            check_connection=lambda _self: {"status": "connected"},
            get_snapshot=lambda _self: ok,
            get_time_config=lambda _self: ok,
            get_http_host=lambda _self: ok,
            get_entrance_param=lambda _self: ok,
            probe_vcl_capabilities=lambda _self: {"status_code": 403},
            export_lp_list_xml=lambda _self: {"status_code": 403},
        ):
            problems, details = self.camera._run_camera_diagnostics()
        return str(problems), str(details)

    def test_the_self_test_does_not_count_a_list_it_could_not_read(self):
        """None is no number of plates."""
        self.device.odd_pages = {1: self.device.page(["CB1001AA"])}

        problems, details = self._self_test()

        self.assertIn("The plate list on the camera cannot be read", problems)
        self.assertNotIn("None", problems + details)

    def test_the_self_test_counts_the_list_it_read(self):
        self.device.plates = {"CB1001AA": {}, "CB1002AA": {}}

        problems, details = self._self_test()

        self.assertIn("plates on the camera: 2 / recorded here: 0", details)
        self.assertNotIn("cannot be read", problems)
