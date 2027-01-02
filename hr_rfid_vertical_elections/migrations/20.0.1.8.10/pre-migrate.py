# Copyright 2027 Polimex Holding Ltd.
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
"""The access rights and record rules of Odoo 19 give way to ``ir.access``."""

from odoo.addons.polimex_ws.migration_utils import free_old_rights


def migrate(cr, version):
    free_old_rights(cr, "hr_rfid_vertical_elections")
