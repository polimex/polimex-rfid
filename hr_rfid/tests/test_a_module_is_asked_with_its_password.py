# Part of Polimex Modules. See LICENSE file for full copyright and licensing details.
"""A module can ask for a password on its own pages and on the pages other
systems use, each with a user of its own. Odoo sends the password to both, and
the set up keeps what a person chose on the page of the module: the password
switch, the bridge, and the device on a serial port."""

import json
from types import SimpleNamespace
from unittest.mock import patch

import requests

from odoo.exceptions import ValidationError
from odoo.http import serialize_exception
from odoo.tests.common import (
    Form,
    HttpCase,
    TransactionCase,
    new_test_user,
    tagged,
)

ADDRESS = "192.0.2.13"
WEBSTACK = "odoo.addons.hr_rfid.models.hr_rfid_webstack"
PASSWORD = "gate-pass-1"
# What a module says of its bridge when nobody has switched it on.
BRIDGE_OFF = {
    "checkbox_Enable_TCP_Bridge": "",
    "checkbox_Enable_custom_Bridge_port": "",
    "Bridge_PORT": 5000,
}
REASONS = {200: "OK", 401: "Unauthorized", 404: "Not Found", 500: "Error"}


class Module:
    """Answers as the firmware does. ``users`` has the password of each user;
    a part of the pages whose user is not in it is open and looks at no login."""

    def __init__(self, users=None, sdk_password=False, bridge=None):
        self.users = users or {}
        self.sdk_password = sdk_password
        # What it says of its bridge in /config.json; None - it says nothing.
        self.bridge = bridge
        self.asked = []

    def config(self):
        return {
            "convertor": "470201",
            "sdk": {"sdkVersion": "1.99", "sdkHardware": "100.1", "devFound": 1},
            "netConfig": {"Host_Name": "gate"},
            "uartConfig": [{"port": 0, "usage": 0}, {"port": 2, "usage": 1}],
            "sdkSettings": {
                "checkbox_SDK_Password_Require": "checked" if self.sdk_password else "",
                **(self.bridge or {}),
            },
        }

    def _says(self, page, auth):
        if page == "/config.json":
            return 200, self.config()
        user = "sdk" if page.startswith("/sdk/") else "admin"
        if user in self.users and auth != (user, self.users[user]):
            return 401, None
        if page == "/sdk/status.json?dev=0":
            return 200, {"dev": {"devID": 7}}
        if page == "/sdk/cmd.json":
            return 200, {"response": {"id": 7, "c": "F0", "e": 0, "d": ""}}
        return 200, None

    def ask(self, url=None, auth=None, **sent):
        page = "/" + url.removeprefix("http://").split("/", 1)[1]
        status, body = self._says(page, auth)
        self.asked.append((page, auth, status, sent))
        text = "%s %s" % (status, REASONS[status]) if body is None else json.dumps(body)
        return SimpleNamespace(
            status_code=status,
            reason=REASONS[status],
            text=text,
            content=text.encode(),
            json=lambda: json.loads(text),
        )

    def set_up_form(self):
        """What the set up sent to the module's own page."""
        return next(
            sent["data"]
            for page, _auth, _status, sent in self.asked
            if page == "/protect/config.htm"
        )

    def pages(self):
        return [(page, status) for page, _auth, status, _sent in self.asked]


@tagged("post_install", "-at_install", "rfid", "rfid_webstack")
class TestAModuleIsAskedWithItsPassword(TransactionCase):
    def setUp(self):
        super().setUp()
        self.env["res.lang"]._activate_lang("en_US")
        self.env = self.env(context=dict(self.env.context, lang="en_US"))
        self.gate = self.env["hr.rfid.webstack"].create(
            {
                "name": "Gate",
                "serial": "470201",
                "hw_version": "100.1",
                "version": "1.99",
                "last_ip": ADDRESS,
                "behind_nat": False,
                "active": True,
                "module_password": PASSWORD,
            }
        )

    def _with(self, module, action, *args):
        with (
            patch(f"{WEBSTACK}.get_local_ip", return_value="192.0.2.1"),
            patch.object(requests, "get", side_effect=module.ask),
            patch.object(requests, "post", side_effect=module.ask),
        ):
            return action(*args)

    def _command(self):
        return {"cmd": {"id": 7, "c": "F0", "d": ""}}

    def test_the_controllers_of_a_module_with_a_password_are_read(self):
        """A person presses the button that reads the controllers. The module
        wants a password for that page and Odoo has it on the form."""
        module = Module({"admin": PASSWORD, "sdk": PASSWORD})
        self._with(module, self.gate.get_controllers)
        self.assertEqual(self.gate.controllers.mapped("ctrl_id"), [7])
        self.assertNotIn(401, [status for _page, status in module.pages()])

    def test_the_controllers_of_a_module_without_a_password_are_read_as_before(self):
        self.gate.module_password = False
        module = Module()
        self._with(module, self.gate.get_controllers)
        self.assertEqual(self.gate.controllers.mapped("ctrl_id"), [7])
        self.assertEqual(
            module.pages(),
            [
                ("/config.json", 200),
                ("/sdk/status.json?dev=0", 200),
                ("/sdk/cmd.json", 200),
            ],
        )

    def test_one_password_opens_both_parts_whichever_user_is_chosen(self):
        """The form has one user. The module's own pages know only `admin`, the
        others only `sdk`; the person must not have to change it back and forth."""
        for chosen in ("admin", "sdk", False):
            with self.subTest(chosen=chosen):
                self.gate.module_username = chosen
                module = Module({"admin": PASSWORD, "sdk": PASSWORD}, bridge=BRIDGE_OFF)
                self._with(module, self.gate.action_set_webstack_settings)
                self._with(module, self.gate.reboot_cmd)
                answer = self._with(
                    module, self.gate._execute_direct_cmd, self._command()
                )
                self.assertEqual(answer["response"]["id"], 7)
                self.assertNotIn(401, [status for _page, status in module.pages()])

    def test_an_older_module_that_knows_only_the_chosen_user_still_works(self):
        """The other user is refused, the chosen one is asked next."""
        module = Module()
        module._says = lambda page, auth: (
            (200, {"response": {"id": 7}})
            if auth == ("admin", PASSWORD)
            else (401, None)
        )
        self.gate.module_username = "admin"
        answer = self._with(module, self.gate._execute_direct_cmd, self._command())
        self.assertEqual(answer, {"response": {"id": 7}})
        self.assertEqual(
            module.pages(), [("/sdk/cmd.json", 401), ("/sdk/cmd.json", 200)]
        )

    def test_a_wrong_password_is_told_and_not_tried_over_and_over(self):
        """The same password is refused the next time too."""
        for chosen, tries in (("sdk", 1), ("admin", 2)):
            with self.subTest(chosen=chosen):
                self.gate.module_username = chosen
                module = Module({"admin": "another", "sdk": "another"})
                with self.assertRaises(ValidationError) as caught:
                    self._with(module, self.gate.get_controllers)
                self.assertIn('"Module Password" on its form', str(caught.exception))
                self.assertEqual(
                    module.pages()[1:], [("/sdk/status.json?dev=0", 401)] * tries
                )
                module.asked.clear()
                with self.assertLogs(WEBSTACK, "ERROR") as log:
                    self._with(module, self.gate._execute_direct_cmd, self._command())
                self.assertEqual(len(log.output), 1)
                self.assertIn("Unauthorized(401)", log.output[0])
                self.assertEqual(module.pages(), [("/sdk/cmd.json", 401)] * tries)
        self.assertFalse(self.gate.controllers)

    def test_another_failure_is_tried_again_as_before(self):
        """NEGATIVE: only a refused login is final."""
        module = Module()
        module._says = lambda page, auth: (500, None)
        with self.assertLogs(WEBSTACK, "ERROR"):
            self._with(module, self.gate._execute_direct_cmd, self._command())
        self.assertEqual(module.pages(), [("/sdk/cmd.json", 500)] * 4)

    def test_the_set_up_leaves_the_password_switch_as_it_was(self):
        """The module switches off what the set up does not name: a person who
        asked for a password on their module must still have it afterwards."""
        for hw_version in ("100.1", "100.2", "10.3"):
            for wanted in (True, False):
                with self.subTest(hw_version=hw_version, wanted=wanted):
                    self.gate.hw_version = hw_version
                    module = Module(sdk_password=wanted, bridge=BRIDGE_OFF)
                    with self.assertNoLogs(WEBSTACK, "WARNING"):
                        self._with(module, self.gate.action_set_webstack_settings)
                    form = module.set_up_form()
                    self.assertEqual(form.get("spr"), 1 if wanted else None)
                    self.assertEqual((form["sdk"], form["hb"]), (1, 1))

    def test_a_module_that_does_not_speak_of_it_is_set_up_as_before(self):
        """Older firmware: nothing is sent about a switch it does not have, and
        the bridge is left on, as always. The log tells of it."""
        for hw_version in ("100.1", "10.3"):
            with self.subTest(hw_version=hw_version):
                self.gate.hw_version = hw_version
                module = Module()
                module.config = lambda: {"convertor": "470201"}
                with self.assertLogs(WEBSTACK, "WARNING") as log:
                    self._with(module, self.gate.action_set_webstack_settings)
                form = module.set_up_form()
                self.assertEqual(form["br"], 1)
                self.assertFalse({"spr", "brp", "brpr", "sets"} & set(form))
                self.assertIn("checkbox_Enable_TCP_Bridge", log.output[0])

    def test_the_reports_of_inputs_and_outputs_are_not_named(self):
        """Nothing in this version receives them: the set up goes on as it did."""
        module = Module(
            bridge={
                **BRIDGE_OFF,
                "checkbox_Enable_HTTP_IO_Event_Server_Push": "checked",
            }
        )
        self._with(module, self.gate.action_set_webstack_settings)
        self.assertNotIn("sets", module.set_up_form())

    def test_the_set_up_leaves_the_bridge_as_it_was(self):
        """The bridge gives anybody on the network the line to the controllers,
        with no password. A module with its bridge off still has it off after the
        set up; one where a person switched it on, and chose its port, has both."""
        off = BRIDGE_OFF
        on = {**off, "checkbox_Enable_TCP_Bridge": "checked"}
        port = {"checkbox_Enable_custom_Bridge_port": "checked"}
        for hw_version in ("100.1", "100.2", "10.3"):
            for says, told in (
                (off, {"br": 0}),
                (on, {"br": 1}),
                # The 10.3 writes the port as text, the 100.1 as a number.
                (
                    {**on, **port, "Bridge_PORT": 7001},
                    {"br": 1, "brp": 1, "brpr": 7001},
                ),
                (
                    {**off, **port, "Bridge_PORT": "7001"},
                    {"br": 0, "brp": 1, "brpr": "7001"},
                ),
                ({**on, **port, "Bridge_PORT": ""}, {"br": 1}),
                # Some firmware says the port and not that it was chosen.
                ({"Bridge_PORT": 7001}, {"br": 1, "brp": 1, "brpr": 7001}),
            ):
                with self.subTest(hw_version=hw_version, says=says):
                    self.gate.hw_version = hw_version
                    module = Module(bridge=says)
                    self._with(module, self.gate.action_set_webstack_settings)
                    form = module.set_up_form()
                    self.assertEqual(
                        {n: form[n] for n in ("br", "brp", "brpr") if n in form}, told
                    )

    def _ports_after_the_set_up(self, *said):
        """The serial ports the set up sent, when the module says these."""
        module = Module(bridge=BRIDGE_OFF)
        config = module.config
        module.config = lambda: {**config(), "uartConfig": list(said)}
        self.told = self._with(module, self.gate.action_set_webstack_settings)["params"]
        sent = next(
            sent["json"]
            for page, _auth, _status, sent in module.asked
            if page == "/protect/uart/conf"
        )
        return {port["port"]: port for port in sent}

    def test_the_set_up_leaves_the_device_on_the_other_port_working(self):
        """A barcode reader, a cash register or a terminal is on a serial port:
        the set up of the controllers must not switch it off."""
        plain = self._ports_after_the_set_up(
            {"port": 0, "usage": 0}, {"port": 2, "usage": 1}
        )
        self.assertEqual({port: plain[port]["usage"] for port in plain}, {0: 0, 2: 1})
        self.assertEqual(self.told["type"], "success")
        for usage in range(2, 10):
            with self.subTest(usage=usage):
                other = {**plain[0], "usage": usage, "br": 115200, "pr": 2}
                ports = self._ports_after_the_set_up(other, plain[2])
                self.assertEqual(ports, {0: other, 2: plain[2]})
                self.assertEqual(self.told["type"], "success")
        reader = {**plain[2], "usage": 2}
        self.assertEqual(
            self._ports_after_the_set_up(plain[0], reader), {0: plain[0], 2: reader}
        )
        self.assertEqual(self.told["type"], "warning")
        self.assertIn("used by another device", self.told["message"])

    def test_the_set_up_puts_the_controllers_on_their_port(self):
        """NEGATIVE: a free port, or one for controllers, is set as always; so
        is one the module says nothing about, and the log tells of it."""
        with self.assertLogs(WEBSTACK, "WARNING") as log:
            plain = self._ports_after_the_set_up("not a port")
        self.assertIn("serial ports 0, 2", log.output[0])
        for first, second in ((0, 0), (1, 0), (1, 1)):
            with self.subTest(first=first, second=second):
                ports = self._ports_after_the_set_up(
                    {**plain[0], "usage": first, "br": 57600},
                    {**plain[2], "usage": second, "br": 57600},
                )
                self.assertEqual(ports, plain)

    def test_a_module_that_does_not_say_its_settings_is_set_up_as_before(self):
        """The set up did not ask for them until now: a module that refuses the
        page, is slow or says something odd is set up as it was. The password
        may be switched off then, so the person reads what to look at."""
        for hw_version in ("100.1", "10.3"):
            for answer, in_the_log in (
                ((500, None), "500"),
                ((401, None), "401"),
                ((404, None), "404"),
                ((200, ["odd"]), "not say"),
                ((200, None), "not say"),
                (requests.exceptions.ReadTimeout("slow"), "slow"),
            ):
                with self.subTest(hw_version=hw_version, answer=answer):
                    self.gate.hw_version = hw_version
                    module = Module()
                    says = module._says

                    def other(page, auth, says=says, answer=answer):
                        if page != "/config.json":
                            return says(page, auth)
                        if isinstance(answer, Exception):
                            raise answer
                        return answer

                    module._says = other
                    with self.assertLogs(WEBSTACK, "WARNING") as log:
                        told = self._set_up(module)
                    self.assertIn(in_the_log, log.output[0])
                    self.assertEqual(module.set_up_form()["br"], 1)
                    self.assertEqual(
                        "/protect/uart/conf" in dict(module.pages()),
                        hw_version == "100.1",
                    )
                    self.assertEqual(told["type"], "warning")
                    self.assertIn("did not say its settings", told["message"])

    def test_a_part_of_the_settings_said_oddly_does_not_stop_the_set_up(self):
        for ports in (2, ["odd"], [{"port": [2], "usage": 2}]):
            with self.subTest(ports=ports):
                module = Module()
                module.config = lambda ports=ports: {
                    "sdkSettings": "none",
                    "uartConfig": ports,
                }
                self.assertEqual(self._set_up(module)["type"], "success")
                self.assertEqual(module.set_up_form()["br"], 1)

    def test_a_module_that_is_switched_off_is_not_said_to_be_set_up(self):
        """NEGATIVE: with no connection nothing was sent to it."""
        module = Module()

        def gone(*_args):
            raise requests.exceptions.ConnectionError("gone")

        module._says = gone
        with self.assertRaises(ValidationError) as caught:
            self._set_up(module)
        self.assertIn("Check if it is turned on", str(caught.exception))
        self.assertEqual(module.pages(), [])

    def test_the_controllers_are_not_read_when_the_module_does_not_say_them(self):
        """The person reads the code the module answered with."""
        module = Module()
        module._says = lambda page, auth: (500, None)
        with self.assertRaises(ValidationError) as caught:
            self._with(module, self.gate.get_controllers)
        self.assertIn("Error (500)", str(caught.exception))
        self.assertEqual(
            [(page, sent) for page, _auth, _status, sent in module.asked],
            [("/config.json", {"timeout": 2})],
        )

    def _set_up(self, module):
        return self._with(module, self.gate.action_set_webstack_settings)["params"]

    def test_a_module_that_refuses_the_commands_is_set_up_and_says_so(self):
        """The module has two passwords, and Odoo keeps one. The set up went
        through with that of `admin`; the commands would be refused."""
        for hw_version in ("100.1", "10.3"):
            for chosen in ("admin", "sdk", False):
                with self.subTest(hw_version=hw_version, chosen=chosen):
                    self.gate.write(
                        {"hw_version": hw_version, "module_username": chosen}
                    )
                    module = Module(
                        {"admin": PASSWORD, "sdk": "another"},
                        sdk_password=True,
                        bridge=BRIDGE_OFF,
                    )
                    told = self._set_up(module)
                    self.assertEqual(told["type"], "warning")
                    self.assertIn("password for the commands", told["message"])
                    self.assertNotIn("used by another device", told["message"])
                    self.assertEqual(module.set_up_form()["spr"], 1)
                    # Asked after the set up, and before a 10.3 restarts.
                    pages = list(dict.fromkeys(page for page, _s in module.pages()))
                    at = pages.index("/sdk/status.json?dev=0")
                    self.assertEqual(pages[at - 1], "/protect/config.htm")
                    self.assertNotIn("/sdk/cmd.json", pages)

    def test_a_module_that_takes_the_commands_says_nothing_of_them(self):
        """NEGATIVE: the same password for both, or none wanted for commands."""
        for users, wanted in (
            ({"admin": PASSWORD, "sdk": PASSWORD}, True),
            ({"admin": PASSWORD}, False),
        ):
            with self.subTest(users=users):
                module = Module(users, sdk_password=wanted, bridge=BRIDGE_OFF)
                with self.assertNoLogs(WEBSTACK, "WARNING"):
                    self.assertEqual(self._set_up(module)["type"], "success")
                self.assertEqual(
                    module.pages().count(("/sdk/status.json?dev=0", 200)), 1
                )

    def test_a_module_behind_nat_is_not_asked_about_the_commands(self):
        """Its commands travel in the answers to its own reports: the password
        for them does not matter, and nothing is said about it."""
        self.gate.behind_nat = True
        module = Module(
            {"admin": PASSWORD, "sdk": "another"}, sdk_password=True, bridge=BRIDGE_OFF
        )
        self.assertEqual(self._set_up(module)["type"], "success")
        self.assertIn("/protect/config.htm", dict(module.pages()))
        self.assertNotIn("/sdk/status.json?dev=0", dict(module.pages()))

    def test_only_a_refused_password_is_told_after_the_set_up(self):
        """NEGATIVE: an old module without that page, or one that is slow to
        answer, is set up as before. The log tells what it answered."""
        for answer in (
            404,
            500,
            requests.exceptions.ReadTimeout("slow"),
            requests.exceptions.ConnectionError("gone"),
        ):
            with self.subTest(answer=answer):
                module = Module(sdk_password=True, bridge=BRIDGE_OFF)
                says = module._says

                def other(page, auth, says=says, answer=answer):
                    if not page.startswith("/sdk/status.json"):
                        return says(page, auth)
                    if isinstance(answer, Exception):
                        raise answer
                    return answer, None

                module._says = other
                with self.assertLogs(WEBSTACK, "WARNING") as log:
                    self.assertEqual(self._set_up(module)["type"], "success")
                self.assertEqual(len(log.output), 1)
                self.assertIn("470201", log.output[0])
                self.assertIn(str(answer), log.output[0])
                self.assertEqual(module.set_up_form()["spr"], 1)

    def _with_the_other_port_at(self, usage, **how):
        """A module that says who is on its serial port for controllers."""
        module = Module(bridge=BRIDGE_OFF, **how)
        config = module.config
        module.config = lambda: {
            **config(),
            "uartConfig": [{"port": 0, "usage": 0}, {"port": 2, "usage": usage}],
        }
        return module

    def test_both_things_to_do_are_told_together(self):
        told = self._set_up(
            self._with_the_other_port_at(
                2, users={"admin": PASSWORD, "sdk": "another"}, sdk_password=True
            )
        )
        self.assertEqual(told["type"], "warning")
        self.assertIn("used by another device", told["message"])
        self.assertIn("password for the commands", told["message"])

    def _typed_in(self, **vals):
        return self.env["hr.rfid.webstack.manual.create"].new(
            {"behind_nat": False, "local_ip_address": ADDRESS, **vals}
        )

    def _found(self, *addresses):
        return self.env["hr.rfid.webstack.discovery"].create(
            {
                "found_webstacks": [
                    (0, 0, {"name": f"Found {ip}", "serial": f"9{n}", "last_ip": ip})
                    for n, ip in enumerate(addresses)
                ],
            }
        )

    def _windows(self):
        """Every way a module comes into Odoo and is set up on the way."""
        return {
            "typed in": lambda: self._typed_in(
                webstack_name="Gate", webstack_serial="470201"
            ).create_webstack,
            "typed in by address": lambda: self._typed_in(
                webstack_name="Gate"
            ).create_webstack,
            "found": lambda: self._found(ADDRESS).setup_modules,
        }

    def _added(self):
        return self.env["hr.rfid.webstack"].search([("serial", "=", "470201")])

    def test_a_module_added_with_its_port_taken_says_so(self):
        """Controllers on that port are not heard until a person gives it back:
        they read it before the list of the modules opens."""
        for way, window in self._windows().items():
            for usage in (0, 1, 2):
                with self.subTest(way=way, usage=usage):
                    self._added().unlink()
                    module = self._with_the_other_port_at(usage)
                    if usage != 2:
                        with self.assertNoLogs(WEBSTACK, "WARNING"):
                            told = self._with(module, window())
                        self.assertEqual(told["type"], "ir.actions.act_window")
                        continue
                    with self.assertLogs(WEBSTACK, "WARNING") as log:
                        told = self._with(module, window())
                    self.assertEqual(len(log.output), 1)
                    self.assertIn("Module 470201", log.output[0])
                    self.assertEqual(told["params"]["type"], "warning")
                    self.assertIn("used by another device", told["params"]["message"])
                    self.assertNotIn("for the commands", told["params"]["message"])
                    self.assertNotIn("Read controllers", told["params"]["message"])
                    self.assertEqual(
                        told["params"]["next"]["res_model"], "hr.rfid.webstack"
                    )
                    self.assertEqual(len(self._added()), 1)

    def test_a_module_added_that_refuses_the_commands_stays_and_says_so(self):
        """Its controllers are not read with a wrong password. The person reads
        where to write the right one, and what to press after that."""
        for way, window in self._windows().items():
            with self.subTest(way=way):
                self._added().unlink()
                module = self._with_the_other_port_at(
                    1, users={"sdk": "another"}, sdk_password=True
                )
                told = self._with(module, window())["params"]
                self.assertEqual(told["type"], "warning")
                self.assertEqual(told["title"], "Setup the Module")
                for part in (
                    "password for the commands",
                    "users admin and sdk on the page of the module",
                    '"Module Password"',
                    "controllers were not read",
                    '"Read controllers"',
                ):
                    self.assertIn(part, told["message"])
                self.assertNotIn("401", told["message"])
                self.assertNotIn("used by another", told["message"])
                self.assertEqual(told["next"]["res_model"], "hr.rfid.webstack")
                self.assertEqual(len(self._added()), 1)
                self.assertFalse(self._added().controllers)
                self.assertIn("/protect/config.htm", dict(module.pages()))

    def _like(self, hw_version, users, **how):
        """A module of that kind; both kinds say what they are."""
        module = Module(users, bridge=BRIDGE_OFF, **how)
        config = module.config
        module.config = lambda: {
            **config(),
            "sdk": {"sdkVersion": "1.99", "sdkHardware": hw_version, "devFound": 1},
        }
        return module

    def test_a_module_that_refuses_its_password_is_not_set_up(self):
        """The person reads where the password is written, not only a number."""
        for hw_version in ("100.1", "10.3"):
            for button in ("action_set_webstack_settings", "reboot_cmd"):
                with self.subTest(hw_version=hw_version, button=button):
                    self.gate.write({"hw_version": hw_version, "key": "1A2B"})
                    module = self._like(hw_version, {"admin": "another"})
                    with self.assertRaises(ValidationError) as caught:
                        self._with(module, getattr(self.gate, button))
                    said = str(caught.exception)
                    self.assertTrue(said.startswith("The module refused the password"))
                    self.assertIn('"Module Password" on its form', said)
                    self.assertIn(ADDRESS, said)
                    self.assertNotIn("/protect/config.htm", self._done_by(module))
                    self.assertEqual(module.pages()[-1][1], 401)
                    self.assertEqual(self.gate.key, "1A2B")

    def _done_by(self, module):
        return [page for page, status in module.pages() if status == 200]

    def test_behind_nat_the_person_reads_how_to_see_the_password_first(self):
        """The restart is offered behind NAT too, and the password is not."""
        self.gate.behind_nat = True
        form = Form(self.gate)
        self.assertTrue(form._get_modifier("module_password", "invisible"))
        form.behind_nat = False
        self.assertFalse(form._get_modifier("module_password", "invisible"))
        with self.assertRaises(ValidationError) as caught:
            self._with(Module({"admin": "another"}), self.gate.reboot_cmd)
        said = str(caught.exception)
        self.assertIn(ADDRESS, said)
        self.assertIn('in "Module Password"', said.split('"Behind NAT"')[1])

    def test_a_module_added_that_refuses_its_password_stays_to_be_set_up(self):
        """The window has no place for a password: the module is added, and its
        form opens with what to write there and what to press after that."""
        for hw_version in ("100.1", "10.3"):
            for way in ("typed in", "typed in by address"):
                for users in ({"admin": "x", "sdk": "x"}, {"admin": "x"}):
                    with self.subTest(hw_version=hw_version, way=way, users=users):
                        self._added().unlink()
                        module = self._like(hw_version, users)
                        told = self._with(module, self._windows()[way]())["params"]
                        added = self._added()
                        self.assertEqual(len(added), 1)
                        self.assertEqual(told["type"], "warning")
                        self.assertEqual(
                            told["title"], "Gate was added, but it is not set up yet"
                        )
                        for part in (
                            '"Module Password" on its form',
                            'press "Read controllers" and "Setup module for this odoo"',
                        ):
                            self.assertEqual(told["message"].count(part), 1)
                        self.assertNotIn("controllers were not read", told["message"])
                        self.assertEqual(told["next"]["res_id"], added.id)
                        self.assertEqual(told["next"]["views"], [[False, "form"]])
                        self.assertEqual(
                            added.controllers.mapped("ctrl_id"),
                            [] if "sdk" in users else [7],
                        )
                        self.assertNotIn("/protect/config.htm", self._done_by(module))

    def _network(self, **modules):
        """Modules at addresses of their own, and the window that found them."""
        network = {f"192.0.2.{last[1:]}": module for last, module in modules.items()}
        for ip, module in network.items():
            config = module.config
            number = f"4702{ip[-2:]}"
            module.config = lambda config=config, number=number: {
                **config(),
                "convertor": number,
            }
        return self._found(*network), SimpleNamespace(
            ask=lambda url=None, **sent: network[url.split("/")[2]].ask(url=url, **sent)
        )

    def test_a_found_module_that_refuses_its_password_does_not_stop_the_others(self):
        """The first and the last are set up and read; of the second the person
        reads what to do. Its password and the two buttons are on its form."""
        self._added().unlink()
        first, last = (self._with_the_other_port_at(1) for _n in range(2))
        refuses = self._like("100.1", {"admin": "another"})
        found, network = self._network(_21=first, _22=refuses, _23=last)
        with self.assertLogs(f"{WEBSTACK}_discovery", "WARNING") as log:
            told = self._with(network, found.setup_modules)["params"]
        self.assertIn("470222", log.output[0])
        for module, done in ((first, True), (refuses, False), (last, True)):
            self.assertEqual("/protect/config.htm" in self._done_by(module), done)
        self.assertEqual(told["type"], "warning")
        self.assertEqual(
            told["title"], "Some modules were added, but are not set up yet"
        )
        self.assertIn("want a password: Found 192.0.2.22.", told["message"])
        steps = ("Module Password", "Read controllers", "Setup module for this odoo")
        places = [told["message"].index(f'"{step}"') for step in steps]
        self.assertEqual(places, sorted(places))
        self.assertNotIn("Behind NAT", told["message"])
        self.assertNotIn("used by another device", told["message"])
        self.assertNotIn("192.0.2.21", told["message"])
        self.assertNotIn("192.0.2.23", told["message"])
        self.assertEqual(told["next"]["res_model"], "hr.rfid.webstack")
        added = self.env["hr.rfid.webstack"].search(
            [("serial", "in", ("470221", "470222", "470223"))], order="serial"
        )
        self.assertEqual(
            [module.controllers.mapped("ctrl_id") for module in added], [[7]] * 3
        )
        self.assertEqual(added.mapped("behind_nat"), [False] * 3)

    def test_a_refused_and_a_taken_port_are_told_in_one_message(self):
        self._added().unlink()
        found, network = self._network(
            _21=self._with_the_other_port_at(5),
            _22=self._like("10.3", {"admin": "another"}),
        )
        said = self._with(network, found.setup_modules)["params"]["message"]
        self.assertIn("want a password: Found 192.0.2.22.", said)
        self.assertIn("Found 192.0.2.21: The module is set up for this system", said)

    def test_a_refusal_is_shown_as_a_message_and_not_as_a_failure_of_odoo(self):
        """The screen knows the refusals of Odoo by name, and not this one."""
        with self.assertRaises(ValidationError) as caught:
            self._with(
                Module({"admin": "another"}), self.gate.action_set_webstack_settings
            )
        self.assertEqual(
            serialize_exception(caught.exception)["context"]["exception_class"],
            "odoo.exceptions.ValidationError",
        )

    def test_a_module_added_that_answers_has_its_controllers(self):
        """NEGATIVE: nothing is left to do, the list of the modules opens."""
        for way, window in self._windows().items():
            with self.subTest(way=way):
                self._added().unlink()
                told = self._with(self._with_the_other_port_at(1), window())
                self.assertEqual(told["type"], "ir.actions.act_window")
                self.assertEqual(self._added().controllers.mapped("ctrl_id"), [7])

    def test_a_refusal_the_module_did_not_announce_is_told_too(self):
        """Older firmware asks for a password and does not say that it does."""
        users = {"admin": PASSWORD, "sdk": "another"}
        told = self._set_up(Module(users, bridge=BRIDGE_OFF))
        self.assertEqual(told["type"], "warning")
        self.assertIn("for the commands", told["message"])
        # Pressed again: nothing was read here, so nothing is said of it.
        self.assertNotIn("Read controllers", told["message"])
        self._added().unlink()
        module = self._with_the_other_port_at(1, users={"sdk": "another"})
        told = self._with(module, self._windows()["typed in"]())["params"]
        self.assertEqual(told["type"], "warning")
        self.assertIn("for the commands", told["message"])

    def test_the_answer_after_the_set_up_is_the_one_told(self):
        """The set up can switch the password for the commands off. Then it is
        not asked for, but the controllers are still to be read."""
        self._added().unlink()
        module = self._with_the_other_port_at(1, users={"sdk": "another"})
        says = module._says

        def switched_off(page, auth):
            if page == "/protect/config.htm":
                module.users.clear()
            return says(page, auth)

        module._says = switched_off
        told = self._with(module, self._windows()["typed in"]())["params"]
        self.assertEqual(told["type"], "warning")
        self.assertNotIn("for the commands", told["message"])
        self.assertIn('"Read controllers"', told["message"])
        self._with(module, self._added().get_controllers)
        self.assertEqual(self._added().controllers.mapped("ctrl_id"), [7])

    def _fails_at(self, page, how, module=None):
        """A module that answers with an error, or not at all, on one page."""
        module = module or self._with_the_other_port_at(1)
        says = module._says

        def fails(asked, auth):
            if not asked.startswith(page):
                return says(asked, auth)
            if isinstance(how, Exception):
                raise how
            return how, None

        module._says = fails
        return module

    def test_another_failure_while_adding_is_told_as_before(self):
        """NEGATIVE: typed in by hand, only a refused password lets it go on."""
        self._added().unlink()
        module = self._fails_at("/sdk/", 500)
        with self.assertRaises(ValidationError) as caught:
            self._with(module, self._windows()["typed in"]())
        self.assertIn("Error(500)", str(caught.exception))

    def test_a_module_that_leaves_out_what_it_is_is_named_by_its_address(self):
        module = Module()
        module.config = lambda: {"convertor": "470201"}
        with self.assertRaises(ValidationError) as caught:
            self._with(module, self.gate.get_controllers)
        self.assertIn(f"at {ADDRESS} is invalid", str(caught.exception))

    def _three_found(self, second):
        """Three found modules are added, and the one in the middle is ``second``.

        :return: what the person is told, and the modules in Odoo
        """
        others = [self._with_the_other_port_at(1) for _n in range(2)]
        found, network = self._network(_21=others[0], _22=second, _23=others[1])
        with self.assertLogs(f"{WEBSTACK}_discovery", "WARNING") as log:
            told = self._with(network, found.setup_modules)["params"]
        self.assertEqual(len(log.output), 1)
        for module in others:
            self.assertIn("/protect/config.htm", self._done_by(module))
        self.assertEqual(
            told["title"], "Some modules were added, but are not set up yet"
        )
        return told, self.env["hr.rfid.webstack"].search(
            [("name", "in", [f"Found 192.0.2.{n}" for n in (21, 22, 23)])],
            order="name",
        )

    def test_a_found_module_that_fails_does_not_stop_the_others(self):
        """Whatever goes wrong with one, the others are set up and stay in Odoo:
        they report here already. The person reads which one is not, and why."""
        gone = requests.exceptions.ConnectionError("no route " + "to host " * 60)
        late = requests.exceptions.ReadTimeout("Read timed out.")
        for page, how, why in (
            ("/", gone, "Could not connect to the module. Check if it is turned on"),
            ("/config.json", late, "Read timed out"),
            ("/sdk/", 500, "Error(500)"),
            ("/protect/uart/conf", 500, "Error(500)"),
            ("/protect/config.htm", late, "Read timed out"),
            ("/protect/config.htm", 500, "Error(500)"),
        ):
            with self.subTest(page=page, why=why), self.env.cr.savepoint() as undo:
                self._added().unlink()
                told, added = self._three_found(self._fails_at(page, how))
                self.assertEqual(len(added), 3)
                self.assertEqual(
                    [added[n].controllers.mapped("ctrl_id") for n in (0, 2)], [[7]] * 2
                )
                said = told["message"]
                self.assertTrue(said.startswith("Found 192.0.2.22 (192.0.2.22): "))
                self.assertIn(why, said)
                self.assertNotIn("\n", said)
                self.assertLess(len(said), 330)
                self.assertTrue(
                    said.endswith(
                        'Then press "Read controllers" and "Setup module for this '
                        'odoo" on the form of each.'
                    )
                )
                self.assertNotIn("want a password", said)
                self.assertNotIn("192.0.2.21", said)
                self.assertNotIn("192.0.2.23", said)
                undo.rollback()

    def test_a_found_module_the_database_refuses_does_not_stop_the_others(self):
        """A damaged answer gives a controller an impossible number: what was
        half written of that module is undone, and the work goes on."""
        self._added().unlink()
        damaged = self._with_the_other_port_at(1)
        says = damaged._says
        damaged._says = lambda page, auth: (
            (200, {"dev": {"devID": 10**12}})
            if page.startswith("/sdk/")
            else says(page, auth)
        )
        with self.assertLogs("odoo.sql_db", "ERROR"):
            told, added = self._three_found(damaged)
        self.assertIn("Found 192.0.2.22 (192.0.2.22): ", told["message"])
        self.assertEqual(
            [module.controllers.mapped("ctrl_id") for module in added], [[7], [], [7]]
        )

    def test_a_failure_and_a_wrong_password_are_told_in_one_message(self):
        """Each module is named once, and what to press is said once."""
        self._added().unlink()
        found, network = self._network(
            _21=self._fails_at("/protect/config.htm", 500),
            _22=self._like("100.1", {"admin": "another"}),
        )
        told = self._with(network, found.setup_modules)["params"]
        said = told["message"]
        self.assertIn("want a password: Found 192.0.2.22.", said)
        self.assertIn("Found 192.0.2.21 (192.0.2.21): ", said)
        for once in ("192.0.2.22", '"Read controllers"', "Setup module for this odoo"):
            self.assertEqual(said.count(once), 1, once)

    def test_a_found_module_that_restarts_is_read_first(self):
        """A 10.3 restarts at the end of the set up and is silent for a while:
        its controllers are in Odoo already, and nothing is said to be wrong."""
        self._added().unlink()
        module = self._like("10.3", {})
        says = module._says

        def silent_after_the_restart(page, auth):
            if ("/protect/reboot.cgi", 200) in module.pages():
                raise requests.exceptions.ConnectionError("it restarts")
            return says(page, auth)

        module._says = silent_after_the_restart
        told = self._with(module, self._windows()["found"]())
        self.assertIn(("/protect/reboot.cgi", 200), module.pages())
        self.assertEqual(told["type"], "ir.actions.act_window")
        self.assertEqual(self._added().controllers.mapped("ctrl_id"), [7])

    def test_of_several_found_modules_only_those_to_look_at_are_named(self):
        """Each with what is left to do on it."""
        self._added().unlink()
        found, network = self._network(
            _21=self._with_the_other_port_at(1),
            _22=self._with_the_other_port_at(5),
            _23=self._with_the_other_port_at(1, users={"sdk": "x"}, sdk_password=True),
        )
        told = self._with(network, found.setup_modules)["params"]
        self.assertEqual(told["title"], "Setup the Module")
        said = told["message"]
        self.assertNotIn("want a password", said)
        self.assertNotIn("192.0.2.21", said)
        port, password = said.split("Found 192.0.2.23: ")
        self.assertTrue(port.startswith("Found 192.0.2.22: "), port)
        self.assertIn("used by another device", port)
        self.assertNotIn("for the commands", port)
        self.assertIn("for the commands", password)
        self.assertNotIn("used by another device", password)


class FoundOnTheNetwork:
    """The answer of one module to the call of Odoo on the local network."""

    AF_INET = SOCK_DGRAM = SOL_SOCKET = SO_BROADCAST = 0
    timeout = TimeoutError

    def socket(self, *_kind):
        said = [b"Gate\n00-00-00-00-00-01\n100.1\n1.99\n470201\n"]

        def recvfrom(_size):
            if not said:
                raise TimeoutError
            return said.pop(), (ADDRESS, 30303)

        def nothing(*_args):
            return None

        return SimpleNamespace(
            recvfrom=recvfrom,
            setsockopt=nothing,
            bind=nothing,
            sendto=nothing,
            settimeout=nothing,
            close=nothing,
        )


@tagged("post_install", "-at_install", "rfid", "rfid_webstack", "rfid_tour")
class TestAModuleIsSetUpOnTheScreen(HttpCase):
    def setUp(self):
        super().setUp()
        self.env["res.lang"]._activate_lang("en_US")
        new_test_user(
            self.env,
            "module_manager",
            "base.group_user,hr_rfid.hr_rfid_group_manager,"
            "hr_rfid.hr_rfid_view_module_discovery",
            lang="en_US",
            tz="Europe/Sofia",
        )

    def _walk(self, module, tour, path=""):
        # Only in the module's own code: the browser of the test is driven
        # through the same library.
        network = SimpleNamespace(
            get=module.ask, post=module.ask, exceptions=requests.exceptions
        )
        with (
            patch(f"{WEBSTACK}.requests", network),
            patch(f"{WEBSTACK}_discovery.socket", FoundOnTheNetwork()),
            patch(f"{WEBSTACK}.get_local_ip", return_value="192.0.2.1"),
        ):
            action = self.env.ref("hr_rfid.hr_rfid_webstack_action")
            self.start_tour(
                f"/web#action={action.id}{path}", tour, login="module_manager"
            )

    def _form_of(self, module):
        return f"&id={module.id}&model=hr.rfid.webstack&view_type=form"

    def test_a_person_adds_a_module_with_another_password(self):
        """The module is in the list, and the person does what the message says:
        writes the password in Odoo and reads the controllers."""
        self._walk(
            Module({"sdk": "another"}, sdk_password=True, bridge=BRIDGE_OFF),
            "hr_rfid_a_module_is_added_tour",
        )
        added = self.env["hr.rfid.webstack"].search([("serial", "=", "470201")])
        self.assertEqual(added.mapped("name"), ["Yard"])
        self.assertEqual(added.controllers.mapped("ctrl_id"), [7])

    def test_a_person_adds_a_module_that_wants_a_password_for_everything(self):
        """The form of the module opens. Without the password the person reads
        again where to write it; with it, the module is set up and read."""
        module = Module({"admin": "another", "sdk": "another"}, bridge=BRIDGE_OFF)
        self._walk(module, "hr_rfid_a_module_with_a_password_is_added_tour")
        self.assertEqual(module.set_up_form()["sdk"], 1)
        added = self.env["hr.rfid.webstack"].search([("serial", "=", "470201")])
        self.assertEqual(added.mapped("name"), ["Yard"])
        self.assertEqual(added.controllers.mapped("ctrl_id"), [7])

    def test_a_person_adds_a_found_module_that_wants_a_password(self):
        """What the message says can be done on the form, in that order."""
        module = Module({"admin": "another", "sdk": "another"}, bridge=BRIDGE_OFF)
        self._walk(module, "hr_rfid_a_found_module_with_a_password_tour")
        self.assertEqual(module.set_up_form()["sdk"], 1)
        added = self.env["hr.rfid.webstack"].search([("serial", "=", "470201")])
        self.assertEqual(added.controllers.mapped("ctrl_id"), [7])

    def test_a_person_adds_a_found_module_with_its_port_taken(self):
        module = Module(bridge=BRIDGE_OFF)
        config = module.config
        module.config = lambda: {**config(), "uartConfig": [{"port": 2, "usage": 2}]}
        self._walk(module, "hr_rfid_a_module_is_found_tour")
        added = self.env["hr.rfid.webstack"].search([("serial", "=", "470201")])
        self.assertEqual(added.mapped("name"), ["Gate"])

    def test_a_person_adds_a_module_that_is_here_already(self):
        """The message is read, and what was typed is still there to correct."""
        self.env["hr.rfid.webstack"].create(
            {"name": "Gate", "serial": "470201", "active": True}
        )
        self._walk(Module(), "hr_rfid_a_known_module_is_not_added_tour")
        self.assertEqual(
            self.env["hr.rfid.webstack"].search_count([("serial", "=", "470201")]), 1
        )

    def test_a_person_sets_up_a_module_and_reads_its_controllers(self):
        """What the person chose on the page of the module stays, and they read
        that the port for controllers is taken."""
        gate = self.env["hr.rfid.webstack"].create(
            {
                "name": "Gate",
                "serial": "470201",
                "hw_version": "100.1",
                "last_ip": ADDRESS,
                "tz": "Europe/Sofia",
                "behind_nat": False,
                "active": True,
                "module_password": PASSWORD,
            }
        )
        module = Module(
            {"admin": PASSWORD, "sdk": PASSWORD}, sdk_password=True, bridge=BRIDGE_OFF
        )
        config = module.config
        module.config = lambda: {**config(), "uartConfig": [{"port": 2, "usage": 2}]}
        self._walk(module, "hr_rfid_a_module_is_set_up_tour", self._form_of(gate))
        self.assertEqual(module.set_up_form()["spr"], 1)
        self.assertEqual(gate.controllers.mapped("ctrl_id"), [7])
