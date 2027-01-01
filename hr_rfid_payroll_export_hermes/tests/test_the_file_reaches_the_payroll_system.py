"""The file reaches the payroll system whole, or the run says it did not.

What is promised (the owner's answers of 07.12.2026):

- in a folder, the file is written under a temporary name in the same folder
  and renamed over the old one in one step: the payroll system never reads half
  a file; the old file's permissions are kept and nothing else stays behind;
- over SFTP the same: a temporary name in the same remote folder, then
  posix-rename over the final name; a server without posix-rename gets the old
  file moved aside, the new one renamed in and the old one removed - and the
  old one put back when the new one cannot go in; a server that refuses the
  rename is not worked around; a failed upload leaves no temporary file;
  without the SFTP library the person is told what to ask for;
- Odoo logs in with the export's user and password only - never with keys or
  an agent of the Odoo server's own account;
- the first SFTP delivery or test that works remembers the server's key; a
  server that later shows another key gets nothing, the export shows that key
  and the message says how to accept it; "Trust the new server key" trusts
  exactly the key shown, so a third key after it is refused too; another
  server address or port forgets the key;
- a file that did not reach its place stays on the run, "Not delivered", with
  the reason, and the export shows it; once the cause is fixed, "Deliver again"
  hands over the same file - only the newest file of the export, and only while
  the export still delivers somewhere;
- "Test delivery" says whether the way out works, without writing anything;
- only an administrator of the system sets the folder (a place on the server);
  an access control manager cannot, but their export is still delivered there.
"""

import os
import stat
import sys
from datetime import date
from unittest.mock import patch

from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests import freeze_time, new_test_user, tagged
from odoo.tools import mute_logger

from .common import (
    EXPORT_LOGGER,
    FIRST_KEY_FINGERPRINT,
    HERMES_FILE,
    RUN_LOGGER,
    SECOND_DAY,
    FakeKey,
    FakeSftpServer,
    PayrollExportCase,
    at,
    fingerprint,
)


@tagged("post_install", "-at_install", "payroll_export", "payroll_export_delivery")
class TestTheFileReachesAFolder(PayrollExportCase):
    def setUp(self):
        super().setUp()
        self.pass_door(self.ivan, self.reader_in, at(SECOND_DAY, 8, 0))

    def test_the_old_file_is_replaced_in_one_step(self):
        folder = self.make_folder()
        final = os.path.join(folder, HERMES_FILE)
        with open(final, "wb") as old:
            old.write(b"yesterday's file\r\n")
        os.chmod(final, 0o640)
        profile = self.make_profile(delivery="folder", folder_path=folder)

        with patch("os.replace", wraps=os.replace) as swap:
            profile.action_generate()

        run = profile.last_run_id
        self.assertEqual((run.state, run.delivered), ("done", True))
        swap.assert_called_once()
        temp_path, target = swap.call_args.args
        self.assertEqual(target, final)
        self.assertEqual(
            os.path.dirname(temp_path), folder, "written next to the file, then swapped"
        )
        with open(final, "rb") as handed:
            self.assertEqual(
                handed.read(), b"ORG01;2026-11-10 08:00:00;1001;IN;AUTO\r\n"
            )
        self.assertEqual(stat.S_IMODE(os.stat(final).st_mode), 0o640)
        self.assertEqual(os.listdir(folder), [HERMES_FILE], "no temporary file left")

        # The next run replaces it again, with what is there now.
        self.pass_door(self.ivan, self.reader_out, at(SECOND_DAY, 17, 0))
        profile.action_generate()
        with open(final, "rb") as handed:
            self.assertEqual(handed.read().count(b"\r\n"), 2)

    def test_a_failed_delivery_keeps_the_file_until_it_is_delivered_again(self):
        parent = self.make_folder()
        folder = os.path.join(parent, "payroll-import")
        profile = self.make_profile(delivery="folder", folder_path=folder)

        with mute_logger(RUN_LOGGER):
            action = profile.action_generate()

        run = profile.last_run_id
        self.assertEqual(action["res_id"], run.id, "the run opens with the reason")
        self.assertEqual((run.state, run.delivered), ("delivery_failed", False))
        self.assertIn(folder, run.message)
        self.assertEqual(
            self.file_of(run), b"ORG01;2026-11-10 08:00:00;1001;IN;AUTO\r\n"
        )
        self.assertEqual(profile.last_run_state, "delivery_failed")
        self.assertEqual(profile.last_run_message, run.message)

        os.mkdir(folder)
        result = run.action_deliver_again()

        self.assertEqual(result["tag"], "display_notification")
        self.assertEqual((run.state, run.delivered, run.message), ("done", True, False))
        with open(os.path.join(folder, HERMES_FILE), "rb") as handed:
            self.assertEqual(handed.read(), self.file_of(run))
        self.assertEqual(len(profile.run_ids), 1, "the same file, not a new run")
        with self.assertRaises(UserError):
            run.action_deliver_again()

    def test_a_new_file_can_be_read_by_the_payroll_system(self):
        folder = self.make_folder()
        profile = self.make_profile(delivery="folder", folder_path=folder)

        profile.action_generate()

        final = os.path.join(folder, HERMES_FILE)
        self.assertEqual(stat.S_IMODE(os.stat(final).st_mode), 0o644)

    def test_a_write_that_fails_leaves_no_temporary_file(self):
        folder = self.make_folder()
        profile = self.make_profile(delivery="folder", folder_path=folder)

        full = OSError(28, "No space left on device")
        with patch("os.replace", side_effect=full), mute_logger(RUN_LOGGER):
            profile.action_generate()

        run = profile.last_run_id
        self.assertEqual(run.state, "delivery_failed")
        self.assertIn("No space left on device", run.message)
        self.assertIn("deliver the file again", run.message)
        self.assertEqual(os.listdir(folder), [], "no temporary file left")

    def test_the_test_says_whether_the_folder_can_take_the_file(self):
        folder = self.make_folder()
        profile = self.make_profile(delivery="folder", folder_path=folder)

        result = profile.action_test_delivery()
        self.assertEqual(result["params"]["type"], "success")
        self.assertIn(folder, result["params"]["message"])
        self.assertEqual(os.listdir(folder), [], "nothing written")

        with patch("os.access", return_value=False), self.assertRaises(UserError):
            profile.action_test_delivery()
        profile.sudo().folder_path = os.path.join(folder, "not-there")
        with self.assertRaises(UserError):
            profile.action_test_delivery()
        with self.assertRaises(UserError):
            self.make_profile(name="Download").action_test_delivery()

    def test_only_the_newest_file_is_delivered_again(self):
        """An older file under the same name would replace a newer one that
        already holds its days and the days after."""
        missing = os.path.join(self.make_folder(), "not-there-yet")
        profile = self.make_profile(delivery="folder", folder_path=missing)
        with mute_logger(RUN_LOGGER):
            older = profile._make_run()
            older._attempt_delivery()
            newer = profile._make_run()
            newer._attempt_delivery()
        self.assertEqual((older.state, newer.state), ("delivery_failed",) * 2)
        self.assertFalse(older.can_deliver_again, "the button is hidden")
        self.assertTrue(newer.can_deliver_again)

        with self.assertRaises(UserError) as refused:
            older.action_deliver_again()
        self.assertIn(newer.name, str(refused.exception))

        # The cause is not fixed yet: told, and the file stays not delivered.
        with mute_logger(RUN_LOGGER):
            result = newer.action_deliver_again()
        self.assertEqual(result["params"]["type"], "danger")
        self.assertEqual(result["params"]["message"], newer.message)
        self.assertEqual(newer.state, "delivery_failed")

        # The export keeps its files for download only now: nowhere to send -
        # the button shown a moment ago goes with the change.
        self.assertTrue(newer.can_deliver_again)
        profile.delivery = "download"
        self.assertFalse(newer.can_deliver_again)
        with self.assertRaises(UserError) as refused:
            newer.action_deliver_again()
        self.assertIn("download only", str(refused.exception))

    @freeze_time("2026-11-10 10:00:00")
    def test_the_refusal_says_where_the_days_of_the_older_file_are(self):
        """Ten days that did not reach payroll, and a newer file of three."""
        profile = self.make_profile(delivery="folder", folder_path="/x", auto_run=True)
        older = profile._make_run(
            scheduled=True, period=(date(2026, 11, 1), date(2026, 11, 10))
        )
        older.state = "delivery_failed"
        newer = profile._make_run()

        def refusal():
            with self.assertRaises(UserError) as refused:
                older.action_deliver_again()
            text = str(refused.exception)
            self.assertIn(newer.name, text)
            return text

        self.assertIn("The next daily file holds its days", refusal())
        profile.auto_run = False
        self.assertIn("Raise 'Days back'", refusal())
        profile.auto_run = True
        # The schedule has handed over everything up to the ninth.
        profile._make_run(
            scheduled=True, period=(date(2026, 11, 9), date(2026, 11, 9))
        ).started = "2026-11-01 10:00:00"
        self.assertIn("Raise 'Days back'", refusal())
        newer.period_from = older.period_from
        self.assertIn("it holds these days too", refusal())

    def test_a_file_not_made_since_does_not_block_delivering_again(self):
        """The hourly retry could not make a file: the one not delivered is
        still the newest file, and can be sent once the cause is fixed."""
        folder = os.path.join(self.make_folder(), "not-there-yet")
        profile = self.make_profile(delivery="folder", folder_path=folder)
        with mute_logger(RUN_LOGGER):
            run = profile._make_run()
            run._attempt_delivery()
        not_made = profile._record_failed_run(
            run.started, profile._period(), "The layout of this export is broken"
        )
        self.assertEqual(not_made.state, "failed")
        self.assertTrue(run.can_deliver_again)

        os.mkdir(folder)
        run.action_deliver_again()
        self.assertEqual((run.state, run.delivered), ("done", True))

    def test_a_file_missing_from_the_database_is_not_sent_empty(self):
        """A database restored without its files reads a file back empty: an
        empty file must not replace the good one at the payroll system."""
        folder = os.path.join(self.make_folder(), "not-there-yet")
        profile = self.make_profile(delivery="folder", folder_path=folder)
        with mute_logger(RUN_LOGGER):
            profile.action_generate()
        run = profile.last_run_id
        self.assertEqual((run.state, run.row_count), ("delivery_failed", 1))
        os.mkdir(folder)
        final = os.path.join(folder, HERMES_FILE)
        with open(final, "wb") as good:
            good.write(b"the good file\r\n")
        # The stored copy is gone; the run still says it had a line.
        stored = self.env["ir.attachment"].search(
            [
                ("res_model", "=", run._name),
                ("res_field", "=", "file"),
                ("res_id", "=", run.id),
            ]
        )
        self.assertEqual(len(stored), 1)
        stored.unlink()
        run.invalidate_recordset(["file"])

        with mute_logger(RUN_LOGGER):
            result = run.action_deliver_again()

        self.assertEqual(result["params"]["type"], "danger")
        self.assertEqual((run.state, run.delivered), ("delivery_failed", False))
        self.assertIn("missing from the files of the database", run.message)
        with open(final, "rb") as kept:
            self.assertEqual(kept.read(), b"the good file\r\n")

    def test_only_a_system_administrator_sets_the_folder(self):
        folder = self.make_folder()
        profile = self.make_profile(delivery="folder", folder_path=folder)
        manager = new_test_user(
            self.env,
            login="payroll_export_manager",
            groups="hr_rfid.hr_rfid_group_manager",
        )
        self.assertFalse(manager.has_group("base.group_system"))
        as_manager = profile.with_user(manager)

        with self.assertRaises(AccessError):
            as_manager.write({"folder_path": "/etc"})
        with self.assertRaises(AccessError):
            self.env["hr.rfid.payroll.export"].with_user(manager).create(
                {
                    "name": "Elsewhere",
                    "target": "hermes",
                    "hermes_org_code": "ORG01",
                    "employee_identifier": "identification_id",
                    "delivery": "folder",
                    "folder_path": "/tmp",
                }
            )
        self.assertEqual(as_manager.folder_path_display, folder)

        as_manager.action_generate()

        run = profile.last_run_id
        self.assertEqual((run.state, run.delivered), ("done", True))
        self.assertTrue(os.path.exists(os.path.join(folder, HERMES_FILE)))


@tagged("post_install", "-at_install", "payroll_export", "payroll_export_delivery")
class TestTheFileReachesAnSftpServer(PayrollExportCase):
    def setUp(self):
        super().setUp()
        self.pass_door(self.ivan, self.reader_in, at(SECOND_DAY, 8, 0))
        self.server = FakeSftpServer()
        self.profile = self.make_profile(
            delivery="sftp",
            sftp_host="sftp.example.com",
            sftp_user="access_control",
            sftp_password="secret",
            sftp_path="/import",
        )

    def serve(self):
        return self.server.serve()

    def test_uploaded_under_a_temporary_name_then_renamed(self):
        self.server.files["/import/" + HERMES_FILE] = b"old"
        with self.serve():
            self.profile.action_generate()

        run = self.profile.last_run_id
        self.assertEqual((run.state, run.delivered), ("done", True))
        self.assertEqual(
            self.server.files,
            {"/import/" + HERMES_FILE: b"ORG01;2026-11-10 08:00:00;1001;IN;AUTO\r\n"},
        )
        upload = [call for call in self.server.calls if call[0] == "putfo"]
        swap = [call for call in self.server.calls if call[0] == "posix_rename"]
        self.assertEqual(len(upload), 1)
        temp_path = upload[0][1]
        self.assertTrue(temp_path.startswith("/import/." + HERMES_FILE))
        self.assertEqual(swap, [("posix_rename", temp_path, "/import/" + HERMES_FILE)])
        self.assertEqual(self.server.calls[-1], ("close",))

    def test_a_server_without_posix_rename_gets_the_old_file_moved_aside(self):
        final = "/import/" + HERMES_FILE
        self.server.posix_rename = False
        self.server.files[final] = b"old"
        with self.serve():
            self.profile.action_generate()

        self.assertEqual(self.profile.last_run_id.state, "done")
        self.assertEqual(
            self.server.files,
            {final: b"ORG01;2026-11-10 08:00:00;1001;IN;AUTO\r\n"},
        )
        steps = self.server.calls[[c[0] for c in self.server.calls].index("putfo") :]
        temp_path = steps[0][1]
        backup = steps[2][2]
        self.assertTrue(backup.startswith("/import/." + HERMES_FILE))
        self.assertNotEqual(backup, temp_path)
        self.assertEqual(
            steps,
            [
                ("putfo", temp_path),
                ("posix_rename", temp_path, final),
                ("rename", final, backup),
                ("rename", temp_path, final),
                ("remove", backup),
                ("close",),
            ],
        )

    def test_the_first_file_on_a_server_without_posix_rename(self):
        self.server.posix_rename = False
        with self.serve():
            self.profile.action_generate()

        self.assertEqual(self.profile.last_run_id.state, "done")
        self.assertEqual(list(self.server.files), ["/import/" + HERMES_FILE])
        self.assertNotIn("remove", [call[0] for call in self.server.calls])

    def test_the_old_file_comes_back_when_the_new_one_cannot_go_in(self):
        final = "/import/" + HERMES_FILE
        self.server.posix_rename = False
        self.server.fail_rename_of_upload = True
        self.server.files[final] = b"old"
        with self.serve(), mute_logger(RUN_LOGGER):
            self.profile.action_generate()

        self.assertEqual(self.profile.last_run_id.state, "delivery_failed")
        self.assertEqual(self.server.files, {final: b"old"}, "nothing else is left")

    def test_a_server_that_refuses_the_rename_is_not_worked_around(self):
        final = "/import/" + HERMES_FILE
        self.server.posix_rename = PermissionError(13, "Permission denied")
        self.server.files[final] = b"old"
        with self.serve(), mute_logger(RUN_LOGGER):
            self.profile.action_generate()

        run = self.profile.last_run_id
        self.assertEqual(run.state, "delivery_failed")
        self.assertIn("Permission denied", run.message)
        self.assertEqual(self.server.files, {final: b"old"})
        self.assertNotIn("rename", [call[0] for call in self.server.calls])

    def test_a_rename_that_timed_out_is_not_worked_around(self):
        """A slow server may have renamed the file all the same: moving the
        file in place aside would then lose it."""
        final = "/import/" + HERMES_FILE
        self.server.posix_rename = TimeoutError("timed out")
        self.server.files[final] = b"old"
        with self.serve(), mute_logger(RUN_LOGGER):
            self.profile.action_generate()

        run = self.profile.last_run_id
        self.assertEqual(run.state, "delivery_failed")
        self.assertIn("timed out", run.message)
        self.assertEqual(self.server.files, {final: b"old"})
        self.assertNotIn("rename", [call[0] for call in self.server.calls])

    def test_a_connection_lost_while_tidying_up_keeps_the_reason(self):
        """The old file could not be put back and the connection is gone: the
        message still names where the old file is now."""
        final = "/import/" + HERMES_FILE
        self.server.posix_rename = False
        self.server.fail_rename_of_upload = True
        self.server.fail_put_back = True
        self.server.fail_remove = EOFError()
        self.server.files[final] = b"old"
        with self.serve(), mute_logger(RUN_LOGGER, EXPORT_LOGGER):
            self.profile.action_generate()

        run = self.profile.last_run_id
        self.assertEqual(run.state, "delivery_failed")
        (backup,) = [path for path in self.server.files if path.endswith(".old")]
        self.assertIn(backup, run.message)

    def test_a_connection_lost_after_the_file_is_in_place_is_a_delivery(self):
        """Only the removal of the old file, moved aside, failed: the new file
        is where the payroll system reads it."""
        final = "/import/" + HERMES_FILE
        self.server.posix_rename = False
        self.server.fail_remove = EOFError()
        self.server.files[final] = b"old"
        with self.serve(), mute_logger(EXPORT_LOGGER):
            self.profile.action_generate()

        run = self.profile.last_run_id
        self.assertEqual((run.state, run.delivered), ("done", True))
        self.assertEqual(
            self.server.files[final], b"ORG01;2026-11-10 08:00:00;1001;IN;AUTO\r\n"
        )

    def test_a_fault_of_the_work_is_not_called_a_bad_address(self):
        """Only the connection's look-up of the name speaks of the address; a
        value error of the upload after it is a fault of the system, not a
        message about the server's address."""
        self.server.fail_upload = ValueError("bad value")
        with self.serve(), self.assertRaises(ValueError):
            self.profile.action_generate()
        self.assertEqual(self.server.files, {}, "the half-way upload is removed")

    def test_the_server_is_named_without_the_spaces_typed_around_it(self):
        self.profile.sftp_host = " sftp.example.com "
        with self.serve():
            result = self.profile.action_test_delivery()
        self.assertIn("logged in to sftp.example.com and", result["params"]["message"])
        self.assertIn(("connect", "sftp.example.com", 22), self.server.calls)

        self.server.fail_connect = ConnectionRefusedError(111, "Connection refused")
        with self.serve(), mute_logger(RUN_LOGGER):
            self.profile.action_generate()
        self.assertIn(
            "the SFTP server sftp.example.com:22 (", self.profile.last_run_id.message
        )

    def test_only_the_export_password_logs_in(self):
        """A wrong password is a refused login; the keys and the agent of the
        Odoo server's account are never tried (the fake server refuses a login
        that would try them)."""
        with self.serve():
            self.assertEqual(
                self.profile.action_test_delivery()["params"]["type"], "success"
            )
        self.profile.sftp_password = "wrong"
        with self.serve(), mute_logger(RUN_LOGGER):
            self.profile.action_generate()
        run = self.profile.last_run_id
        self.assertEqual(run.state, "delivery_failed")
        self.assertIn("the password", run.message)
        self.assertIn("Authentication failed", run.message)

    def test_a_connection_the_server_closes_is_reported(self):
        self.server.fail_connect = EOFError()
        with self.serve(), mute_logger(RUN_LOGGER):
            self.profile.action_generate()
        run = self.profile.last_run_id
        self.assertEqual(run.state, "delivery_failed")
        self.assertIn("(EOFError)", run.message)

    def test_a_failed_upload_leaves_no_temporary_file(self):
        self.server.files["/import/" + HERMES_FILE] = b"old"
        self.server.fail_upload = OSError(28, "No space left on device")
        with self.serve(), mute_logger(RUN_LOGGER):
            self.profile.action_generate()

        run = self.profile.last_run_id
        self.assertEqual(run.state, "delivery_failed")
        self.assertIn("No space left on device", run.message)
        self.assertEqual(
            self.server.files, {"/import/" + HERMES_FILE: b"old"}, "the old file stays"
        )
        self.assertIn("remove", [call[0] for call in self.server.calls])

    def test_without_the_sftp_library_the_person_is_told(self):
        with patch.dict(sys.modules, {"paramiko": None}), mute_logger(RUN_LOGGER):
            self.profile.action_generate()

        run = self.profile.last_run_id
        self.assertEqual(run.state, "delivery_failed")
        self.assertIn("paramiko", run.message)
        with patch.dict(sys.modules, {"paramiko": None}), self.assertRaises(UserError):
            self.profile.action_test_delivery()

    def test_the_server_key_is_remembered_and_a_changed_one_refused(self):
        second_key = fingerprint(b"server-key-two")
        self.assertFalse(self.profile.sftp_host_key)
        with self.serve():
            result = self.profile.action_test_delivery()
        self.assertEqual(result["params"]["type"], "success")
        self.assertEqual(self.profile.sftp_host_key, FIRST_KEY_FINGERPRINT)

        # The same key next time: delivered.
        with self.serve():
            self.profile.action_generate()
        self.assertEqual(self.profile.last_run_id.state, "done")

        # Another machine answers at the address: nothing is sent to it, and
        # the export shows the key it showed.
        self.server.key = FakeKey(b"server-key-two")
        self.server.files.clear()
        self.server.calls.clear()
        with self.serve(), mute_logger(RUN_LOGGER):
            self.profile.action_generate()
        run = self.profile.last_run_id
        self.assertEqual(run.state, "delivery_failed")
        self.assertIn(second_key, run.message)
        self.assertIn("Trust the new server key", run.message)
        self.assertNotIn(("login", "access_control"), self.server.calls)
        self.assertEqual(self.server.files, {})
        self.assertEqual(
            (self.profile.sftp_host_key, self.profile.sftp_host_key_offered),
            (FIRST_KEY_FINGERPRINT, second_key),
        )
        # The test says it on the screen and keeps the key shown for trusting.
        with self.serve():
            result = self.profile.action_test_delivery()
        self.assertEqual(result["params"]["type"], "danger")
        self.assertIn(second_key, result["params"]["message"])
        self.assertEqual(self.profile.sftp_host_key_offered, second_key)

        # The administrator confirmed this key: exactly it is trusted.
        self.trust(second_key)
        self.assertEqual(
            (self.profile.sftp_host_key, self.profile.sftp_host_key_offered),
            (second_key, False),
        )

        # A third machine answering now is refused as well - nothing is learnt
        # after the trust.
        self.server.key = FakeKey(b"server-key-three")
        with self.serve():
            result = self.profile.action_test_delivery()
        self.assertEqual(result["params"]["type"], "danger")
        self.assertEqual(self.profile.sftp_host_key, second_key)
        self.assertEqual(
            self.profile.sftp_host_key_offered, fingerprint(b"server-key-three")
        )

        # The trusted server answers again: delivered, nothing offered any more.
        self.server.key = FakeKey(b"server-key-two")
        with self.serve():
            run.action_deliver_again()
        self.assertEqual(run.state, "done")
        self.assertFalse(self.profile.sftp_host_key_offered)

    def trust(self, shown_key):
        """'Trust the new server key' on a form that shows ``shown_key``."""
        return self.profile.with_context(
            shown_key=shown_key
        ).action_trust_new_host_key()

    def test_nothing_to_trust_without_a_key_shown(self):
        with self.assertRaises(UserError):
            self.trust(False)

    def test_only_the_key_the_person_saw_is_trusted(self):
        """The form shows the second key; before the person presses the button,
        a scheduled retry meets a third machine. The press trusts nothing."""
        second_key = fingerprint(b"server-key-two")
        third_key = fingerprint(b"server-key-three")
        with self.serve():
            self.profile.action_test_delivery()
        self.server.key = FakeKey(b"server-key-two")
        with self.serve():
            self.profile.action_test_delivery()
        self.assertEqual(self.profile.sftp_host_key_offered, second_key)

        # What the form shows now; meanwhile the schedule's retry.
        shown = self.profile.sftp_host_key_offered
        self.server.key = FakeKey(b"server-key-three")
        with self.serve(), mute_logger(RUN_LOGGER):
            self.profile.action_generate()
        self.assertEqual(self.profile.sftp_host_key_offered, third_key)

        with self.assertRaises(UserError) as refused:
            self.trust(shown)
        self.assertIn("Reload the page", str(refused.exception))
        self.assertIn(third_key, str(refused.exception))
        self.assertEqual(
            (self.profile.sftp_host_key, self.profile.sftp_host_key_offered),
            (FIRST_KEY_FINGERPRINT, third_key),
            "nothing trusted, the newest key still offered",
        )
        # Without the key the form showed (a call from elsewhere): refused too.
        with self.assertRaises(UserError):
            self.profile.action_trust_new_host_key()
        self.assertEqual(self.profile.sftp_host_key, FIRST_KEY_FINGERPRINT)

    def test_an_address_that_cannot_be_looked_up_is_told(self):
        """An empty part or one over 63 characters: the connection's look-up
        refuses it with a UnicodeError, a kind of ValueError."""
        for host in ("sftp..example.com", "a" * 64 + ".example.com"):
            with self.assertRaises(ValidationError) as refused:
                self.make_profile(
                    name="Mistyped", delivery="sftp", sftp_host=host, sftp_user="u"
                )
            self.assertIn("cannot be the address of a server", str(refused.exception))
            self.assertIn(host, str(refused.exception))
        self.make_profile(
            name="Fine", delivery="sftp", sftp_host="10.0.0.5", sftp_user="u"
        )

        # An address the check lets through, which the look-up refuses still.
        self.server.fail_connect = UnicodeError("label empty or too long")
        with self.serve(), mute_logger(RUN_LOGGER):
            self.profile.action_generate()
        run = self.profile.last_run_id
        self.assertEqual(run.state, "delivery_failed", "the file is kept")
        self.assertIn("cannot be the address of a server", run.message)
        self.assertIn("label empty or too long", run.message)
        with self.serve(), self.assertRaises(UserError):
            self.profile.action_test_delivery()

    def test_a_copy_trusts_the_key_of_the_same_server(self):
        with self.serve():
            self.profile.action_test_delivery()
        copy = self.profile.copy()
        self.assertEqual(copy.sftp_host_key, FIRST_KEY_FINGERPRINT)

        # Another machine answers at the address: the copy refuses it too.
        self.server.key = FakeKey(b"server-key-two")
        self.server.calls.clear()
        with self.serve(), mute_logger(RUN_LOGGER):
            copy.action_generate()
        self.assertEqual(copy.last_run_id.state, "delivery_failed")
        self.assertEqual(copy.sftp_host_key, FIRST_KEY_FINGERPRINT)
        self.assertNotIn(("login", "access_control"), self.server.calls)

        # A copy for another server learns that server's key.
        other = self.profile.copy({"sftp_host": "sftp2.example.com"})
        self.assertFalse(other.sftp_host_key)

    def test_the_test_names_the_folder_the_user_lands_in(self):
        self.profile.sftp_path = False
        with self.serve():
            result = self.profile.action_test_delivery()
        self.assertIn("/home/access_control", result["params"]["message"])
        self.assertIn(("listdir", "."), self.server.calls)

    def test_an_old_file_that_cannot_be_put_back_is_named(self):
        final = "/import/" + HERMES_FILE
        self.server.posix_rename = False
        self.server.fail_rename_of_upload = True
        self.server.fail_put_back = True
        self.server.files[final] = b"old"
        with self.serve(), mute_logger(RUN_LOGGER, EXPORT_LOGGER):
            self.profile.action_generate()

        run = self.profile.last_run_id
        self.assertEqual(run.state, "delivery_failed")
        (backup,) = self.server.files
        self.assertTrue(backup.endswith(".old"))
        self.assertEqual(self.server.files[backup], b"old", "no temporary file left")
        self.assertIn(backup, run.message)
        self.assertIn("rename it back to " + final, run.message)

    def test_a_failed_first_contact_remembers_no_key(self):
        self.server.fail_upload = OSError(13, "Permission denied")
        with self.serve(), mute_logger(RUN_LOGGER):
            self.profile.action_generate()
        self.assertEqual(self.profile.last_run_id.state, "delivery_failed")
        self.assertFalse(self.profile.sftp_host_key)

    def test_another_server_address_forgets_the_key(self):
        with self.serve():
            self.profile.action_test_delivery()
        self.assertTrue(self.profile.sftp_host_key)

        self.profile.sftp_path = "/import/new"
        self.assertTrue(self.profile.sftp_host_key, "another folder, same server")
        self.profile.sftp_host = " sftp.example.com "
        self.assertTrue(self.profile.sftp_host_key, "the same address, with spaces")
        self.profile.sftp_port = 2222
        self.assertFalse(self.profile.sftp_host_key, "another port, another server")

        with self.serve():
            self.profile.action_test_delivery()
        self.profile.sftp_host_key_offered = fingerprint(b"server-key-two")
        self.profile.sftp_host = "sftp2.example.com"
        self.assertFalse(self.profile.sftp_host_key)
        self.assertFalse(self.profile.sftp_host_key_offered)
