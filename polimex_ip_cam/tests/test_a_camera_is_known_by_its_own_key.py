# Copyright 2026 Polimex Holding Ltd.
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
"""A camera sends its plates to an address nobody else can guess.

The address used to end with the serial number of the camera, which is printed
on its label. Now it ends with a key made for the camera, and:

- a camera set up before goes on working with its old address, untouched;
- once it has sent something to the new address, the old one is no longer
  enough for it: such a report counts only when it comes from the camera's IP;
- the manager sees on the camera that it still uses the old address, and the
  button that gives it the new one;
- a camera refused for sending to its old address again says so on its form,
  with the same button;
- the key is shown on no screen, in no report and in no log.
"""

from datetime import timedelta
from unittest.mock import MagicMock, patch

from odoo import fields
from odoo.exceptions import AccessError
from odoo.tests.common import HttpCase, TransactionCase, new_test_user, tagged

from odoo.addons.hr_rfid.tests.common import read_english
from odoo.addons.polimex_ip_cam.helpers.camera_api import HikvisionCamera

SERIAL = "KEYSUB0001"
FAR_AWAY = "10.0.0.51"
HERE = "127.0.0.1"
EVENT_PATH = "/ipcam/anpr/event"


def new_camera(env, **values):
    return env["cctv.camera"].create(
        {
            "name": "Key Cam",
            "company_id": env.company.id,
            "ip_address": FAR_AWAY,
            "port": 80,
            "username": "admin",
            "password": "x",
            "tz": "Europe/Sofia",
            "sub_serial_number": SERIAL,
            **values,
        }
    )


def address_given_to(camera):
    """The address the camera is told to send to by the button."""
    given = {}

    def _set(_api, config):
        given.update(config)
        return {"status": "success", "response": "ok"}

    with patch.object(HikvisionCamera, "set_http_host", _set):
        camera.action_set_http_host()
    return given["url"]


@tagged("post_install", "-at_install", "polimex_ip_cam", "ipcam_key")
class TestTheKeyOfACamera(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.camera = new_camera(cls.env)

    def test_the_address_carries_a_key_and_not_the_serial_number(self):
        address = address_given_to(self.camera)
        prefix, key = address.rsplit("/", 1)
        self.assertEqual(prefix, EVENT_PATH)
        self.assertGreaterEqual(len(key), 22)
        self.assertNotIn(SERIAL, address)
        self.assertEqual(
            address, address_given_to(self.camera), "pressed again, the address stays"
        )

    def test_every_camera_has_a_key_of_its_own(self):
        other = new_camera(
            self.env, sub_serial_number="KEYSUB0002", ip_address="10.0.0.52"
        )
        copied = self.camera.copy()
        keys = (self.camera | other | copied).mapped("event_secret")
        self.assertEqual(len(set(keys)), 3)
        self.assertTrue(all(keys))
        self.camera.event_address_key = "secret"
        self.assertFalse(self.camera.copy().event_address_key)

    def test_the_cameras_from_before_the_update_get_a_key_each(self):
        other = new_camera(
            self.env,
            sub_serial_number="KEYSUB0002",
            ip_address="10.0.0.52",
            active=False,
        )
        both = self.camera | other
        self.env.flush_all()
        self.env.cr.execute(
            "ALTER TABLE cctv_camera ALTER COLUMN event_secret DROP NOT NULL"
        )
        self.env.cr.execute(
            "UPDATE cctv_camera SET event_secret = NULL WHERE id IN %s",
            [tuple(both.ids)],
        )
        both._init_event_secret()
        self.env.invalidate_all()
        self.assertTrue(all(both.mapped("event_secret")))
        self.assertNotEqual(self.camera.event_secret, other.event_secret)

    def test_another_new_column_is_filled_as_odoo_does_it(self):
        self.env.flush_all()
        self.env.cr.execute(
            "UPDATE cctv_camera SET active = NULL WHERE id = %s", [self.camera.id]
        )
        self.camera._fields["active"]._init_column_data(self.camera)
        self.env.invalidate_all()
        self.assertTrue(self.camera.active)

    def test_the_old_address_read_from_the_camera_is_not_given_back_to_it(self):
        """ "Get Push Server Information" keeps what the camera has, address
        included; the next setting would send the serial number again."""
        for url in (f"{EVENT_PATH}/{SERIAL}", EVENT_PATH, f"{EVENT_PATH}/"):
            with self.subTest(url=url):
                self.camera.server_setup = f"ipAddress=192.0.2.5\nurl={url}\nportNo=80"
                self.assertEqual(
                    address_given_to(self.camera),
                    f"{EVENT_PATH}/{self.camera.event_secret}",
                )

    def test_an_address_of_its_own_keeps_what_is_around_the_key(self):
        self.camera.server_setup = f"url=/office{EVENT_PATH}/{SERIAL}?db=main"
        self.assertEqual(
            address_given_to(self.camera),
            f"/office{EVENT_PATH}/{self.camera.event_secret}?db=main",
        )
        self.camera.server_setup = "url=/somewhere/else"
        self.assertEqual(address_given_to(self.camera), "/somewhere/else")

    def test_the_key_is_not_kept_where_everybody_reads_it(self):
        """What is read back from the camera is shown to every camera user."""
        answer = {
            "status": "success",
            "response": {
                "url": f"{EVENT_PATH}/{self.camera.event_secret}",
                "portNo": "80",
            },
        }
        with patch.object(HikvisionCamera, "get_http_host", return_value=answer):
            self.camera.action_get_http_host()
        self.assertIn("portNo=80", self.camera.server_setup)
        self.assertIn(f"url={EVENT_PATH}/", self.camera.server_setup)
        self.assertNotIn(self.camera.event_secret, self.camera.server_setup)
        self.assertEqual(
            address_given_to(self.camera), f"{EVENT_PATH}/{self.camera.event_secret}"
        )

    def test_the_key_is_for_the_manager_only(self):
        self.camera.flush_recordset()
        user = new_test_user(
            self.env, login="key_user", groups="polimex_ip_cam.group_cctv_user"
        )
        self.assertTrue(self.camera.with_user(user).read(["name", "event_address_key"]))
        with self.assertRaises(AccessError):
            self.camera.with_user(user).read(["event_secret"])

    def _connection_checked(self, answer):
        """Check Connection pressed on a camera that is online and answers
        ``answer`` when it is given its address."""
        with (
            patch.object(
                HikvisionCamera,
                "check_connection",
                return_value={"status": "connected", "subserial": SERIAL},
            ),
            patch.object(
                HikvisionCamera, "set_http_host", return_value=answer
            ) as given,
            patch.object(
                type(self.camera), "action_set_entrance_param", return_value=True
            ),
            patch.object(type(self.camera), "action_get_snapshot", return_value=True),
        ):
            said = self.camera.action_check_connection()["params"]
        return said, given.call_args.args[0]["url"]

    def test_check_connection_gives_the_camera_its_address(self):
        said, address = self._connection_checked({"status": "success"})
        self.assertEqual(said["type"], "success")
        self.assertTrue(address.endswith(f"/{self.camera.event_secret}"))

    def test_the_setup_of_the_camera_is_sent_with_its_address(self):
        self.camera.server_setup = (
            "ANPR.detectionUpLoadPicturesType=none\nSubscribeEvent.heartbeat=45"
        )
        with patch.object(
            HikvisionCamera, "set_http_host", return_value={"status": "success"}
        ) as given:
            said = self.camera.action_set_http_host()["params"]
        self.assertEqual(said["type"], "success")
        sent = given.call_args.args[0]
        self.assertEqual(sent["ANPR"], {"detectionUpLoadPicturesType": "none"})
        self.assertEqual(
            sent["SubscribeEvent"], {"heartbeat": "45", "eventMode": "all"}
        )

    def test_check_connection_says_when_the_address_was_not_accepted(self):
        """Green would hide that the plates go to the old address, or nowhere."""
        said, address = self._connection_checked(
            {"status": "failed", "error": f"bad url {self.camera.event_secret}"}
        )
        self.assertTrue(address.endswith(f"/{self.camera.event_secret}"))
        self.assertEqual(said["type"], "warning")
        self.assertIn("bad url ***", said["message"])
        self.assertIn("Set Push Server Information", said["message"])
        self.assertEqual(self.camera.connection_status, "connected")

    def test_a_camera_that_repeats_what_it_was_sent_does_not_tell_the_key(self):
        """Not an XML answer: shown and logged as it came, address included."""
        sent = []

        def _put(_url, data=None, **_kwargs):
            sent.append(data.decode())
            return MagicMock(status_code=status, text=f"echo {data.decode()}")

        api = "odoo.addons.polimex_ip_cam.helpers.camera_api.requests"
        for status in (400, 200):
            with (
                self.subTest(status=status),
                patch(f"{api}.get", return_value=MagicMock(status_code=404)),
                patch(f"{api}.put", side_effect=_put),
                self.assertLogs("odoo.addons.polimex_ip_cam", "DEBUG") as log,
            ):
                said = self.camera.action_set_http_host()["params"]["message"]
            if status == 400:
                self.assertIn("***", said, "the reason stays, without the key")
            self.assertIn(self.camera.event_secret, sent[-1])
            self.assertNotIn(self.camera.event_secret, "\n".join(log.output) + said)

    def test_a_camera_that_refuses_without_a_word_is_a_refusal(self):
        """A wrong password is often answered with an empty page."""
        api = "odoo.addons.polimex_ip_cam.helpers.camera_api.requests"
        with (
            patch(f"{api}.get", return_value=MagicMock(status_code=401, text="")),
            patch(f"{api}.put", return_value=MagicMock(status_code=401, text="")),
        ):
            said = self.camera.action_set_http_host()["params"]
        self.assertEqual(said["type"], "danger")
        self.assertIn("401", said["message"])
        self.assertTrue(self._connection_checked({"status": "failed"})[0]["message"])
        self.assertEqual(
            self._connection_checked({"status": "failed", "error": ""})[0]["type"],
            "warning",
        )

    def test_the_answer_kept_on_a_command_does_not_tell_the_key(self):
        command = self.env["cctv.camera.command"].create(
            {
                "camera_id": self.camera.id,
                "command_type": "set_http_host",
                "request_data": "{}",
            }
        )
        answer = {"status": "failed", "error": f"echo {self.camera.event_secret}"}
        with patch.object(HikvisionCamera, "set_http_host", return_value=answer):
            command.action_execute()
        self.assertIn("echo ***", command.response_data)
        self.assertNotIn(self.camera.event_secret, command.response_data)

    def test_a_user_of_the_cameras_opens_the_readers(self):
        user = new_test_user(
            self.env, "key_reader_user", "polimex_ip_cam.group_cctv_user"
        )
        action = self.camera.with_user(user).action_show_reader()
        self.assertEqual(action["res_model"], "hr.rfid.reader")
        self.assertEqual(action["domain"], [("camera_id", "in", self.camera.ids)])

    def test_the_self_test_is_offered_to_the_manager_only(self):
        """A user of the cameras would only be refused by its window."""
        for group, offered in (("user", False), ("manager", True)):
            user = new_test_user(
                self.env, f"key_self_{group}", f"polimex_ip_cam.group_cctv_{group}"
            )
            view = self.env["cctv.camera"].with_user(user).get_view(view_type="form")
            with self.subTest(group=group):
                self.assertEqual("action_camera_diagnostics" in view["arch"], offered)
                self.assertEqual(
                    self.env["cctv.camera.diagnostic"]
                    .with_user(user)
                    .has_access("create"),
                    offered,
                )


@tagged("post_install", "-at_install", "polimex_ip_cam", "ipcam_key")
class TestWhatACameraSendsIsAccepted(HttpCase):
    """The camera is 10.0.0.51 and the test client is 127.0.0.1: only a key can
    be what lets the report in."""

    _registry_readonly_enabled = False

    def setUp(self):
        super().setUp()
        read_english(self.env)
        self.camera = new_camera(self.env)

    def _plate(self, plate, key=None, serial=SERIAL):
        body = (
            '<EventNotificationAlert xmlns="http://www.isapi.org/ver20/XMLSchema">'
            f"<deviceUUID>{serial}</deviceUUID><eventType>ANPR</eventType>"
            "<dateTime>2026-06-11T09:00:00+02:00</dateTime>"
            f"<ANPR><licensePlate>{plate}</licensePlate>"
            "<barrierGateCtrlType>0</barrierGateCtrlType></ANPR></EventNotificationAlert>"
        )
        return self._send("anpr.xml", body, key)

    def _heartbeat(self, key=None, ip=FAR_AWAY):
        body = f"<heartBeat><ipAddress>{ip}</ipAddress><dateTime>2026-06-11T09:00:00</dateTime></heartBeat>"
        return self._send("heartBeat.xml", body, key)

    def _send(self, name, body, key):
        self.env.flush_all()
        answer = self.url_open(
            EVENT_PATH + (f"/{key}" if key else ""),
            files={name: (name, body.encode(), "application/xml")},
        )
        self.env.invalidate_all()
        return answer

    def _recorded(self):
        found = 0
        for model in ("hr.rfid.event.system", "hr.rfid.event.user"):
            found += (
                self.env[model]
                .sudo()
                .search_count([("camera_id", "=", self.camera.id)])
            )
        return found

    def _is_let_in(self, send, *args, **kwargs):
        before = self._recorded()
        answer = send(*args, **kwargs)
        return answer.status_code == 200 and self._recorded() == before + 1

    def test_a_camera_from_before_goes_on_with_its_serial_number(self):
        """Nobody has touched it after the update."""
        for plate in ("OLD0001", "OLD0002"):
            self.assertTrue(self._is_let_in(self._plate, plate, SERIAL))
        self.assertEqual(self.camera.event_address_key, "serial")
        self.assertEqual(self._heartbeat(SERIAL).status_code, 200)
        self.assertTrue(self.camera.last_heart_beat)

    def test_the_key_lets_the_camera_in_from_any_address(self):
        self.assertTrue(
            self._is_let_in(self._plate, "NEW0001", self.camera.event_secret)
        )
        self.assertEqual(self.camera.event_address_key, "secret")

    def test_a_camera_whose_address_changes_is_still_let_in(self):
        """A new address from the router or the provider: the key is enough."""
        self._heartbeat(self.camera.event_secret)
        for address in ("10.0.0.77", False):
            with self.subTest(address=address):
                self.camera.ip_address = address or "camera.example.com"
                self.assertTrue(
                    self._is_let_in(self._plate, "MOVED001", self.camera.event_secret)
                )
                self.camera.last_heart_beat = False
                self._heartbeat(self.camera.event_secret, ip="172.16.0.9")
                self.assertTrue(self.camera.last_heart_beat)

    def test_the_log_says_why_a_heartbeat_was_not_taken(self):
        for key, reason in (
            ("a-key-of-nobody", "an unknown key"),
            (None, "no key"),
        ):
            with (
                self.subTest(key=key),
                self.assertLogs("odoo.addons.polimex_ip_cam", "WARNING") as log,
            ):
                self._heartbeat(key)
            self.assertIn(reason, "\n".join(log.output))
            self.assertNotIn("a-key-of-nobody", "\n".join(log.output))

    def test_after_the_key_was_used_the_serial_number_opens_nothing(self):
        self.assertTrue(self._is_let_in(self._plate, "OLD0003", SERIAL))
        self._heartbeat(self.camera.event_secret)
        self.assertEqual(
            self.camera.event_address_key, "secret", "a heartbeat is enough"
        )
        for plate, key in (
            ("FALSE001", SERIAL),
            ("FALSE002", None),
            ("FALSE003", "nobody"),
        ):
            with self.subTest(key=key):
                before = self._recorded()
                self.assertEqual(self._plate(plate, key).status_code, 404)
                self.assertEqual(self._recorded(), before)
        self.assertEqual(self.camera.event_address_key, "secret")
        self.assertTrue(
            self._is_let_in(self._plate, "NEW0002", self.camera.event_secret)
        )

    def test_from_the_address_of_the_camera_the_old_way_is_left(self):
        """A camera reset to its first settings, on the same network."""
        self._heartbeat(self.camera.event_secret)
        self.camera.ip_address = HERE
        for key in (SERIAL, None):
            with self.subTest(key=key):
                self.assertTrue(self._is_let_in(self._plate, "HERE0001", key))

    def test_switching_the_address_check_off_does_not_undo_the_key(self):
        """The check is switched off for cameras whose address is not seen;
        one that has shown its key does not need that."""
        self.env["ir.config_parameter"].sudo().set_str(
            "polimex_ip_cam.anpr_verify_source_ip", "0"
        )
        self.assertTrue(
            self._is_let_in(self._plate, "OFF0001", None), "as before the update"
        )
        self._heartbeat(self.camera.event_secret)
        self.camera.last_heart_beat = False
        for key in (SERIAL, None):
            with self.subTest(key=key):
                self.assertEqual(self._plate("FALSE004", key).status_code, 404)
                self._heartbeat(key)
                self.assertFalse(self.camera.last_heart_beat)

    def test_a_refused_camera_says_so_on_its_form(self):
        """Reset, or restored from an old copy of its settings, it sends to the
        old address again: without a trace it would only fall silent."""
        for send in (self._plate, self._heartbeat):
            self._heartbeat(self.camera.event_secret)
            self.assertFalse(self.camera.old_address_refused_at)
            with self.subTest(send=send.__name__):
                send(*(["BACK0001"] if send == self._plate else []), SERIAL)
                self.assertTrue(self.camera.old_address_refused_at)
                self.assertEqual(self.camera.event_address_key, "secret")
        self._heartbeat(self.camera.event_secret)
        self.assertEqual(self._plate("BACK0002", None).status_code, 404)
        self.assertTrue(self.camera.old_address_refused_at)

    def test_a_refused_camera_is_noted_once_and_not_for_every_plate(self):
        self._heartbeat(self.camera.event_secret)
        first = fields.Datetime.now() - timedelta(hours=1)
        self.camera.old_address_refused_at = first
        lines = len(self.camera.message_ids)
        for plate in ("BACK0003", "BACK0004"):
            self.assertEqual(self._plate(plate, SERIAL).status_code, 404)
        self.assertEqual(self.camera.old_address_refused_at, first)
        self.assertEqual(len(self.camera.message_ids), lines)

    def test_nothing_is_noted_on_a_camera_that_was_not_refused(self):
        """A camera from before, or one no camera of ours answers for."""
        self.assertTrue(self._is_let_in(self._plate, "OLD0005", SERIAL))
        self.assertEqual(self._plate("FALSE005", None).status_code, 404)
        self.assertFalse(self.camera.old_address_refused_at)
        self._heartbeat(self.camera.event_secret)
        self._heartbeat("a-key-of-nobody")
        self._heartbeat(None)
        self.assertFalse(self.camera.old_address_refused_at)

    def test_the_serial_number_of_one_camera_is_not_answered_by_another(self):
        other = new_camera(
            self.env, sub_serial_number="KEYSUB0002", ip_address="10.0.0.52"
        )
        self._heartbeat(other.event_secret)
        self.assertTrue(self._is_let_in(self._plate, "OLD0004", SERIAL))
        self.assertEqual(self.camera.event_address_key, "serial")

    def test_no_key_is_written_in_the_log(self):
        with self.assertLogs("odoo.addons.polimex_ip_cam", "DEBUG") as log:
            self._plate("LOG0001", self.camera.event_secret)
            self._plate("LOG0002", "a-key-of-nobody", serial="KEYSUB0009")
            self._heartbeat("a-key-of-nobody")
        written = "\n".join(log.output)
        self.assertIn("matched no camera", written)
        self.assertIn("did not match any", written)
        self.assertNotIn(self.camera.event_secret, written)
        self.assertNotIn("a-key-of-nobody", written)

    def test_the_manager_moves_a_camera_to_its_key_tour(self):
        """Process: the form of a camera with the old address says so, the
        button beside it gives the new one, and after the first report from
        the camera the warning is gone."""
        self._heartbeat(SERIAL)
        given = {}

        def _set(_api, config):
            given.update(config)
            return {"status": "success", "response": "ok"}

        url = f"/odoo/action-polimex_ip_cam.action_cctv_camera/{self.camera.id}"
        new_test_user(
            self.env,
            login="key_manager",
            # The menu of the cameras is in the RFID application.
            groups="hr_rfid.hr_rfid_group_officer,polimex_ip_cam.group_cctv_manager",
            company_id=self.env.company.id,
            lang="en_US",
        )
        with patch.object(HikvisionCamera, "set_http_host", _set):
            self.start_tour(url, "ipcam_old_address_tour", login="key_manager")
        self.assertEqual(given["url"], f"{EVENT_PATH}/{self.camera.event_secret}")
        self._heartbeat(given["url"].rsplit("/", 1)[1])
        self.start_tour(url, "ipcam_new_address_tour", login="key_manager")
        # The camera is reset: refused, it says so and is given its address again.
        self._plate("BACK0005", SERIAL)
        with patch.object(HikvisionCamera, "set_http_host", _set):
            self.start_tour(url, "ipcam_refused_camera_tour", login="key_manager")
        self._heartbeat(given["url"].rsplit("/", 1)[1])
        self.start_tour(url, "ipcam_new_address_tour", login="key_manager")
