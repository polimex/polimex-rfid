# Copyright 2026 Polimex Holding Ltd.
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
"""The help of a module's user and password says what Odoo does with them now.

Odoo itself drops the translations of a text whose source changed only since
July 2026 (odoo 36eee85dbae); on an older one they are dropped here. The upgrade
fills the right texts from the catalogs after this script.
"""

from odoo import SUPERUSER_ID, api

from odoo.addons.hr_rfid.translations import forget_translations


def migrate(cr, version):
    if not version:
        return
    env = api.Environment(cr, SUPERUSER_ID, {})
    fields = env["hr.rfid.webstack"]._fields
    changed = {fields[name].help for name in ("module_username", "module_password")}
    forget_translations(
        env, "hr_rfid", lambda source, _lang, _translation: source in changed
    )
