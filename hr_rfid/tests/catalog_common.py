# Polimex Holding Ltd. - https://polimex.co
"""What the tests of the catalogs of the RFID modules have in common."""

import glob
import importlib.util
import os
import re

import polib

from odoo.modules import Manifest
from odoo.tests.common import TransactionCase
from odoo.tools.translate import ParsedTranslation

from odoo.addons.hr_rfid.translations import is_bulgarian_abroad


def is_written_in_bulgarian(text):
    text = re.sub("<[^>]*>", "", text or "")
    return len(re.findall("[\u0400-\u04ff]", text)) > len(re.findall("[A-Za-z]", text))


class CatalogCase(TransactionCase):
    module = None
    # Where the text is Bulgarian on purpose: how the place of it begins.
    bulgarian_places = ()

    def _path(self, *names):
        return os.path.join(Manifest.for_addon(self.module).path, *names)

    def _assert_nobody_abroad_reads_bulgarian(self):
        catalogs = glob.glob(self._path("i18n", "*.po"))
        self.assertGreater(len(catalogs), 1)
        self._assert_the_screens_are_written_in_english()
        for path in catalogs:
            lang = os.path.basename(path).removesuffix(".po")
            with self.subTest(catalog=lang):
                texts = [entry for entry in polib.pofile(path) if not entry.obsolete]
                self.assertFalse(
                    [
                        text.msgid
                        for text in texts
                        if is_bulgarian_abroad(text.msgid, lang, text.msgstr)
                    ]
                )
                self.assertFalse(
                    [text.msgid for text in texts if not text.msgstr], "not translated"
                )

    def _assert_the_screens_are_written_in_english(self):
        """A text written in Bulgarian in the code is read in Bulgarian by
        everybody whose language has no catalog, and on the English screen."""
        self._assert_the_code_is_written_in_english()
        texts = [
            entry
            for entry in polib.pofile(self._path("i18n", "bg.po"))
            if not entry.obsolete
        ]
        self.assertTrue(texts)
        self.assertFalse(
            [
                text.msgid
                for text in texts
                if is_written_in_bulgarian(text.msgid)
                and not all(
                    place.startswith(self.bulgarian_places)
                    for place, _line in text.occurrences
                )
            ]
        )

    def _assert_the_code_is_written_in_english(self):
        """The views and the fields themselves: the catalog may be older. A
        printed form (qweb) may be Bulgarian by law."""
        views = self._records_of("ir.ui.view").filtered(lambda v: v.type != "qweb")
        arch = views._fields["arch_db"]
        texts = [
            term
            for view in views
            for term in ParsedTranslation(arch, view.arch_db).terms
        ]
        model_fields = self._records_of("ir.model.fields")
        self.assertTrue(texts or model_fields)
        texts += model_fields.mapped("field_description")
        texts += model_fields.mapped("help")
        self.assertFalse([text for text in texts if is_written_in_bulgarian(text)])

    def _records_of(self, model):
        ids = self.env["ir.model.data"].search(
            [("module", "=", self.module), ("model", "=", model)]
        )
        return (
            self.env[model].browse(ids.mapped("res_id")).with_context(lang="en_US")
        ).exists()

    def _install_language(self, lang):
        self.env["res.lang"]._activate_lang(lang)
        self.env["ir.module.module"]._load_module_terms(
            [self.module], [lang], overwrite=True
        )

    def _upgrade_to(self, version):
        """What an upgrade does with the translations: the script of the version,
        then the catalogs for what is missing."""
        spec = importlib.util.spec_from_file_location(
            "post_migrate", self._path("migrations", version, "post-migrate.py")
        )
        script = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(script)
        script.migrate(self.env.cr, version)
        langs = [code for code, _name in self.env["res.lang"].get_installed()]
        self.env["ir.module.module"]._load_module_terms([self.module], langs)
