"""People arrive with their job, their manager, their coach and who approves
their time off, and a department with its manager and its own tolerances.

What is promised:

- the job, the manager, the coach and the approver are the same people and the
  same job as over there, whoever of them was read first;
- where the other system says nobody, nobody is said here - Odoo's own guesses
  (the manager as coach and as approver, the manager of the department as
  manager) are not made;
- somebody who was not brought is left out and counted, never replaced;
- a second run fills what is still empty and touches nothing set here - the
  user and the department too, one user for one person;
- who stays without something, and why, is said by name.
"""

from unittest.mock import patch

from odoo.exceptions import ValidationError
from odoo.tests.common import tagged
from odoo.tools import mute_logger

from ..models.importers.people_importer import PeopleImporter
from .common import OPTIONS, TransferCase
from .test_second_run_changes_nothing import _StubbedSource

DEPARTMENT, OTHER_DEPARTMENT = 10, 11
WORKER, SECOND_WORKER, BOSS, COACH = 100, 101, 200, 201
BOSS_USER, APPROVER_USER = 300, 301
JOB = 400
LINKS = "hr.employee (job, manager, coach, approver)"
MANAGERS = "hr.department (manager)"
PLACE = "hr.employee (user, department)"
TOLERANCES = {
    "ignore_early_come_time": 0.0,
    "ignore_late_time": 0.25,
    "ignore_early_leave_time": 0.5,
    "ignore_overtime": 0.0,
    "ignore_extra_time": 1.0,
}


@tagged("post_install", "-at_install", "rfid_odoo_import", "rfid_import_place")
class TestAPersonKeepsTheirPlace(TransferCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        if "leave_manager_id" not in cls.env["hr.employee"]._fields:
            raise cls.skipTest(cls, "hr_holidays is not installed")

    def _data(self, worker=None, **models):
        """The worker comes first, everybody the worker points at comes later."""
        data = {
            "hr.department": [
                self.department(DEPARTMENT, "Assembly", manager_id=[BOSS, "Boss"])
            ],
            "hr.job": [
                {
                    "id": JOB,
                    "name": "Fitter",
                    "company_id": self.there,
                    "department_id": [DEPARTMENT, "Assembly"],
                    "description": "<p>Fits.</p>",
                }
            ],
            "hr.employee": [
                self.person(
                    WORKER,
                    "Worker",
                    **dict(
                        {
                            "department_id": [DEPARTMENT, "Assembly"],
                            "job_id": [JOB, "Fitter"],
                            "parent_id": [BOSS, "Boss"],
                            "coach_id": [COACH, "Coach"],
                            "leave_manager_id": [APPROVER_USER, "approver"],
                        },
                        **(worker or {}),
                    ),
                ),
                self.person(BOSS, "Boss", user_id=[BOSS_USER, "boss"]),
                self.person(COACH, "Coach", user_id=[APPROVER_USER, "approver"]),
            ],
            "res.users": [
                self.user(BOSS_USER, "place.boss@example.com"),
                self.user(APPROVER_USER, "place.approver@example.com"),
            ],
            "res.partner": [],
            "ir.model.data": [],
        }
        data.update(models)
        return data

    def _run(self, data, **options):
        return self.transfer(data, **dict({"import_users": True}, **options))

    # ── the first run ─────────────────────────────────────────

    def test_a_person_arrives_with_job_manager_coach_and_approver(self):
        lines = self._run(self._data())

        worker = self.here("hr.employee", WORKER)
        self.assertEqual(worker.job_id, self.here("hr.job", JOB))
        self.assertEqual(worker.job_id.name, "Fitter")
        self.assertEqual(worker.parent_id, self.here("hr.employee", BOSS))
        self.assertEqual(worker.coach_id, self.here("hr.employee", COACH))
        self.assertEqual(worker.leave_manager_id, self.here("res.users", APPROVER_USER))
        self.assertEqual((lines[LINKS]["status"], lines[LINKS]["error"]), ("done", ""))
        self.assertEqual(lines[LINKS]["imported_count"], 1)

    def test_nobody_over_there_is_nobody_here(self):
        """NEGATIVE: the manager is not made coach and approver by guess."""
        self._run(self._data({"coach_id": False, "leave_manager_id": False}))

        worker = self.here("hr.employee", WORKER)
        self.assertEqual(worker.parent_id, self.here("hr.employee", BOSS))
        self.assertFalse(worker.coach_id)
        self.assertFalse(worker.leave_manager_id)

    def test_the_department_manager_is_not_made_the_persons_manager(self):
        """NEGATIVE: a person without a manager over there has none here."""
        lines = self._run(self._data({"parent_id": False, "coach_id": False}))

        department = self.here("hr.department", DEPARTMENT)
        self.assertEqual(department.manager_id, self.here("hr.employee", BOSS))
        self.assertFalse(self.here("hr.employee", WORKER).parent_id)
        self.assertEqual(lines[MANAGERS]["imported_count"], 1)

    def test_a_job_title_written_by_hand_over_there_stays(self):
        self._run(self._data({"job_title": "Senior fitter"}))

        worker = self.here("hr.employee", WORKER)
        self.assertEqual(worker.job_id, self.here("hr.job", JOB))
        self.assertEqual(worker.job_title, "Senior fitter")

    def test_somebody_not_brought_is_left_out_and_counted(self):
        """NEGATIVE: nobody is better than another name."""
        data = self._data(
            {"parent_id": [999, "Elsewhere"], "leave_manager_id": [998, "x"]},
            **{
                "hr.department": [
                    self.department(DEPARTMENT, "Assembly", manager_id=[999, "x"])
                ]
            },
        )
        lines = self._run(data)

        worker = self.here("hr.employee", WORKER)
        self.assertFalse(worker.parent_id)
        self.assertFalse(worker.leave_manager_id)
        self.assertEqual(worker.coach_id, self.here("hr.employee", COACH))
        self.assertFalse(self.here("hr.department", DEPARTMENT).manager_id)
        self.assertEqual(lines[LINKS]["status"], "partial")
        self.assertIn("2 link(s)", lines[LINKS]["error"])
        self.assertEqual(lines[MANAGERS]["status"], "partial")
        self.assertEqual(lines[MANAGERS]["imported_count"], 0)
        self.assertIn("1 link(s)", lines[MANAGERS]["error"])

    def test_a_person_who_lost_every_link_is_not_counted_as_done(self):
        """NEGATIVE: nothing could be written, and the numbers say so."""
        lines = self._run(
            self._data(
                {
                    "job_id": False,
                    "parent_id": [999, "Elsewhere"],
                    "coach_id": False,
                    "leave_manager_id": False,
                }
            )
        )

        self.assertEqual(
            (lines[LINKS]["imported_count"], lines[LINKS]["skipped_count"]), (0, 1)
        )

    def test_somebody_the_operator_left_out_is_not_a_lost_link(self):
        """NEGATIVE: their own decision is recorded where they made it."""
        self._run(self._data())
        self.source._set_target_id("hr.employee", 777, None)
        self.assertFalse(self.source.linked_here("hr.employee", [777, "Left out"]))
        self.assertEqual(self.source._make_result("x", 0, 0)["error"], "")

    def test_an_older_system_without_these_things_gets_no_lines(self):
        """Nothing kept over there is not a step that went wrong."""
        data = self._data()
        del data["hr.job"]
        for department in data["hr.department"]:
            del department["manager_id"]
        for person in data["hr.employee"]:
            for name in ("job_id", "parent_id", "coach_id", "leave_manager_id"):
                del person[name]
        lines = self._run(data)

        self.assertTrue(self.here("hr.employee", WORKER))
        for line in (LINKS, MANAGERS, "hr.job", "import jobs"):
            self.assertNotIn(line, lines)

    def test_nobody_holds_a_card_so_nobody_comes(self):
        data = self._data()
        data["hr.rfid.card"] = []
        lines = self._run(data, import_all_employees=False)

        self.assertFalse(self.here("hr.employee", WORKER))
        self.assertEqual(lines["hr.employee"]["source_count"], 0)
        self.assertNotIn(LINKS, lines)
        self.assertNotIn("link employees", lines)
        self.assertNotIn(PLACE, lines)
        self.assertNotIn("place employees", lines)

    def test_a_link_the_system_refuses_is_said_and_the_rest_come(self):
        """One manager refused costs that person the manager and nobody else."""
        data = self._data()
        data["hr.employee"][2]["parent_id"] = [BOSS, "Boss"]
        Employee = type(self.env["hr.employee"])
        write = Employee.write

        def refuse_the_worker(employees, vals):
            if "parent_id" in vals and employees.name == "Worker":
                # pylint: disable=translation-required
                raise ValidationError("This manager is not possible")
            return write(employees, vals)

        with patch.object(Employee, "write", refuse_the_worker):
            lines = self._run(data)

        worker = self.here("hr.employee", WORKER)
        self.assertFalse(worker.parent_id)
        self.assertEqual(worker.job_id, self.here("hr.job", JOB))
        self.assertEqual(
            self.here("hr.employee", COACH).parent_id, self.here("hr.employee", BOSS)
        )
        self.assertEqual(lines[LINKS]["status"], "partial")
        self.assertIn("This manager is not possible", lines[LINKS]["error"])

    # ── the jobs ──────────────────────────────────────────────

    def test_a_job_arrives_with_its_department_and_nobody_as_recruiter(self):
        self._run(self._data())

        job = self.here("hr.job", JOB)
        self.assertEqual(job.company_id, self.company)
        self.assertEqual(job.department_id, self.here("hr.department", DEPARTMENT))
        self.assertIn("Fits.", job.description)
        self.assertFalse(
            job.recruiter_id, "whoever ran the transfer became the recruiter"
        )

    def test_a_job_already_kept_here_is_not_merged_by_name(self):
        """The same job made here by hand: said, and people come without it."""
        for department in (True, False):
            with self.subTest(in_a_department=department):
                data = self._data()
                self._run(dict(data, **{"hr.job": [], "hr.employee": []}))
                if not department:
                    data["hr.job"][0].update(id=JOB + 1, department_id=False)
                    data["hr.employee"][0]["job_id"] = [JOB + 1, "Fitter"]
                mine = self.env["hr.job"].create(
                    {
                        "name": "Fitter",
                        "company_id": self.company.id,
                        "department_id": department
                        and self.here("hr.department", DEPARTMENT).id,
                    }
                )
                data["hr.employee"][0]["id"] = WORKER + 50 + department
                lines = self._run(data)

                worker = self.here("hr.employee", WORKER + 50 + department)
                self.assertTrue(worker)
                self.assertFalse(worker.job_id)
                self.assertIn('"Fitter"', lines["hr.job"]["error"])
                self.assertEqual(lines["hr.job"]["status"], "partial")
                self.assertEqual(
                    self.env["hr.job"].search([("company_id", "=", self.company.id)]),
                    mine,
                )
                self.assertIn("1 link(s)", lines[LINKS]["error"])
                mine.unlink()

    def test_two_jobs_of_one_name_over_there_both_come(self):
        """NEGATIVE: the job this transfer brought is not "already kept here"."""
        data = self._data()
        data["hr.job"][0]["department_id"] = False
        data["hr.job"].append(dict(data["hr.job"][0], id=JOB + 1))
        lines = self._run(data)

        self.assertEqual(lines["hr.job"]["imported_count"], 2)
        self.assertEqual(
            (lines["hr.job"]["status"], lines["hr.job"]["error"]), ("done", "")
        )
        self.assertNotEqual(self.here("hr.job", JOB), self.here("hr.job", JOB + 1))

    def test_two_jobs_the_database_takes_for_one(self):
        """One name twice in one department: the second is refused and said."""
        data = self._data()
        data["hr.job"].append(dict(data["hr.job"][0], id=JOB + 1))
        with mute_logger("odoo.sql_db"):
            lines = self._run(data)

        line = lines["hr.job"]
        self.assertEqual((line["imported_count"], line["skipped_count"]), (1, 1))
        self.assertEqual(line["status"], "partial")
        self.assertTrue(line["error"])

    def test_a_job_renamed_here_keeps_its_name(self):
        self._run(self._data())
        job = self.here("hr.job", JOB)
        job.name = "Renamed here"

        lines = self._run(self._data())

        self.assertEqual(job.name, "Renamed here")
        self.assertEqual(
            (lines["hr.job"]["imported_count"], lines["hr.job"]["linked_count"]), (0, 1)
        )

    def test_jobs_that_cannot_be_read_do_not_keep_the_people_away(self):
        """An account over there that is not allowed to see the jobs."""
        read = _StubbedSource._search_read

        def refuse_jobs(source, model, *args, **kwargs):
            if model == "hr.job":
                raise RuntimeError("not allowed to read jobs")
            return read(source, model, *args, **kwargs)

        with patch.object(_StubbedSource, "_search_read", refuse_jobs):
            lines = self._run(self._data())

        worker = self.here("hr.employee", WORKER)
        self.assertEqual(worker.parent_id, self.here("hr.employee", BOSS))
        self.assertEqual(lines["import jobs"]["status"], "error")
        self.assertIn("not allowed to read jobs", lines["import jobs"]["error"])

    def test_only_card_holders_come_and_a_link_to_the_others_is_counted(self):
        """The default choice: people without cards stay behind."""
        data = self._data()
        data["hr.rfid.card"] = [
            {
                "id": 1,
                "number": "0000880001",
                "company_id": self.there,
                "active": True,
                "employee_id": [WORKER, "Worker"],
                "contact_id": False,
            }
        ]
        lines = self._run(data, import_all_employees=False)

        worker = self.here("hr.employee", WORKER)
        self.assertFalse(self.here("hr.employee", BOSS))
        self.assertEqual(worker.job_id, self.here("hr.job", JOB))
        self.assertFalse(worker.parent_id)
        self.assertFalse(self.here("hr.department", DEPARTMENT).manager_id)
        # The manager and the coach. The users of a company all come, with or
        # without a card, so the approver is here.
        self.assertIn("2 link(s)", lines[LINKS]["error"])
        self.assertEqual(worker.leave_manager_id, self.here("res.users", APPROVER_USER))
        self.assertEqual(lines[LINKS]["status"], "partial")

    def test_the_links_wait_until_everybody_has_been_read(self):
        """A big company comes in several passes; the manager in the last one."""
        data = self._data()
        data["hr.job"], data["hr.department"][0]["manager_id"] = [], False
        source = _StubbedSource(
            self.env, data, {101: self.company.id}, dict(OPTIONS, import_users=True)
        )
        source.time_is_up = lambda: True
        first = PeopleImporter(source).run(None)
        self.assertTrue(source.stopped_early)
        self.assertNotIn(LINKS, [line["model"] for line in first])

        source.time_is_up, source.stopped_early = None, False
        last = PeopleImporter(source).run(None)
        self.assertIn(LINKS, [line["model"] for line in last])
        self.source = source
        self.assertEqual(
            self.here("hr.employee", WORKER).parent_id, self.here("hr.employee", BOSS)
        )

    # ── a second run ──────────────────────────────────────────

    def test_a_second_run_completes_people_an_older_transfer_left_bare(self):
        """People brought before this was carried get it from the next run."""
        bare = self._data(
            {
                "job_id": False,
                "parent_id": False,
                "coach_id": False,
                "leave_manager_id": False,
            }
        )
        bare["hr.department"][0]["manager_id"] = False
        self._run(bare)
        self.assertFalse(self.here("hr.employee", WORKER).parent_id)

        lines = self._run(self._data())

        worker = self.here("hr.employee", WORKER)
        self.assertEqual(worker.job_id, self.here("hr.job", JOB))
        self.assertEqual(worker.parent_id, self.here("hr.employee", BOSS))
        self.assertEqual(worker.coach_id, self.here("hr.employee", COACH))
        self.assertEqual(worker.leave_manager_id, self.here("res.users", APPROVER_USER))
        self.assertEqual(
            self.here("hr.department", DEPARTMENT).manager_id,
            self.here("hr.employee", BOSS),
        )
        self.assertEqual(lines[LINKS]["imported_count"], 1)

    def test_users_ticked_only_later_find_their_people(self):
        """The first transfer came without users, as it does by default."""
        first = self._run(self._data(), import_users=False)
        worker = self.here("hr.employee", WORKER)
        boss = self.here("hr.employee", BOSS)
        self.assertFalse(boss.user_id)
        self.assertEqual(first[PLACE]["status"], "done")
        self.assertIn('"Create users" was not ticked', first[PLACE]["error"])
        self.assertIn("2 person(s)", first[PLACE]["error"])
        boss.write({"work_email": "boss@site.example.com", "work_phone": "0123"})

        lines = self._run(self._data())

        self.assertEqual(boss.user_id, self.here("res.users", BOSS_USER))
        self.assertEqual(
            self.here("hr.employee", COACH).user_id,
            self.here("res.users", APPROVER_USER),
        )
        self.assertEqual(worker.leave_manager_id, self.here("res.users", APPROVER_USER))
        self.assertEqual(
            (boss.work_email, boss.work_phone),
            ("boss@site.example.com", "0123"),
            "the contact of the user replaced what was kept here",
        )
        self.assertEqual(lines[PLACE]["imported_count"], 2)
        self.assertEqual((lines[PLACE]["status"], lines[PLACE]["error"]), ("done", ""))

    def test_an_approver_without_a_user_is_a_remark_when_users_were_not_asked(self):
        """NEGATIVE: what nobody ticked is not a transfer that came in part."""
        line = self._run(
            self._data({"job_id": False, "parent_id": False, "coach_id": False}),
            import_users=False,
        )[LINKS]

        self.assertEqual(line["status"], "done")
        self.assertIn("1 person(s) have an approver", line["error"])
        self.assertIn('"Create users" was not ticked', line["error"])
        self.assertEqual((line["skipped_count"], line["linked_count"]), (0, 1))

    def test_one_user_belongs_to_one_person(self):
        """The user is already somebody else's here: said, not taken over."""
        self._run(self._data(), import_users=False)
        self._run(self._data(), import_users=True)
        user = self.here("res.users", BOSS_USER)
        boss = self.here("hr.employee", BOSS)
        boss.user_id = False
        self.env.flush_all()
        other = self.env["hr.employee"].create(
            {"name": "Somebody else", "company_id": self.company.id, "user_id": user.id}
        )

        line = self._run(self._data())[PLACE]

        self.assertFalse(boss.user_id)
        self.assertEqual(other.user_id, user)
        self.assertEqual(line["status"], "partial")
        self.assertIn("1 person(s) stay without a user", line["error"])
        self.assertIn("Boss", line["error"])

    def test_two_people_with_one_user_over_there(self):
        """The older systems allow it: the first one gets the user."""
        data = self._data()
        data["hr.employee"][2]["user_id"] = [BOSS_USER, "boss"]
        for _run in range(2):
            line = self._run(data)[PLACE]

            self.assertEqual(
                self.here("hr.employee", BOSS).user_id,
                self.here("res.users", BOSS_USER),
            )
            self.assertFalse(self.here("hr.employee", COACH).user_id)
            self.assertIn("Coach", line["error"])
            self.assertNotIn("Boss", line["error"])

    def _two_with_one_user_here_already(self):
        data = self._data()
        data["hr.employee"][2]["user_id"] = [BOSS_USER, "boss"]
        self._run(data, import_users=False)
        return data

    def test_two_people_already_here_with_one_user_over_there(self):
        """The first gets the user, the second is named - nothing is refused."""
        line = self._run(self._two_with_one_user_here_already())[PLACE]

        user = self.here("res.users", BOSS_USER)
        self.assertEqual(self.here("hr.employee", BOSS).user_id, user)
        self.assertFalse(self.here("hr.employee", COACH).user_id)
        self.assertIn("1 person(s) stay without a user", line["error"])
        self.assertIn("Coach", line["error"])
        self.assertNotIn("Boss", line["error"])

    def test_a_user_refused_for_one_person_is_free_for_the_next(self):
        data = self._two_with_one_user_here_already()
        write = PeopleImporter._write_links

        def refuse_the_boss(importer, record, vals):
            if vals.get("user_id") and record.name == "Boss":
                return False
            return write(importer, record, vals)

        with patch.object(PeopleImporter, "_write_links", refuse_the_boss):
            line = self._run(data)[PLACE]

        self.assertEqual(
            self.here("hr.employee", COACH).user_id, self.here("res.users", BOSS_USER)
        )
        self.assertEqual(line["status"], "partial")

    def test_a_department_that_is_not_here_is_counted(self):
        for _run in range(2):
            line = self._run(self._data({"department_id": [999, "Elsewhere"]}))[PLACE]

            self.assertFalse(self.here("hr.employee", WORKER).department_id)
            self.assertEqual((line["imported_count"], line["skipped_count"]), (0, 1))
            self.assertEqual(line["status"], "partial")

    def test_a_user_chosen_here_stays(self):
        self._run(self._data())
        boss = self.here("hr.employee", BOSS)
        chosen = self.env["res.users"].create(
            {
                "name": "Chosen",
                "login": "place.chosen@example.com",
                "company_id": self.company.id,
                "company_ids": [(6, 0, self.company.ids)],
            }
        )
        boss.user_id = chosen

        line = self._run(self._data())[PLACE]

        self.assertEqual(boss.user_id, chosen)
        self.assertEqual((line["status"], line["error"]), ("done", ""))

    def test_an_empty_department_is_filled_and_opens_no_door(self):
        """Who may open what comes from the other system, not from this."""
        self._run(self._data())
        worker = self.here("hr.employee", WORKER)
        department = self.here("hr.department", DEPARTMENT)
        group = self.env["hr.rfid.access.group"].create(
            {"name": "Of the department", "company_id": self.company.id}
        )
        worker.department_id = False
        department.hr_rfid_allowed_access_groups = [(4, group.id)]
        department.hr_rfid_default_access_group = group

        line = self._run(self._data())[PLACE]

        self.assertEqual(worker.department_id, department)
        self.assertFalse(worker.hr_rfid_access_group_ids, "a door was opened")
        self.assertEqual(line["imported_count"], 1)

    def test_a_department_chosen_here_stays(self):
        self._run(self._data())
        worker = self.here("hr.employee", WORKER)
        chosen = self.env["hr.department"].create(
            {"name": "Chosen here", "company_id": self.company.id}
        )
        worker.department_id = chosen

        self._run(self._data())

        self.assertEqual(worker.department_id, chosen)

    def test_a_department_that_did_not_come_leaves_no_manager_uncounted(self):
        """The line is about every department over there, not only those here."""
        data = self._data()
        data["hr.department"].append(
            self.department(OTHER_DEPARTMENT, "Lost", manager_id=[BOSS, "Boss"])
        )
        load = _StubbedSource._load_records

        def lose_one(source, model, data_list):
            if model == "hr.department" and data_list[0]["values"]["name"] == "Lost":
                return source.env[model]
            return load(source, model, data_list)

        with patch.object(_StubbedSource, "_load_records", lose_one):
            line = self._run(data)[MANAGERS]

        self.assertEqual(
            (line["source_count"], line["imported_count"], line["skipped_count"]),
            (2, 1, 1),
        )
        self.assertEqual(line["status"], "partial")

    def test_a_second_run_keeps_what_was_set_here(self):
        """Somebody put another manager, coach, approver and job here."""
        self._run(self._data())
        worker = self.here("hr.employee", WORKER)
        department = self.here("hr.department", DEPARTMENT)
        coach = self.here("hr.employee", COACH)
        boss = self.here("hr.employee", BOSS)
        job = self.env["hr.job"].create(
            {"name": "Chosen here", "company_id": self.company.id}
        )
        department.manager_id = coach
        worker.write(
            {
                "job_id": job.id,
                "parent_id": coach.id,
                "coach_id": boss.id,
                "leave_manager_id": boss.user_id.id,
            }
        )

        lines = self._run(self._data())

        self.assertEqual(department.manager_id, coach)
        self.assertEqual(worker.job_id, job)
        self.assertEqual(worker.parent_id, coach)
        self.assertEqual(worker.coach_id, boss)
        self.assertEqual(worker.leave_manager_id, boss.user_id)
        self.assertEqual(
            (lines[LINKS]["imported_count"], lines[LINKS]["linked_count"]), (0, 1)
        )
        self.assertEqual(lines[LINKS]["skipped_count"], 0)

    def test_filling_the_manager_leaves_the_coach_chosen_here(self):
        """One is empty, the others were chosen here: only the empty one moves."""
        self._run(self._data())
        worker = self.here("hr.employee", WORKER)
        boss = self.here("hr.employee", BOSS)
        worker.write(
            {
                "parent_id": False,
                "coach_id": boss.id,
                "leave_manager_id": boss.user_id.id,
            }
        )

        self._run(self._data())

        self.assertEqual(worker.parent_id, boss)
        self.assertEqual(worker.coach_id, boss)
        self.assertEqual(worker.leave_manager_id, boss.user_id)

    def test_filling_the_department_manager_moves_nobody(self):
        """NEGATIVE: Odoo hands a new department manager to its people."""
        self._run(self._data({"parent_id": False, "coach_id": False}))
        department = self.here("hr.department", DEPARTMENT)
        department.with_context(rfid_import_keep_managers=True).manager_id = False
        added_here = self.env["hr.employee"].create(
            {
                "name": "Added here",
                "company_id": self.company.id,
                "department_id": department.id,
            }
        )
        added_here.parent_id = False

        self._run(self._data({"parent_id": False, "coach_id": False}))

        self.assertEqual(department.manager_id, self.here("hr.employee", BOSS))
        self.assertFalse(added_here.parent_id)

    def test_a_department_manager_changed_by_hand_still_moves_its_people(self):
        """NEGATIVE: what Odoo does for a person on the screen is unchanged."""
        self._run(self._data({"parent_id": False, "coach_id": False}))
        department = self.here("hr.department", DEPARTMENT)
        worker = self.here("hr.employee", WORKER)
        worker.parent_id = department.manager_id

        department.manager_id = self.here("hr.employee", COACH)

        self.assertEqual(worker.parent_id, self.here("hr.employee", COACH))

    # ── the tolerances of a department ────────────────────────

    def _tolerances(self, department):
        return {name: round(department[name], 2) for name in TOLERANCES}

    def _with_tolerances(self, **values):
        department = self.department(DEPARTMENT, "Assembly", **values)
        return {"hr.department": [department], "hr.employee": [], "hr.job": []}

    def _needs_tolerances(self):
        if "ignore_late_time" not in self.env["hr.department"]._fields:
            self.skipTest("late arrivals are not part of this installation")

    def test_a_department_arrives_with_its_tolerances_zero_included(self):
        self._needs_tolerances()
        self._run(self._with_tolerances(**TOLERANCES))

        self.assertEqual(
            self._tolerances(self.here("hr.department", DEPARTMENT)), TOLERANCES
        )

    def test_a_second_run_gives_an_untouched_department_its_tolerances(self):
        self._needs_tolerances()
        self._run(self._with_tolerances())
        department = self.here("hr.department", DEPARTMENT)
        self.assertNotEqual(self._tolerances(department), TOLERANCES)

        lines = self._run(self._with_tolerances(**TOLERANCES))

        self.assertEqual(self._tolerances(department), TOLERANCES)
        self.assertIn("1 department(s)", lines["hr.department"]["error"])
        again = self._run(self._with_tolerances(**TOLERANCES))
        self.assertEqual(again["hr.department"]["error"], "")

    def test_one_tolerance_changed_here_keeps_all_five(self):
        """NEGATIVE: a department somebody has set up here is theirs."""
        self._needs_tolerances()
        self._run(self._with_tolerances())
        department = self.here("hr.department", DEPARTMENT)
        department.ignore_late_time = 0.0
        chosen = self._tolerances(department)

        line = self._run(self._with_tolerances(**TOLERANCES))["hr.department"]

        self.assertEqual(self._tolerances(department), chosen)
        self.assertIn("1 department(s) keep the lateness", line["error"])
        self.assertIn("Assembly", line["error"])
        same = self._run(self._with_tolerances(**chosen))["hr.department"]
        self.assertEqual(same["error"], "", "nothing differs any more")
