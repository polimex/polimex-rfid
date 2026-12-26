# Polimex Holding Ltd. - https://polimex.co
"""The screen speaks the language of its reader, the printed form is Bulgarian.

In German, Greek, Italian, Romanian and Spanish the months, the buttons and the
fields of the wizard were in Bulgarian, while two headings of the Bulgarian sheet
and a word of the time-off request were printed translated. In Bulgarian the
request had a misspelt salutation. The upgrade fills the right texts from the
catalogs after this script.
"""

from odoo import SUPERUSER_ID, api

from odoo.addons.hr_rfid.translations import forget_translations, is_bulgarian_abroad

# What the catalogs before this version printed on the Bulgarian forms.
PRINTED = {
    "Неотработени човекочасове": (
        "Nicht geleistete Arbeitsstunden",
        "Μη εργασθείσες ανθρωποώρες",
        "Horas-persona no trabajadas",
        "Ore-uomo non lavorate",
        "Ore-om nelucrate",
    ),
    "Отработени човекочасове": (
        "Geleistete Arbeitsstunden",
        "Εργασθείσες ανθρωποώρες",
        "Horas-persona trabajadas",
        "Ore-uomo lavorate",
        "Ore-om lucrate",
    ),
    "в": ("in", "σε", "en", "în"),
}
MISSPELT = "Уважаеми г-н Управилтел,"


def is_wrong(source, lang, translation):
    if lang == "bg_BG":
        return translation == MISSPELT
    return translation in PRINTED.get(source, ()) or is_bulgarian_abroad(
        source, lang, translation
    )


def migrate(cr, version):
    forget_translations(
        api.Environment(cr, SUPERUSER_ID, {}), "l10n_bg_hr_form_76", is_wrong
    )
