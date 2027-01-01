# Copyright 2026 Polimex Holding Ltd.
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
"""The window that replaces a module offers every other module, not itself."""

from odoo.tests import HttpCase, new_test_user, tagged

from .hardware import one_door


@tagged("post_install", "-at_install", "rfid_tour")
class TestAModuleIsReplaced(HttpCase):
    _registry_readonly_enabled = False

    def test_the_module_itself_is_not_offered(self):
        self.env["res.lang"]._activate_lang("en_US")
        new_test_user(
            self.env, "swap_manager", "hr_rfid.hr_rfid_group_manager", lang="en_US"
        )
        old, new = (
            one_door(self.env, label, number, 6)[0].controller_id.webstack_id
            for label, number in (("Swap Old", 8462), ("Swap New", 8463))
        )
        for module, tour in (
            (old, "hr_rfid_module_moves_its_controllers_tour"),
            (new, "hr_rfid_module_takes_controllers_tour"),
        ):
            with self.subTest(tour=tour):
                self.start_tour(
                    f"/odoo/action-hr_rfid.hr_rfid_webstack_action/{module.id}",
                    tour,
                    login="swap_manager",
                )
