# Copyright 2026 Polimex Holding Ltd.
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
"""What the screens of the vending machines say, in each language."""

from odoo.tests.common import tagged

from odoo.addons.hr_rfid.tests.catalog_common import CatalogCase

TAKE_OUT = "Изваждане на парите"
OLD_HELP = "Сума пари, които служител зарежда на автомата"


@tagged("post_install", "-at_install", "rfid_vending", "rfid_catalog")
class TestEveryoneReadsTheirOwnLanguage(CatalogCase):
    module = "hr_rfid_vending"

    def _view(self, lang):
        return self.env.ref(
            "hr_rfid_vending.hr_rfid_ctrl_view_form_inherit_hr_rfid_vending"
        ).with_context(lang=lang)

    def _amount_to_take_out(self, lang):
        return self.env.ref(
            "hr_rfid_vending.field_hr_rfid_ctrl_cash_wiz__value"
        ).with_context(lang=lang)

    def test_nobody_abroad_reads_bulgarian(self):
        """The operator of a machine in Romania read "Дневник за събиране на
        пари" instead of a text in Romanian."""
        self._assert_nobody_abroad_reads_bulgarian()

    def test_taking_the_money_out_is_not_called_loading_a_card(self):
        """The button that empties the machine said "Зареждане" (loading): it
        had one text with the event of a person who loads their card."""
        self._install_language("bg_BG")
        self.assertIn(f'string="{TAKE_OUT}"', self._view("bg_BG").arch_db)
        events = self.env["hr.rfid.vending.event"].with_context(lang="bg_BG")
        said = events.fields_get(["event_action"])["event_action"]["selection"]
        self.assertEqual(dict(said)["50"], "Пари, заредени на карта")

    def test_the_operator_of_a_working_system_reads_it_after_the_upgrade(self):
        """The database already holds "Зареждане" and an upgrade keeps what it
        finds. What somebody translated by hand stays theirs."""
        self._install_language("bg_BG")
        view, amount = self._view("bg_BG"), self._amount_to_take_out("bg_BG")
        view.update_field_translations(
            "arch_db", {"bg_BG": {"Collect cash": "Зареждане", "Prices": "Ценоразпис"}}
        )
        amount.update_field_translations("help", {"bg_BG": OLD_HELP})
        self.assertIn('string="Зареждане"', view.arch_db)
        self.env["ir.model.data"].create(
            {
                "module": self.module,
                "name": "from_an_older_version",
                "model": "hr.rfid.gone",
                "res_id": 1,
            }
        )
        self.assertEqual(amount.help, OLD_HELP)

        self._upgrade_to("19.0.1.8.11")

        self.assertIn(f'string="{TAKE_OUT}"', view.arch_db)
        self.assertIn('string="Ценоразпис"', view.arch_db)
        self.assertNotIn("Зареждане", view.arch_db)
        self.assertNotIn("зарежда", amount.help)
        self.assertNotEqual(amount.help, amount.with_context(lang="en_US").help)

    def test_a_german_reads_german_after_the_upgrade(self):
        self._install_language("de_DE")
        reverse = self.env.ref(
            "hr_rfid_vending.action_vending_event_reverse"
        ).with_context(lang="de_DE")
        form = self.env.ref("hr_rfid_vending.hr_rfid_vending_event_form").with_context(
            lang="de_DE"
        )
        german = reverse.name, form.arch_db
        self.assertEqual(german[0], "Kauf stornieren")
        amount = self._amount_to_take_out("de_DE")
        amount.update_field_translations("field_description", {"de_DE": "Mein Betrag"})
        reverse.update_field_translations("name", {"de_DE": "Анулиране на покупка"})
        form.update_field_translations("arch_db", {"de_DE": {"Reverse": "Анулиране"}})
        self.assertIn("Анулиране", form.arch_db)

        self._upgrade_to("19.0.1.8.11")

        self.assertEqual((reverse.name, form.arch_db), german)
        self.assertEqual(amount.field_description, "Mein Betrag")

    def test_a_language_without_our_catalog_keeps_what_somebody_wrote(self):
        """The module has no French: whatever stands there a person wrote."""
        self.env["res.lang"]._activate_lang("fr_FR")
        reverse = self.env.ref(
            "hr_rfid_vending.action_vending_event_reverse"
        ).with_context(lang="fr_FR")
        reverse.update_field_translations("name", {"fr_FR": "Анулиране"})

        self._upgrade_to("19.0.1.8.11")

        self.assertEqual(reverse.name, "Анулиране")
