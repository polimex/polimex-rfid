# Polimex Holding Ltd. - https://polimex.co
"""The operator reads what the button does, everybody in their own language.

In Bulgarian the button that empties the machine said "loading", and so did the
help of the amount to take out. In German, Greek, Italian, Romanian and Spanish
some texts were in Bulgarian. The upgrade fills the right ones from the catalogs
after this script.
"""

from odoo import SUPERUSER_ID, api

from odoo.addons.hr_rfid.translations import forget_translations, is_bulgarian_abroad

LOADING = {
    "Collect cash": "Зареждане",
    "Amount of cash to collect from each selected vending machine.": "Сума пари, които служител зарежда на автомата",
}


def is_wrong(source, lang, translation):
    if lang == "bg_BG":
        return LOADING.get(source.split("\n")[0].strip()) == translation.strip()
    return is_bulgarian_abroad(source, lang, translation)


def migrate(cr, version):
    forget_translations(
        api.Environment(cr, SUPERUSER_ID, {}), "hr_rfid_vending", is_wrong
    )
