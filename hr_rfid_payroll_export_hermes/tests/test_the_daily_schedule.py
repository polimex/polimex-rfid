"""The daily file is made once a day, after its hour; old files are cleared.

What is promised (the owner's answers of 07.12.2026):

- the schedule checks every hour; an export that runs every day gets its file
  in the first check after its hour, on the company's wall clock - for a late
  hour (23:30) that check is already after midnight;
- once a file was handed over (a run that ended done, by hand or by the
  schedule) since the hour last passed, there is no second one; a file that was
  not made, or not delivered, is tried again at the next check;
- one export that breaks does not stop the exports after it, nor does a clash
  with another transaction (the scheduler hears of that at the end); the
  exports of every company run; when the scheduler's time is up the rest waits
  for the next turn;
- the followers of an export are told when its daily file did not reach
  payroll - once, not at every hourly retry;
- 90 days after it was made, a run's file is deleted; the run stays, says so,
  and cannot be delivered again. The files of a deleted export go with it.
"""

import os
import shutil
from datetime import date, timedelta
from unittest.mock import patch

import psycopg2.errors

from odoo import fields
from odoo.exceptions import UserError
from odoo.tests import freeze_time, new_test_user, tagged
from odoo.tools import mute_logger

from .common import EXPORT_LOGGER, RUN_LOGGER, SECOND_DAY, PayrollExportCase, at

CRON = "hr_rfid_payroll_export.ir_cron_hr_rfid_payroll_export_run_due"
# The refusal a broken layout raises in these tests; a test text, not a text
# the product shows, so it is kept out of the translations.
BROKEN_LAYOUT = "The layout of this export is broken"


@tagged("post_install", "-at_install", "payroll_export", "payroll_export_schedule")
class TestTheDailySchedule(PayrollExportCase):
    def setUp(self):
        super().setUp()
        # Outside a scheduler, _commit_progress commits; the test keeps its
        # transaction (sms_twilio/tests/test_sms_twilio.py does the same).
        self.patch(
            self.registry["ir.cron"],
            "_commit_progress",
            lambda cron, processed=0, remaining=None, **kwargs: 1,
        )
        # The schedule takes every daily export of the database: only the
        # tests' own run here (undone with the test).
        self.env["hr.rfid.payroll.export"].search([("auto_run", "=", True)]).write(
            {"auto_run": False}
        )
        self.pass_door(self.ivan, self.reader_in, at(SECOND_DAY, 8, 0))
        self.daily = self.make_profile(auto_run=True, run_hour=6.0)

    def run_schedule(self):
        """What the scheduled action runs, every hour."""
        cron = self.env.ref(CRON)
        self.assertEqual(cron.code, "model._cron_run_due_exports()")
        self.assertEqual((cron.interval_number, cron.interval_type), (1, "hours"))
        self.env[cron.model_id.model]._cron_run_due_exports()

    def run_schedule_through_a_clash(self):
        """The schedule runs to its end; the clash is only in the log.

        Raised, it would count as a failure of the whole scheduled action, and
        ir.cron switches off an action that keeps failing - for every export.
        """
        with self.assertLogs(EXPORT_LOGGER, "WARNING") as logged:
            self.run_schedule()
        self.assertTrue(
            any("changed at the same time" in line for line in logged.output),
            logged.output,
        )

    def runs_of(self, profile):
        return profile.run_ids.sorted("id")

    def notices(self):
        """What the followers of the daily export were told."""
        return self.env["mail.message"].search(
            [
                ("model", "=", self.daily._name),
                ("res_id", "=", self.daily.id),
                ("subtype_id", "=", self.env.ref("mail.mt_comment").id),
            ]
        )

    def make_second(self):
        """A second daily export, which the schedule reaches after the first.

        Asserted, not assumed: a test that breaks the first export shows that
        the second still runs only when the first comes first.
        """
        second = self.make_profile(name="Second export", auto_run=True, run_hour=6.0)
        order = self.env["hr.rfid.payroll.export"].search([("auto_run", "=", True)]).ids
        self.assertLess(order.index(self.daily.id), order.index(second.id))
        return second

    def break_the_folder(self):
        missing = self.make_folder() + "/not-there-yet"
        self.daily.write({"delivery": "folder", "folder_path": missing})
        return missing

    def made_at(self, profile, moment):
        """A file of the export handed over at that moment (UTC)."""
        with freeze_time(moment):
            run = profile._make_run(scheduled=True)
        self.assertEqual(run.state, "done")
        return run

    def test_made_once_a_day_after_its_hour(self):
        by_hand = self.make_profile(name="By hand only")
        # Yesterday's file was made after yesterday's hour.
        self.made_at(self.daily, "2026-11-10 04:30:00")
        # 05:30 in Sofia: before today's hour.
        with freeze_time("2026-11-11 03:30:00"):
            self.run_schedule()
        self.assertEqual(len(self.daily.run_ids), 1)

        # 06:30 in Sofia: the first check after the hour makes it.
        with freeze_time("2026-11-11 04:30:00"):
            self.run_schedule()
        self.assertEqual(self.runs_of(self.daily).mapped("state"), ["done", "done"])
        self.assertFalse(by_hand.run_ids, "not every day: only by hand")

        # The checks after it, the same day and past midnight UTC: nothing
        # more (22:30 UTC is 00:30 of the next Sofia day, before its hour).
        for moment in (
            "2026-11-11 05:30:00",
            "2026-11-11 21:30:00",
            "2026-11-11 22:30:00",
        ):
            with freeze_time(moment):
                self.run_schedule()
        self.assertEqual(len(self.daily.run_ids), 2)

        # The next day, after the hour: the next file.
        with freeze_time("2026-11-12 04:30:00"):
            self.run_schedule()
        self.assertEqual(len(self.daily.run_ids), 3)

    # The days since the last file that reached payroll

    def scheduled_period(self, moment="2026-11-11 04:30:00"):
        """The days the schedule puts in the file it makes at that moment."""
        before = self.daily.run_ids
        with freeze_time(moment):
            self.run_schedule()
        run = self.daily.run_ids - before
        self.assertEqual(len(run), 1)
        self.assertTrue(run.scheduled)
        return run.period_from, run.period_to

    def test_days_a_stopped_server_missed_are_in_the_next_file(self):
        """Two days back, and nothing for six: the file begins with the last
        day that was handed over, which was not over then."""
        self.made_at(self.daily, "2026-11-05 04:30:00")
        self.pass_door(self.maria, self.reader_in, at(date(2026, 11, 6), 8, 0))

        self.assertEqual(
            self.scheduled_period(), (date(2026, 11, 5), date(2026, 11, 11))
        )
        lines = self.lines_of(self.daily.run_ids.sorted("id")[-1])
        self.assertTrue([line for line in lines if "1002" in line], lines)

    def test_a_file_of_yesterday_leaves_the_usual_days(self):
        """NEGATIVE: with no gap the days are the ones the export says."""
        self.made_at(self.daily, "2026-11-10 04:30:00")
        self.assertEqual(
            self.scheduled_period(), (date(2026, 11, 9), date(2026, 11, 11))
        )

    def test_the_first_file_holds_the_usual_days(self):
        self.assertEqual(
            self.scheduled_period(), (date(2026, 11, 9), date(2026, 11, 11))
        )

    def test_a_file_that_did_not_reach_payroll_does_not_move_the_days(self):
        """Neither the one not delivered nor the one not made."""
        self.made_at(self.daily, "2026-11-04 04:30:00")
        not_delivered = self.made_at(self.daily, "2026-11-05 04:30:00")
        not_delivered.state = "delivery_failed"
        not_made = self.made_at(self.daily, "2026-11-06 04:30:00")
        not_made.state = "failed"

        self.assertEqual(self.scheduled_period()[0], date(2026, 11, 4))

    def test_a_file_made_by_hand_keeps_its_days_and_does_not_hide_the_missed(self):
        """Made by hand after the gap, it holds the usual days only: the days
        before them are still to be handed over."""
        self.made_at(self.daily, "2026-11-04 04:30:00")
        with freeze_time("2026-11-10 10:00:00"):
            by_hand = self.daily._make_run()
        self.assertEqual(by_hand.period_from, date(2026, 11, 8))

        self.assertEqual(self.scheduled_period()[0], date(2026, 11, 4))

    def test_the_files_of_another_export_say_nothing_about_this_one(self):
        self.made_at(self.make_profile(name="Another"), "2026-11-04 04:30:00")
        self.assertEqual(self.scheduled_period()[0], date(2026, 11, 9))

    def test_the_day_is_remembered_after_its_file_is_deleted(self):
        """The server stood for four months: the file is gone, the run is not."""
        self.pass_door(self.ivan, self.reader_in, at(date(2026, 7, 9), 8, 0))
        old = self.made_at(self.daily, "2026-07-10 04:30:00")
        self.env["hr.rfid.payroll.export.run"]._gc_expired_files()
        self.assertTrue(old.file_removed)

        self.assertEqual(self.scheduled_period()[0], date(2026, 7, 10))

    def failed_at(self, moment, state="delivery_failed"):
        """A file of the schedule that never reached payroll."""
        run = self.made_at(self.daily, moment)
        run.state = state
        return run

    def test_a_new_export_that_never_delivered_owes_the_days_of_its_failures(self):
        """A wrong password from the first day on: nothing handed over yet."""
        self.failed_at("2026-11-04 04:30:00", "failed")
        self.failed_at("2026-11-05 04:30:00")
        # Not even its days could be counted.
        self.daily._record_failed_run(
            fields.Datetime.to_datetime("2026-11-03 04:30:00"), None, "Broken"
        )

        self.assertEqual(
            self.scheduled_period(), (date(2026, 11, 2), date(2026, 11, 11))
        )

    def test_a_folder_broken_for_days_loses_none_of_them(self):
        """Broken from the first file on, mended after nine days: the passes of
        the day before the first failure are in the file that gets there."""
        missing = self.break_the_folder()
        self.pass_door(self.maria, self.reader_in, at(date(2026, 11, 1), 8, 0))
        for day in range(2, 11):
            with (
                freeze_time(f"2026-11-{day:02} 04:30:00"),
                mute_logger(RUN_LOGGER),
            ):
                self.run_schedule()
        self.assertEqual(
            self.runs_of(self.daily).mapped("state"), ["delivery_failed"] * 9
        )

        os.mkdir(missing)
        self.assertEqual(
            self.scheduled_period(), (date(2026, 10, 31), date(2026, 11, 11))
        )

        self.assertEqual(self.runs_of(self.daily)[-1].state, "done")
        (name,) = os.listdir(missing)
        with open(
            os.path.join(missing, name), encoding="ascii", newline=""
        ) as delivered:
            lines = delivered.read().split("\r\n")
        self.assertIn("ORG01;2026-11-01 08:00:00;1002;IN;AUTO", lines)
        self.assertIn("ORG01;2026-11-10 08:00:00;1001;IN;AUTO", lines)

    def test_a_failure_by_hand_owes_nothing(self):
        """NEGATIVE: whoever pressed the button saw it."""
        self.failed_at("2026-11-04 04:30:00").scheduled = False
        self.assertEqual(self.scheduled_period()[0], date(2026, 11, 9))

    def run_every_day(self, switched_on, moment):
        with freeze_time(moment):
            self.daily.auto_run = switched_on
            self.env.flush_all()
            self.env.cr.flush()  # the change is written in the chatter

    def test_the_months_it_was_switched_off_are_not_owed(self):
        """On again since yesterday: the usual days before that, not July's."""
        self.made_at(self.daily, "2026-07-10 04:30:00")
        self.run_every_day(False, "2026-07-10 10:00:00")
        self.run_every_day(True, "2026-11-10 10:00:00")

        self.assertEqual(self.scheduled_period()[0], date(2026, 11, 8))

    def test_the_days_missed_since_it_was_switched_on_are_owed(self):
        """NEGATIVE: on since the first, and nothing handed over since the
        fourth: from the fourth, whenever it was switched on."""
        self.run_every_day(False, "2026-10-01 10:00:00")
        self.run_every_day(True, "2026-11-01 10:00:00")
        self.made_at(self.daily, "2026-11-04 04:30:00")

        self.assertEqual(self.scheduled_period()[0], date(2026, 11, 4))

    def test_another_export_switched_on_says_nothing_about_this_one(self):
        self.made_at(self.daily, "2026-11-04 04:30:00")
        this, self.daily = self.daily, self.make_profile(name="Another", run_hour=6.0)
        self.run_every_day(True, "2026-11-10 10:00:00")
        self.run_every_day(False, "2026-11-10 11:00:00")
        self.daily = this

        self.assertEqual(self.scheduled_period()[0], date(2026, 11, 4))

    def test_a_new_export_gets_its_first_file_at_the_first_check(self):
        """Set up before its hour: the hour of the day before has passed and no
        file was handed over since, so the first check makes one - and only
        one."""
        # 05:30 in Sofia, before today's 06:00; nothing was made before.
        self.assertFalse(self.daily.run_ids)
        with freeze_time("2026-11-11 03:30:00"):
            self.run_schedule()
        run = self.daily.run_ids
        self.assertEqual(run.mapped("state"), ["done"])
        self.assertTrue(run.scheduled)
        # Its days are counted from the moment it is made: 2 days back and today.
        self.assertEqual(
            (str(run.period_from), str(run.period_to)),
            (
                "2026-11-09",
                "2026-11-11",
            ),
        )

        with freeze_time("2026-11-11 03:45:00"):
            self.run_schedule()
        self.assertEqual(len(self.daily.run_ids), 1, "not a second one")

    def test_a_late_hour_is_served_by_the_check_after_midnight(self):
        """23:30 with the hourly check at ten past: the check that comes after
        it is already the next day, 00:10."""
        late = self.make_profile(name="Late export", auto_run=True, run_hour=23.5)
        # Made at 00:10 of the 10th (Sofia), for the hour of the 9th.
        self.made_at(late, "2026-11-09 22:10:00")

        # 23:10 on the 10th in Sofia: before the hour.
        with freeze_time("2026-11-10 21:10:00"):
            self.run_schedule()
        self.assertEqual(len(late.run_ids), 1)

        # 00:10 on the 11th in Sofia: the first check after 23:30 of the 10th.
        # Its file, like every file, holds the days back from the moment it is
        # made: up to the 11th.
        with freeze_time("2026-11-10 22:10:00"):
            self.run_schedule()
        self.assertEqual(self.runs_of(late).mapped("state"), ["done", "done"])
        self.assertEqual(str(self.runs_of(late)[-1].period_to), "2026-11-11")

        # 01:10: nothing more.
        with freeze_time("2026-11-10 23:10:00"):
            self.run_schedule()
        self.assertEqual(len(late.run_ids), 2)

    def test_the_hour_is_the_company_wall_clock_not_utc(self):
        """01:00 in Sofia is 23:00 UTC of the day before."""
        early = self.make_profile(name="Early export", auto_run=True, run_hour=1.0)
        # Made on the 10th at 06:30 in Sofia, after the 10th's 01:00.
        self.made_at(early, "2026-11-10 04:30:00")

        # 01:10 on the 11th in Sofia (23:10 UTC on the 10th): the 11th's hour
        # has passed.
        with freeze_time("2026-11-10 23:10:00"):
            self.run_schedule()
        self.assertEqual(len(early.run_ids), 2)

        with freeze_time("2026-11-11 00:10:00"):
            self.run_schedule()
        self.assertEqual(len(early.run_ids), 2)

    def test_a_file_made_by_hand_since_the_hour_counts(self):
        # 06:00 in Sofia exactly: the hour has passed.
        with freeze_time("2026-11-11 04:00:00"):
            self.daily.action_generate()
        with freeze_time("2026-11-11 04:30:00"):
            self.run_schedule()
        self.assertEqual(len(self.daily.run_ids), 1)

    def test_a_file_made_by_hand_before_the_hour_does_not_count(self):
        """05:00 in Sofia is before today's 06:00: the schedule still makes
        today's file after the hour."""
        self.made_at(self.daily, "2026-11-10 04:30:00")
        with freeze_time("2026-11-11 03:00:00"):
            self.daily.action_generate()
        with freeze_time("2026-11-11 04:30:00"):
            self.run_schedule()
        self.assertEqual(len(self.daily.run_ids), 3)
        self.assertTrue(self.runs_of(self.daily)[-1].scheduled)

    def test_a_file_not_delivered_is_tried_again_the_same_day(self):
        missing = self.break_the_folder()

        with freeze_time("2026-11-11 04:30:00"), mute_logger(RUN_LOGGER):
            self.run_schedule()
        self.assertEqual(self.runs_of(self.daily).mapped("state"), ["delivery_failed"])

        with freeze_time("2026-11-11 05:30:00"), mute_logger(RUN_LOGGER):
            self.run_schedule()
        self.assertEqual(
            self.runs_of(self.daily).mapped("state"),
            ["delivery_failed", "delivery_failed"],
        )

        os.mkdir(missing)
        with freeze_time("2026-11-11 06:30:00"):
            self.run_schedule()
        with freeze_time("2026-11-11 07:30:00"):
            self.run_schedule()
        self.assertEqual(
            self.runs_of(self.daily).mapped("state"),
            ["delivery_failed", "delivery_failed", "done"],
        )

    def test_a_file_not_made_is_tried_again_and_does_not_stop_the_others(self):
        second = self.make_second()
        Export = type(self.env["hr.rfid.payroll.export"])
        build = Export._build_file
        broken_id = self.daily.id

        def build_or_break(profile, rows):
            if profile.id == broken_id:
                raise UserError(BROKEN_LAYOUT)
            return build(profile, rows)

        with (
            patch.object(Export, "_build_file", build_or_break),
            freeze_time("2026-11-11 04:30:00"),
            mute_logger(EXPORT_LOGGER),
        ):
            self.run_schedule()
        failed = self.daily.run_ids
        self.assertEqual(failed.mapped("state"), ["failed"])
        self.assertIn("broken", failed.message)
        self.assertFalse(failed.file)
        self.assertEqual(second.run_ids.mapped("state"), ["done"], "the next one ran")
        self.assertEqual(self.daily.last_run_state, "failed")

        # A fault of the system, not a message: still kept, still not blocking.
        def crash(profile, rows):
            if profile.id == broken_id:
                raise ZeroDivisionError
            return build(profile, rows)

        with (
            patch.object(Export, "_build_file", crash),
            freeze_time("2026-11-11 05:30:00"),
            mute_logger(EXPORT_LOGGER),
        ):
            self.run_schedule()
        self.assertEqual(self.runs_of(self.daily).mapped("state"), ["failed", "failed"])
        self.assertIn("server log", self.runs_of(self.daily)[-1].message)
        self.assertEqual(len(second.run_ids), 1, "second had its file today")

        with freeze_time("2026-11-11 06:30:00"):
            self.run_schedule()
        self.assertEqual(self.runs_of(self.daily)[-1].state, "done")

    def test_a_fault_after_the_run_was_kept_leaves_no_done_run(self):
        """The file was made and kept as a run when the delivery broke with a
        fault of the system: the run is undone with the rest of the work, so
        the failure is what stays and the next check tries again."""
        second = self.make_second()
        Run = type(self.env["hr.rfid.payroll.export.run"])
        attempt = Run._attempt_delivery
        broken_id = self.daily.id

        def deliver_or_crash(run):
            if run.profile_id.id == broken_id:
                raise ZeroDivisionError
            return attempt(run)

        with (
            patch.object(Run, "_attempt_delivery", deliver_or_crash),
            freeze_time("2026-11-11 04:30:00"),
            mute_logger(EXPORT_LOGGER),
        ):
            self.run_schedule()
        self.assertEqual(self.daily.run_ids.mapped("state"), ["failed"])
        self.assertIn("server log", self.daily.run_ids.message)
        self.assertEqual(second.run_ids.mapped("state"), ["done"])

        with freeze_time("2026-11-11 05:30:00"):
            self.run_schedule()
        self.assertEqual(self.runs_of(self.daily).mapped("state"), ["failed", "done"])

    def test_a_clash_after_the_run_was_kept_leaves_no_run(self):
        Run = type(self.env["hr.rfid.payroll.export.run"])

        def clash(run):
            raise psycopg2.errors.SerializationFailure

        with (
            patch.object(Run, "_attempt_delivery", clash),
            freeze_time("2026-11-11 04:30:00"),
        ):
            self.run_schedule_through_a_clash()
        self.assertFalse(self.daily.run_ids)

        with freeze_time("2026-11-11 05:30:00"):
            self.run_schedule()
        self.assertEqual(self.daily.run_ids.mapped("state"), ["done"])

    def test_a_fault_in_deciding_does_not_stop_the_others(self):
        second = self.make_second()
        Export = type(self.env["hr.rfid.payroll.export"])
        is_due = Export._is_due
        broken_id = self.daily.id

        def due_or_crash(profile):
            if profile.id == broken_id:
                raise ZeroDivisionError
            return is_due(profile)

        with (
            patch.object(Export, "_is_due", due_or_crash),
            freeze_time("2026-11-11 04:30:00"),
            mute_logger(EXPORT_LOGGER),
        ):
            self.run_schedule()
        self.assertEqual(self.daily.run_ids.mapped("state"), ["failed"])
        self.assertEqual(second.run_ids.mapped("state"), ["done"])

    def test_a_database_error_in_counting_the_days_does_not_stop_the_others(self):
        second = self.make_second()
        Export = type(self.env["hr.rfid.payroll.export"])
        scheduled_period = Export._scheduled_period
        broken_id = self.daily.id

        def count_or_crash(profile):
            if profile.id == broken_id:
                profile.env.cr.execute("SELECT 1 / 0")
            return scheduled_period(profile)

        with (
            patch.object(Export, "_scheduled_period", count_or_crash),
            freeze_time("2026-11-11 04:30:00"),
            mute_logger(EXPORT_LOGGER, "odoo.sql_db"),
        ):
            self.run_schedule()
        self.assertEqual(self.daily.run_ids.mapped("state"), ["failed"])
        self.assertFalse(self.daily.run_ids.period_from)
        self.assertEqual(second.run_ids.mapped("state"), ["done"])

    def test_the_exports_of_every_company_run_as_the_schedule_runs(self):
        """The scheduled action runs as its own user, whatever company any
        person works in; the branch's export gets its file too."""
        branch, door, reader_in, _reader_out = self.another_company_with_a_door()
        self.pass_door(self.ivan, reader_in, at(SECOND_DAY, 13, 0), door=door)
        branch_export = self.make_profile(
            name="HeRMeS - branch", company_id=branch.id, auto_run=True, run_hour=6.0
        )
        cron = self.env.ref(CRON)

        with freeze_time("2026-11-11 04:30:00"):
            self.env[cron.model_id.model].with_user(
                cron.user_id
            )._cron_run_due_exports()

        self.assertEqual(self.daily.run_ids.mapped("state"), ["done"])
        self.assertEqual(branch_export.run_ids.mapped("state"), ["done"])
        self.assertEqual(
            self.lines_of(branch_export.run_ids),
            ["ORG01;2026-11-10 13:00:00;1001;IN;AUTO"],
        )

    def test_out_of_time_the_rest_waits_for_the_next_turn(self):
        """When the scheduler says the time is up, the run stops after the
        export it is on; the scheduler starts it again for the rest."""
        second = self.make_second()
        self.patch(
            self.registry["ir.cron"],
            "_commit_progress",
            lambda cron, processed=0, remaining=None, **kwargs: 0 if processed else 1,
        )
        with freeze_time("2026-11-11 04:30:00"):
            self.run_schedule()
        self.assertEqual(len(self.daily.run_ids), 1)
        self.assertFalse(second.run_ids, "waits for the next turn")

    def test_the_followers_hear_once_that_the_file_did_not_reach_payroll(self):
        """The hourly retries of the same trouble say nothing new; the first
        failure after a good day is told again."""
        missing = self.break_the_folder()
        for hour in ("04:30", "05:30"):
            with freeze_time(f"2026-11-11 {hour}:00"), mute_logger(RUN_LOGGER):
                self.run_schedule()
        self.assertEqual(len(self.notices()), 1)
        self.assertIn("made but not delivered", self.notices().body)
        self.assertIn(missing, self.notices().body)

        os.mkdir(missing)
        with freeze_time("2026-11-11 06:30:00"):
            self.run_schedule()
        shutil.rmtree(missing)
        with freeze_time("2026-11-12 04:30:00"), mute_logger(RUN_LOGGER):
            self.run_schedule()
        self.assertEqual(len(self.notices()), 2, "a new trouble after a good day")

    def test_a_file_handed_over_by_hand_ends_the_trouble(self):
        """Somebody fixed the cause and pressed 'Generate now': the schedule's
        next failure is a new trouble, told again."""
        missing = self.break_the_folder()
        with freeze_time("2026-11-11 04:30:00"), mute_logger(RUN_LOGGER):
            self.run_schedule()
        self.assertEqual(len(self.notices()), 1)

        os.mkdir(missing)
        with freeze_time("2026-11-11 05:00:00"):
            self.daily.action_generate()
        self.assertEqual(self.runs_of(self.daily)[-1].state, "done")
        shutil.rmtree(missing)

        with freeze_time("2026-11-12 04:30:00"), mute_logger(RUN_LOGGER):
            self.run_schedule()
        self.assertEqual(
            self.runs_of(self.daily).mapped("state"),
            ["delivery_failed", "done", "delivery_failed"],
        )
        self.assertEqual(len(self.notices()), 2)

    def test_a_failure_by_hand_does_not_hide_the_schedule_failure(self):
        """The person who pressed the button saw their failure; the followers
        still hear of the schedule's."""
        self.break_the_folder()
        with freeze_time("2026-11-11 04:00:00"), mute_logger(RUN_LOGGER):
            self.daily.action_generate()
        self.assertEqual(self.daily.run_ids.mapped("state"), ["delivery_failed"])

        with freeze_time("2026-11-11 04:30:00"), mute_logger(RUN_LOGGER):
            self.run_schedule()

        self.assertEqual(len(self.notices()), 1)
        self.assertIn("made but not delivered", self.notices().body)

    def test_the_run_and_its_notice_are_kept_together(self):
        """A clash while the followers are told undoes the run too: the next
        check makes it again and tells them then."""
        self.break_the_folder()
        Export = type(self.env["hr.rfid.payroll.export"])

        def clash(profile, **kwargs):
            raise psycopg2.errors.SerializationFailure

        with (
            patch.object(Export, "message_post", clash),
            freeze_time("2026-11-11 04:30:00"),
            mute_logger(RUN_LOGGER),
        ):
            self.run_schedule_through_a_clash()
        self.assertFalse(self.daily.run_ids, "no run without its notice")

        with freeze_time("2026-11-11 05:30:00"), mute_logger(RUN_LOGGER):
            self.run_schedule()
        self.assertEqual(self.daily.run_ids.mapped("state"), ["delivery_failed"])
        self.assertEqual(len(self.notices()), 1)

    def test_a_conflict_with_another_transaction_does_not_stop_the_others(self):
        """Two transactions changed the same rows: the export's work is rolled
        back, the exports after it run, and the export is tried again at its
        next check."""
        second = self.make_second()
        Export = type(self.env["hr.rfid.payroll.export"])
        build = Export._build_file
        broken_id = self.daily.id

        def build_or_break(profile, rows):
            if profile.id == broken_id:
                raise UserError(BROKEN_LAYOUT)
            return build(profile, rows)

        def conflict(profile, started, period, message):
            raise psycopg2.errors.SerializationFailure

        with (
            patch.object(Export, "_build_file", build_or_break),
            patch.object(Export, "_record_failed_run", conflict),
            freeze_time("2026-11-11 04:30:00"),
        ):
            self.run_schedule_through_a_clash()
        self.assertFalse(self.daily.run_ids)
        self.assertEqual(second.run_ids.mapped("state"), ["done"], "the next one ran")

        # A clash while the file is made is not kept as a fault of the export
        # either: nothing is recorded, the next check makes it.
        def build_or_clash(profile, rows):
            if profile.id == broken_id:
                raise psycopg2.errors.SerializationFailure
            return build(profile, rows)

        with (
            patch.object(Export, "_build_file", build_or_clash),
            freeze_time("2026-11-11 05:30:00"),
        ):
            self.run_schedule_through_a_clash()
        self.assertFalse(self.daily.run_ids, "no failure recorded for a clash")

        with freeze_time("2026-11-11 06:30:00"):
            self.run_schedule()
        self.assertEqual(self.daily.run_ids.mapped("state"), ["done"])

    def test_a_failure_that_cannot_be_kept_does_not_stop_the_others(self):
        """Not even the failed run could be saved: the log has it, the next
        export still runs."""
        second = self.make_second()
        Export = type(self.env["hr.rfid.payroll.export"])
        build = Export._build_file
        broken_id = self.daily.id

        def build_or_break(profile, rows):
            if profile.id == broken_id:
                raise UserError(BROKEN_LAYOUT)
            return build(profile, rows)

        def cannot_keep(profile, started, period, message):
            raise ZeroDivisionError

        with (
            patch.object(Export, "_build_file", build_or_break),
            patch.object(Export, "_record_failed_run", cannot_keep),
            freeze_time("2026-11-11 04:30:00"),
            self.assertLogs(EXPORT_LOGGER, "ERROR") as logged,
        ):
            self.run_schedule()
        self.assertFalse(self.daily.run_ids)
        self.assertEqual(second.run_ids.mapped("state"), ["done"])
        self.assertTrue(
            any("could not be kept on a run" in line for line in logged.output)
        )


@tagged("post_install", "-at_install", "payroll_export", "payroll_export_schedule")
class TestOldFilesAreDeleted(PayrollExportCase):
    def test_a_file_older_than_90_days_goes_the_run_stays(self):
        self.pass_door(self.ivan, self.reader_in, at(SECOND_DAY, 8, 0))
        profile = self.make_profile()
        now = fields.Datetime.now()
        old = profile._make_run()
        recent = profile._make_run()
        old.write({"started": now - timedelta(days=91), "state": "delivery_failed"})
        recent.write({"started": now - timedelta(days=89)})

        Run = self.env["hr.rfid.payroll.export.run"]
        self.assertTrue(
            getattr(type(Run)._gc_expired_files, "_autovacuum", False),
            "run by the daily clean-up of the database",
        )
        Run._gc_expired_files()

        self.assertTrue(old.exists(), "the run stays")
        self.assertTrue(old.file_removed)
        self.assertFalse(old.file)
        # The stored copy of a file field is found only by naming the field.
        stored = self.env["ir.attachment"].search(
            [
                ("res_model", "=", Run._name),
                ("res_field", "=", "file"),
                ("res_id", "in", (old | recent).ids),
            ]
        )
        self.assertEqual(stored.mapped("res_id"), recent.ids)
        self.assertEqual((old.row_count, old.file_name), (1, "IMP_PA_CHECKINS.TXT"))
        self.assertFalse(recent.file_removed)
        self.assertEqual(self.file_of(recent).count(b"\r\n"), 1)
        with self.assertRaises(UserError) as refused:
            old.action_deliver_again()
        self.assertIn("deleted 90 days after it was made", str(refused.exception))

        # Nothing left to delete: a second pass changes nothing.
        Run._gc_expired_files()
        self.assertTrue(recent.file)

    def stored_files(self, runs):
        """The stored copies of the runs' files (found only by naming the field)."""
        return self.env["ir.attachment"].search(
            [
                ("res_model", "=", "hr.rfid.payroll.export.run"),
                ("res_field", "=", "file"),
                ("res_id", "in", runs.ids),
            ]
        )

    def test_deleting_an_export_deletes_the_files_of_its_runs(self):
        """By an access control manager, who cannot delete runs himself."""
        self.pass_door(self.ivan, self.reader_in, at(SECOND_DAY, 8, 0))
        profile = self.make_profile()
        runs = profile._make_run() | profile._make_run()
        self.assertEqual(len(self.stored_files(runs)), 2)
        manager = new_test_user(
            self.env,
            login="payroll_export_deleting_manager",
            groups="hr_rfid.hr_rfid_group_manager",
        )

        profile.with_user(manager).unlink()

        self.assertFalse(runs.exists())
        self.assertFalse(self.stored_files(runs), "no passes of people are left")

    def test_a_file_whose_run_is_gone_is_deleted(self):
        """A run deleted by the database alone (as its cascade does) leaves its
        file behind; the daily clean-up finds it."""
        self.pass_door(self.ivan, self.reader_in, at(SECOND_DAY, 8, 0))
        profile = self.make_profile()
        gone, kept = profile._make_run(), profile._make_run()
        gone_ids = gone.ids
        self.env.flush_all()
        self.env.cr.execute(
            "DELETE FROM hr_rfid_payroll_export_run WHERE id = %s", [gone.id]
        )
        self.env.invalidate_all()
        orphan = self.stored_files(gone.browse(gone_ids))
        self.assertEqual(len(orphan), 1, "the file outlived its run")

        self.env["hr.rfid.payroll.export.run"]._gc_expired_files()

        self.assertFalse(orphan.exists())
        self.assertEqual(len(self.stored_files(kept)), 1, "a recent run keeps its file")
        self.assertFalse(kept.file_removed)
