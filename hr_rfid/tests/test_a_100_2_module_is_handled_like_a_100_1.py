# Part of Polimex Modules. See LICENSE file for full copyright and licensing details.
"""The 100.2 is the newer module of the same family as the 100.1: the same pages,
the same reports. What a person does with a 100.1 from Odoo - set it up, restart
it - works with a 100.2 too, and Odoo never says that it restarted a module it
sent nothing to."""

from types import SimpleNamespace
from unittest.mock import patch

import requests

from odoo.exceptions import UserError, ValidationError
from odoo.tests.common import TransactionCase, tagged

ADDRESS = "192.0.2.12"
WEBSTACK = "odoo.addons.hr_rfid.models.hr_rfid_webstack"
# What the firmware session of the 100.2 tried on the board itself (26.12.2026):
# answered with 200, port 0 off, port 2 (the RS485 terminal) for controllers.
PORTS = [
    {
        "br": 9600,
        "db": 3,
        "fc": 0,
        "ft": 122,
        "port": 0,
        "pr": 0,
        "rt": False,
        "sb": 1,
        "usage": 0,
    },
    {
        "br": 9600,
        "db": 3,
        "fc": 0,
        "ft": 122,
        "port": 2,
        "pr": 0,
        "rt": False,
        "sb": 1,
        "usage": 1,
    },
]


@tagged("post_install", "-at_install", "rfid_webstack")
class TestA100_2ModuleIsHandledLikeA100_1(TransactionCase):
    def setUp(self):
        super().setUp()
        self.asked = []
        self.env["res.lang"]._activate_lang("en_US")
        self.env = self.env(context=dict(self.env.context, lang="en_US"))

    def _module(self, serial, hw_version, version=False):
        return self.env["hr.rfid.webstack"].create(
            {
                "name": "Gate",
                "serial": serial,
                "hw_version": hw_version,
                "version": version,
                "last_ip": ADDRESS,
                "behind_nat": False,
                "active": True,
            }
        )

    def _with_the_module(self, action, status=200, reason="OK"):
        """Do ``action`` while the module answers this to everything it is asked."""

        def answers(how):
            def ask(url=None, **sent):
                self.asked.append((how, url.removeprefix(f"http://{ADDRESS}"), sent))
                return SimpleNamespace(
                    status_code=status, reason=reason, text="", json=dict
                )

            return ask

        with (
            patch(f"{WEBSTACK}.get_local_ip", return_value="192.0.2.1"),
            patch.object(requests, "get", side_effect=answers("get")),
            patch.object(requests, "post", side_effect=answers("post")),
        ):
            return action()

    def _pages(self):
        return [page for _how, page, _sent in self.asked]

    def test_the_set_up_of_a_100_2_sets_its_ports_and_its_server(self):
        """A person presses the set up button of a 100.2: its RS485 port is set
        for controllers and it is told where to report, as with a 100.1."""
        for serial, hw_version in (("470101", "100.1"), ("470102", "100.2")):
            with self.subTest(hw_version=hw_version):
                self.asked.clear()
                module = self._module(serial, hw_version, "1.99")
                self._with_the_module(module.action_set_webstack_settings)
                self.assertEqual(
                    self._pages(),
                    [
                        "/config.json",
                        "/protect/uart/conf",
                        "/protect/config.htm",
                        "/sdk/status.json?dev=0",
                    ],
                )
                self.assertEqual(self.asked[1][2]["json"], PORTS)
                self.assertEqual(self.asked[2][2]["data"]["odoo"], 1)

    def test_a_10_3_is_set_up_as_before(self):
        """The old module has no page for its ports and is restarted after it."""
        module = self._module("243001", "10.3", "1.34")
        self._with_the_module(module.action_set_webstack_settings)
        self.assertEqual(
            self._pages(),
            [
                "/config.json",
                "/protect/config.htm",
                "/sdk/status.json?dev=0",
                "/protect/reboot.cgi",
            ],
        )
        self.assertNotIn("odoo", self.asked[1][2]["data"])

    def test_the_restart_button_restarts_the_module(self):
        """Each kind at its own page."""
        for serial, hw_version, page in (
            ("470101", "100.1", ("get", "/protect/restart")),
            ("470102", "100.2", ("get", "/protect/restart")),
            ("243001", "10.3", ("post", "/protect/reboot.cgi")),
            # What a module says of itself comes before its number.
            ("470104", "10.3", ("post", "/protect/reboot.cgi")),
        ):
            with self.subTest(hw_version=hw_version):
                self.asked.clear()
                told = self._with_the_module(
                    self._module(serial, hw_version).reboot_cmd
                )
                self.assertEqual([asked[:2] for asked in self.asked], [page])
                self.assertEqual(told["params"]["type"], "success")
                self.assertIn("was rebooted", told["params"]["message"])

    def test_a_refused_restart_is_not_called_a_restart(self):
        """The password on the module was changed: the person reads the refusal."""
        for serial, hw_version in (("470102", "100.2"), ("243001", "10.3")):
            with (
                self.subTest(hw_version=hw_version),
                self.assertRaisesRegex(ValidationError, "401"),
            ):
                self._with_the_module(
                    self._module(serial, hw_version).reboot_cmd, 401, "Unauthorized"
                )

    def test_a_module_that_is_switched_off_is_said_to_be_out_of_reach(self):
        """The person reads what to check, not the words of the network library."""
        module = self._module("470102", "100.2")
        off = requests.exceptions.ConnectionError("Connection refused")
        for button in (
            module.reboot_cmd,
            module.action_set_webstack_settings,
            module.action_check_if_ws_available,
            module.get_controllers,
        ):
            with (
                self.subTest(button=button.__name__),
                patch(f"{WEBSTACK}.get_local_ip", return_value="192.0.2.1"),
                patch.object(requests, "get", side_effect=off),
                patch.object(requests, "post", side_effect=off),
                self.assertRaisesRegex(ValidationError, "Check if it is turned on"),
            ):
                button()

    def test_a_module_that_does_not_answer_in_time_is_not_called_restarted(self):
        module = self._module("470102", "100.2")
        slow = requests.exceptions.ReadTimeout("Read timed out")
        with (
            patch.object(requests, "get", side_effect=slow),
            self.assertRaisesRegex(
                ValidationError, "(?s)Error while trying to connect.*Read timed out"
            ),
        ):
            module.reboot_cmd()

    def test_a_module_known_only_by_its_number_is_restarted_too(self):
        """A module that added itself by its first report has not said its kind;
        a number that starts with 4 says it is one of the newer ones."""
        self._with_the_module(self._module("470103", False).reboot_cmd)
        self.assertEqual(self._pages(), ["/protect/restart"])

    def test_nobody_is_told_of_a_restart_that_was_not_sent(self):
        """Odoo has no way to restart one kind, and does not know the kind of
        another until the person presses "Test module connection". It said "The
        module was rebooted" and had sent nothing."""
        for serial, hw_version, says in (
            ("355001", "50.1", "not restarted: Odoo cannot restart this type"),
            ("243002", False, "not restarted.*Behind NAT.*Test module connection"),
        ):
            with (
                self.subTest(hw_version=hw_version),
                self.assertRaisesRegex(UserError, says),
            ):
                self._with_the_module(self._module(serial, hw_version).reboot_cmd)
        self.assertFalse(self.asked)

    def test_the_passages_of_a_100_2_keep_their_day_and_month(self):
        """It writes the month first, also before its version is known: read
        the other way, 3 April became 4 March."""
        module = self._module("470201", "100.2")
        self.assertEqual(module.time_format, "%m.%d.%y %H:%M:%S")
