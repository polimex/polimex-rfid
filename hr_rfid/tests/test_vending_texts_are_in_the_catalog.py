# Polimex Holding Ltd. - https://polimex.co
"""The vending events read their passages in the user's language.

A vending event is made from a passage event (hr_rfid_vending), so the labels
of its passages belong to this module and are looked for in its catalog. An
export from a database without the vending module leaves them out, and the
vending screen then shows them in English.
"""

import glob
import os

from odoo.tests.common import TransactionCase, tagged

LINE = "#: model:ir.model.fields.selection,name:hr_rfid.selection__%s__event_action__"
PASSAGE = LINE % "hr_rfid_event_user"
VENDING = LINE % "hr_rfid_vending_event"


@tagged("post_install", "-at_install", "rfid_catalog")
class TestVendingTextsAreInTheCatalog(TransactionCase):
    def test_every_catalog_names_the_vending_events_too(self):
        folder = os.path.join(os.path.dirname(os.path.dirname(__file__)), "i18n")
        catalogs = glob.glob(os.path.join(folder, "*.po*"))
        self.assertTrue(catalogs)
        for catalog in catalogs:
            with open(catalog, encoding="utf-8") as lines:
                text = lines.read().splitlines()
            passages = {
                line[len(PASSAGE) :] for line in text if line.startswith(PASSAGE)
            }
            vending = {
                line[len(VENDING) :] for line in text if line.startswith(VENDING)
            }
            with self.subTest(catalog=os.path.basename(catalog)):
                self.assertTrue(passages)
                self.assertFalse(passages - vending)
