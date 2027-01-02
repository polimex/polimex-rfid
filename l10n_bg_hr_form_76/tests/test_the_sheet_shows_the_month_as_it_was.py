# Copyright 2026 Polimex Holding Ltd..
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
"""The attendance sheet (form 76) says what the month was.

The sheet's columns are those of the NSI template (Приложение 1, "Таблица за
отчитане явяването/неявяването на работа"): "Явяване на работа - всичко
човекодни, в т.ч. целодневен престой", "Неявявания" by letter, "Отработени
човекочасове - всичко, в т.ч. извънредни" and "Неотработени човекочасове -
частични". The person who keeps the sheet hands it to payroll and to an
inspector; every column must hold what its heading says, for the month the
sheet is about.
"""

import importlib.util
from datetime import date

from lxml import etree

from odoo.tests.common import freeze_time, new_test_user, tagged
from odoo.tools.misc import file_path
from odoo.tools.safe_eval import safe_eval

from .test_form_76 import TestForm76Common


@tagged("post_install", "-at_install")
class TestTheSheetShowsTheMonthAsItWas(TestForm76Common):
    def _line(self, employee, **data):
        values = {
            "report_year": 2026,
            "report_month": 3,
            "precision": 2,
            "department_ids": self.department.ids,
            "company_id": self.company.id,
            "set_hours_to": 0,
        }
        values.update(data)
        report = self.env["report.l10n_bg_hr_form_76.report_form_76"]
        lines = report._get_report_values(None, data=values)["departments"].values()
        found = [
            line
            for dept in lines
            for line in dept
            if line["employee_id"] == employee.id
        ]
        self.assertEqual(len(found), 1, "the person has one line on the sheet")
        return found[0]

    def _day(self, employee, day, **figures):
        values = {
            "employee_id": employee.id,
            "for_date": day,
            "theoretical_work_time": 8.0,
        }
        values.update(figures)
        return self.env["hr.attendance.extra"].create(values)

    def test_the_morning_after_the_last_night_is_a_day_off(self):
        """Five nights a week: Saturday holds only the end of Friday's, and is
        no day the person failed to come."""
        rows = [(d, 22, 24) for d in range(5)]
        rows += [(d, 0, 6) for d in range(1, 6)]
        nights = self.env["resource.calendar"].create(
            {
                "name": "Weeknights",
                "attendance_ids": [
                    (5, 0, 0),
                    *(
                        (
                            0,
                            0,
                            {
                                "dayofweek": str(day),
                                "hour_from": start,
                                "hour_to": stop,
                            },
                        )
                        for day, start, stop in rows
                    ),
                ],
            }
        )
        self.employee_1.resource_calendar_id = nights
        report = self.env["report.l10n_bg_hr_form_76.report_form_76"]

        days = report._get_holiday_map(
            self.employee_1.ids, date(2026, 11, 9), date(2026, 11, 15)
        )[self.employee_1.id]

        self.assertEqual(list(days.values()), [False] * 5 + ["Н", "Н"])

    # -- The sheet itself ---------------------------------------------------

    def test_hr_can_print_the_sheet_with_the_nsi_headings(self):
        """The sheet opened from the menu's wizard renders, with the person,
        the position and the NSI group headings over the hour columns."""
        self.employee_1.job_title = "Монтажник"
        wizard = self.env["hr.attendance.form76.wizard"].create(
            {
                "report_year": 2026,
                "report_month": "3",
                "department_ids": [(6, 0, self.department.ids)],
            }
        )
        report = self.env.ref("l10n_bg_hr_form_76.form_76_report")

        # The data the wizard's "Print" and "Preview" hand to the report.
        html = report._render_qweb_html(
            report.report_name, [], data=wizard._prepare_report_data()
        )[0].decode()

        for text in (
            "Иван Тестов",
            "Монтажник",
            "Отработени човекочасове",
            "Неотработени човекочасове",
            "в т.ч. целодневен престой",
        ):
            self.assertIn(text, html)
        # The whole month fits the screen, no column over another.
        self.assertIn("min-width: 1300px", html)
        self.assertIn("table-layout: auto", html)

    def test_the_printed_sheet_writes_its_headings_letter_by_letter(self):
        """The printed (PDF) sheet stands its column headings upright, one
        letter per line; the line breaks are breaks, not the text "<br/>"
        printed into the heading."""
        wizard = self.env["hr.attendance.form76.wizard"].create(
            {
                "report_year": 2026,
                "report_month": "3",
                "department_ids": [(6, 0, self.department.ids)],
            }
        )
        report = self.env.ref("l10n_bg_hr_form_76.form_76_report")

        # Under tests core renders the PDF path as its HTML, report_type 'pdf'.
        printed = report._render_qweb_pdf(
            report.report_name, [], data=wizard._prepare_report_data()
        )[0].decode()

        self.assertIn("Ч<br/>а<br/>с<br/>т<br/>и<br/>ч<br/>н<br/>и", printed)
        self.assertNotIn("&lt;br", printed)
        # The paper keeps its own size.
        self.assertNotIn("min-width: 1300px", printed)
        self.assertNotIn("white-space: normal", printed)

    # -- Time off from the Bulgarian catalog ---------------------------------

    def _catalog_type(self, letter):
        if "l10n_bg_form76_code" not in self.env["hr.work.entry.type"]._fields:
            self.skipTest("the Bulgarian time-off catalog is not installed")
        return self.env["hr.work.entry.type"].create(
            {
                "name": "Catalog time off %s" % letter,
                "code": "F76T5%s" % (letter or ""),
                "count_as": "absence",
                "unit_of_measure": "day",
                "requires_allocation": False,
                "l10n_bg_form76_code": letter,
            }
        )

    def _time_off(self, leave_type, day_from, day_to):
        leave = self.env["hr.leave"].create(
            {
                "employee_id": self.employee_1.id,
                "work_entry_type_id": leave_type.id,
                "request_date_from": day_from,
                "request_date_to": day_to,
            }
        )
        leave.action_approve()
        if leave.state != "validate":
            leave.action_validate()
        return leave

    def test_time_off_marked_in_the_bulgarian_catalog_prints_its_letter(self):
        """HR marks a catalog time-off type with "А" on its own form; the
        sheet prints "А" on those days and counts them under "С разреш. на
        администр.", not "NA" counted nowhere."""
        self._time_off(self._catalog_type("А"), "2026-03-02", "2026-03-03")

        line = self._line(self.employee_1)

        self.assertEqual(line["days"][1:3], ["А", "А"])
        self.assertEqual(line["otpusk_a"], 2)

    def test_a_letter_typed_on_a_latin_keyboard_counts_in_its_column(self):
        """HR types "O" on an English keyboard for paid leave: the type keeps
        the Cyrillic "О" of the legend, and the sheet counts those days under
        "О" - not printed alike and counted nowhere."""
        leave_type = self.env["hr.work.entry.type"].create(
            {
                "name": "Paid leave typed in Latin",
                "code": "F76T6",
                "count_as": "absence",
                "unit_of_measure": "day",
                "requires_allocation": False,
                "form76_code": "O",
            }
        )
        self.assertEqual(leave_type.form76_code, "\u041e")
        leave_type.form76_code = "A"
        self.assertEqual(
            leave_type.form76_code, "\u0410", "the same when it is changed"
        )
        leave_type.form76_code = "NA"
        self.assertEqual(
            leave_type.form76_code, "NA", "a code with a Latin-only letter is kept"
        )
        leave_type.form76_code = "O"
        self._time_off(leave_type, "2026-03-02", "2026-03-03")

        line = self._line(self.employee_1)

        self.assertEqual(line["days"][1:3], ["\u041e", "\u041e"])
        self.assertEqual(line["otpusk_o"], 2)

    def _run_upgrade(self, version, from_version):
        path = file_path(f"l10n_bg_hr_form_76/migrations/{version}/post-migrate.py")
        spec = importlib.util.spec_from_file_location("form76_letters", path)
        script = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(script)
        script.migrate(self.env.cr, from_version)
        self.env.invalidate_all()

    def _store_code(self, leave_type, code):
        self.env.flush_all()
        self.env.cr.execute(
            "UPDATE hr_work_entry_type SET form76_code = %s WHERE id = %s",
            [code, leave_type.id],
        )
        self.env.invalidate_all()

    def test_letters_saved_in_latin_before_are_made_cyrillic_on_upgrade(self):
        """A type that holds a Latin "A" from before is counted under "А"
        after the upgrade; a letter that is not a look-alike stays, and so
        does "NA", the type without a letter."""
        leave_type = self.env["hr.work.entry.type"].create(
            {"name": "Old Latin letter", "code": "F76T7", "count_as": "absence"}
        )
        other = self.env["hr.work.entry.type"].create(
            {
                "name": "Not a letter of the legend",
                "code": "F76T8",
                "count_as": "absence",
            }
        )
        without_letter = self.env["hr.work.entry.type"].create(
            {"name": "No letter", "code": "F76T9", "count_as": "absence"}
        )
        self.assertEqual(without_letter.form76_code, "NA")
        self._store_code(leave_type, "A")
        self._store_code(other, "Z")

        self._run_upgrade("19.0.1.0.11", "19.0.1.0.10")

        self.assertEqual(leave_type.form76_code, "\u0410")
        self.assertEqual(other.form76_code, "Z")
        self.assertEqual(without_letter.form76_code, "NA")

    def _run_upgrade_to_20(self):
        for phase in ("pre", "post"):
            path = file_path(
                f"l10n_bg_hr_form_76/migrations/20.0.1.0.19/{phase}-migrate.py"
            )
            spec = importlib.util.spec_from_file_location(f"form76_20_{phase}", path)
            script = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(script)
            self.env.flush_all()
            script.migrate(self.env.cr, "19.0.1.0.19")
            self.env.invalidate_all()

    def _types_of_odoo_19(self, rows):
        """The table of time off types as OpenUpgrade leaves it."""
        self.env.cr.execute("DROP TABLE IF EXISTS hr_leave_type")
        self.env.cr.execute(
            "CREATE TABLE hr_leave_type (id serial, openupgrade_type_id integer,"
            " form76_code varchar, form76_law_reason varchar, form76_description text)"
        )
        for row in rows:
            self.env.cr.execute(
                "INSERT INTO hr_leave_type (openupgrade_type_id, form76_code,"
                " form76_law_reason, form76_description) VALUES (%s, %s, %s, %s)",
                row,
            )

    def _type(self, code):
        return self.env["hr.work.entry.type"].create(
            {"name": code, "code": code, "count_as": "absence"}
        )

    def test_the_letters_of_odoo_19_come_over(self):
        """HR gave its types letters and grounds in Odoo 19: they read the
        same after the upgrade, and a type without an old one is left alone."""
        paid, merged, new = (
            self._type("F76M1"),
            self._type("F76M2"),
            self._type("F76M3"),
        )
        new.form76_code = "М"
        self._types_of_odoo_19(
            [
                (paid.id, "О", "чл. 155", "Бележка"),
                (merged.id, "NA", "чл. 1", None),
                (merged.id, "Б", "чл. 162", None),
                (None, "Д", "чл. 157", None),
            ]
        )

        self._run_upgrade_to_20()

        self.assertEqual(
            (paid.form76_code, paid.form76_law_reason, paid.form76_description),
            ("О", "чл. 155", "Бележка"),
        )
        self.assertEqual(
            (merged.form76_code, merged.form76_law_reason), ("Б", "чл. 162")
        )
        self.assertEqual(new.form76_code, "М")

    def test_without_the_old_types_ours_get_their_letters_back(self):
        """The old table is gone: the types of the module have their letters
        from it, what HR wrote stays, and HR's own are named in the log."""
        self.env.cr.execute("DROP TABLE IF EXISTS hr_leave_type")
        paid = self.env.ref("l10n_bg_hr_form_76.holiday_status_f76_1")
        sick = self.env.ref("l10n_bg_hr_form_76.holiday_status_f76_3")
        letter = sick.form76_code
        self.assertNotEqual(letter, "NA")
        paid.write({"form76_code": "Д", "name": "Named by HR"})
        sick.form76_code = "NA"
        own = self._type("F76M4")

        with self.assertLogs(level="WARNING") as caught:
            self._run_upgrade_to_20()

        self.assertEqual((paid.form76_code, paid.name), ("Д", "Named by HR"))
        self.assertEqual(sick.form76_code, letter)
        self.assertEqual(own.form76_code, "NA")
        self.assertIn(str(own.id), "".join(caught.output))

    def test_na_made_half_cyrillic_by_the_upgrade_is_given_back(self):
        """The upgrade to 19.0.1.0.11 made "NA" an "N" and a Cyrillic "А";
        the next one gives "NA" back and leaves real letters alone."""
        broken = self.env["hr.work.entry.type"].create(
            {"name": "Half Cyrillic", "code": "F76T10", "count_as": "absence"}
        )
        letter = self.env["hr.work.entry.type"].create(
            {
                "name": "Real letter",
                "code": "F76T11",
                "count_as": "absence",
                "unit_of_measure": "day",
                "form76_code": "\u0410",
            }
        )
        self._store_code(broken, "N\u0410")

        self._run_upgrade("19.0.1.0.12", "19.0.1.0.11")

        self.assertEqual(broken.form76_code, "NA")
        self.assertEqual(letter.form76_code, "\u0410")

    def test_the_sheets_own_letter_is_hidden_where_the_catalog_has_one(self):
        """On the time-off type form HR sees one letter: the catalog's when it
        is filled in, the sheet's own when the catalog's is empty."""
        view = self.env.ref("hr_holidays.hr_work_entry_type_view_form")
        arch = self.env["hr.work.entry.type"].get_view(view.id, "form")["arch"]
        node = etree.fromstring(arch).xpath("//field[@name='form76_code']")
        self.assertEqual(len(node), 1)
        invisible = node[0].get("invisible")
        with_letter = self._catalog_type("Б")
        without_letter = self._catalog_type("")
        for leave_type, hidden in ((with_letter, True), (without_letter, False)):
            values = {"form76_code_from_catalog": leave_type.form76_code_from_catalog}
            self.assertEqual(
                bool(safe_eval(invisible, values)), hidden, leave_type.name
            )

    def test_the_catalog_letter_wins_over_the_sheets_own(self):
        """The letter HR filled in the catalog is the type's letter even when
        the sheet's own field holds another one."""
        leave_type = self._catalog_type("Б")
        leave_type.form76_code = "О"
        self._time_off(leave_type, "2026-03-02", "2026-03-02")

        line = self._line(self.employee_1)

        self.assertEqual(line["days"][1], "Б")
        self.assertEqual((line["otpusk_b"], line["otpusk_o"]), (1, 0))

    def test_a_catalog_type_without_a_letter_keeps_the_sheets_own(self):
        """NEGATIVE: an empty letter in the catalog does not hide the letter
        set on the sheet's own field of the same type."""
        leave_type = self._catalog_type(False)
        leave_type.form76_code = "О"
        self._time_off(leave_type, "2026-03-02", "2026-03-02")

        line = self._line(self.employee_1)

        self.assertEqual(line["days"][1], "О")
        self.assertEqual(line["otpusk_o"], 1)

    # -- Worked and missed hours ---------------------------------------------

    def test_overtime_on_a_working_day_is_in_the_overtime_column(self):
        """Two hours over the schedule on a Monday are overtime as much as
        four hours on a Saturday: "в т.ч. извънредни" holds both, 6, and both
        are hours worked: Monday shows the 10 hours worked, "Всичко" is 14.

        The figures are as the attendance calculation keeps them: the hours
        inside the schedule apart from the overtime after it."""
        self._day(self.employee_1, "2026-03-09", actual_work_time=8.0, overtime=2.0)
        self._day(
            self.employee_1, "2026-03-14", theoretical_work_time=0.0, extra_time=4.0
        )

        line = self._line(self.employee_1)

        self.assertEqual(line["days"][8], "10")
        self.assertEqual(line["extra_hours"], 6.0)
        self.assertEqual(line["hours_summary"].split("/")[0], "14.0")

    def test_hours_on_a_public_holiday_are_overtime_once(self):
        """A weekday public holiday is a day off for everyone: the person who
        stayed home has "Н", not "С", and the four hours of the person who
        came are counted once, in "в т.ч. извънредни" and in "Всичко"."""
        self.env["resource.calendar.leaves"].create(
            {
                "name": "Public holiday F76",
                "calendar_id": self.company.resource_calendar_id.id,
                "resource_id": False,
                "date_from": "2026-03-03 22:00:00",
                "date_to": "2026-03-04 21:59:59",
            }
        )
        self._day(
            self.employee_1, "2026-03-04", theoretical_work_time=0.0, extra_time=4.0
        )

        worked = self._line(self.employee_1)
        stayed_home = self._line(self.employee_2)

        self.assertEqual(stayed_home["days"][3], "Н")
        self.assertEqual(worked["days"][3], "Н")
        self.assertEqual(worked["extra_hours"], 4.0)
        self.assertEqual(worked["hours_summary"].split("/")[0], "4.0")

    def test_another_companys_holiday_is_not_on_this_sheet(self):
        """A day off another company of the database declares for all its
        people is an ordinary working day on this company's sheet."""
        other = self.env["res.company"].create({"name": "Other company F76"})
        self.env["resource.calendar.leaves"].with_company(other).create(
            {
                "name": "Their closing day",
                "company_id": other.id,
                "calendar_id": False,
                "resource_id": False,
                "date_from": "2026-03-09 22:00:00",
                "date_to": "2026-03-10 21:59:59",
            }
        )

        line = self._line(self.employee_2)

        self.assertNotEqual(line["days"][9], "Н", "10 March is a working day here")

    def test_whole_hours_print_as_whole_numbers_rounded_half_up(self):
        """With the wizard's default precision 0 the columns print "3" like
        the day cells do, and half an hour rounds up as in the cells."""
        self._day(self.employee_1, "2026-03-09", actual_work_time=8.0, overtime=2.5)

        line = self._line(self.employee_1, precision=0)

        self.assertEqual(line["days"][8], "11")
        self.assertEqual(line["extra_hours"], 3)
        self.assertIsInstance(line["extra_hours"], int)
        self.assertEqual(line["partial"], 0)
        self.assertIsInstance(line["partial"], int)

    def test_hours_missed_on_a_day_the_person_came_are_partial(self):
        """An hour late on Tuesday and half an hour left early on Wednesday
        are 1.5 unworked hours under "Частични"."""
        self._day(self.employee_1, "2026-03-10", actual_work_time=7.0, late_time=1.0)
        self._day(
            self.employee_1, "2026-03-11", actual_work_time=7.5, early_leave_time=0.5
        )

        line = self._line(self.employee_1)

        self.assertEqual(line["partial"], 1.5)

    def test_fixed_hours_take_nothing_from_the_real_day(self):
        """NEGATIVE: with the hours of every worked day replaced by 8, the
        sheet shows a full day, so neither the overtime nor the late hour of
        that day is added. A Saturday worked is not a replaced day: its four
        hours stay overtime and hours worked."""
        self._day(self.employee_1, "2026-03-09", actual_work_time=8.0, overtime=2.0)
        self._day(self.employee_1, "2026-03-10", actual_work_time=7.0, late_time=1.0)
        self._day(
            self.employee_1, "2026-03-14", theoretical_work_time=0.0, extra_time=4.0
        )

        line = self._line(self.employee_1, set_hours_to=8)

        self.assertEqual(line["days"][8:10], [8, 8])
        self.assertEqual(line["extra_hours"], 4.0)
        self.assertEqual(line["partial"], 0)
        self.assertEqual(line["hours_summary"].split("/")[0], "20.0")

    def test_a_day_of_absence_is_not_partial(self):
        """NEGATIVE: a working day with no attendance is "С", a whole day
        missed; it adds no partial hours."""
        line = self._line(self.employee_1)

        self.assertEqual(line["days"][1], "С")
        self.assertEqual(line["partial"], 0)

    def test_full_working_days_are_not_reported_as_standstill(self):
        """Two full days at work are not two days of standstill: nothing in
        the system records standstill, so "в т.ч. целодневен престой" stays
        empty for the person who keeps the sheet."""
        self._day(self.employee_1, "2026-03-09", actual_work_time=8.0)
        self._day(self.employee_1, "2026-03-11", actual_work_time=8.0, overtime=1.0)

        line = self._line(self.employee_1)

        self.assertEqual(line["covekodni"], 2)
        self.assertEqual(line["covekodni_celi"], "")

    # -- Position and department of the month --------------------------------

    def _promote_in_april(self):
        new_department = self.env["hr.department"].create(
            {
                "name": "Department from April F76",
                "company_id": self.company.id,
            }
        )
        self.employee_1.version_ids[:1].write(
            {
                "date_version": date(2026, 1, 1),
                "job_title": "Работник",
            }
        )
        self.employee_1.create_version(
            {
                "date_version": date(2026, 4, 1),
                "job_title": "Бригадир",
                "department_id": new_department.id,
            }
        )
        return new_department

    def test_the_sheet_of_march_shows_the_position_held_in_march(self):
        """Promoted on 1 April, the person is "Работник" in the March sheet
        of the old department."""
        self._promote_in_april()

        line = self._line(self.employee_1)

        self.assertEqual(line["job_title"], "Работник")
        self.assertEqual(line["department_name"], self.department.complete_name)

    def test_a_move_in_the_middle_of_the_month_is_on_the_new_departments_sheet(self):
        """Moved to another department on 20 March, the person is on that
        department's March sheet with the position held at the month's end,
        and no longer on the old department's March sheet."""
        new_department = self.env["hr.department"].create(
            {
                "name": "Department from 20 March F76",
                "company_id": self.company.id,
            }
        )
        self.employee_1.version_ids[:1].date_version = date(2026, 1, 1)
        self.employee_1.create_version(
            {
                "date_version": date(2026, 3, 20),
                "job_title": "Склададжия",
                "department_id": new_department.id,
            }
        )

        line = self._line(self.employee_1, department_ids=new_department.ids)

        self.assertEqual(line["job_title"], "Склададжия")
        self.assertEqual(len(line["days"]), 31)
        report = self.env["report.l10n_bg_hr_form_76.report_form_76"]
        _days, rows = report._get_attendance_data(
            {
                "report_year": 2026,
                "report_month": 3,
                "precision": 2,
                "department_ids": self.department.ids,
                "company_id": self.company.id,
                "set_hours_to": 0,
            }
        )
        self.assertNotIn(self.employee_1.id, [row[0] for row in rows])

    def test_the_sheet_of_april_shows_the_new_position(self):
        """NEGATIVE: the April sheet is the new department's, with the new
        position; the old department's April sheet does not list the person."""
        new_department = self._promote_in_april()

        line = self._line(
            self.employee_1, report_month=4, department_ids=new_department.ids
        )

        self.assertEqual(line["job_title"], "Бригадир")
        report = self.env["report.l10n_bg_hr_form_76.report_form_76"]
        _days, rows = report._get_attendance_data(
            {
                "report_year": 2026,
                "report_month": 4,
                "precision": 2,
                "department_ids": self.department.ids,
                "company_id": self.company.id,
                "set_hours_to": 0,
            }
        )
        self.assertNotIn(self.employee_1.id, [row[0] for row in rows])

    # -- Who is on the sheet, and on which days ------------------------------

    def _rows(self, month):
        report = self.env["report.l10n_bg_hr_form_76.report_form_76"]
        _days, rows = report._get_attendance_data(
            {
                "report_year": 2026,
                "report_month": month,
                "precision": 2,
                "department_ids": self.department.ids,
                "company_id": self.company.id,
                "set_hours_to": 0,
            }
        )
        return [row[0] for row in rows]

    def _contract(self, employee, start, end=False):
        employee.version_ids[:1].write(
            {
                "date_version": start,
                "contract_date_start": start,
                "contract_date_end": end,
            }
        )

    def test_a_person_who_left_in_the_month_is_on_its_sheet_until_the_last_day(self):
        """The contract ended on 10 March and the person was archived: the
        March sheet still lists them. The days after the 10th are blank, not
        absences, and the norm counts only the 7 working days up to the 10th."""
        self._contract(self.employee_2, date(2026, 1, 1), date(2026, 3, 10))
        self.employee_2.with_context(no_wizard=True).action_archive()

        line = self._line(self.employee_2)

        self.assertEqual(line["days"][9], "С")
        self.assertEqual(set(line["days"][10:]), {""})
        self.assertEqual(line["samootluchka"], 7)
        self.assertEqual(line["hours_summary"].split("/")[1], "56")

        # Eight hours on the 12th all the same: shown, and of the norm.
        self._day(self.employee_2, "2026-03-12", actual_work_time=8)
        line = self._line(self.employee_2)
        self.assertEqual(line["days"][10:13], ["", "8", ""])
        self.assertEqual(line["hours_summary"].split("/")[1], "64")

    def test_a_person_who_left_before_the_month_is_not_on_its_sheet(self):
        """NEGATIVE: the contract ended on 20 February; the March sheet does
        not list the person."""
        self._contract(self.employee_2, date(2026, 1, 1), date(2026, 2, 20))
        self.employee_2.with_context(no_wizard=True).action_archive()

        self.assertNotIn(self.employee_2.id, self._rows(3))
        self.assertIn(self.employee_2.id, self._rows(2))

    def test_a_person_hired_in_the_month_is_blank_before_the_first_day(self):
        """Hired on Friday 20 March, the person is on the March sheet; the
        days before the 20th are blank, the 20th is a working day."""
        newcomer = self.env["hr.employee"].create(
            {
                "name": "Петър Нов",
                "department_id": self.department.id,
                "company_id": self.company.id,
                "date_version": date(2026, 3, 20),
                "contract_date_start": date(2026, 3, 20),
            }
        )

        line = self._line(newcomer)

        self.assertEqual(set(line["days"][:19]), {""})
        self.assertEqual(line["days"][19], "С")

    # -- A day is missed once it is over -------------------------------------

    def test_a_day_not_over_yet_is_not_missed(self):
        """Printed on Wednesday 11 March at half past ten in the evening:
        Monday and Tuesday are missed, Wednesday and what is to come are blank,
        and the norm is still the whole month's."""
        whole_month = self._line(self.employee_1)["hours_summary"].split("/")[1]
        with freeze_time("2026-03-11 20:30:00"):  # 22:30 in Sofia
            line = self._line(self.employee_1)

        self.assertEqual(line["days"][8:10], ["С", "С"])
        self.assertEqual(line["days"][10:13], ["", "", ""])
        self.assertEqual(line["days"][13:15], ["Н", "Н"], "days off are known ahead")
        self.assertEqual(line["samootluchka"], line["days"][:10].count("С"))
        self.assertEqual(line["hours_summary"].split("/")[1], whole_month)

    def test_the_day_is_over_at_the_midnight_of_the_person(self):
        """Half past midnight on Thursday in Sofia is still Wednesday in London."""
        with freeze_time("2026-03-11 22:30:00"):
            line = self._line(self.employee_1)

        self.assertEqual(line["days"][10:12], ["С", ""])

    def test_the_hours_and_the_time_off_of_today_and_after_are_shown(self):
        """NEGATIVE: only the missing is left blank."""
        with freeze_time("2026-03-11 10:00:00"):
            self._day(self.employee_1, date(2026, 3, 11), actual_work_time=3)
            leave = self.env["hr.leave"].create(
                {
                    "employee_id": self.employee_1.id,
                    "work_entry_type_id": self.leave_type_regular.id,
                    "request_date_from": "2026-03-12",
                    "request_date_to": "2026-03-12",
                }
            )
            leave.action_approve()
            line = self._line(self.employee_1)

        self.assertEqual(line["days"][10:13], ["3", "О", ""])

    def _own_hours(self, name, hours_per_day, hours_per_week):
        """A schedule without fixed hours."""
        return self.env["resource.calendar"].create(
            {
                "name": name,
                "company_id": self.company.id,
                "calendar_type": "undefined",
                "hours_per_day": hours_per_day,
                "hours_per_week": hours_per_week,
            }
        )

    def test_whoever_chooses_their_hours_misses_no_day(self):
        """A flexible schedule, or none: no hours are expected on any one day."""
        flexible = self._own_hours("Forty hours a week", 8, 40)
        none = self._own_hours("No hours said", 0, 0)
        for schedule in (flexible, none):
            with self.subTest(schedule=schedule.name):
                self.employee_1.resource_calendar_id = schedule
                self.env["hr.attendance.extra"].search(
                    [("employee_id", "=", self.employee_1.id)]
                ).unlink()
                self._day(self.employee_1, date(2026, 3, 10), actual_work_time=6)

                line = self._line(self.employee_1)

                self.assertEqual(line["samootluchka"], 0)
                self.assertEqual(line["days"][8:11], ["", "6", ""])
                if schedule == none:
                    self.assertEqual(
                        line["days"][13:16], ["Н", "Н", ""], "the company's days off"
                    )
                self.assertEqual(
                    line["hours_summary"].split("/")[1],
                    str((31 - line["pochivni"]) * 8),
                    "the days left blank are of the norm",
                )

    def test_the_schedule_of_each_day_says_whether_it_could_be_missed(self):
        """On fixed hours until the 10th and on flexible ones from the 11th."""
        self._contract(self.employee_1, date(2026, 1, 1))
        self.employee_1.create_version(
            {
                "date_version": date(2026, 3, 11),
                "resource_calendar_id": self._own_hours("Own hours", 8, 40).id,
            }
        )

        line = self._line(self.employee_1)

        self.assertEqual(line["days"][8:12], ["С", "С", "", ""])

    def test_a_person_hired_after_the_month_is_not_on_its_sheet(self):
        """NEGATIVE: hired on 20 March, the person is not on the February
        sheet with a month of absences."""
        newcomer = self.env["hr.employee"].create(
            {
                "name": "Петър Нов",
                "department_id": self.department.id,
                "company_id": self.company.id,
                "date_version": date(2026, 3, 20),
                "contract_date_start": date(2026, 3, 20),
            }
        )

        self.assertNotIn(newcomer.id, self._rows(2))

    def _six_days_until_april(self):
        attendances = [
            (
                0,
                0,
                {
                    "dayofweek": str(day),
                    "hour_from": hour_from,
                    "hour_to": hour_to,
                },
            )
            for day in range(6)
            for hour_from, hour_to in ((8, 12), (13, 17))
        ]
        six_days = self.env["resource.calendar"].create(
            {
                "name": "Six days a week F76",
                "company_id": self.company.id,
                "attendance_ids": attendances,
            }
        )
        self.employee_2.version_ids[:1].write(
            {
                "date_version": date(2026, 1, 1),
                "contract_date_start": date(2026, 1, 1),
                "resource_calendar_id": six_days.id,
            }
        )
        self.employee_2.create_version(
            {
                "date_version": date(2026, 4, 1),
                "resource_calendar_id": self.company.resource_calendar_id.id,
            }
        )

    def test_the_days_off_of_march_are_those_of_the_march_schedule(self):
        """The person worked six days a week until April and five since: on
        the March sheet Saturday 14 March is a working day missed ("С"), not
        a day off taken from today's schedule."""
        self._six_days_until_april()

        line = self._line(self.employee_2)

        self.assertEqual(line["days"][13], "С")
        self.assertEqual(line["days"][14], "Н")

    def test_the_days_off_of_april_are_those_of_the_april_schedule(self):
        """NEGATIVE: on the April sheet Saturday 4 April is a day off."""
        self._six_days_until_april()

        line = self._line(self.employee_2, report_month=4)

        self.assertEqual(line["days"][3], "Н")

    # -- Hours not worked on a day the person came ---------------------------

    def _hourly_type(self):
        return self.env["hr.work.entry.type"].create(
            {
                "name": "Hourly time off F76",
                "code": "F76T12",
                "count_as": "absence",
                "requires_allocation": False,
                "request_unit": "hour",
            }
        )

    def _hours_off(self, leave_type, day, hour_from, hour_to, approve=True):
        leave = self.env["hr.leave"].create(
            {
                "employee_id": self.employee_1.id,
                "work_entry_type_id": leave_type.id,
                "request_date_from": day,
                "request_date_to": day,
                "request_duration": "specific",
                "request_hour_from": hour_from,
                "request_hour_to": hour_to,
            }
        )
        if approve:
            leave.action_approve()
            if leave.state != "validate":
                leave.action_validate()
        return leave

    def _came_and_counted(self, day, check_in_utc, check_out_utc):
        """The person badges in and out (UTC; Sofia is UTC+2 in March) and
        the daily figures are worked out as the attendance module does."""
        self.env["hr.attendance"].create(
            {
                "employee_id": self.employee_1.id,
                "check_in": "%s %s" % (day, check_in_utc),
                "check_out": "%s %s" % (day, check_out_utc),
            }
        )
        self.employee_1.update_extra_attendance_data(
            date.fromisoformat(day), overwrite_existing=True
        )

    def test_a_morning_off_is_four_partial_hours(self):
        """Approved time off 08:00-12:00 on Tuesday, at work 13:00-17:00:
        the four hours off are unworked hours under "Частични" (NSI does not
        count leave as worked time) - four, once."""
        leave = self._hours_off(self._hourly_type(), "2026-03-10", 8, 12)
        self.assertEqual(leave.number_of_hours, 4.0)
        self._came_and_counted("2026-03-10", "11:00:00", "15:00:00")

        line = self._line(self.employee_1)

        self.assertEqual(line["days"][9], "4")
        self.assertEqual(line["partial"], 4.0)

    def test_a_morning_off_approved_afterwards_is_no_lateness(self):
        """In at eleven on Tuesday; until the request for the morning is
        approved it is three hours late, and again once it is refused."""
        self._came_and_counted("2026-03-10", "09:00:00", "15:00:00")
        day = self.env["hr.attendance.extra"].search(
            [("employee_id", "=", self.employee_1.id)]
        )
        self.assertAlmostEqual(day.late_time, 3.0, 2)

        leave = self._hours_off(self._hourly_type(), "2026-03-10", 8, 11)
        self.assertEqual(leave.state, "validate")
        self.assertAlmostEqual(day.late_time, 0.0, 2)
        self.assertAlmostEqual(day.theoretical_work_time, 5.0, 2)

        leave.action_refuse()
        self.assertAlmostEqual(day.late_time, 3.0, 2)

    def test_coming_after_lunch_misses_four_hours_not_five(self):
        """At work 13:00-17:00 without any time off, on an 08:00-17:00 day
        with a lunch hour: four scheduled hours were missed, the lunch hour
        is not one of them."""
        self._came_and_counted("2026-03-10", "11:00:00", "15:00:00")

        line = self._line(self.employee_1)

        self.assertEqual(line["partial"], 4.0)

    def test_time_off_not_yet_approved_is_not_counted_twice(self):
        """NEGATIVE: the morning off was only asked for, not approved; the
        four hours are missed hours of the day, counted once, not again as
        time off."""
        self._hours_off(self._hourly_type(), "2026-03-10", 8, 12, approve=False)
        self._came_and_counted("2026-03-10", "11:00:00", "15:00:00")

        line = self._line(self.employee_1)

        self.assertEqual(line["partial"], 4.0)

    def test_half_a_day_off_is_four_partial_hours(self):
        """Approved the morning off as half a day, at work in the afternoon:
        four partial hours."""
        half_day = self.env["hr.work.entry.type"].create(
            {
                "name": "Half-day time off F76",
                "code": "F76T13",
                "count_as": "absence",
                "requires_allocation": False,
                "request_unit": "half_day",
            }
        )
        leave = self.env["hr.leave"].create(
            {
                "employee_id": self.employee_1.id,
                "work_entry_type_id": half_day.id,
                "request_date_from": "2026-03-10",
                "request_date_to": "2026-03-10",
                "request_duration": "am",
                "request_date_from_period": "am",
                "request_date_to_period": "am",
            }
        )
        leave.action_approve()
        if leave.state != "validate":
            leave.action_validate()
        self._came_and_counted("2026-03-10", "11:00:00", "15:00:00")

        line = self._line(self.employee_1)

        self.assertEqual(line["partial"], 4.0)

    def test_time_off_over_two_days_is_partial_on_the_day_the_person_came(self):
        """Approved time off from Tuesday 13:00 to Wednesday 12:00, at work
        Tuesday morning and Wednesday afternoon: the afternoon off and the
        morning off are four partial hours each."""
        leave = self.env["hr.leave"].create(
            {
                "employee_id": self.employee_1.id,
                "work_entry_type_id": self._hourly_type().id,
                "request_date_from": "2026-03-10",
                "request_date_to": "2026-03-11",
                "request_hour_from": 13,
                "request_hour_to": 12,
            }
        )
        leave.action_approve()
        if leave.state != "validate":
            leave.action_validate()
        self._came_and_counted("2026-03-10", "06:00:00", "10:00:00")
        self._came_and_counted("2026-03-11", "11:00:00", "15:00:00")

        line = self._line(self.employee_1)

        self.assertEqual(line["partial"], 8.0)

    def test_a_whole_day_off_is_not_partial(self):
        """NEGATIVE: time off for the whole of Tuesday, 08:00-17:00, is a day
        of leave, not nine or eight partial hours, whatever the type's unit."""
        self._hours_off(self._hourly_type(), "2026-03-10", 8, 17)
        self._day(
            self.employee_1,
            "2026-03-10",
            theoretical_work_time=0.0,
            actual_work_time=1.0,
        )

        line = self._line(self.employee_1)

        self.assertEqual(line["partial"], 0)

    # -- Who else is not on the sheet ----------------------------------------

    def test_an_archived_person_without_contract_dates_is_not_on_the_sheet(self):
        """NEGATIVE: a former employee archived without contract dates is not
        on every later sheet with a month of absences."""
        self.employee_2.with_context(no_wizard=True).action_archive()

        self.assertNotIn(self.employee_2.id, self._rows(3))

    def test_the_attendance_manager_prints_people_with_contracts(self):
        """The attendance manager, who is not an HR manager and cannot read
        contract dates, prints the March sheet; the person who left on
        10 March is on it."""
        self._contract(self.employee_2, date(2026, 1, 1), date(2026, 3, 10))
        manager = new_test_user(
            self.env,
            login="f76_attendance_manager",
            groups="base.group_user,hr_attendance.group_hr_attendance_manager",
        )
        report = self.env["report.l10n_bg_hr_form_76.report_form_76"].with_user(manager)

        lines = report._get_report_values(
            None,
            data={
                "report_year": 2026,
                "report_month": 3,
                "precision": 2,
                "department_ids": self.department.ids,
                "company_id": self.company.id,
                "set_hours_to": 0,
            },
        )["departments"]

        self.assertIn(
            self.employee_2.id,
            [line["employee_id"] for dept in lines.values() for line in dept],
        )
