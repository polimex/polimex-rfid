# Polimex Holding Ltd. - https://polimex.co
"""Everybody reads the labour costs in their own language.

In German, Greek, Italian, Romanian and Spanish the names of the costs were in
Bulgarian. The upgrade fills the right ones from the catalogs after this script.
"""

from odoo import SUPERUSER_ID, api

from odoo.addons.hr_rfid.translations import forget_translations, is_bulgarian_abroad


def migrate(cr, version):
    forget_translations(
        api.Environment(cr, SUPERUSER_ID, {}),
        "hr_attendace_rfid_hr_hourly_cost",
        is_bulgarian_abroad,
    )
