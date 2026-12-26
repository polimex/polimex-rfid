# Polimex Holding Ltd. - https://polimex.co
"""What the tests of the catalogs of the RFID modules have in common."""

import glob
import importlib.util
import os

import polib

from odoo.modules import Manifest
from odoo.tests.common import TransactionCase

from odoo.addons.hr_rfid.translations import is_bulgarian_abroad


class CatalogCase(TransactionCase):
    module = None

    def _path(self, *names):
        return os.path.join(Manifest.for_addon(self.module).path, *names)

    def _assert_nobody_abroad_reads_bulgarian(self):
        catalogs = glob.glob(self._path("i18n", "*.po"))
        self.assertGreater(len(catalogs), 1)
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
