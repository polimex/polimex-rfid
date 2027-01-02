# Copyright 2026 Polimex Holding Ltd..
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
"""Without this module nobody would open the passages: its rules name the camera."""

from odoo.tests.common import TransactionCase, tagged

from odoo.addons.polimex_ip_cam import REPLACED_RULES, uninstall_hook


@tagged("standard", "post_install", "-at_install", "rfid_security")
class TestRulesAreGivenBackAtUninstall(TransactionCase):
    def _rules_of(self, module):
        names = self.env["ir.model.data"].search(
            [("module", "=", module), ("model", "=", "ir.access")]
        )
        rules = self.env["ir.access"].browse(names.mapped("res_id"))
        return rules.filtered(lambda rule: not rule.group_id)

    def _rules_with_a_camera(self):
        """The ones in force that do not go with this module."""
        ours = self._rules_of("polimex_ip_cam")
        rules = self.env["ir.access"].search([("group_id", "=", False)])
        return (rules - ours).filtered(lambda rule: "camera_id" in (rule.domain or ""))

    def _replaced(self):
        rules = self.env["ir.access"]
        for name in REPLACED_RULES:
            rules += self.env.ref(name)
        return rules

    def test_the_rules_no_longer_ask_for_the_camera(self):
        replaced = self._replaced()
        self.assertEqual(len(replaced), 6)
        self.assertFalse(any(replaced.mapped("active")))
        ours = self._rules_of("polimex_ip_cam").filtered("active")
        for rule in replaced:
            # Ours stands in the place of each, for the same operations.
            takes_its_place = ours.filtered(
                lambda own, rule=rule: own.model_id == rule.model_id
                and own.operation == rule.operation
            )
            self.assertEqual(len(takes_its_place), 1, rule.name)
            self.assertIn("camera_id", takes_its_place.domain)
        uninstall_hook(self.env)
        self.assertTrue(all(replaced.mapped("active")))
        self.assertFalse(self._rules_with_a_camera())

    def test_a_rule_somebody_deleted_does_not_stop_the_uninstall(self):
        deleted, *left = REPLACED_RULES
        self.env.ref(deleted).unlink()

        uninstall_hook(self.env)

        self.assertFalse(self.env.ref(deleted, raise_if_not_found=False))
        for name in left:
            with self.subTest(rule=name):
                self.assertTrue(self.env.ref(name).active)
