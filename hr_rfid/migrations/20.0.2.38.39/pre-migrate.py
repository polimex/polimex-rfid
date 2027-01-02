# Polimex Holding Ltd. - https://polimex.co
"""What the module of Odoo 19 left in the database and Odoo 20 cannot use.

Access rights: ``ir.model.access`` and ``ir.rule`` are one model since Odoo 20,
``ir.access``, and ``security/ir.access.csv`` keeps their external ids: an id
that still points to the old model stops the update with "found record of
different model".

Icons of the first steps: Odoo 20 has no FontAwesome. The steps are
``noupdate``, so the new icons are written here, only over the icon this module
gave them.
"""

from odoo.addons.polimex_ws.migration_utils import free_old_rights

# external id of the step: (icon in 19, icon in 20), by the table of core
# (odoo/upgrade_code/material_symbols_icons_mapping.py)
SHIPPED_ICONS = {
    "onboarding_step_module_settings": ("fa-cog", "settings"),
    "onboarding_step_add_webstack": ("fa-server", "dns"),
    "onboarding_step_scan_controllers": ("fa-search", "search"),
    "onboarding_step_create_access_group": ("fa-key", "key"),
    "onboarding_step_register_card": ("fa-id-card", "badge"),
}


def convert_step_icons(cr):
    for name, (old, new) in SHIPPED_ICONS.items():
        cr.execute(
            """
            UPDATE onboarding_onboarding_step step
               SET done_icon = %s
              FROM ir_model_data data
             WHERE data.module = 'hr_rfid'
               AND data.model = 'onboarding.onboarding.step'
               AND data.name = %s
               AND step.id = data.res_id
               AND step.done_icon = %s
            """,
            (new, name, old),
        )


def migrate(cr, version):
    free_old_rights(cr, "hr_rfid")
    convert_step_icons(cr)
