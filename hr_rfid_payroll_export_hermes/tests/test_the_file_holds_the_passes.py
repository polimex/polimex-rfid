"""The HeRMeS file holds the passes of the company's people, as HeRMeS reads them.

What is promised (the HeRMeS import sheet "Data for entries and exits from the
access control system", and the owner's answers of 07.12.2026):

- the file holds exactly the passes the door let through, through the doors of
  the export's company, in the days of the export; a pass is the company's of
  the door, whoever employs the person;
- in or out is what the set says everywhere: the reader's type, or the work
  code at a reader that asks for one; a pass that says neither is left out;
- every pass is in the person's own local time and day, the lines sorted by
  it; a pass shortly after midnight in Sofia is that Sofia day, not the UTC
  one, and a person in New York is in on the New York day;
- a refused pass and a pass let through without entry are not in it;
- a person HeRMeS cannot know - no number, a number that is not digits, a pass
  without a card when the card is the number - is left out whole, and named in
  the run with the reason; the others stay;
- each line is, byte for byte, "org code;YYYY-MM-DD HH:MM:SS;number;IN|OUT;AUTO"
  ending with CR LF, in a file called IMP_PA_CHECKINS.TXT;
- with nobody passing, the run is still made and an empty file is handed over.
"""

import os
from datetime import datetime, time, timedelta

from odoo import Command
from odoo.exceptions import UserError
from odoo.tests import freeze_time, new_test_user, tagged

from .common import FIRST_DAY, SECOND_DAY, TODAY, PayrollExportCase, at


@tagged("post_install", "-at_install", "payroll_export", "payroll_export_file")
class TestTheFileHoldsThePasses(PayrollExportCase):
    def test_granted_passes_of_the_company_in_local_time_sorted(self):
        _branch, branch_door, branch_in, _branch_out = (
            self.another_company_with_a_door()
        )
        # Reported out of order on purpose: the file is sorted by the time.
        self.pass_door(self.maria, self.reader_out, at(SECOND_DAY, 17, 5))
        self.pass_door(self.ivan, self.reader_in, at(SECOND_DAY, 8, 0))
        self.pass_door(self.maria, self.reader_in, at(SECOND_DAY, 7, 55))
        self.pass_door(self.ivan, self.reader_out, at(SECOND_DAY, 16, 30))
        # 00:30 in Sofia on the first day is 22:30 UTC the day before: in.
        self.pass_door(self.ivan, self.reader_in, at(FIRST_DAY, 0, 30))
        # 23:30 in Sofia the day before the first day: out of the period.
        self.pass_door(
            self.maria, self.reader_in, at(FIRST_DAY - timedelta(days=1), 23, 30)
        )
        # Today until now (noon) is in.
        self.pass_door(self.ivan, self.reader_in, at(TODAY, 9, 0))
        # Not passes of this company: refused, let through without entry, and
        # through the door of another company of the database.
        self.pass_door(self.ivan, self.reader_in, at(SECOND_DAY, 12, 0), "2")
        self.pass_door(self.ivan, self.reader_in, at(SECOND_DAY, 12, 1), "6")
        self.pass_door(self.ivan, branch_in, at(SECOND_DAY, 9, 0), door=branch_door)

        profile = self.make_profile()
        action = profile.action_generate()
        run = profile.last_run_id

        self.assertEqual(action["res_id"], run.id, "Generate now opens the run")
        self.assertEqual(run.state, "done")
        self.assertEqual(
            (run.period_from, run.period_to), (FIRST_DAY, TODAY), "two days and today"
        )
        self.assertEqual(run.file_name, "IMP_PA_CHECKINS.TXT")
        self.assertEqual(
            self.lines_of(run),
            [
                "ORG01;2026-11-09 00:30:00;1001;IN;AUTO",
                "ORG01;2026-11-10 07:55:00;1002;IN;AUTO",
                "ORG01;2026-11-10 08:00:00;1001;IN;AUTO",
                "ORG01;2026-11-10 16:30:00;1001;OUT;AUTO",
                "ORG01;2026-11-10 17:05:00;1002;OUT;AUTO",
                "ORG01;2026-11-11 09:00:00;1001;IN;AUTO",
            ],
        )
        self.assertEqual((run.row_count, run.skipped_count), (6, 0))
        self.assertFalse(run.delivered, "kept for download only")
        self.assertEqual(profile.last_run_state, "done")

    def test_a_line_is_byte_for_byte_the_sheet(self):
        self.pass_door(self.ivan, self.reader_in, at(SECOND_DAY, 8, 0, 7))
        self.pass_door(self.ivan, self.reader_out, at(SECOND_DAY, 16, 59, 59))

        run = self.make_profile(hermes_org_code=" ORG01 ")._make_run()

        self.assertEqual(
            self.file_of(run),
            b"ORG01;2026-11-10 08:00:07;1001;IN;AUTO\r\n"
            b"ORG01;2026-11-10 16:59:59;1001;OUT;AUTO\r\n",
        )

    def test_people_hermes_cannot_know_are_left_out_and_named(self):
        nameless = self.env["hr.employee"].create(
            {"name": "Nobody Numbered", "tz": "Europe/Sofia"}
        )
        lettered = self.env["hr.employee"].create(
            {
                "name": "Lettered Number",
                "identification_id": "A12",
                "tz": "Europe/Sofia",
            }
        )
        # Digits of another script pass str.isdigit() but are not a number
        # HeRMeS can read.
        wide = self.env["hr.employee"].create(
            {
                "name": "Wide Digits",
                "identification_id": "\uff11\uff10\uff10\uff14",
                "tz": "Europe/Sofia",
            }
        )
        self.pass_door(nameless, self.reader_in, at(SECOND_DAY, 8, 0))
        self.pass_door(wide, self.reader_in, at(SECOND_DAY, 8, 3))
        self.pass_door(lettered, self.reader_in, at(SECOND_DAY, 8, 1))
        self.pass_door(lettered, self.reader_out, at(SECOND_DAY, 17, 1))
        self.pass_door(self.ivan, self.reader_in, at(SECOND_DAY, 8, 2))

        run = self.make_profile()._make_run()

        self.assertEqual(self.lines_of(run), ["ORG01;2026-11-10 08:02:00;1001;IN;AUTO"])
        self.assertEqual((run.row_count, run.skipped_count), (1, 3))
        label = self.env["hr.employee"]._fields["identification_id"].string
        self.assertEqual(
            run.skipped_note.split("\n"),
            [
                (
                    f"Lettered Number: {label} 'A12' is not a number, and HeRMeS "
                    "takes numbers only"
                ),
                f"Nobody Numbered: has no {label}",
                (
                    f"Wide Digits: {label} '\uff11\uff10\uff10\uff14' is not a "
                    "number, and HeRMeS takes numbers only"
                ),
            ],
        )

    def test_by_card_the_number_is_the_card_of_the_pass(self):
        second_card = self._card(self.ivan, "0000079999")
        self.pass_door(
            self.ivan, self.reader_in, at(SECOND_DAY, 8, 0), card=self.ivan_card
        )
        self.pass_door(
            self.ivan, self.reader_out, at(SECOND_DAY, 9, 0), card=second_card
        )

        run = self.make_profile(employee_identifier="card")._make_run()

        self.assertEqual(
            self.lines_of(run),
            [
                "ORG01;2026-11-10 08:00:00;0000071001;IN;AUTO",
                "ORG01;2026-11-10 09:00:00;0000079999;OUT;AUTO",
            ],
        )

    def test_by_card_a_person_with_a_pass_without_card_is_left_out_whole(self):
        """HeRMeS gets all of a person's passes or none: half of a day (only the
        morning, the evening missing) would be a wrong day in payroll."""
        self.pass_door(
            self.ivan, self.reader_in, at(SECOND_DAY, 8, 0), card=self.ivan_card
        )
        # The evening pass came with no card of the system (deleted since).
        self.pass_door(self.ivan, self.reader_out, at(SECOND_DAY, 17, 0))
        self.pass_door(
            self.maria, self.reader_in, at(SECOND_DAY, 8, 5), card=self.maria_card
        )

        run = self.make_profile(employee_identifier="card")._make_run()

        self.assertEqual(
            self.lines_of(run), ["ORG01;2026-11-10 08:05:00;0000071002;IN;AUTO"]
        )
        self.assertEqual((run.row_count, run.skipped_count), (1, 1))
        self.assertEqual(
            run.skipped_note, "Ivan Workman: has no card in the system for this pass"
        )

    def test_a_pass_is_in_the_file_of_the_company_of_its_door(self):
        """A head-office person who works a day at the branch is in the branch's
        file for it, not in the head office's: a company's file holds the
        passes through its doors. The branch's export is made by a manager of
        both companies while the screen is set to the head office."""
        branch, door, reader_in, reader_out = self.another_company_with_a_door()
        self.pass_door(self.ivan, self.reader_in, at(SECOND_DAY, 8, 0))
        self.pass_door(self.ivan, reader_in, at(SECOND_DAY, 13, 0), door=door)
        self.pass_door(self.ivan, reader_out, at(SECOND_DAY, 17, 0), door=door)
        head_office_export = self.make_profile()
        branch_export = self.make_profile(name="HeRMeS - branch", company_id=branch.id)
        manager = new_test_user(
            self.env,
            login="payroll_export_two_companies",
            groups="hr_rfid.hr_rfid_group_manager",
            company_id=self.company.id,
            company_ids=[Command.set([self.company.id, branch.id])],
        )
        as_manager = branch_export.with_user(manager).with_context(
            allowed_company_ids=[self.company.id, branch.id]
        )
        self.assertEqual(as_manager.env.company, self.company)

        as_manager.action_generate()

        branch_run = branch_export.last_run_id
        self.assertEqual(
            self.lines_of(branch_run),
            [
                "ORG01;2026-11-10 13:00:00;1001;IN;AUTO",
                "ORG01;2026-11-10 17:00:00;1001;OUT;AUTO",
            ],
        )
        self.assertEqual(branch_run.company_id, branch)
        self.assertEqual(
            self.lines_of(head_office_export._make_run()),
            ["ORG01;2026-11-10 08:00:00;1001;IN;AUTO"],
        )

    def test_a_person_in_another_zone_is_in_their_own_day(self):
        """The company counts Sofia days; a person who works from New York is in
        the file on the New York day and at the New York hour of the pass."""
        remote = self.env["hr.employee"].create(
            {
                "name": "Remote Worker",
                "identification_id": "1003",
                "tz": "America/New_York",
            }
        )
        # 06:00 in Sofia on the first day is 23:00 the day before in New York:
        # not one of the days of the file for this person.
        self.pass_door(remote, self.reader_in, at(FIRST_DAY, 6, 0))
        # 05:30 in Sofia today is 22:30 yesterday in New York.
        self.pass_door(remote, self.reader_out, at(TODAY, 5, 30))

        run = self.make_profile()._make_run()

        self.assertEqual(
            self.lines_of(run), ["ORG01;2026-11-10 22:30:00;1003;OUT;AUTO"]
        )

    def test_the_work_code_says_the_way_and_a_pass_without_one_is_left_out(self):
        """At a reader that asks for a work code the code says in or out, as in
        the attendance of the set; a code that ends nothing says neither, so
        that pass is not in the file - and the file is still made."""
        self.reader_in.with_context(no_hardware_commands=True).mode = "03"
        Code = self.env["hr.rfid.workcode"]
        pause = Code.create(
            {"name": "Going to a break", "workcode": "8102", "user_action": "break"}
        )
        end = Code.create(
            {"name": "End last action", "workcode": "8103", "user_action": "stop"}
        )
        self.pass_door(self.ivan, self.reader_in, at(SECOND_DAY, 8, 0))
        # A break typed at the entry reader takes the person out ...
        self.pass_door(self.ivan, self.reader_in, at(SECOND_DAY, 12, 0), workcode=pause)
        # ... and ending it brings them back in.
        self.pass_door(self.ivan, self.reader_in, at(SECOND_DAY, 12, 30), workcode=end)
        # Maria ends an action she never began: no way to tell in or out.
        self.pass_door(self.maria, self.reader_in, at(SECOND_DAY, 9, 0), workcode=end)

        run = self.make_profile()._make_run()

        self.assertEqual(run.state, "done")
        self.assertEqual(
            self.lines_of(run),
            [
                "ORG01;2026-11-10 08:00:00;1001;IN;AUTO",
                "ORG01;2026-11-10 12:00:00;1001;OUT;AUTO",
                "ORG01;2026-11-10 12:30:00;1001;IN;AUTO",
            ],
        )
        self.assertEqual((run.row_count, run.skipped_count), (3, 0))

    def test_nobody_passed_still_hands_over_an_empty_file(self):
        folder = self.make_folder()
        with open(os.path.join(folder, "IMP_PA_CHECKINS.TXT"), "wb") as old:
            old.write(b"ORG01;2026-11-01 08:00:00;1001;IN;AUTO\r\n")
        profile = self.make_profile(delivery="folder", folder_path=folder)

        profile.action_generate()
        run = profile.last_run_id

        self.assertEqual((run.state, run.delivered, run.row_count), ("done", True, 0))
        self.assertEqual(run.file_name, "IMP_PA_CHECKINS.TXT")
        with open(os.path.join(folder, "IMP_PA_CHECKINS.TXT"), "rb") as handed:
            self.assertEqual(handed.read(), b"", "the old passes are not read twice")

    def test_a_pass_stays_when_its_door_and_person_are_archived_after(self):
        self.pass_door(self.ivan, self.reader_in, at(SECOND_DAY, 8, 0))
        # The door is taken out of service and the person leaves before the
        # file is made: the pass happened and payroll still gets it.
        self.door.controller_id.webstack_id.with_context(
            no_hardware_commands=True
        ).active = False
        self.ivan.active = False

        run = self.make_profile()._make_run()

        self.assertEqual(self.lines_of(run), ["ORG01;2026-11-10 08:00:00;1001;IN;AUTO"])

    def test_a_number_whose_module_was_removed_is_told_not_guessed(self):
        profile = self.make_profile()
        # What the database holds after the module bringing the chosen number
        # is uninstalled: the choice names a field that no longer exists.
        self.env.cr.execute(
            "UPDATE hr_rfid_payroll_export SET employee_identifier = %s WHERE id = %s",
            ("x_removed_number", profile.id),
        )
        profile.invalidate_recordset(["employee_identifier"])
        self.pass_door(self.ivan, self.reader_in, at(SECOND_DAY, 8, 0))

        with self.assertRaisesRegex(UserError, "x_removed_number.*no longer"):
            profile.action_generate()
        self.assertFalse(profile.run_ids, "no run is made from a guess")


@tagged("post_install", "-at_install", "payroll_export", "payroll_export_file")
class TestTheDaysOfTheCompany(PayrollExportCase):
    """The days of the export are the company's, never those of who presses."""

    def setUp(self):
        super().setUp()
        # Whoever makes the file sits in New York.
        self.env.user.tz = "America/New_York"
        self.zone_company = self.env["res.company"].create({"name": "Zone employer"})
        self.zone_company.resource_calendar_id = False

    def _period_at(self, moment):
        profile = self.make_profile(company_id=self.zone_company.id, days_back=1)
        with freeze_time(moment):
            run = profile._make_run()
        return run.period_from, run.period_to

    def test_without_working_hours_the_zone_of_the_company_contact(self):
        self.zone_company.partner_id.tz = "Europe/Sofia"
        # 23:30 UTC on the 10th is already the 11th in Sofia, still the 10th
        # in New York.
        self.assertEqual(
            self._period_at("2026-11-10 23:30:00"), (SECOND_DAY, TODAY), "the Sofia day"
        )

    def test_with_no_zone_at_all_the_days_are_utc(self):
        self.zone_company.partner_id.tz = False
        # 03:30 UTC on the 11th is still the 10th in New York.
        self.assertEqual(
            self._period_at("2026-11-11 03:30:00"), (SECOND_DAY, TODAY), "the UTC day"
        )


@tagged("post_install", "-at_install", "payroll_export", "payroll_export_file")
class TestAttendanceRows(PayrollExportCase):
    """The attendance a payroll system may take instead of the passes.

    HeRMeS takes passes only, so no export of this module makes these rows;
    they are what the base module hands a payroll system that takes attendance.
    """

    def test_one_row_per_person_and_local_day(self):
        person = self.env["hr.employee"].create(
            {
                "name": "Attending Person",
                "identification_id": "3001",
                "tz": "Europe/Sofia",
            }
        )
        Attendance = self.env["hr.attendance"]
        Attendance.create(
            {
                "employee_id": person.id,
                "check_in": at(SECOND_DAY, 0, 30),
                "check_out": at(SECOND_DAY, 4, 30),
            }
        )
        Attendance.create(
            {
                "employee_id": person.id,
                "check_in": at(SECOND_DAY, 13, 0),
                "check_out": at(SECOND_DAY, 17, 0),
            }
        )

        rows = self.make_profile()._rows_attendance(FIRST_DAY, TODAY)
        mine = [row for row in rows if row["employee"] == person]

        self.assertEqual(len(mine), 1, "00:30 Sofia is the 10th there, one day")
        self.assertEqual(mine[0]["day"], SECOND_DAY)
        # Local wall-clock times of the person, without a zone.
        self.assertEqual(mine[0]["check_in"], datetime.combine(SECOND_DAY, time(0, 30)))
        self.assertEqual(
            mine[0]["check_out"], datetime.combine(SECOND_DAY, time(17, 0))
        )
        self.assertAlmostEqual(mine[0]["worked_hours"], 8.0, places=2)

    def test_the_mark_of_a_missed_day_is_no_arrival(self):
        """The system writes one second at midnight for a day nobody came: no
        row of its own, and no arrival at midnight on a day somebody did."""
        for day in (FIRST_DAY, SECOND_DAY):
            self.env["hr.attendance"].create(
                {
                    "employee_id": self.ivan.id,
                    "check_in": at(day, 0),
                    "check_out": at(day, 0, 0, 1),
                    "in_mode": "technical",
                    "out_mode": "technical",
                }
            )
        self.env["hr.attendance"].create(
            {
                "employee_id": self.ivan.id,
                "check_in": at(SECOND_DAY, 13, 0),
                "check_out": at(SECOND_DAY, 17, 0),
            }
        )

        rows = self.make_profile()._rows_attendance(FIRST_DAY, TODAY)

        self.assertEqual(
            [(row["day"], row["check_in"]) for row in rows],
            [(SECOND_DAY, datetime.combine(SECOND_DAY, time(13, 0)))],
        )

    def test_the_company_people_including_those_who_left(self):
        """A person who left yesterday still worked the days before; a person
        of another company is not the company's; a day not closed yet has an
        arrival and no departure."""
        Employee = self.env["hr.employee"]
        left = Employee.create(
            {
                "name": "Left Yesterday",
                "identification_id": "3002",
                "tz": "Europe/Sofia",
            }
        )
        other_company = self.env["res.company"].create({"name": "Another employer"})
        stranger = Employee.create(
            {
                "name": "Stranger Elsewhere",
                "identification_id": "3003",
                "tz": "Europe/Sofia",
                "company_id": other_company.id,
            }
        )
        Attendance = self.env["hr.attendance"]
        for person in (left, stranger):
            Attendance.create(
                {
                    "employee_id": person.id,
                    "check_in": at(FIRST_DAY, 8, 0),
                    "check_out": at(FIRST_DAY, 16, 0),
                }
            )
        Attendance.create({"employee_id": self.maria.id, "check_in": at(TODAY, 8, 0)})
        left.active = False

        rows = self.make_profile()._rows_attendance(FIRST_DAY, TODAY)
        by_person = {row["employee"]: row for row in rows}

        self.assertIn(left, by_person)
        self.assertNotIn(stranger, by_person)
        self.assertEqual(by_person[self.maria]["day"], TODAY)
        self.assertFalse(by_person[self.maria]["check_out"])

    def test_by_card_the_person_card_and_only_an_active_one(self):
        """By card, attendance (which has no card of its own) takes the person's
        card; a card given back does not count, two cards in use leave the
        person out - HeRMeS would not know which of them is the person."""
        Attendance = self.env["hr.attendance"]
        for person in (self.ivan, self.maria):
            Attendance.create(
                {
                    "employee_id": person.id,
                    "check_in": at(SECOND_DAY, 8, 0),
                    "check_out": at(SECOND_DAY, 16, 0),
                }
            )
        given_back = self._card(self.ivan, "0000071009")
        given_back.with_context(no_hardware_commands=True).active = False
        self._card(self.maria, "0000071008")
        profile = self.make_profile(employee_identifier="card")

        rows, skipped = profile._identify(profile._rows_attendance(FIRST_DAY, TODAY))
        ours = self.ivan | self.maria

        self.assertEqual(
            [
                (row["employee"], row["identifier"])
                for row in rows
                if row["employee"] in ours
            ],
            [(self.ivan, "0000071001")],
        )
        self.assertEqual(
            {person: why for person, why in skipped.items() if person in ours},
            {self.maria: "has more than one active card"},
        )
