# Copyright 2026 Polimex Holding Ltd.
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
"""Every button on a door opens the list it names.

On the form and on the card of a door the person clicks "Zones", "Cards",
"Access groups", "Events" and the others, and gets the list of those records
for this door. A button that fails shows an error instead of the list. The
buttons are read from the door's own screens, so a new button is checked too;
the list behind "Zones" is checked to hold exactly the zones of the door.
"""

import ast

from lxml import etree

from odoo.tests.common import tagged

from .common import RFIDAppCase, create_controller


@tagged("post_install", "-at_install", "rfid", "rfid_hardware")
class TestEveryButtonOfADoorOpensItsList(RFIDAppCase):
    def _buttons_on_screens(self):
        res_models = set()
        for view_type in ("form", "kanban"):
            arch = self.env["hr.rfid.door"].get_view(view_type=view_type)["arch"]
            for button in etree.fromstring(arch).iter("button"):
                if button.get("name") != "button_act_window":
                    continue
                context = ast.literal_eval(button.get("context"))
                res_models.add(context["res_model"])
        return res_models

    def test_every_button_opens_a_list(self):
        ctrl = create_controller(self.env, "DOORBTN01", 94)
        door = self.env["hr.rfid.door"].create(
            {
                "name": "Door with buttons",
                "number": 1,
                "controller_id": ctrl.id,
                "company_id": self.test_company_id,
            }
        )
        res_models = self._buttons_on_screens()
        self.assertGreaterEqual(len(res_models), 8, res_models)
        view_types = {
            value for value, _label in self.env["ir.ui.view"]._fields["type"].selection
        }
        for res_model in sorted(res_models):
            with self.subTest(res_model=res_model):
                action = door.with_context(res_model=res_model).button_act_window()
                self.assertEqual(action["res_model"], res_model)
                for view_type in action["view_mode"].split(","):
                    self.assertIn(view_type, view_types)
                self.env[res_model].search(action["domain"])

    def test_the_zones_button_lists_the_zones_of_the_door(self):
        ctrl = create_controller(self.env, "DOORBTN02", 95)
        door = self.env["hr.rfid.door"].create(
            {
                "name": "Door in one zone",
                "number": 1,
                "controller_id": ctrl.id,
                "company_id": self.test_company_id,
            }
        )
        zone_with_door = self.env["hr.rfid.zone"].create(
            {
                "name": "Zone with the door",
                "company_id": self.test_company_id,
                "door_ids": [(4, door.id)],
            }
        )
        self.env["hr.rfid.zone"].create(
            {"name": "Zone without the door", "company_id": self.test_company_id}
        )
        action = door.with_context(res_model="hr.rfid.zone").button_act_window()
        self.assertEqual(
            self.env["hr.rfid.zone"].search(action["domain"]), zone_with_door
        )
