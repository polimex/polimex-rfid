# Part of Polimex Modules. See LICENSE file for full copyright and licensing details.
"""A 100.2 gets its serial number at the factory. Until then it says 0, as every
other such module does, and reports to no server. Odoo never writes one down
under the number 0, and says to the person what is missing."""

from unittest.mock import patch

import requests

from odoo.exceptions import UserError
from odoo.tests.common import HttpCase, TransactionCase, new_test_user, tagged

from odoo.addons.hr_rfid.tests.test_a_module_is_asked_with_its_password import (
    ADDRESS,
    DISCOVERY,
    WEBSTACK,
    Module,
    network_where,
)

FIRST, SECOND = "192.0.2.21", "192.0.2.22"
#: What a 100.2 without a number answers to the search on the network.
NO_NUMBER = ("", "100.2", "1.99", "0")
NOT_ADDED = "have no serial number yet and were not added"


class SaysItsNumber(Module):
    """A 100.2 that says whether its number was issued."""

    def __init__(self, number, issued, **kwargs):
        super().__init__(hardware="100.2", **kwargs)
        self.number = number
        self.issued = issued

    def config(self):
        return dict(super().config(), convertor=self.number, serial_issued=self.issued)


@tagged("post_install", "-at_install", "rfid_webstack")
class TestAModuleWithoutANumber(TransactionCase):
    def setUp(self):
        super().setUp()
        self.env = self.env(context=dict(self.env.context, lang="en_US"))
        self.module = Module()

    def _with(self, module, action):
        with (
            patch(f"{WEBSTACK}.get_local_ip", return_value="192.0.2.1"),
            patch.object(requests, "get", side_effect=module.ask),
            patch.object(requests, "post", side_effect=module.ask),
        ):
            return action()

    def _gate(self):
        return self.env["hr.rfid.webstack"].create(
            {
                "name": "Gate",
                "serial": "480001",
                "hw_version": "100.2",
                "last_ip": ADDRESS,
                "behind_nat": False,
                "active": True,
            }
        )

    def _found(self, *answers):
        """The person opens the discovery window; these modules answer."""
        with patch(f"{DISCOVERY}.socket", network_where(answers)):
            return self.env["hr.rfid.webstack.discovery"].create({})

    def _in_odoo(self, *serials):
        return (
            self.env["hr.rfid.webstack"]
            .with_context(active_test=False)
            .search([("serial", "in", serials)])
        )

    def test_the_buttons_say_that_the_number_is_missing(self):
        """The person reads why the module will never report, not that all is
        well, and the number they wrote for it is not replaced with 0."""
        gate = self._gate()
        for button in (
            gate.action_check_if_ws_available,
            gate.action_set_webstack_settings,
            gate.get_controllers,
        ):
            # A module fresh from the box may have no password either.
            for new in (False, True):
                module = SaysItsNumber(0, 0, new=new)
                said = ""
                # Not assertRaises: it would undo what the button had written.
                try:
                    self._with(module, button)
                except UserError as refused:
                    said = str(refused)
                self.assertIn("This module has no serial number yet", said)
                self.assertEqual(gate.serial, "480001")
                self.assertEqual(module.pages(), [("/config.json", 200)])

    def test_a_module_that_got_its_number_is_known_by_it(self):
        gate = self._gate()
        self._with(SaysItsNumber(480002, 1), gate.action_check_if_ws_available)
        self.assertEqual((gate.serial, gate.version), ("480002", "1.99"))

    def test_an_older_firmware_that_says_0_is_not_refused(self):
        """NEGATIVE: it does not say whether its number was issued."""
        gate = self._gate()
        self.module.config = lambda: dict(Module.config(self.module), convertor=0)
        self._with(self.module, gate.action_check_if_ws_available)
        self.assertEqual(gate.serial, "0")

    def test_a_module_typed_in_by_hand_is_refused(self):
        window = self.env["hr.rfid.webstack.manual.create"].create(
            {
                "webstack_name": "Gate",
                "webstack_serial": "480003",
                "behind_nat": False,
                "local_ip_address": ADDRESS,
            }
        )
        with self.assertRaises(UserError) as refused:
            self._with(SaysItsNumber(0, 0), window.create_webstack)
        self.assertIn("has no serial number yet", str(refused.exception))

        # Odoo does not reach it: the person copied the 0 from its page.
        window.write({"behind_nat": True, "webstack_serial": "0"})
        with self.assertRaises(UserError) as refused:
            window.create_webstack()
        self.assertIn("has no serial number yet", str(refused.exception))

        # Odoo reaches it: the module says its number itself.
        window.behind_nat = False
        self._with(self.module, window.create_webstack)
        self.assertEqual(self._in_odoo("0", "470201").serial, "470201")

    def test_the_found_modules_without_a_number_are_named_and_not_added(self):
        """Both are listed, though both say 0. The module beside them is added
        and set up, and the message names the two by their addresses."""
        self._gate()
        window = self._found(
            # The search hears its own question too, and a module Odoo knows.
            (SECOND, ()),
            (SECOND, ("GATE", "", "100.2", "1.99", "480001")),
            (FIRST, ("FRONT", *NO_NUMBER)),
            (SECOND, ("BACK", *NO_NUMBER)),
            (FIRST, ("FRONT", *NO_NUMBER)),
            (ADDRESS, ("SIDE", "", "100.1", "1.99", "470201")),
        )
        self.assertEqual(
            window.found_webstacks.mapped("last_ip"), [FIRST, SECOND, ADDRESS]
        )

        told = self._with(self.module, window.setup_modules)

        self.assertFalse(self._in_odoo("0"))
        self.assertEqual(self._in_odoo("470201").controllers.mapped("ctrl_id"), [7])
        self.assertEqual(told["params"]["title"], "Some modules were not added")
        message = told["params"]["message"]
        self.assertIn(f"{NOT_ADDED}: FRONT ({FIRST}), BACK ({SECOND}).", message)
        self.assertNotIn("SIDE", message)
        self.assertEqual(told["params"]["next"]["res_model"], "hr.rfid.webstack")

    def test_they_are_named_beside_a_module_that_was_refused(self):
        window = self._found(
            (FIRST, ("FRONT", *NO_NUMBER)),
            (ADDRESS, ("SIDE", "", "100.1", "1.99", "470201")),
        )
        told = self._with(Module(new=True), window.setup_modules)
        self.assertEqual(
            told["params"]["title"],
            "Some modules were added, but are not set up yet",
        )
        self.assertIn(NOT_ADDED, told["params"]["message"])
        self.assertIn("want a password: SIDE", told["params"]["message"])

    def test_nothing_is_said_of_numbers_when_all_have_one(self):
        """NEGATIVE"""
        window = self._found((ADDRESS, ("SIDE", "", "100.1", "1.99", "470201")))
        told = self._with(Module(found=0), window.setup_modules)
        self.assertEqual(told["params"]["title"], "No controllers were found")
        self.assertNotIn("serial number", told["params"]["message"])

    def test_they_are_not_written_down_as_inactive_either(self):
        """Nothing is sent to any module, and only the one with a number is kept."""
        window = self._found(
            (FIRST, ("FRONT", *NO_NUMBER)),
            (ADDRESS, ("SIDE", "", "100.1", "1.99", "470201")),
        )
        window.what_to_do = "add"
        told = self._with(self.module, window.setup_modules)
        self.assertFalse(self._in_odoo("0"))
        kept = self._in_odoo("470201")
        self.assertEqual((kept.name, kept.active), ("SIDE", False))
        self.assertEqual(self.module.asked, [])
        self.assertIn(NOT_ADDED, told["params"]["message"])
        self.assertNotIn("SIDE", told["params"]["message"])

    def test_an_older_module_is_taken_at_its_word(self):
        """NEGATIVE: only the newer modules say 0 for "no number yet"."""
        window = self._found((ADDRESS, ("OLD", "", "10.3", "1.34", "0")))
        window.what_to_do = "add"
        action = self._with(self.module, window.setup_modules)
        self.assertEqual(action["type"], "ir.actions.act_window")
        self.assertEqual(self._in_odoo("0").name, "OLD")


@tagged("post_install", "-at_install", "rfid", "rfid_tour")
class TestAPersonFindsAModuleWithoutANumber(HttpCase):
    # Odoo 19: the hardware factory writes, so the test runs on one cursor.
    _registry_readonly_enabled = False

    def test_a_person_reads_that_the_module_has_no_number(self):
        self.env["res.lang"]._activate_lang("en_US")
        new_test_user(
            self.env,
            "module_manager",
            "base.group_user,hr_rfid.hr_rfid_group_manager",
            lang="en_US",
            tz="Europe/Sofia",
        )
        with patch(
            f"{DISCOVERY}.socket", network_where([(FIRST, ("FRONT", *NO_NUMBER))])
        ):
            self.start_tour(
                "/odoo/action-hr_rfid.hr_rfid_webstack_discovery_action",
                "hr_rfid_a_found_module_has_no_number_tour",
                login="module_manager",
            )
        self.assertFalse(
            self.env["hr.rfid.webstack"]
            .with_context(active_test=False)
            .search_count([("serial", "=", "0")])
        )
