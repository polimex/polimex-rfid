from odoo.addons.polimex_ws.migration_utils import free_old_rights


def migrate(cr, version):
    """Bring the data of Odoo 19 over.

    1. ``ir.model.access`` and ``ir.rule`` are one model, ``ir.access``, since
       Odoo 20, and the files in ``security`` keep the external ids: an id that
       still points to the old model stops the update with "found record of
       different model".
    2. The icons are Material Symbols since Odoo 20. The type of the activity is
       in a ``noupdate`` file, so the update does not touch it.
    """
    if not version:
        return
    free_old_rights(cr, "polimex_ip_cam")
    cr.execute(
        """
        UPDATE mail_activity_type t
           SET icon = 'videocam'
          FROM ir_model_data d
         WHERE d.module = 'polimex_ip_cam'
           AND d.name = 'mail_activity_plates_not_sent'
           AND d.model = 'mail.activity.type'
           AND t.id = d.res_id
           AND t.icon = 'fa-video-camera'
        """
    )
