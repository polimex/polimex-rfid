"""Free the external ids of the access rights and record rules of Odoo 19."""

from odoo.addons.polimex_ws.migration_utils import free_old_rights


def migrate(cr, version):
    free_old_rights(cr, "hr_attendance_multi_rfid")
