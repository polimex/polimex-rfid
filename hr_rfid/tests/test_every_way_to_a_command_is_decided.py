# Copyright 2026 Polimex Holding Ltd..
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
"""Whoever is logged in reaches the hardware only by a way somebody decided on.

A public method can be called by every user of the database through the program
interface, whatever the screens show, and the command it makes is written as
the superuser. So every public method of our models that leads to a command is
in the list below with the reason it may stay public. A new one that is not
there fails this test: mark it ``@api.private`` when only Python calls it, or
check the right of the person in it and add it to the list.
"""

import ast
import functools
import inspect
from pathlib import Path

from odoo.exceptions import AccessError
from odoo.models import BaseModel, get_public_method
from odoo.tests.common import TransactionCase, tagged

RIGHT = "asks for the right to open, to arm or to switch the emergency"
READS = "only reads from the controller"
SETS_UP = "asks for write access to what it sets up, before anything is sent"
MANAGER = "a window only a manager can fill in"
OWN_RIGHTS = "written with the rights of the person"
NO_COMMAND = "has the name of a method with a command, and makes none"

DECIDED = {
    ("hr.rfid.command", "resend_action"): RIGHT,
    ("hr.rfid.ctrl", "action_open_every_door_in_emergency"): SETS_UP,
    ("hr.rfid.ctrl", "button_reload_cards"): SETS_UP,
    ("hr.rfid.ctrl", "read_controller_information_cmd"): READS,
    ("hr.rfid.ctrl", "read_input_masks_cmd"): READS,
    ("hr.rfid.ctrl", "read_io_table_cmd"): READS,
    ("hr.rfid.ctrl", "read_status"): READS,
    ("hr.rfid.ctrl", "siren_off"): RIGHT,
    ("hr.rfid.ctrl", "siren_on"): RIGHT,
    ("hr.rfid.ctrl.alarm", "arm"): RIGHT,
    ("hr.rfid.ctrl.alarm", "disarm"): RIGHT,
    ("hr.rfid.ctrl.alarm", "siren_off"): RIGHT,
    ("hr.rfid.ctrl.alarm", "siren_on"): RIGHT,
    ("hr.rfid.ctrl.alarm.group", "arm"): RIGHT,
    ("hr.rfid.ctrl.alarm.group", "disarm"): RIGHT,
    ("hr.rfid.ctrl.emergency.group", "emergency_off"): RIGHT,
    ("hr.rfid.ctrl.emergency.group", "emergency_on"): RIGHT,
    ("hr.rfid.ctrl.io.table.wiz", "save_table"): SETS_UP,
    ("hr.rfid.ctrl.ts.week.wiz", "save_ts"): SETS_UP,
    ("hr.rfid.ctrl.vending.settings", "save_settings"): SETS_UP,
    ("hr.rfid.door", "arm_door"): RIGHT,
    ("hr.rfid.door", "close_door"): RIGHT,
    ("hr.rfid.door", "disarm_door"): RIGHT,
    ("hr.rfid.door", "open_door"): RIGHT,
    ("hr.rfid.door", "siren_off"): RIGHT,
    ("hr.rfid.door", "siren_on"): RIGHT,
    ("hr.rfid.door.open.close.wiz", "close_doors"): RIGHT,
    ("hr.rfid.door.open.close.wiz", "open_doors"): RIGHT,
    ("hr.rfid.event.sys.wiz", "add_card"): NO_COMMAND,
    ("hr.rfid.site", "arm"): RIGHT,
    ("hr.rfid.site", "disarm"): RIGHT,
    ("hr.rfid.time.schedule", "reset_ts_data"): OWN_RIGHTS,
    # The module is read first, and only who may change it can read it.
    ("hr.rfid.webstack", "get_controllers"): SETS_UP,
    ("hr.rfid.webstack.discovery", "setup_modules"): MANAGER,
    ("hr.rfid.webstack.manual.create", "create_webstack"): MANAGER,
    ("hr.rfid.webstack.replace.wiz", "confirm_transfer"): MANAGER,
    ("hr.rfid.zone", "clear_contacts"): OWN_RIGHTS,
    ("hr.rfid.zone", "clear_employees"): OWN_RIGHTS,
    ("rfid.service.sale", "fix_partner"): OWN_RIGHTS,
    # "Do not disturb" and "clean" of a room: write access to its door.
    ("rfid_pms_base.room", "toggle_hotel"): SETS_UP,
}

# What makes or hands over a command.
MAKES_A_COMMAND = {"_base_command", "send_command", "_execute_direct_cmd"}
# Writing one of these switches something at the site.
SWITCHES = {"siren_state", "emergency_state", "lock_state", "hb_dnd", "hb_clean"}
OUR_MODULES = Path(__file__).resolve().parents[2]


@functools.cache
def _functions_of(path):
    """The code of every method in the file, by "Class.method"."""
    tree = ast.parse(Path(path).read_text(encoding="utf-8"))
    return {
        f"{owner.name}.{node.name}": node
        for owner in ast.walk(tree)
        if isinstance(owner, ast.ClassDef)
        for node in owner.body
        if isinstance(node, ast.FunctionDef)
    }


def _makes_a_command(node):
    """Creates a record of the queue itself."""
    source = ast.unparse(node)
    return "'hr.rfid.command'" in source and ".create(" in source


def _uses(node):
    """The names of what the method calls, and of the fields it sets."""
    called = {
        call.func.attr
        for call in ast.walk(node)
        if isinstance(call, ast.Call) and isinstance(call.func, ast.Attribute)
    }
    # g.emergency_group_id.state = ... goes on to the controllers of the group.
    set_ = {
        name.attr
        for name in ast.walk(node)
        if isinstance(name, ast.Attribute) and isinstance(name.ctx, ast.Store)
    }
    return called | set_


@tagged(
    "standard",
    "post_install",
    "-at_install",
    "rfid",
    "rfid_security",
    "rfid_command_right",
)
class TestEveryWayToACommandIsDecided(TransactionCase):
    def _our_methods(self):
        """(model, name) -> the code of the method in each module that has it."""
        methods = {}
        for model_name, model in self.env.items():
            for owner in type(model).mro():
                for name, method in vars(owner).items():
                    if not inspect.isfunction(method):
                        continue
                    path = Path(method.__code__.co_filename).resolve()
                    if not path.is_relative_to(OUR_MODULES):
                        continue
                    node = _functions_of(str(path)).get(method.__qualname__)
                    if node:
                        methods.setdefault((model_name, name), []).append(node)
        return methods

    def _leading_to_a_command(self, methods):
        """The names of the methods from which a command can come out.

        By name, whatever the model: too many rather than too few. Core's own
        names (create, write...) are left out - there the access rights and
        the record rules of the person decide."""
        uses = {}
        leading = MAKES_A_COMMAND | SWITCHES
        for (model_name, name), nodes in methods.items():
            if hasattr(BaseModel, name):
                continue
            for node in nodes:
                uses.setdefault(name, set()).update(_uses(node))
                if _makes_a_command(node):
                    leading = leading | {name}
                if model_name == "hr.rfid.ctrl.emergency.group" and "state" in _uses(
                    node
                ):
                    leading = leading | {name}
        while True:
            more = {name for name, used in uses.items() if used & leading} - leading
            if not more:
                return leading
            leading = leading | more

    def _open_to_everybody(self, model_name, name):
        try:
            get_public_method(self.env[model_name], name)
        except AccessError:
            return False
        return True

    def test_no_public_method_sends_a_command_without_a_decision(self):
        methods = self._our_methods()
        leading = self._leading_to_a_command(methods)
        found = {
            (model_name, name)
            for model_name, name in methods
            if name in leading and self._open_to_everybody(model_name, name)
        }
        self.assertEqual(
            sorted(found - DECIDED.keys()),
            [],
            "every user can call these through the program interface",
        )
        here = {key for key in DECIDED if key in methods}
        self.assertEqual(sorted(here - found), [], "decided, but there no longer")
        self.assertGreater(len(here), 25, "the methods were not looked through")
