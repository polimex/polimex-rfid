# Part of Polimex Modules. See LICENSE file for full copyright and licensing details.
"""A module can ask for a password on its own pages and on the pages other
systems use, each with a user of its own. Odoo sends the password to both, keeps
the module's password switch as the person left it, and says when a new module
still has no password at all."""

import json
from types import SimpleNamespace
from unittest.mock import patch

import requests

from odoo import Command
from odoo.exceptions import UserError
from odoo.tests import Form
from odoo.tests.common import HttpCase, TransactionCase, new_test_user, tagged
from odoo.tools.safe_eval import safe_eval

from odoo.addons.hr_rfid.tests.common import read_english
from odoo.addons.hr_rfid.tests.hardware import one_door, run_post_migration

ADDRESS = "192.0.2.13"
WEBSTACK = "odoo.addons.hr_rfid.models.hr_rfid_webstack"
DISCOVERY = "odoo.addons.hr_rfid.models.hr_rfid_webstack_discovery"
PASSWORD = "gate-pass-1"
# What a module says of its bridge when nobody has switched it on.
BRIDGE_OFF = {
    "checkbox_Enable_TCP_Bridge": "",
    "checkbox_Enable_custom_Bridge_port": "",
    "Bridge_PORT": 5000,
}
REASONS = {
    200: "OK",
    401: "Unauthorized",
    403: "Forbidden",
    404: "Not Found",
    500: "Error",
}
# The page that is asked whether the module takes the commands.
ASKS_THE_COMMANDS = "/sdk/status.json?dev=0"


class Module:
    """Answers as the firmware does. ``users`` has the password of each user;
    a part of the pages whose user is not in it is open and looks at no login."""

    def __init__(
        self,
        users=None,
        sdk_password=False,
        new=False,
        found=1,
        hardware="100.1",
        bridge=None,
    ):
        self.users = users or {}
        self.sdk_password = sdk_password
        self.new = new
        self.found = found
        self.hardware = hardware
        # What it says of its bridge in /config.json; None - it says nothing.
        self.bridge = bridge
        self.serial = "470201"
        self.asked = []

    def config(self):
        config = {
            "convertor": self.serial,
            "sdk": {
                "sdkVersion": "1.99",
                "sdkHardware": self.hardware,
                "devFound": self.found,
            },
            "netConfig": {"Host_Name": "gate"},
            "uartConfig": [{"port": 0, "usage": 0}, {"port": 2, "usage": 1}],
            "sdkSettings": {
                "checkbox_SDK_Password_Require": "checked" if self.sdk_password else "",
                **(self.bridge or {}),
            },
        }
        if self.new:
            config["mustSetPassword"] = 1
        return config

    def _says(self, page, auth):
        if page == "/config.json":
            return 200, self.config()
        if self.new:
            return 403, {
                "status": 103,
                "additional_info": 0,
                "msg": "set the administrator password first",
            }
        user = "sdk" if page.startswith("/sdk/") else "admin"
        if user in self.users and auth != (user, self.users[user]):
            return 401, None
        if page == "/sdk/status.json?dev=0":
            return 200, {"dev": {"devID": 7}}
        if page == "/sdk/cmd.json":
            return 200, {"response": {"id": 7, "c": "F0", "e": 0, "d": ""}}
        return 200, None

    def ask(self, url=None, auth=None, **sent):
        host, page = url.removeprefix("http://").split("/", 1)
        page = f"/{page}"
        # A name in place of the address: the module with that number.
        self.serial = "470201" if host == ADDRESS else host
        status, body = self._says(page, auth)
        self.asked.append((page, auth, status, sent))
        text = "401 Unauthorized" if body is None else json.dumps(body)
        return SimpleNamespace(
            status_code=status,
            reason=REASONS[status],
            text=text,
            content=text.encode(),
            json=lambda: json.loads(text),
        )

    def set_up_form(self):
        """What the first set up sent to the module's own page."""
        return next(
            sent["data"]
            for page, _auth, _status, sent in self.asked
            if page == "/protect/config.htm"
        )

    def pages(self):
        return [(page, status) for page, _auth, status, _sent in self.asked]


def network_where(answers):
    """A network where these modules answer the search of the discovery window.

    :param answers: pairs of the address of a module and the lines it says:
                    name, MAC, kind, firmware, serial number
    """

    class Socket:
        """The library itself is not touched: the browser needs it."""

        def __init__(self, *args):
            self.left = list(answers)

        def recvfrom(self, _size):
            if not self.left:
                raise TimeoutError
            address, lines = self.left.pop(0)
            return "".join(f"{line}\n" for line in lines).encode(), (address, 30303)

        def setsockopt(self, *args):
            pass

        bind = settimeout = setsockopt

        def sendto(self, *args):
            return 10

        def close(self):
            pass

    return SimpleNamespace(
        socket=Socket,
        timeout=TimeoutError,
        AF_INET=0,
        SOCK_DGRAM=0,
        SOL_SOCKET=0,
        SO_BROADCAST=0,
    )


@tagged("post_install", "-at_install", "rfid_webstack")
class TestAModuleIsAskedWithItsPassword(TransactionCase):
    def setUp(self):
        super().setUp()
        read_english(self.env)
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

    @staticmethod
    def _late(url=None, **sent):
        raise requests.exceptions.ReadTimeout("late")

    def _found(self, *serials):
        """The discovery window with these modules; each is at its own address."""
        return self.env["hr.rfid.webstack.discovery"].create(
            {
                "found_webstacks": [
                    Command.create(
                        {
                            "name": serial,
                            "serial": serial,
                            "hw_version": "100.1",
                            "last_ip": serial,
                        }
                    )
                    for serial in serials
                ]
            }
        )

    def _added(self, *serials):
        return (
            self.env["hr.rfid.webstack"]
            .with_context(active_test=False)
            .search([("serial", "in", serials)])
        )

    def _command(self):
        return {"cmd": {"id": 7, "c": "F0", "d": ""}}

    def test_the_controllers_of_a_module_with_a_password_are_read(self):
        """A person presses the button that reads the controllers. The module
        wants a password for that page and Odoo has it on the form."""
        module = Module({"admin": PASSWORD, "sdk": PASSWORD})
        self._with(module, self.gate.get_controllers)
        self.assertEqual(self.gate.controllers.mapped("ctrl_id"), [7])

    def test_one_password_opens_both_parts_whichever_user_is_chosen(self):
        """The form has one user. The module's own pages know only `admin`, the
        others only `sdk`; the person must not have to change it back and forth."""
        for chosen in ("admin", "sdk", False):
            with self.subTest(chosen=chosen):
                self.gate.module_username = chosen
                module = Module({"admin": PASSWORD, "sdk": PASSWORD})
                self._with(module, self.gate.action_set_webstack_settings)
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

    def test_a_wrong_password_is_tried_once_and_the_person_reads_what_to_do(self):
        """The module refuses before it does anything, so the same password is
        refused the next time too. Whatever the person pressed, they read that it
        is about the password and where it is written."""
        for chosen, tries in (("sdk", 1), ("admin", 2)):
            for button in (
                self.gate.get_controllers,
                lambda: self.gate._execute_direct_cmd(self._command()),
            ):
                with self.subTest(chosen=chosen):
                    self.gate.module_username = chosen
                    module = Module({"admin": "another", "sdk": "another"})
                    with self.assertRaisesRegex(
                        UserError, "refused the password.*401.*Module Password"
                    ):
                        self._with(module, button)
                    refused = [page for page, status in module.pages() if status == 401]
                    self.assertEqual(len(refused), tries)
        self.assertFalse(self.gate.controllers)

    def test_a_door_that_did_not_open_says_that_it_was_the_password(self):
        """Somebody opens a door from the screen and it stays closed. The log of
        the controller must send them to the password, not to the cable."""
        door = one_door(self.env, "Yard", 4711, 5)[0]
        module = door.controller_id.webstack_id
        module.write(
            {"last_ip": ADDRESS, "behind_nat": False, "module_password": "old"}
        )
        for answers, said in (
            (Module({"sdk": "another"}), "refused the password"),
            (Module(new=True), "The module is new"),
        ):
            with self.subTest(said=said):
                told = self._with(answers, door.open_door)["params"]
                self.assertEqual(told["title"], "The door was not opened")
                self.assertEqual(told["type"], "warning")
                self.assertIn("Refused the Password", told["message"])
                self.assertEqual(len(told["links"]), 1)
                command = self.env["hr.rfid.command"].search(
                    [("controller_id", "=", door.controller_id.id), ("cmd", "=", "DB")],
                    order="id desc",
                    limit=1,
                )
                self.assertEqual((command.status, command.error), ("Failure", "401"))
                line = self.env["hr.rfid.event.system"].search(
                    [("controller_id", "=", door.controller_id.id)],
                    order="id desc",
                    limit=1,
                )
                self.assertIn("was not carried out", line.error_description)
                self.assertIn(said, line.error_description)
                self.assertNotIn("No answer came", line.error_description)

    def test_an_alarm_line_that_was_not_switched_is_named(self):
        """Armed on the screen and not armed at all is a house left open."""
        door = one_door(self.env, "Yard", 4711, 5)[0]
        door.controller_id.webstack_id.write(
            {"last_ip": ADDRESS, "behind_nat": False, "module_password": "old"}
        )
        line = self.env["hr.rfid.ctrl.alarm"].create(
            {
                "name": "The hall",
                "line_number": 1,
                "control_output": 9,
                "controller_id": door.controller_id.id,
                "door_id": door.id,
            }
        )
        for record, button in (
            (line, "arm"),
            (line, "disarm"),
            (door, "arm_door"),
            (door, "disarm_door"),
        ):
            with self.subTest(button=button):
                told = self._with(Module({"sdk": "another"}), getattr(record, button))
                told = told["params"]
                self.assertEqual(told["title"], "Some alarm lines are not switched")
                self.assertEqual(told["type"], "warning")
                self.assertEqual(
                    told["message"],
                    "The command waits for the module to get in touch: The hall.",
                )
        # Of two lines only the one that waits is named; a refusal, with its reason.
        other = line.copy({"name": "The attic", "line_number": 2, "control_output": 10})
        refuses = Module()
        refuses._says = lambda page, auth: (
            200,
            {"response": {"id": 5, "c": "DB", "e": 3, "d": ""}},
        )
        told = self._with(refuses, (line | other).arm)["params"]
        self.assertIn("The command failed for: The hall (", told["message"])
        self.assertIn("The attic (", told["message"])
        carries_out = self._that_carries_out()
        told = self._with(carries_out, (line | other).arm)["params"]
        self.assertEqual(
            (told["title"], told["type"]), ("Arm command success", "success")
        )

    def _that_carries_out(self):
        module = Module()
        module._says = lambda page, auth: (
            200,
            {"response": {"id": 5, "c": "DB", "e": 0, "d": ""}},
        )
        return module

    def test_over_the_real_time_channel_nothing_is_said_to_wait(self):
        """The guard may not read the module, and is told that it is done."""
        door = one_door(self.env, "Yard", 4711, 5)[0]
        module = door.controller_id.webstack_id
        module.write({"behind_nat": True})
        line = self.env["hr.rfid.ctrl.alarm"].create(
            {
                "name": "The hall",
                "line_number": 1,
                "control_output": 9,
                "controller_id": door.controller_id.id,
                "door_id": door.id,
            }
        )
        guard = self._guard()
        Webstack = type(module)
        for online, kind in ((True, "success"), (False, "warning")):
            for record, button in (
                (line, "arm"),
                (door, "disarm_door"),
                (door, "siren_on"),
            ):
                self.env.invalidate_all()
                with (
                    self.subTest(online=online, button=button),
                    patch.object(Webstack, "ws_online", online),
                ):
                    told = getattr(record.with_user(guard), button)()["params"]
                    self.assertEqual(told["type"], kind)

    def _guard(self):
        return new_test_user(
            self.env,
            login="guard_of_the_hall",
            lang="en_US",
            groups="base.group_user,hr_rfid.hr_rfid_group_viewer,"
            "hr_rfid.hr_rfid_view_door_arm_disarm,hr_rfid.hr_rfid_view_door_open_close",
        )

    def test_a_guard_is_told_who_can_put_it_right(self):
        """A failed command is nothing they can look at."""
        door = one_door(self.env, "Yard", 4711, 5)[0]
        door.controller_id.webstack_id.write({"last_ip": ADDRESS, "behind_nat": False})
        self.env["hr.rfid.ctrl.alarm"].create(
            {
                "name": "The hall",
                "line_number": 1,
                "control_output": 9,
                "controller_id": door.controller_id.id,
                "door_id": door.id,
            }
        )
        refuses = Module()
        refuses._says = lambda page, auth: (
            200,
            {"response": {"id": 5, "c": "DB", "e": 3, "d": ""}},
        )
        guard = self._guard()
        for button in ("open_door", "arm_door", "disarm_door", "siren_on", "siren_off"):
            with self.subTest(button=button):
                told = self._with(refuses, getattr(door.with_user(guard), button))[
                    "params"
                ]
                self.assertEqual(told["type"], "warning")
                self.assertIn("Tell the administrator", told["message"])

    def test_the_siren_is_shown_on_only_when_it_may_be(self):
        door = one_door(self.env, "Yard", 4711, 5)[0]
        ctrl = door.controller_id
        ctrl.webstack_id.write({"last_ip": ADDRESS, "behind_nat": False})
        refuses = Module()
        refuses._says = lambda page, auth: (
            200,
            {"response": {"id": 5, "c": "DB", "e": 3, "d": ""}},
        )
        told = self._with(refuses, door.siren_on)["params"]
        self.assertIn(f"The command failed for: {ctrl.name} (", told["message"])
        self.assertFalse(ctrl.siren_state)
        with patch.object(type(self.env.user), "_bus_send") as sent:
            self._with(refuses, ctrl.write, {"siren_state": True})
        self.assertFalse(ctrl.siren_state)
        kind, told = sent.call_args.args
        self.assertEqual(kind, "simple_notification")
        self.assertIn(f"The command failed for: {ctrl.name} (", told["message"])
        # A command that waits for the module is not shown as done in silence.
        ctrl.webstack_id.behind_nat = True
        with patch.object(type(self.env.user), "_bus_send") as sent:
            ctrl.siren_state = True
        _kind, told = sent.call_args.args
        self.assertEqual(told["title"], "The command waits")
        self.assertIn(
            f"waits for the module to get in touch: {ctrl.name}", told["message"]
        )
        ctrl.webstack_id.behind_nat = False
        # Given up after its answers came damaged: it may be sounding.
        command = ctrl.change_output_state(ctrl._siren_output(), 1, 99)
        command.write({"status": "Failure", "error": "22"})
        with patch.object(type(ctrl), "_command_the_siren", return_value=command):
            told = door.siren_on()["params"]
        self.assertEqual(told["title"], "Check the sirens: some may not be switched")
        told = self._with(self._that_carries_out(), door.siren_off)["params"]
        self.assertEqual(told["message"], "Siren turned Off successful")
        told = self._with(self._that_carries_out(), door.siren_on)["params"]
        self.assertEqual(told["type"], "success")
        self.assertEqual(told["message"], "Siren turned On successful")
        self.assertTrue(ctrl.siren_state)
        self._with(refuses, door.siren_off)
        self.assertTrue(ctrl.siren_state)

    def test_the_screen_does_not_say_more_than_is_known(self):
        """No answer came in time: the door may have moved, so the person is sent
        to look at it. An answer with a success is told in green, as before."""
        door = one_door(self.env, "Yard", 4711, 5)[0]
        door.controller_id.webstack_id.write({"last_ip": ADDRESS, "behind_nat": False})

        silent = SimpleNamespace(ask=self._late)
        opens = Module()
        opens._says = lambda page, auth: (
            200,
            {"response": {"id": 5, "c": "DB", "e": 0, "d": ""}},
        )
        for button, unsure, done in (
            (
                door.open_door,
                "Check the door: it may not be opened",
                "Open door command success",
            ),
            (
                door.close_door,
                "Check the door: it may not be closed",
                "Close door command success",
            ),
        ):
            with self.subTest(button=button.__name__):
                with self.assertLogs(WEBSTACK, "ERROR"):
                    told = self._with(silent, button)["params"]
                self.assertEqual((told["title"], told["type"]), (unsure, "warning"))
                told = self._with(opens, button)["params"]
                self.assertEqual((told["title"], told["type"]), (done, "success"))

    def test_a_change_the_module_refused_is_not_lost(self):
        """NEGATIVE: only what was meant for that moment is given up. A change
        waits until the password is put right."""
        door = one_door(self.env, "Yard", 4711, 5)[0]
        ctrl = door.controller_id
        ctrl.webstack_id.write({"last_ip": ADDRESS, "behind_nat": False})
        module = Module({"sdk": "another"})
        for change in ("F6", "F0"):
            command = self._with(module, ctrl._base_command, change)
            self.assertEqual(command.status, "Wait")
        self.assertEqual(len(module.asked), 4, "both were tried as both users")
        lines = self.env["hr.rfid.event.system"].search(
            [("controller_id", "=", ctrl.id)]
        )
        said = [
            line for line in lines.mapped("error_description") if "password" in line
        ]
        self.assertEqual(len(said), 1, "said once, not for every command")
        self.assertIn("wait", said[0])

    def test_a_module_that_is_away_is_not_blamed_on_the_password(self):
        """NEGATIVE: a change that waits because nobody answered."""
        ctrl = one_door(self.env, "Yard", 4711, 5)[0].controller_id
        ctrl.webstack_id.write({"last_ip": ADDRESS, "behind_nat": False})
        module = Module()
        module._says = lambda page, auth: (500, None)
        with self.assertLogs(WEBSTACK, "ERROR"):
            command = self._with(module, ctrl._base_command, "F6")
        self.assertEqual(command.status, "Wait")
        self.assertFalse(
            self.env["hr.rfid.event.system"].search([("controller_id", "=", ctrl.id)])
        )

    def test_many_doors_the_ones_that_did_not_open_are_named(self):
        """Opened together, some doors stay closed: green would be a lie."""
        yard = one_door(self.env, "Yard", 4711, 5)[0]
        hall = one_door(self.env, "Hall", 4712, 6)[0]
        barcode = self.env["hr.rfid.door"].create({"name": "Barcode Door", "number": 1})
        yard.controller_id.webstack_id.write({"last_ip": ADDRESS, "behind_nat": False})
        wizard = self.env["hr.rfid.door.open.close.wiz"].create(
            {"doors": [Command.set((yard + hall + barcode).ids)], "time": 3}
        )
        for button, title in (
            (wizard.open_doors, "Some doors are not opened"),
            (wizard.close_doors, "Some doors are not closed"),
        ):
            with self.subTest(button=button.__name__):
                told = self._with(Module({"sdk": "another"}), button)["params"]
                self.assertEqual((told["title"], told["type"]), (title, "warning"))
                self.assertIn("Yard Door (The Module Refused", told["message"])
                self.assertIn("Barcode Door", told["message"])
                self.assertNotIn("Hall Door", told["message"])

        with self.assertLogs(WEBSTACK, "ERROR"):
            for button, title in (
                (wizard.open_doors, "Check the doors: some may not be opened"),
                (wizard.close_doors, "Check the doors: some may not be closed"),
            ):
                told = self._with(SimpleNamespace(ask=self._late), button)["params"]
                self.assertEqual(told["title"], title)

    def test_many_doors_that_all_obeyed_are_told_in_green(self):
        """NEGATIVE: no warning when nothing failed; and a door without a
        controller alone is no failed command."""
        yard = one_door(self.env, "Yard", 4711, 5)[0]
        yard.controller_id.webstack_id.write({"last_ip": ADDRESS, "behind_nat": False})
        barcode = self.env["hr.rfid.door"].create({"name": "Barcode Door", "number": 1})
        opens = Module()
        opens._says = lambda page, auth: (
            200,
            {"response": {"id": 5, "c": "DB", "e": 0, "d": ""}},
        )
        wizard = self.env["hr.rfid.door.open.close.wiz"].create(
            {"doors": [Command.set(yard.ids)], "time": 3}
        )
        told = self._with(opens, wizard.open_doors)["params"]
        self.assertEqual((told["title"], told["type"]), ("Doors opened", "success"))
        told = self._with(opens, wizard.close_doors)["params"]
        self.assertEqual((told["title"], told["type"]), ("Doors closed", "success"))
        wizard.doors += barcode
        told = self._with(opens, wizard.open_doors)["params"]
        self.assertEqual(told["title"], "Some doors are not opened")
        self.assertNotIn("The command failed", told["message"])
        self.assertIn("Barcode Door", told["message"])

    def test_a_guard_is_told_whom_to_turn_to(self):
        """A guard may open doors but not see the commands: no link that ends in
        a refusal, and a sentence about who can help."""
        door = one_door(self.env, "Yard", 4711, 5)[0]
        door.controller_id.webstack_id.write({"last_ip": ADDRESS, "behind_nat": False})
        guard = new_test_user(
            self.env,
            "gate_guard",
            "base.group_user,hr_rfid.hr_rfid_group_viewer,"
            "hr_rfid.hr_rfid_view_door_open_close",
        )
        refusing = Module({"sdk": "another"})
        told = self._with(refusing, door.with_user(guard).open_door)["params"]
        self.assertNotIn("links", told)
        self.assertIn("Tell the administrator", told["message"])
        self.assertNotIn(
            "Tell the administrator",
            self._with(refusing, door.open_door)["params"]["message"],
        )
        door.controller_id.webstack_id.behind_nat = True
        told = self._with(refusing, door.with_user(guard).open_door)["params"]
        self.assertNotIn("links", told)

    def test_a_module_that_does_not_know_the_switch_is_set_up_as_before(self):
        """Nothing is sent about a switch the module does not have."""
        module = Module()
        module.config = lambda: {"convertor": "470201"}
        with self.assertLogs(WEBSTACK, "WARNING"):
            self._with(module, self.gate.action_set_webstack_settings)
        form = module.set_up_form()
        self.assertNotIn("spr", form)

    def test_another_failure_is_tried_again_as_before(self):
        """NEGATIVE: only a refused login is final."""
        module = Module()
        module._says = lambda page, auth: (500, None)
        with self.assertLogs(WEBSTACK, "ERROR"):
            self._with(module, self.gate._execute_direct_cmd, self._command())
        self.assertEqual(len(module.asked), 4)

    def test_the_set_up_leaves_the_password_switch_as_it_was(self):
        """The module switches off what the set up does not name: a person who
        asked for a password on their module must still have it afterwards."""
        for hw_version, wanted in (
            ("100.1", True),
            ("100.1", False),
            ("10.3", True),
            ("10.3", False),
        ):
            with self.subTest(hw_version=hw_version, wanted=wanted):
                self.gate.hw_version = hw_version
                module = Module(sdk_password=wanted, bridge=BRIDGE_OFF)
                with self.assertNoLogs(WEBSTACK, "WARNING"):
                    self._with(module, self.gate.action_set_webstack_settings)
                form = module.set_up_form()
                self.assertEqual(form.get("spr"), 1 if wanted else None)
                self.assertEqual(form["sdk"], 1)

    def test_the_set_up_leaves_the_reports_of_inputs_and_outputs_as_they_were(self):
        """A person switched on, on the module's own page, that it reports the
        changes of its inputs and outputs: the set up does not switch it off.
        Nobody did: the set up does not switch it on. A 10.3 is set up as
        before."""
        name = "checkbox_Enable_HTTP_IO_Event_Server_Push"
        for hw_version, says, told in (
            ("100.1", {name: "checked"}, 1),
            ("100.1", {name: ""}, None),
            ("100.1", {}, None),
            ("10.3", {name: "checked"}, None),
        ):
            with self.subTest(hw_version=hw_version, says=says):
                self.gate.hw_version = hw_version
                module = Module(bridge={**BRIDGE_OFF, **says})
                with self.assertNoLogs(WEBSTACK, "WARNING"):
                    self._with(module, self.gate.action_set_webstack_settings)
                self.assertEqual(module.set_up_form().get("sets"), told)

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
        self.gate.hw_version = "100.1"
        plain = self._ports_after_the_set_up(
            {"port": 0, "usage": 0}, {"port": 2, "usage": 1}
        )
        self.assertEqual({port: plain[port]["usage"] for port in plain}, {0: 0, 2: 1})
        for usage in (2, 3, 4, 5, 6, 7, 8, 9):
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
        self.assertNotIn("password", self.told["message"])

    def test_the_set_up_puts_the_controllers_on_their_port(self):
        """NEGATIVE: a free port, or one for controllers, is set as always; so
        is one the module says nothing about, and the log tells of it."""
        self.gate.hw_version = "100.1"
        with self.assertLogs(WEBSTACK, "WARNING") as log:
            plain = self._ports_after_the_set_up({"port": 0, "br": 115200})
        self.assertIn("serial ports 0, 2", log.output[0])
        for first, second in ((0, 0), (1, 0), (1, 1)):
            with self.subTest(first=first, second=second):
                ports = self._ports_after_the_set_up(
                    {**plain[0], "usage": first, "br": 57600},
                    {**plain[2], "usage": second, "br": 57600},
                )
                self.assertEqual(ports, plain)

    def _bridge_after_the_set_up(self, module):
        """What the set up told the module about its bridge."""
        self._with(module, self.gate.action_set_webstack_settings)
        form = module.set_up_form()
        return {name: form[name] for name in ("br", "brp", "brpr") if name in form}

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
                # Some firmware says the port and not that it was chosen.
                ({"Bridge_PORT": 7001}, {"br": 1, "brp": 1, "brpr": 7001}),
            ):
                with self.subTest(hw_version=hw_version, says=says):
                    self.gate.hw_version = hw_version
                    self.assertEqual(
                        self._bridge_after_the_set_up(Module(bridge=says)), told
                    )

    def test_a_module_that_does_not_speak_of_its_bridge_is_set_up_as_before(self):
        """Other systems may use the bridge of a module already at work."""
        for hw_version in ("100.1", "100.2", "10.3"):
            with self.subTest(hw_version=hw_version):
                self.gate.hw_version = hw_version
                with self.assertLogs(WEBSTACK, "WARNING") as said:
                    told = self._bridge_after_the_set_up(Module())
                self.assertEqual(told, {"br": 1})
                self.assertIn("checkbox_Enable_TCP_Bridge", said.output[0])

    def test_a_set_up_module_is_told_its_real_time_address_again(self):
        """After a set up the module takes the next address it is told, so it is
        told - when the real-time connection is on for it."""
        for enabled in (True, False):
            with self.subTest(enabled=enabled):
                self.gate.write({"ws_enabled": enabled, "ws_provision_pending": False})
                self._with(
                    Module(bridge=BRIDGE_OFF), self.gate.action_set_webstack_settings
                )
                self.assertEqual(self.gate.ws_provision_pending, enabled)

    def test_a_module_that_does_not_say_its_settings_is_not_set_up(self):
        """Its password would be switched off without anybody knowing."""
        module = Module()
        says = module._says
        module._says = lambda page, auth: (
            (500, None) if page == "/config.json" else says(page, auth)
        )
        with self.assertRaisesRegex(UserError, "500"):
            self._with(module, self.gate.action_set_webstack_settings)
        self.assertEqual(module.pages(), [("/config.json", 500)])

    def test_a_new_module_without_a_password_says_what_to_do(self):
        """A new module does nothing until it has an administrator password.
        Whatever button the person presses, they read that, and what to do."""
        for button in (
            self.gate.action_check_if_ws_available,
            self.gate.action_set_webstack_settings,
            self.gate.get_controllers,
            self.gate.reboot_cmd,
        ):
            for found in (0, 1):
                with self.subTest(button=button.__name__, found=found):
                    module = Module(new=True, found=found)
                    with self.assertRaises(UserError) as refused:
                        self._with(module, button)
                    said = str(refused.exception)
                    self.assertTrue(said.startswith("The module is new"), said)
                    self.assertIn("Module Password", said)
                    self.assertEqual(len(module.asked), 1)

    def _assert_in_this_order(self, said, *parts):
        """Each step is said once, and after the one that makes it possible."""
        self.assertEqual([said.count(part) for part in parts], [1] * len(parts), said)
        self.assertEqual(sorted(parts, key=said.index), list(parts))

    def test_behind_nat_the_person_reads_how_to_see_the_password_first(self):
        """The restart is offered behind NAT too, and the password is not."""
        self.gate.behind_nat = True
        form = Form(self.gate)
        self.assertTrue(form._get_modifier("module_password", "invisible"))
        form.behind_nat = False
        self.assertFalse(form._get_modifier("module_password", "invisible"))
        for module, starts in (
            (Module({"admin": "another"}), "The module refused the password"),
            (Module(new=True), "The module is new"),
        ):
            with self.subTest(starts=starts):
                with self.assertRaises(UserError) as caught:
                    self._with(module, self.gate.reboot_cmd)
                said = str(caught.exception)
                self.assertTrue(said.startswith(starts), said)
                self.assertIn(ADDRESS, said)
                self._assert_in_this_order(
                    said, 'switch off "Behind NAT"', 'in "Module Password"'
                )

    def test_a_reached_module_is_not_told_to_switch_nat_off(self):
        """NEGATIVE: the form shows the password already."""
        for module in (Module({"admin": "another"}), Module(new=True)):
            with self.assertRaises(UserError) as caught:
                self._with(module, self.gate.reboot_cmd)
            self.assertIn('in "Module Password"', str(caught.exception))
            self.assertNotIn("Behind NAT", str(caught.exception))

    def test_what_a_found_module_is_told_to_do_is_on_its_form(self):
        """The message names the password and then the buttons: the form of a
        module added by that window shows them all, with nothing to switch."""
        wants = Module({"admin": "another", "sdk": "another"})
        told = self._with(wants, self._found("470241", "470242").setup_modules)
        said = told["params"]["message"]
        self._assert_in_this_order(
            said,
            'in "Module Password"',
            'press "Read controllers"',
            '"Setup module for this odoo"',
        )
        self.assertNotIn("Behind NAT", said)
        for module in self._added("470241", "470242"):
            form = Form(module)
            self.assertFalse(form._get_modifier("module_password", "invisible"))
            for button in ("get_controllers", "action_set_webstack_settings"):
                values = module.read()[0]
                shown = [
                    node
                    for node in form._view["tree"].iter("button")
                    if node.get("name") == button
                    and not any(
                        safe_eval(part.get("invisible") or "False", dict(values))
                        for part in (node, *node.iterancestors())
                    )
                ]
                self.assertTrue(shown, button)

    def test_the_modules_found_on_the_network_are_all_added(self):
        """One of the found modules wants a password. It and the others are added
        all the same, and the person is told which one is not set up yet."""

        wants = Module({"admin": "another", "sdk": "another"})
        both, one, open_one = (
            self._found("470202", "470206", "470203"),
            self._found("470204"),
            self._found("470205"),
        )
        says = wants._says
        opened = Module()._says
        wants._says = lambda page, auth: (
            opened(page, auth)
            if wants.serial == "470206" and page != "/config.json"
            else says(page, auth)
        )
        told = self._with(wants, both.setup_modules)
        self.assertEqual(len(self._added("470202", "470203", "470206")), 3)
        for serial in ("470202", "470203"):
            self.assertIn(serial, told["params"]["message"])
            self.assertFalse(self._added(serial).behind_nat)
        self.assertNotIn("470206", told["params"]["message"])
        self.assertEqual(told["params"]["next"]["res_model"], "hr.rfid.webstack")

        told = self._with(wants, one.setup_modules)
        self.assertEqual(told["params"]["next"]["res_id"], self._added("470204").id)
        self.assertFalse(
            self._added("470204").behind_nat, "there is no place for the password"
        )

        told = self._with(Module(), open_one.setup_modules)
        self.assertEqual(told["type"], "ir.actions.act_window")
        self.assertEqual(self._added("470205").version, "1.99")
        self.assertEqual(self._added("470205").controllers.mapped("ctrl_id"), [7])

    def test_a_found_module_that_restarts_is_read_all_the_same(self):
        """A 10.3 restarts when it is set up and is away for some seconds."""
        network = Module(hardware="10.3")
        ask = network.ask

        def away_after_the_restart(url=None, **sent):
            if ("/protect/reboot.cgi", 200) in network.pages():
                raise requests.exceptions.ConnectionError("it restarts")
            return ask(url=url, **sent)

        network.ask = away_after_the_restart
        told = self._with(network, self._found("470213").setup_modules)
        self.assertEqual(told["type"], "ir.actions.act_window")
        self.assertEqual(self._added("470213").controllers.mapped("ctrl_id"), [7])
        self.assertIn(("/protect/config.htm", 200), network.pages())
        self.assertIn(("/protect/reboot.cgi", 200), network.pages())

    def test_a_found_module_without_controllers_is_named(self):
        """Its controllers are not connected yet: the person does not go away
        thinking that everything was read."""
        told = self._with(Module(found=0), self._found("470214").setup_modules)
        self.assertEqual(told["params"]["title"], "No controllers were found")
        self.assertIn("have no controllers: 470214.", told["params"]["message"])
        self.assertNotIn("Setup module", told["params"]["message"])
        self.assertEqual(told["params"]["next"]["res_model"], "hr.rfid.webstack")

    def test_a_module_without_controllers_is_named_beside_a_refused_one(self):
        network = Module(found=0)
        says = network._says
        network._says = lambda page, auth: (
            (401, None)
            if network.serial == "470217" and page != "/config.json"
            else says(page, auth)
        )
        told = self._with(network, self._found("470216", "470217").setup_modules)
        said = told["params"]["message"]
        self.assertIn("want a password: 470217.", said)
        self.assertIn("have no controllers: 470216.", said)

    def test_a_module_with_barcode_readers_only_is_ready(self):
        """NEGATIVE: such a module needs no controllers."""
        network = Module(found=0)
        config = network.config
        network.config = lambda: {
            **config(),
            "uartConfig": [{"port": 0, "usage": 2}],
        }
        told = self._with(network, self._found("470218").setup_modules)
        self.assertEqual(told["type"], "ir.actions.act_window")
        self.assertTrue(self._added("470218").barcode_reader_ids)

    def _another_device_on(self, *ports, found=0):
        """These ports of the module are for something else than controllers."""
        network = Module(found=found)
        config = network.config
        network.config = lambda: {
            **config(),
            "uartConfig": [{"port": port, "usage": usage} for port, usage in ports],
        }
        return network

    def test_a_found_module_with_its_port_taken_says_so(self):
        """Nobody can find controllers on a port given to a cash register: the
        person is told where to give it back, not to look for controllers."""
        told = self._with(
            self._another_device_on((0, 0), (2, 5)), self._found("470219").setup_modules
        )
        said = told["params"]["message"]
        self.assertIn("used by another device, and it was left so: 470219.", said)
        self.assertNotIn("find its controllers", said)
        self.assertEqual(told["params"]["next"]["type"], "ir.actions.act_window")

        # Its controllers were read, and from now on nobody hears them.
        told = self._with(
            self._another_device_on((0, 0), (2, 5), found=1),
            self._found("470223").setup_modules,
        )
        self.assertTrue(self._added("470223").controllers)
        said = told["params"]["message"]
        self.assertIn("used by another device, and it was left so: 470223.", said)
        self.assertNotIn("find its controllers", said)

        # NEGATIVE: two barcode readers and nothing else is a ready module.
        told = self._with(
            self._another_device_on((0, 2), (2, 2)), self._found("470220").setup_modules
        )
        self.assertEqual(told["type"], "ir.actions.act_window")

    def test_a_module_typed_in_with_its_port_taken_says_so(self):
        for serial, usage, kind in (
            ("470221", 5, "ir.actions.client"),
            ("470222", 1, "ir.actions.act_window"),
        ):
            with self.subTest(usage=usage):
                window = self.env["hr.rfid.webstack.manual.create"].create(
                    {
                        "webstack_name": serial,
                        "webstack_serial": serial,
                        "behind_nat": False,
                        "local_ip_address": serial,
                    }
                )
                told = self._with(
                    self._another_device_on((0, 0), (2, usage)), window.create_webstack
                )
                self.assertEqual(told["type"], kind)
                if kind == "ir.actions.client":
                    self.assertIn("used by another device", told["params"]["message"])
                    self.assertEqual(
                        told["params"]["next"]["type"], "ir.actions.act_window"
                    )

    def _set_up(self, module):
        return self._with(module, self.gate.action_set_webstack_settings)["params"]

    def test_a_module_that_refuses_the_commands_is_set_up_and_says_so(self):
        """The module has two passwords, and Odoo keeps one. The set up went
        through with that of `admin`; the commands would be refused."""
        for hw_version in ("100.1", "10.3"):
            for chosen, tries in (("admin", 2), ("sdk", 1), (False, 1)):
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
                    self.assertIn("users admin and sdk", told["message"])
                    self.assertIn('"Module Password"', told["message"])
                    self.assertNotIn("used by another device", told["message"])
                    self.assertEqual(module.set_up_form()["spr"], 1)
                    # Asked once, after the set up and before a 10.3 restarts.
                    pages = module.pages()
                    self.assertEqual(pages.count((ASKS_THE_COMMANDS, 401)), tries)
                    pages = list(dict.fromkeys(page for page, _status in pages))
                    at = pages.index(ASKS_THE_COMMANDS)
                    self.assertEqual(pages[at - 1], "/protect/config.htm")
                    self.assertEqual(
                        pages[at + 1 :],
                        ["/protect/reboot.cgi"] if hw_version == "10.3" else [],
                    )

    def test_a_module_that_takes_the_commands_says_nothing_of_them(self):
        """NEGATIVE: the same password for both, or none wanted for commands."""
        for users, wanted in (
            ({"admin": PASSWORD, "sdk": PASSWORD}, True),
            ({"admin": PASSWORD}, False),
        ):
            with self.subTest(users=users):
                module = Module(users, sdk_password=wanted, bridge=BRIDGE_OFF)
                with self.assertNoLogs(WEBSTACK, "WARNING"):
                    told = self._set_up(module)
                self.assertEqual(told["type"], "success")
                self.assertNotIn("password", told["message"])
                self.assertEqual(module.pages().count((ASKS_THE_COMMANDS, 200)), 1)

    def test_a_module_behind_nat_is_not_asked_about_the_commands(self):
        """Its commands travel in the answers to its own reports: the password
        for them does not matter, and nothing is said about it."""
        self.gate.behind_nat = True
        module = Module(
            {"admin": PASSWORD, "sdk": "another"}, sdk_password=True, bridge=BRIDGE_OFF
        )
        self.assertEqual(self._set_up(module)["type"], "success")
        self.assertIn("/protect/config.htm", dict(module.pages()))
        self.assertNotIn(ASKS_THE_COMMANDS, dict(module.pages()))

    def test_only_a_refused_password_is_told_after_the_set_up(self):
        """NEGATIVE: an old module without that page, one that is slow to answer
        or one that has no password yet is set up as before. The log tells what
        it answered."""
        for answer, logged in (
            ((404, None), "404"),
            ((500, None), "500"),
            ((403, {"status": 96}), "403"),
            ((403, {"status": 103}), "The module is new"),
            (requests.exceptions.ReadTimeout("slow"), "slow"),
            (requests.exceptions.ConnectionError("gone"), "gone"),
        ):
            with self.subTest(answer=answer):
                module = Module(sdk_password=True, bridge=BRIDGE_OFF)
                says = module._says

                def other(page, auth, says=says, answer=answer):
                    if page != ASKS_THE_COMMANDS:
                        return says(page, auth)
                    if isinstance(answer, Exception):
                        raise answer
                    return answer

                module._says = other
                with self.assertLogs(WEBSTACK, "WARNING") as log:
                    self.assertEqual(self._set_up(module)["type"], "success")
                self.assertEqual(len(log.output), 1)
                self.assertIn("470201", log.output[0])
                self.assertIn(logged, log.output[0])
                self.assertEqual(module.set_up_form()["spr"], 1)

    def test_both_things_to_do_are_told_together(self):
        module = self._another_device_on((0, 0), (2, 2), found=1)
        module.users = {"admin": PASSWORD, "sdk": "another"}
        told = self._set_up(module)
        self.assertEqual(told["type"], "warning")
        self.assertIn("used by another device", told["message"])
        self.assertIn("password for the commands", told["message"])

    def _typed_in(self, serial):
        return self.env["hr.rfid.webstack.manual.create"].create(
            {
                "webstack_name": serial,
                "webstack_serial": serial,
                "behind_nat": False,
                "local_ip_address": serial,
            }
        )

    def test_a_module_with_no_controllers_yet_still_says_its_password(self):
        """With no controllers to read, the set up is the first to learn that
        the module takes no commands. The person reads it, whichever window
        the module came through, and the module is in the list."""
        told = self._with(
            Module({"sdk": "another"}, found=0),
            self._typed_in("470231").create_webstack,
        )
        self.assertEqual(told["params"]["type"], "warning")
        self.assertIn("password for the commands", told["params"]["message"])
        self.assertEqual(told["params"]["next"]["res_model"], "hr.rfid.webstack")
        self.assertTrue(self._added("470231"))

        network = Module({"sdk": "another"}, found=0)
        says = network._says
        opened = Module(found=0)._says
        network._says = lambda page, auth: (
            opened(page, auth)
            if network.serial == "470233" and page != "/config.json"
            else says(page, auth)
        )
        told = self._with(network, self._found("470232", "470233").setup_modules)
        said = told["params"]["message"]
        self.assertIn("470232 (470232): The module is set up, but it wants", said)
        self.assertIn("users admin and sdk", said)
        self.assertIn("have no controllers: 470232, 470233.", said)
        self.assertEqual(told["params"]["next"]["res_model"], "hr.rfid.webstack")
        self.assertIn(("/protect/config.htm", 200), network.pages())

    def test_a_module_with_barcode_readers_says_its_password_too(self):
        """It has no controllers and needs none, but a password is wanted."""
        network = Module({"sdk": "another"}, found=0)
        config = network.config
        network.config = lambda: {**config(), "uartConfig": [{"port": 0, "usage": 2}]}
        told = self._with(network, self._found("470234").setup_modules)["params"]
        self.assertEqual(told["title"], "Setup the Module")
        self.assertIn(
            "470234 (470234): The module is set up, but it wants", told["message"]
        )
        self.assertIn("users admin and sdk", told["message"])
        self.assertNotIn("no controllers", told["message"])

    def test_the_password_is_told_once_while_a_module_is_added(self):
        """NEGATIVE: reading its controllers was refused already, and its form
        opens with what to do. The set up does not say the same again."""
        for way, serial in (("typed in", "470235"), ("found", "470236")):
            with self.subTest(way=way):
                window = (
                    self._typed_in(serial).create_webstack
                    if way == "typed in"
                    else self._found(serial).setup_modules
                )
                module = Module({"sdk": "another"})
                told = self._with(module, window)["params"]
                self.assertEqual(told["next"]["res_id"], self._added(serial).id)
                self.assertIn("refused the password", told["message"])
                self.assertNotIn("password for the commands", told["message"])
                self.assertNotIn("/protect/config.htm", dict(module.pages()))

    def test_a_module_that_does_not_answer_does_not_stop_the_others(self):
        """One module was switched off meanwhile, one wants a password. The third
        is set up, and the person reads what to do about each of the two."""
        network = Module()
        set_up = []
        ask = network.ask
        says = network._says

        def some_are_away(url=None, **sent):
            if "470208" in url:
                raise requests.exceptions.ConnectionError("no route")
            answer = ask(url=url, **sent)
            if answer.status_code == 200:
                set_up.append((network.serial, network.asked[-1][0]))
            return answer

        network.ask = some_are_away
        network._says = lambda page, auth: (
            (401, None)
            if network.serial == "470209" and page != "/config.json"
            else says(page, auth)
        )
        with self.assertLogs(DISCOVERY, "WARNING") as logged:
            told = self._with(
                network, self._found("470208", "470209", "470207").setup_modules
            )
        self.assertEqual(len(logged.output), 2)
        self.assertIn("470208", logged.output[0])
        self.assertIn("470209", logged.output[1])
        modules = self._added("470207", "470208", "470209")
        self.assertEqual(len(modules), 3)
        self.assertEqual(self._added("470207").controllers.mapped("ctrl_id"), [7])
        said = told["params"]["message"]
        self.assertIn("want a password: 470209.", said)
        self.assertNotIn("470209 (470209)", said, "it is told about once")
        self.assertIn("470208 (470208): Could not connect to the module.", said)
        self.assertNotIn("470207", said)
        self.assertIn(("470207", "/protect/config.htm"), set_up)

    def test_the_only_found_module_does_not_answer(self):
        """It stays in Odoo, its form opens and says why it is not set up."""
        network = Module()

        def nobody(*_args, **_sent):
            raise requests.exceptions.ConnectionError("no route")

        network.ask = nobody
        told = self._with(network, self._found("470215").setup_modules)
        self.assertEqual(told["params"]["next"]["res_id"], self._added("470215").id)
        self.assertIn("Could not connect to the module.", told["params"]["message"])

        told = self._with(network, self._found("470219", "470220").setup_modules)
        self.assertNotIn("password", told["params"]["message"].lower())

    def test_a_module_added_as_inactive_is_only_written_down(self):
        """NEGATIVE: the site is not ready; nothing is sent to the module."""
        network = Module()
        found = self._found("470210")
        found.what_to_do = "add"
        told = self._with(network, found.setup_modules)
        module = self._added("470210")
        self.assertFalse(module.active)
        self.assertEqual((module.hw_version, module.last_ip), ("100.1", "470210"))
        self.assertEqual(network.asked, [])
        self.assertEqual(told["type"], "ir.actions.act_window")

    def test_another_refusal_is_not_taken_for_a_new_module(self):
        """NEGATIVE: the module answers 403 for other reasons too."""
        for body in ({"status": 96}, ["x"], None):
            with self.subTest(body=body):
                module = Module()
                module._says = lambda page, auth, body=body: (403, body)
                with self.assertRaisesRegex(UserError, "403"):
                    self._with(module, self.gate.reboot_cmd)

    def test_the_old_help_of_the_password_goes_with_the_update(self):
        """Who reads Odoo in Bulgarian must not go on reading the old help. The
        translation of a help that did not change stays."""
        self.env["res.lang"]._activate_lang("bg_BG")

        def field(name):
            return self.env["ir.model.fields"]._get("hr.rfid.webstack", name)

        for name in ("module_password", "last_ip"):
            field(name).with_context(lang="bg_BG").help = "Old"
        run_post_migration(self.env, "19.0.2.38.23", "19.0.2.38.22")
        self.assertNotEqual(
            field("module_password").with_context(lang="bg_BG").help, "Old"
        )
        self.assertEqual(field("last_ip").with_context(lang="bg_BG").help, "Old")


class TourOfAModule(HttpCase):
    """A person works on the screen with a module that answers."""

    _registry_readonly_enabled = False

    def _walk(self, module, tour, path):
        self.env["res.lang"]._activate_lang("en_US")
        new_test_user(
            self.env,
            "module_manager",
            "base.group_user,hr_rfid.hr_rfid_group_manager",
            lang="en_US",
            tz="Europe/Sofia",
        )
        # Only in the module's own code: the browser of the test is driven
        # through the same library.
        network = SimpleNamespace(
            get=module.ask, post=module.ask, exceptions=requests.exceptions
        )
        with (
            patch(f"{WEBSTACK}.requests", network),
            patch(f"{WEBSTACK}.get_local_ip", return_value="192.0.2.1"),
        ):
            self.start_tour(path, tour, login="module_manager")


@tagged("post_install", "-at_install", "rfid_webstack", "rfid_tour")
class TestThePasswordIsGivenOnTheScreen(TourOfAModule):
    def test_a_person_writes_the_password_and_sees_the_controllers(self):
        """The module wants a password. The person presses "Read controllers",
        reads what is missing, writes the password and sees the controller."""
        gate = self.env["hr.rfid.webstack"].create(
            {
                "name": "Gate",
                "serial": "470201",
                "hw_version": "100.1",
                "last_ip": ADDRESS,
                "tz": "Europe/Sofia",
                "behind_nat": False,
                "active": True,
            }
        )
        module = Module({"admin": PASSWORD, "sdk": PASSWORD}, sdk_password=True)
        self._walk(
            module,
            "hr_rfid_the_password_of_a_module_is_written_tour",
            f"/odoo/action-hr_rfid.hr_rfid_webstack_action/{gate.id}",
        )
        self.assertEqual(gate.controllers.mapped("ctrl_id"), [7])

    def test_a_person_sets_up_a_module_and_reads_what_is_left_to_do(self):
        """The set up went through, but the commands want another password and
        a barcode reader is on the port for controllers. The person makes the
        two passwords the same on the page of the module, writes it in Odoo and
        sets the module up again."""
        gate = self.env["hr.rfid.webstack"].create(
            {
                "name": "Gate",
                "serial": "470201",
                "hw_version": "100.1",
                "last_ip": ADDRESS,
                "tz": "Europe/Sofia",
                "behind_nat": False,
                "active": True,
                "module_password": "gate-pass-0",
            }
        )
        module = Module(
            {"admin": "gate-pass-0", "sdk": PASSWORD},
            sdk_password=True,
            bridge=BRIDGE_OFF,
        )
        config = module.config
        module.config = lambda: {**config(), "uartConfig": [{"port": 2, "usage": 2}]}
        ask = module.ask

        def the_person_makes_them_the_same(url=None, **sent):
            """After the commands were refused, on the page of the module."""
            answer = ask(url=url, **sent)
            if answer.status_code == 401 and "/sdk/" in url:
                module.users["admin"] = PASSWORD
            return answer

        module.ask = the_person_makes_them_the_same
        self._walk(
            module,
            "hr_rfid_a_module_is_set_up_tour",
            f"/odoo/action-hr_rfid.hr_rfid_webstack_action/{gate.id}",
        )
        self.assertEqual(gate.module_password, PASSWORD)
        self.assertEqual(module.pages()[-1], (ASKS_THE_COMMANDS, 200))
        self.assertEqual(module.set_up_form()["spr"], 1)

    def test_a_person_adds_a_new_module_and_gives_it_a_password(self):
        """The person adds a module that is out of its box. It stays in Odoo, its
        form opens and says what to do; with the password written, it is set up."""
        module = Module(
            {"admin": PASSWORD, "sdk": PASSWORD}, new=True, bridge=BRIDGE_OFF
        )
        ask = module.ask

        def the_person_sets_it_on_the_page(url=None, **sent):
            """Between the first refusal and the next press of a button."""
            answer = ask(url=url, **sent)
            module.new = False
            return answer

        module.ask = the_person_sets_it_on_the_page
        self._walk(
            module,
            "hr_rfid_a_new_module_is_added_tour",
            "/odoo/action-hr_rfid.hr_rfid_webstack_manual_create_action",
        )
        gate = self.env["hr.rfid.webstack"].search([("serial", "=", "470201")])
        self.assertEqual(gate.module_password, PASSWORD)
        self.assertEqual((gate.hw_version, gate.version), ("100.1", "1.99"))
        self.assertIn(("/protect/config.htm", 200), module.pages())
        self.assertEqual(module.set_up_form()["br"], 0)

    def _discover(self, tour, users=None):
        """The person looks for modules; two answer on the network."""
        answers = [
            (serial, (name, "", "100.1", "1.99", serial))
            for name, serial in (("FRONT", "470211"), ("BACK", "470212"))
        ]
        network = network_where(answers)
        module = Module(users, bridge=BRIDGE_OFF)
        with patch(f"{DISCOVERY}.socket", network):
            self._walk(
                module, tour, "/odoo/action-hr_rfid.hr_rfid_webstack_discovery_action"
            )
        found = self.env["hr.rfid.webstack"].with_context(active_test=False)
        return module, found.search([("serial", "in", ("470211", "470212"))])

    def test_a_person_adds_the_found_modules_and_sees_their_controllers(self):
        """ "Add as Active and read all information" does what it says, for the
        module the person left in the list."""
        module, added = self._discover("hr_rfid_found_modules_are_set_up_tour")
        self.assertIn(("/protect/config.htm", 200), module.pages())
        self.assertEqual(module.set_up_form()["br"], 0)
        self.assertEqual(added.mapped("serial"), ["470211"])
        self.assertTrue(added.active)
        self.assertEqual(added.controllers.mapped("ctrl_id"), [7])

    def test_a_person_reads_which_found_modules_want_a_password(self):
        """Both are added and the person sees what is left to do."""
        _module, added = self._discover(
            "hr_rfid_found_modules_want_a_password_tour",
            {"admin": PASSWORD, "sdk": PASSWORD},
        )
        self.assertEqual(len(added), 2)

    def test_a_person_only_writes_the_found_modules_down(self):
        """ "Add as Inactive only": nothing is sent to them."""
        module, added = self._discover("hr_rfid_found_modules_are_written_down_tour")
        self.assertEqual(len(added), 2)
        self.assertFalse(any(added.mapped("active")))
        self.assertEqual(module.asked, [])
