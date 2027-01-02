from odoo.addons.polimex_ws.migration_utils import free_old_rights


def migrate(cr, version):
    """Bring the data of Odoo 19 over.

    1. ``ir.model.access`` and ``ir.rule`` are one model, ``ir.access``, since
       Odoo 20, and the files in ``security`` keep the external ids: an id that
       still points to the old model stops the update with "found record of
       different model".
    2. The icons are Material Symbols since Odoo 20. The steps are in a
       ``noupdate`` file, so the update does not touch them.
    """
    if not version:
        return
    free_old_rights(cr, "rfid_service_base")
    for name, old, new in (
        ("onboarding_step_service_define", "fa-ticket", "confirmation_number"),
        ("onboarding_step_service_first_sale", "fa-id-card", "badge"),
    ):
        cr.execute(
            """
            UPDATE onboarding_onboarding_step s
               SET done_icon = %s
              FROM ir_model_data d
             WHERE d.module = 'rfid_service_base'
               AND d.name = %s
               AND d.model = 'onboarding.onboarding.step'
               AND s.id = d.res_id
               AND s.done_icon = %s
            """,
            [new, name, old],
        )
