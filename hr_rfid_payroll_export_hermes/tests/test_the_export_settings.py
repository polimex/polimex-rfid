"""An export is set up only in a way its payroll system can read and keep.

What is promised (the HeRMeS import sheet, the owner's answers of 07.12.2026
and the review of 07.12.2026):

- HeRMeS takes passes only, numbers it can read, and a line it can split: the
  organisation code is required, in Latin letters, digits and signs, and holds
  no ';' (the column separator); an export that would make another file is
  refused when it is saved, not on the first night;
- the days back are at least one, the daily hour is an hour of the day, an
  SFTP delivery has a server, a user and a port;
- an export that made files for a company keeps that company, and each file
  keeps the company it was made for;
- the SFTP password is seen only by access control managers and never lands
  in the history of the export;
- a manager's Duplicate keeps the folder the administrator set, and the
  trusted key of the same SFTP server;
- a manager of one company neither sees nor duplicates the exports and the
  files of another company.
"""

from odoo import Command
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests import new_test_user, tagged

from .common import PayrollExportCase


@tagged("post_install", "-at_install", "payroll_export", "payroll_export_settings")
class TestTheExportSettings(PayrollExportCase):
    def test_settings_the_payroll_system_cannot_read_are_refused(self):
        sftp = {
            "delivery": "sftp",
            "sftp_host": "sftp.example.com",
            "sftp_user": "access_control",
        }
        refused = {
            "no organisation code": {"hermes_org_code": "  "},
            "the column separator": {"hermes_org_code": "ORG;01"},
            "a letter HeRMeS may not read": {"hermes_org_code": "ОРГ01"},
            "no day back": {"days_back": 0},
            # A typing slip must not make every file read years of passes.
            "more than a year back": {"days_back": 367},
            "an hour past the day": {"run_hour": 24.0},
            "an hour before the day": {"run_hour": -1.0},
            "attendance, which HeRMeS does not take": {"source": "attendance"},
            "SFTP without a server": {**sftp, "sftp_host": " "},
            "SFTP without a user": {**sftp, "sftp_user": ""},
            "SFTP on port 0": {**sftp, "sftp_port": 0},
        }
        for case, values in refused.items():
            with self.subTest(case), self.assertRaises(ValidationError):
                self.make_profile(**values)

        accepted = self.make_profile(
            hermes_org_code="ORG-01_A", run_hour=23.99, days_back=366, **sftp
        )
        self.assertEqual(accepted.source, "passes", "HeRMeS takes the passes")
        with self.assertRaises(ValidationError):
            accepted.source = "attendance"

    def test_an_export_that_made_files_keeps_its_company(self):
        other = self.env["res.company"].create({"name": "Another employer"})
        fresh = self.make_profile(name="Not used yet")
        fresh.company_id = other
        self.assertEqual(fresh.company_id, other, "nothing made: may still change")

        used = self.make_profile()
        run = used._make_run()
        self.assertEqual(run.company_id, self.company)
        with self.assertRaises(UserError):
            used.company_id = other
        used.company_id = self.company
        self.assertEqual(
            (used.company_id, run.company_id), (self.company, self.company)
        )

    def test_the_sftp_password_is_for_managers_and_stays_out_of_the_history(self):
        profile = self.make_profile(
            delivery="sftp",
            sftp_host="sftp.example.com",
            sftp_user="access_control",
            sftp_password="first-Secret-1",
        )
        # As if saved, then changed later: the history is written at the end
        # of each transaction.
        self.env.flush_all()
        self.env.cr.precommit.run()
        profile.write({"sftp_password": "second-Secret-2", "sftp_user": "payroll"})
        self.env.flush_all()
        self.env.cr.precommit.run()

        messages = self.env["mail.message"].search(
            [("model", "=", profile._name), ("res_id", "=", profile.id)]
        )
        tracked = self.env["mail.tracking.value"].search(
            [("mail_message_id", "in", messages.ids)]
        )
        self.assertIn(
            "sftp_user", tracked.field_id.mapped("name"), "the history is kept"
        )
        self.assertNotIn("sftp_password", tracked.field_id.mapped("name"))
        history = " ".join(
            str(value)
            for value in messages.mapped("body")
            + tracked.mapped("old_value_char")
            + tracked.mapped("new_value_char")
        )
        for password in ("first-Secret-1", "second-Secret-2"):
            self.assertNotIn(password, history)

        manager = new_test_user(
            self.env,
            login="payroll_export_password_manager",
            groups="hr_rfid.hr_rfid_group_manager",
        )
        self.assertEqual(
            profile.with_user(manager).read(["sftp_password"])[0]["sftp_password"],
            "second-Secret-2",
        )
        employee_user = new_test_user(
            self.env, login="payroll_export_password_user", groups="base.group_user"
        )
        self.assertFalse(employee_user.has_group("hr_rfid.hr_rfid_group_manager"))
        with self.assertRaises(AccessError):
            profile.with_user(employee_user).read(["sftp_password"])

    def test_a_manager_duplicates_an_export_with_its_folder(self):
        folder = self.make_folder()
        original = self.make_profile(
            name="HeRMeS - by folder", delivery="folder", folder_path=folder
        )
        trusted = self.make_profile(
            name="HeRMeS - by SFTP",
            delivery="sftp",
            sftp_host="sftp.example.com",
            sftp_user="access_control",
            sftp_host_key="ssh-ed25519 SHA256:trusted",
        )
        manager = new_test_user(
            self.env,
            login="payroll_export_duplicating_manager",
            groups="hr_rfid.hr_rfid_group_manager",
            company_ids=[Command.set([self.company.id])],
        )
        self.assertFalse(manager.has_group("base.group_system"))

        copy = original.with_user(manager).copy()

        self.assertEqual(copy.env.user, manager)
        self.assertNotEqual(copy, original)
        self.assertEqual(copy.sudo().folder_path, folder)
        self.assertEqual(copy.with_user(manager).folder_path_display, folder)
        sftp_copy = trusted.with_user(manager).copy()
        self.assertEqual(
            sftp_copy.sftp_host_key,
            "ssh-ed25519 SHA256:trusted",
            "the same server: never the first key the copy is shown",
        )
        # A copy with a folder of the manager's own goes the ordinary way.
        with self.assertRaises(AccessError):
            original.with_user(manager).copy({"folder_path": "/etc"})

    def test_a_manager_of_one_company_cannot_reach_another_companys_exports(self):
        """Not by the list, not by the record's number, not by Duplicate - which
        runs with more rights to carry the folder, after the manager's own."""
        branch = self.env["res.company"].create({"name": "Branch employer"})
        theirs = self.make_profile(
            name="HeRMeS - branch",
            company_id=branch.id,
            delivery="sftp",
            sftp_host="sftp.branch.example.com",
            sftp_user="branch",
            sftp_password="branch-Secret-1",
        )
        their_run = theirs._make_run()
        ours = self.make_profile()
        our_run = ours._make_run()
        manager = new_test_user(
            self.env,
            login="payroll_export_one_company_manager",
            groups="hr_rfid.hr_rfid_group_manager",
            company_id=self.company.id,
            company_ids=[Command.set([self.company.id])],
        )
        Export = self.env["hr.rfid.payroll.export"].with_user(manager)
        Run = self.env["hr.rfid.payroll.export.run"].with_user(manager)

        self.assertEqual(Export.search([("id", "in", (ours | theirs).ids)]), ours)
        self.assertEqual(Run.search([("id", "in", (our_run | their_run).ids)]), our_run)
        with self.assertRaises(AccessError):
            theirs.with_user(manager).read(["name"])
        with self.assertRaises(AccessError):
            their_run.with_user(manager).read(["file_name"])

        exports_before = Export.sudo().search_count([])
        with self.assertRaises(AccessError):
            theirs.with_user(manager).copy()
        self.assertEqual(Export.sudo().search_count([]), exports_before, "no copy made")
