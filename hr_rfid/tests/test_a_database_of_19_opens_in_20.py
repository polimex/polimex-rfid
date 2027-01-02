# Part of Polimex Modules. See LICENSE file for full copyright and licensing details.
"""A database that worked in Odoo 19 is updated and nothing stops it."""

from odoo.modules.module import load_script
from odoo.tests.common import TransactionCase, tagged


@tagged("post_install", "-at_install", "rfid", "rfid_migration")
class TestADatabaseOf19OpensIn20(TransactionCase):
    def _migrate(self):
        self.env.flush_all()
        load_script(
            "hr_rfid/migrations/20.0.2.38.39/pre-migrate.py", "hr_rfid_pre_20"
        ).migrate(self.env.cr, "19.0.2.38.39")
        self.env.invalidate_all()

    def _external_id(self, name, model, module="hr_rfid"):
        return self.env["ir.model.data"].create(
            {"module": module, "name": name, "model": model, "res_id": 1}
        )

    def test_the_names_of_the_old_rights_are_free_for_the_new(self):
        left = self._external_id("access_of_19", "ir.model.access")
        left |= self._external_id("rule_of_19", "ir.rule")
        kept = self._external_id("x_custom_ir_rule", "ir.rule")
        kept |= self._external_id("x_custom_ir_model_access", "ir.model.access")
        kept |= self._external_id("rule_of_19", "ir.rule", "another_module")
        kept |= self._external_id("group_of_19", "res.groups")

        self._migrate()

        self.assertFalse(left.exists())
        self.assertEqual(kept.exists(), kept)

    def test_the_first_steps_have_icons_that_odoo_20_has(self):
        names = {
            "onboarding_step_module_settings": ("fa-cog", "settings"),
            "onboarding_step_add_webstack": ("fa-server", "dns"),
            "onboarding_step_scan_controllers": ("fa-search", "search"),
            "onboarding_step_create_access_group": ("fa-key", "key"),
            "onboarding_step_register_card": ("fa-id-card", "badge"),
        }
        steps = {name: self.env.ref(f"hr_rfid.{name}") for name in names}
        for name, (old, _new) in names.items():
            steps[name].done_icon = old

        self._migrate()

        for name, (_old, new) in names.items():
            self.assertEqual(steps[name].done_icon, new)

    def test_an_icon_somebody_chose_stays(self):
        step = self.env.ref("hr_rfid.onboarding_step_add_webstack")
        step.done_icon = "star"

        self._migrate()

        self.assertEqual(step.done_icon, "star")
