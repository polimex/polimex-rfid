# Polimex Holding Ltd. - https://polimex.co
"""The settings of a time-off type are written in English and translated.

They were written in Bulgarian in the code, one of them misspelt ("оптуска") and
one saying that the legal grounds are printed in Form 76, while the time-off
request prints them. Odoo itself drops the translations of a text whose source
changed only since July 2026 (odoo 36eee85dbae); on an older one they are dropped
here. The upgrade fills the right texts from the catalogs after this script.
"""

from odoo import SUPERUSER_ID, api

from odoo.addons.hr_rfid.translations import forget_translations

# What reads otherwise since this version.
CHANGED = (
    ("hr.work.entry.type", "form76_code", ("string", "help")),
    ("hr.work.entry.type", "form76_law_reason", ("string", "help")),
    ("hr.work.entry.type", "form76_description", ("string", "help")),
    ("hr.employee", "corporate_internal_number", ("help",)),
    ("hr.attendance.form76.wizard", "report_year", ("help",)),
    ("hr.attendance.form76.wizard", "report_month", ("help",)),
)


def migrate(cr, version):
    env = api.Environment(cr, SUPERUSER_ID, {})
    sources = {
        getattr(env[model]._fields[name], attribute)
        for model, name, attributes in CHANGED
        for attribute in attributes
    }
    forget_translations(
        env,
        "l10n_bg_hr_form_76",
        lambda source, _lang, _translation: source in sources,
    )
