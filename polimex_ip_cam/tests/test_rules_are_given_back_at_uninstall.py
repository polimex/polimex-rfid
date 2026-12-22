# Copyright 2026 Polimex Holding Ltd..
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
"""Without this module nobody would open the passages: its rules name the camera."""

from odoo.tests.common import TransactionCase, tagged

from odoo.addons.polimex_ip_cam import uninstall_hook


@tagged("standard", "post_install", "-at_install", "rfid_security")
class TestRulesAreGivenBackAtUninstall(TransactionCase):
    def _rules_with_a_camera(self):
        names = self.env["ir.model.data"].search(
            [("module", "=", "hr_rfid"), ("model", "=", "ir.rule")]
        )
        rules = self.env["ir.rule"].browse(names.mapped("res_id"))
        return rules.filtered(lambda rule: "camera_id" in (rule.domain_force or ""))

    def test_the_rules_no_longer_ask_for_the_camera(self):
        self.assertTrue(self._rules_with_a_camera())
        uninstall_hook(self.env)
        self.assertFalse(self._rules_with_a_camera())
