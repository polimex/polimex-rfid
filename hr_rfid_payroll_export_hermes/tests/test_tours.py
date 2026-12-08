"""The export through the screens of the people who run it.

The tours are in static/tests/tours/payroll_export_tours.js; each test here
prepares what the person finds, runs the tour, and checks what it left in the
database and on the disk.
"""

import os
import shutil
from datetime import timedelta

from odoo import fields
from odoo.tests import HttpCase, new_test_user, tagged
from odoo.tools import mute_logger

from .common import (
    FIRST_KEY_FINGERPRINT,
    HERMES_FILE,
    RUN_LOGGER,
    FakeSftpServer,
    PeopleAtADoor,
)

EXPORTS = "/odoo/action-hr_rfid_payroll_export.hr_rfid_payroll_export_action"


@tagged("post_install", "-at_install", "payroll_export", "payroll_export_tour")
class TestPayrollExportTours(PeopleAtADoor, HttpCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.manager = new_test_user(
            cls.env,
            login="payroll_export_tour_manager",
            groups="base.group_user,hr_rfid.hr_rfid_group_manager",
        )

    def setUp(self):
        super().setUp()
        # The folder the administrator types in the set-up tour (TOUR_FOLDER
        # there): one per database, so two databases' tests never share it.
        self.tour_folder = f"/tmp/hr_rfid_payroll_export_tour_{self.env.cr.dbname}"
        shutil.rmtree(self.tour_folder, ignore_errors=True)
        os.mkdir(self.tour_folder)
        self.addCleanup(shutil.rmtree, self.tour_folder, ignore_errors=True)
        self.pass_door(
            self.ivan,
            self.reader_in,
            fields.Datetime.now() - timedelta(days=1),
            card=self.ivan_card,
        )

    def test_an_administrator_sets_up_the_export_and_makes_the_first_file(self):
        Export = self.env["hr.rfid.payroll.export"].with_context(active_test=False)
        before = Export.search([])

        self.start_tour(EXPORTS, "hr_rfid_payroll_export_set_up_tour", login="admin")

        profile = Export.search([]) - before
        self.assertEqual(len(profile), 1, "one export made by the tour")
        self.assertEqual(profile.name, "HeRMeS - tour")
        self.assertEqual(
            (
                profile.target,
                profile.hermes_org_code,
                profile.employee_identifier,
                profile.delivery,
                profile.folder_path,
            ),
            ("hermes", "ORG01", "card", "folder", self.tour_folder),
        )
        run = profile.run_ids
        self.assertEqual(len(run), 1, "the try without a folder made nothing")
        self.assertEqual((run.state, run.delivered, run.row_count), ("done", True, 1))
        self.assertRegex(
            self.file_of(run),
            rb"^ORG01;\d{4}-\d\d-\d\d \d\d:\d\d:\d\d;0000071001;IN;AUTO\r\n$",
        )
        with open(os.path.join(self.tour_folder, HERMES_FILE), "rb") as handed:
            self.assertEqual(handed.read(), self.file_of(run))

    def test_a_manager_delivers_the_file_again(self):
        missing = os.path.join(self.tour_folder, "not-there-yet")
        profile = self.make_profile(
            name="Tour - not delivered", delivery="folder", folder_path=missing
        )
        with mute_logger(RUN_LOGGER):
            profile.action_generate()
        run = profile.last_run_id
        self.assertEqual(run.state, "delivery_failed")
        # Whoever runs the server made the folder; the manager hands the file over.
        os.mkdir(missing)

        self.start_tour(
            EXPORTS,
            "hr_rfid_payroll_export_deliver_again_tour",
            login=self.manager.login,
        )

        self.env.invalidate_all()
        self.assertEqual((run.state, run.delivered, run.message), ("done", True, False))
        self.assertEqual(len(profile.run_ids), 1, "the same file, not a new one")
        self.assertEqual(profile.folder_path, missing, "the manager changed no folder")
        with open(os.path.join(missing, HERMES_FILE), "rb") as handed:
            self.assertEqual(handed.read(), self.file_of(run))

    def test_a_manager_trusts_the_new_key_of_the_sftp_server(self):
        server = FakeSftpServer()
        replaced = "ssh-ed25519 SHA256:the-key-of-the-machine-that-was-replaced"
        profile = self.make_profile(
            name="Tour - SFTP",
            delivery="sftp",
            sftp_host="sftp.example.com",
            sftp_user="access_control",
            sftp_password="secret",
            sftp_path="/import",
            sftp_host_key=replaced,
        )

        with server.serve():
            self.start_tour(
                EXPORTS,
                "hr_rfid_payroll_export_server_key_tour",
                login=self.manager.login,
            )

        self.env.invalidate_all()
        self.assertEqual(
            (profile.sftp_host_key, profile.sftp_host_key_offered),
            (FIRST_KEY_FINGERPRINT, False),
        )
        self.assertEqual(server.connections, 2, "refused once, then tested")
        self.assertEqual(
            [call for call in server.calls if call[0] == "login"],
            [("login", "access_control")],
            "the server with the unknown key was given no password",
        )
        self.assertEqual(server.files, {}, "a test writes nothing")
