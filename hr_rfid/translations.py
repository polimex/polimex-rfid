# Polimex Holding Ltd. - https://polimex.co
"""Takes a wrong translation out of a database, for the upgrade scripts of the RFID modules.

An upgrade keeps every translation that is already in the database and fills in
only the missing ones (odoo/tools/translate.py, TranslationImporter.save without
overwrite). So a corrected catalog changes nothing on a system that works,
until the wrong translation is gone.
"""

import logging
import re

from odoo.tools import SQL
from odoo.tools.translate import StoredTranslations, get_po_paths

_logger = logging.getLogger(__name__)

CYRILLIC_WORD = re.compile("[\u0400-\u04ff]+")
WRITTEN_IN_CYRILLIC = ("be", "bg", "kk", "ky", "mk", "mn", "ru", "sr@Cyrl", "tg", "uk")


def is_bulgarian_abroad(source, lang, translation):
    """Whether somebody who reads ``lang`` was given a text in Bulgarian.

    The words the English text itself has in Bulgarian, such as the name of a
    law, stay as they are."""
    if lang.split("_")[0] in WRITTEN_IN_CYRILLIC:
        return False
    return bool(
        set(CYRILLIC_WORD.findall(translation)) - set(CYRILLIC_WORD.findall(source))
    )


def forget_translations(env, module, is_wrong):
    """Take out of the records of ``module`` the translations that are wrong.

    Called from a post-migrate script: core fills them from the catalogs right
    after it (odoo/modules/loading.py). Only the languages the module has a
    catalog for are looked at, and only the wrong texts go. Only the texts of the
    screens (the ``ir.*`` records: views, fields, menus, actions) are looked at:
    the name of a time-off type or of a product is the client's to change.

    :param is_wrong: function of the English text, the language and the translation
    """
    langs = [
        code
        for code, _name in env["res.lang"].get_installed()
        if code != "en_US" and any(get_po_paths(module, code))
    ]
    env.flush_all()
    env.cr.execute(
        "SELECT DISTINCT model FROM ir_model_data WHERE module = %s AND model LIKE %s",
        [module, "ir.%"],
    )
    for (model_name,) in env.cr.fetchall():
        model = env.get(model_name)
        if model is None:
            continue  # a model an older version had
        for field in model._fields.values():
            if field.translate and field.store and field.column_type:
                _forget_in_field(model, module, field, langs, is_wrong)


def _forget_in_field(model, module, field, langs, is_wrong):
    model.env.cr.execute(
        SQL(
            """
            SELECT r.id, r.%(column)s
              FROM %(table)s r
              JOIN ir_model_data d ON d.res_id = r.id AND d.model = %(model)s AND d.module = %(module)s
             WHERE r.%(column)s IS NOT NULL
            """,
            column=SQL.identifier(field.name),
            table=SQL.identifier(model._table),
            model=model._name,
            module=module,
        )
    )
    for record_id, values in model.env.cr.fetchall():
        english = values.get("en_US") or ""
        for lang in langs:
            wrong = _wrong_texts(field, english, lang, values.get(lang), is_wrong)
            if not wrong:
                continue
            _logger.info(
                "%s(%s).%s in %s: these translations are wrong and go: %s",
                model._name,
                record_id,
                field.name,
                lang,
                list(wrong.values()),
            )
            gone = dict.fromkeys(wrong, False) if callable(field.translate) else False
            model.browse(record_id).update_field_translations(field.name, {lang: gone})


def _wrong_texts(field, english, lang, translation, is_wrong):
    """The wrong translations by their English text: a view holds many texts,
    any other field is one."""
    if not translation:
        return {}
    if callable(field.translate):
        terms = StoredTranslations._get_translation_dictionary(
            field, english, {lang: translation}
        )
        texts = {term: by_lang[lang] for term, by_lang in terms.items()}
    else:
        texts = {english: translation}
    return {term: text for term, text in texts.items() if is_wrong(term, lang, text)}
