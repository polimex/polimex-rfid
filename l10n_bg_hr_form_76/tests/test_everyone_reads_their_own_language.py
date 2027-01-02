# Polimex Holding Ltd. - https://polimex.co
"""The wizard speaks the language of whoever prints the sheet; the sheet is Bulgarian."""

import glob

import polib

from odoo.tests.common import tagged

from odoo.addons.hr_rfid.tests.catalog_common import CatalogCase

PRINTED_VIEWS = ("l10n_bg_hr_form_76.report_f", "l10n_bg_hr_form_76.hr_holiday")


@tagged("post_install", "-at_install", "rfid_catalog")
class TestEveryoneReadsTheirOwnLanguage(CatalogCase):
    module = "l10n_bg_hr_form_76"
    # The two printed forms, the name their file gets and the types of time off
    # of the Labour Code.
    bulgarian_places = (
        "model_terms:ir.ui.view,arch_db:l10n_bg_hr_form_76.report_f",
        "model_terms:ir.ui.view,arch_db:l10n_bg_hr_form_76.hr_holiday",
        "model:ir.actions.report,print_report_name:",
        "model:hr.work.entry.type,name:",
        # The same names as Odoo 19 kept them; the catalogs still carry the line.
        "model:hr.leave.type,name:",
    )

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        # A system may have been installed without the language of the sources.
        cls.env["res.lang"]._activate_lang("en_US")

    def _record(self, name, lang):
        return self.env.ref(f"l10n_bg_hr_form_76.{name}").with_context(lang=lang)

    def test_nobody_abroad_reads_bulgarian(self):
        """The German accountant of a Bulgarian branch chose "април" from the months."""
        self._assert_nobody_abroad_reads_bulgarian()

    def test_the_printed_form_is_the_same_for_everybody(self):
        """The sheet goes to payroll and to an inspector: its headings are those
        of the Bulgarian form, whoever prints it."""
        for path in glob.glob(self._path("i18n", "*.po")):
            printed = [
                text
                for text in polib.pofile(path)
                if any(
                    view in place
                    for place, _line in text.occurrences
                    for view in PRINTED_VIEWS
                )
                and any(
                    place.startswith("model_terms") for place, _line in text.occurrences
                )
            ]
            with self.subTest(catalog=path):
                self.assertGreater(len(printed), 50)
                self.assertFalse(
                    [text.msgstr for text in printed if text.msgstr != text.msgid]
                )

    def test_a_working_system_reads_it_after_the_upgrade(self):
        self._install_language("de_DE")
        april = self._record(
            "selection__hr_attendance_form76_wizard__report_month__4", "de_DE"
        )
        wizard = self._record("view_hr_attendance_extra_wizard", "de_DE")
        sheet = self._record("report_form_76", "de_DE")
        request = self._record("hr_holidays_request_document", "de_DE")
        german, printed, requested = wizard.arch_db, sheet.arch_db, request.arch_db
        self.assertIn('string="Drucken"', german)
        april.update_field_translations("name", {"de_DE": "април"})
        wizard.update_field_translations(
            "arch_db", {"de_DE": {"Print": "Печат", "Cancel": "Отказ"}}
        )
        sheet.update_field_translations(
            "arch_db",
            {
                "de_DE": {
                    "Отработени човекочасове": "Geleistete Arbeitsstunden",
                    "Неотработени човекочасове": "Nicht geleistete Arbeitsstunden",
                }
            },
        )
        request.update_field_translations("arch_db", {"de_DE": {"в": "in"}})
        self.assertIn('string="Печат"', wizard.arch_db)
        self.assertIn("Geleistete Arbeitsstunden", sheet.arch_db)
        self.assertNotEqual(request.arch_db, requested)

        self._upgrade_to("19.0.1.0.16")

        self.assertEqual(april.name, "April")
        self.assertEqual(wizard.arch_db, german)
        self.assertEqual(sheet.arch_db, printed)
        self.assertEqual(request.arch_db, requested)

    def test_the_forms_are_bulgarian_again_for_every_language(self):
        """What each catalog printed on the forms before: worked, not worked, "in"."""
        for lang, worked, not_worked, preposition in (
            (
                "de_DE",
                "Geleistete Arbeitsstunden",
                "Nicht geleistete Arbeitsstunden",
                "in",
            ),
            ("el_GR", "Εργασθείσες ανθρωποώρες", "Μη εργασθείσες ανθρωποώρες", "σε"),
            ("es_ES", "Horas-persona trabajadas", "Horas-persona no trabajadas", "en"),
            ("it_IT", "Ore-uomo lavorate", "Ore-uomo non lavorate", "in"),
            ("ro_RO", "Ore-om lucrate", "Ore-om nelucrate", "în"),
        ):
            with self.subTest(lang=lang):
                self._install_language(lang)
                sheet = self._record("report_form_76", lang)
                request = self._record("hr_holidays_request_document", lang)
                printed, requested = sheet.arch_db, request.arch_db
                sheet.update_field_translations(
                    "arch_db",
                    {
                        lang: {
                            "Отработени човекочасове": worked,
                            "Неотработени човекочасове": not_worked,
                        }
                    },
                )
                request.update_field_translations("arch_db", {lang: {"в": preposition}})
                self.assertIn(worked, sheet.arch_db)
                self.assertIn(not_worked, sheet.arch_db)
                self.assertNotEqual(request.arch_db, requested)

                self._upgrade_to("19.0.1.0.16")

                self.assertEqual(sheet.arch_db, printed)
                self.assertEqual(request.arch_db, requested)

    def test_what_the_client_wrote_stays_after_the_upgrade(self):
        """HR calls its time-off types as it likes, whatever language its screen is in."""
        self._install_language("de_DE")
        reference = self.env["ir.model.data"].search(
            [("module", "=", self.module), ("model", "=", "hr.work.entry.type")],
            limit=1,
        )
        self.assertTrue(reference)
        leave_type = self.env["hr.work.entry.type"].browse(reference.res_id)
        leave_type = leave_type.with_context(lang="de_DE")
        leave_type.name = "Платен отпуск по КТ"
        wizard = self._record("view_hr_attendance_extra_wizard", "de_DE")
        wizard.update_field_translations("arch_db", {"de_DE": {"Preview": "Ansehen"}})
        sheet = self._record("report_form_76", "de_DE")
        sheet.update_field_translations(
            "arch_db", {"de_DE": {"Отработени човекочасове": "Stunden"}}
        )

        for version in ("19.0.1.0.16", "19.0.1.0.17"):
            self._upgrade_to(version)
            self.assertEqual(leave_type.name, "Платен отпуск по КТ")
            self.assertIn('string="Ansehen"', wizard.arch_db)
            self.assertIn("Stunden", sheet.arch_db)

    def test_a_german_reader_gets_a_german_screen(self):
        self._install_language("de_DE")
        fields = (
            self.env["hr.attendance.form76.wizard"]
            .with_context(lang="de_DE")
            .fields_get(["report_month"])
        )
        self.assertEqual(fields["report_month"]["string"], "Berichtsmonat")
        self.assertIn(("4", "April"), fields["report_month"]["selection"])

    def test_the_salutation_of_the_request_is_corrected_and_a_changed_one_stays(self):
        self._install_language("bg_BG")
        request = self._record("hr_holidays_request_document", "bg_BG")
        for stands, reads in (
            ("Уважаеми г-н Управилтел,", "Уважаеми г-н Управител,"),
            ("Уважаема г-жо Управител,", "Уважаема г-жо Управител,"),
        ):
            with self.subTest(stands=stands):
                request.update_field_translations(
                    "arch_db", {"bg_BG": {"Уважаеми г-н Управител,": stands}}
                )
                self._upgrade_to("19.0.1.0.16")
                self.assertIn(reads, request.arch_db)

    def test_the_settings_of_a_time_off_type_after_the_upgrade(self):
        """HR in Bulgaria read "Основание за оптуска", in Germany as well."""
        misspelt = "Основание за оптуска"
        for lang in ("bg_BG", "de_DE"):
            with self.subTest(lang=lang):
                self._install_language(lang)
                grounds = self._record(
                    "field_hr_work_entry_type__form76_law_reason", lang
                )
                label, help_text = grounds.field_description, grounds.help
                grounds.update_field_translations("field_description", {lang: misspelt})
                grounds.update_field_translations(
                    "help",
                    {
                        lang: "Правното основание за този тип отпуск (член/алинея от КТ или "
                        "друг нормативен акт). Излиза в съответната колона на справката."
                    },
                )
                self.assertEqual(grounds.field_description, misspelt)

                self._upgrade_to("19.0.1.0.17")

                self.assertEqual(grounds.field_description, label)
                self.assertEqual(grounds.help, help_text)
