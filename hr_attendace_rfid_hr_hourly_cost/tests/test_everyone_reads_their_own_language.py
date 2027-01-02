# Polimex Holding Ltd. - https://polimex.co
"""The names of the labour costs, in each language."""

from odoo.tests.common import tagged

from odoo.addons.hr_rfid.tests.catalog_common import CatalogCase


@tagged("post_install", "-at_install", "rfid_catalog")
class TestEveryoneReadsTheirOwnLanguage(CatalogCase):
    module = "hr_attendace_rfid_hr_hourly_cost"

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        # A system may have been installed without the language of the sources.
        cls.env["res.lang"]._activate_lang("en_US")

    def test_nobody_abroad_reads_bulgarian(self):
        """An accountant in Romania read "Нощна добавка" for the night supplement."""
        self._assert_nobody_abroad_reads_bulgarian()

    def test_a_working_system_reads_it_after_the_upgrade(self):
        self._install_language("ro_RO")
        night = self.env.ref(
            "hr_attendace_rfid_hr_hourly_cost.field_hr_attendance_extra__cost_night_supplement"
        ).with_context(lang="ro_RO")
        night.update_field_translations("field_description", {"ro_RO": "Нощна добавка"})
        self.assertEqual(night.field_description, "Нощна добавка")
        in_romanian = night.help
        night.update_field_translations(
            "help", {"ro_RO": "Добавъчна нощна добавка (НСОРЗ чл. 8)"}
        )

        self._upgrade_to("19.0.1.3.6")

        self.assertEqual(night.field_description, "Spor de noapte")
        self.assertEqual(night.help, in_romanian)
        self.assertIn("НСОРЗ", in_romanian, "the law keeps its name")
