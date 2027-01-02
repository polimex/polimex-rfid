"""What the transfer could not bring is written in the summary, with names.

- a balance that cannot be approved here is not counted as brought, is named,
  and is approved by a later transfer once that is possible;
- a step that takes many passes says at the end everything it had to say, not
  only what the last pass saw;
- a detail or a whole kind of data the account over there may not see is told
  apart from one the other system does not keep;
- a problem of the moment is not written down as a refusal.
"""

import xmlrpc.client
from unittest.mock import patch

from psycopg2.errors import SerializationFailure

from odoo.exceptions import UserError, ValidationError
from odoo.tests.common import tagged
from odoo.tools import mute_logger

from ..models.importers.base_importer import BaseImporter
from ..models.importers.leave_importer import LeaveImporter
from .common import TransferCase
from .test_second_run_changes_nothing import _StubbedSource

ALLOCATIONS, LEAVES = "hr.leave.allocation", "hr.leave"
TOLERANCES = (
    "ignore_early_come_time",
    "ignore_late_time",
    "ignore_early_leave_time",
    "ignore_overtime",
    "ignore_extra_time",
)
BASE_LOGGER = "odoo.addons.hr_rfid_odoo_import.models.importers.base_importer"


class _GuardedRpc:
    """Answers questions about fields and models the way a real Odoo does.

    A field the account may not see is left out of the list of fields; asked
    for by name it is refused with code 4, while one that does not exist is an
    ordinary failure (code 1).
    """

    def __init__(self, data, hidden_fields, hidden_models):
        self.data = data
        self.hidden_fields = hidden_fields
        self.hidden_models = hidden_models
        self.asked = []

    def execute_kw(self, _db, _uid, _pwd, model, method, _args, kwargs=None):
        if model in self.hidden_models:
            raise xmlrpc.client.Fault(4, "nicht erlaubt")
        if model not in self.data and method == "fields_get":
            return {}
        if model not in self.data:
            raise xmlrpc.client.Fault(1, "KeyError")
        names = {name for record in self.data[model] for name in record}
        hidden = self.hidden_fields.get(model, set())
        if method == "fields_get":
            return {name: {"store": True} for name in names - hidden}
        if method == "search_count":
            return len(self.data[model])
        if method == "search_read":
            for name in kwargs["fields"]:
                self.asked.append((model, name))
                if name in hidden:
                    raise xmlrpc.client.Fault(4, "nicht erlaubt")
                if name not in names:
                    raise xmlrpc.client.Fault(1, "ValueError")
            return []
        raise AssertionError("unexpected question %r" % method)


class _GuardedSource(_StubbedSource):
    """The invented system, asked through the real questions about its fields."""

    hidden_fields = {}
    hidden_models = ()

    def __init__(self, env, data, company_map, options):
        super().__init__(env, data, company_map, options)
        self.rpc_models = _GuardedRpc(data, self.hidden_fields, self.hidden_models)

    _has_model = BaseImporter._has_model
    _has_field = BaseImporter._has_field
    _get_source_fields = BaseImporter._get_source_fields
    _can_read_fields = BaseImporter._can_read_fields


@tagged("post_install", "-at_install", "rfid_odoo_import", "rfid_import_said")
class TestWhatDidNotComeIsSaid(TransferCase):
    # ── balances and absences ─────────────────────────────────

    def _time_off(self, people=1, one_by_one=False, **allocation):
        if ALLOCATIONS not in self.env:
            self.skipTest("time off is not part of this installation")
        numbers = range(people)
        data = {
            "hr.employee": [self.person(100 + n, "Holder %s" % n) for n in numbers],
            "res.partner": [],
            "hr.leave.type": [
                {
                    "id": 11,
                    "name": "Said Leave",
                    "active": True,
                    "requires_allocation": "yes",
                    "company_id": self.there,
                }
            ],
            ALLOCATIONS: [
                dict(
                    {
                        "id": 21 + n,
                        "employee_id": [100 + n, "p"],
                        "holiday_status_id": [11, "l"],
                        "state": "validate",
                        "name": "Yearly",
                        "number_of_days": 20.0,
                        "date_from": "2026-01-01",
                    },
                    **allocation,
                )
                for n in numbers
            ],
            LEAVES: [],
        }
        return self.transfer(data, one_by_one=one_by_one, import_leaves=True)

    def _refusing_approval(self, error, names=None):
        """This system refuses to approve balances (of the people named)."""
        if ALLOCATIONS not in self.env:
            self.skipTest("time off is not part of this installation")
        Allocation = type(self.env[ALLOCATIONS])
        write = Allocation.write

        def refuse(allocations, vals):
            if vals.get("state") == "validate" and (
                names is None or allocations.employee_id.name in names
            ):
                raise error
            return write(allocations, vals)

        return patch.object(Allocation, "write", refuse)

    # pylint: disable=translation-required
    REFUSAL = ValidationError("This balance is not possible")

    def test_a_balance_that_cannot_be_approved_is_named_not_counted(self):
        with self._refusing_approval(self.REFUSAL, names=("Holder 1",)):
            line = self._time_off(people=2)[ALLOCATIONS]

        self.assertEqual(self.here(ALLOCATIONS, 21).state, "validate")
        self.assertEqual(self.here(ALLOCATIONS, 22).state, "confirm")
        self.assertEqual((line["imported_count"], line["skipped_count"]), (1, 1))
        self.assertEqual(line["status"], "partial")
        self.assertIn("1 balance(s) could not be approved", line["error"])
        self.assertIn("Holder 1", line["error"])
        self.assertIn("This balance is not possible", line["error"])
        self.assertNotIn("Holder 0", line["error"])

    def test_a_later_transfer_approves_it(self):
        with self._refusing_approval(self.REFUSAL):
            self._time_off()

        line = self._time_off()[ALLOCATIONS]

        self.assertEqual(self.here(ALLOCATIONS, 21).state, "validate")
        self.assertEqual((line["status"], line["error"]), ("done", ""))
        self.assertEqual(line["linked_count"], 1)

    def test_it_is_said_again_while_it_is_still_refused(self):
        with self._refusing_approval(self.REFUSAL):
            self._time_off()
            line = self._time_off()[ALLOCATIONS]

        self.assertIn("Holder 0", line["error"])
        self.assertEqual((line["linked_count"], line["skipped_count"]), (0, 1))

    def test_a_balance_refused_here_by_a_person_stays_refused(self):
        """NEGATIVE: only one still waiting is approved."""
        self._time_off()
        balance = self.here(ALLOCATIONS, 21)
        balance.with_context(leave_skip_state_check=True).state = "refuse"

        line = self._time_off()[ALLOCATIONS]

        self.assertEqual(balance.state, "refuse")
        self.assertEqual(line["linked_count"], 1)

    def test_a_problem_of_the_moment_is_not_a_refusal(self):
        """The row was busy: that stops the step, nobody is named for it."""
        with (
            self._refusing_approval(SerializationFailure("could not serialize")),
            mute_logger("odoo.addons.hr_rfid_odoo_import.models.importers.phase"),
        ):
            lines = self._time_off()

        self.assertNotIn(ALLOCATIONS, lines)
        self.assertEqual(lines["import allocations"]["status"], "error")
        self.assertFalse(self.here(ALLOCATIONS, 21))

    # ── a step that takes many passes ─────────────────────────

    def test_every_pass_is_in_the_last_line(self):
        """Three balances, one record a pass: each with something to say."""
        with self._refusing_approval(self.REFUSAL):
            line = self._time_off(
                people=3, one_by_one=True, approver_id=[999, "elsewhere"]
            )[ALLOCATIONS]

        self.assertGreater(self.passes, 3)
        self.assertEqual((line["source_count"], line["skipped_count"]), (3, 3))
        self.assertIn("3 balance(s) could not be approved", line["error"])
        for name in ("Holder 0", "Holder 1", "Holder 2"):
            self.assertIn(name, line["error"])
        self.assertIn("3 approval(s) were given over there", line["error"])

    def test_the_approvers_filled_in_earlier_passes_are_counted(self):
        self._time_off(people=3)
        for n in range(3):
            self.here(ALLOCATIONS, 21 + n).approver_id = False

        line = self._time_off(people=3, one_by_one=True, approver_id=[100, "Holder 0"])[
            ALLOCATIONS
        ]

        self.assertIn("3 balance(s) that were here already", line["error"])

    def test_absences_of_every_pass_are_counted(self):
        if LEAVES not in self.env:
            self.skipTest("time off is not part of this installation")
        absences = [
            {
                "id": 31 + n,
                "employee_id": [100, "p"],
                "holiday_status_id": [11, "l"],
                "state": "validate",
                "date_from": "2026-03-0%s 07:00:00" % day,
                "date_to": "2026-03-0%s 15:00:00" % day,
                "request_date_from": "2026-03-0%s" % day,
                "request_date_to": "2026-03-0%s" % day,
                "number_of_days": 1.0,
                "first_approver_id": [999, "elsewhere"],
            }
            for n, day in enumerate((3, 4, 5))
        ]
        data = {
            "hr.employee": [self.person(100, "Holder")],
            "res.partner": [],
            "hr.leave.type": [
                {
                    "id": 11,
                    "name": "Said Leave",
                    "active": True,
                    "requires_allocation": "yes",
                    "company_id": self.there,
                }
            ],
            ALLOCATIONS: [],
            LEAVES: absences,
        }
        line = self.transfer(data, one_by_one=True, import_leaves=True)[LEAVES]

        self.assertEqual(line["imported_count"], 3)
        self.assertIn("3 approval(s) were given over there", line["error"])
        self.assertIn("3 absence(s) approved on the other system", line["error"])

    def _one_absence(self, counted=True):
        absence = {
            "id": 31,
            "employee_id": [100, "Holder"],
            "holiday_status_id": [11, "l"],
            "state": "validate",
            "date_from": "2026-03-03 07:00:00",
            "date_to": "2026-03-03 15:00:00",
            "request_date_from": "2026-03-03",
            "request_date_to": "2026-03-03",
            "number_of_days": 1.0,
        }
        data = {
            "hr.employee": [self.person(100, "Holder")],
            "res.partner": [],
            "hr.leave.type": [
                {
                    "id": 11,
                    "name": "Said Leave",
                    "active": True,
                    "requires_allocation": "no",
                    "company_id": self.there,
                }
            ],
            ALLOCATIONS: [],
            LEAVES: [absence],
        }
        with patch.object(LeaveImporter, "_as_counted_there", return_value=counted):
            return self.transfer(data, import_leaves=True)[LEAVES]

    def test_an_absence_with_nothing_to_say_says_nothing(self):
        if LEAVES not in self.env:
            self.skipTest("time off is not part of this installation")
        line = self._one_absence()
        self.assertEqual((line["status"], line["error"]), ("done", ""))

    def test_an_absence_counted_otherwise_here_is_said(self):
        if LEAVES not in self.env:
            self.skipTest("time off is not part of this installation")
        line = self._one_absence(counted=False)
        self.assertIn("1 approved absence(s) could not be given", line["error"])

    # ── what the account over there may not see ───────────────

    def _guarded(self, fields=None, models=(), one_by_one=False, **data):
        source = type(
            "Guarded",
            (_GuardedSource,),
            {"hidden_fields": fields or {}, "hidden_models": models},
        )
        department = dict(
            self.department(10, "Assembly"), **dict.fromkeys(TOLERANCES, 0.5)
        )
        worker = self.person(100, "Worker", department_id=[10, "Assembly"])
        base = {
            "hr.department": [department],
            "hr.job": [
                {
                    "id": 400,
                    "name": "Fitter",
                    "company_id": self.there,
                    "department_id": False,
                }
            ],
            "hr.employee": [worker],
            "res.partner": [],
        }
        with (
            patch.object(type(self), "Source", source),
            mute_logger(BASE_LOGGER),
        ):
            return self.transfer(dict(base, **data), one_by_one=one_by_one)

    def _refused(self, model):
        """What the summary says about data it was not allowed to see."""
        return self.run_record.log_ids.filtered(
            lambda line: line.phase == "fields" and line.model == model
        )

    def test_tolerances_the_account_may_not_see_are_said(self):
        if TOLERANCES[0] not in self.env["hr.department"]._fields:
            self.skipTest("late arrivals are not part of this installation")
        self._guarded(fields={"hr.department": set(TOLERANCES)})

        line = self._refused("hr.department")
        self.assertEqual(len(line), 1)
        self.assertEqual(line.status, "partial")
        for name in TOLERANCES:
            self.assertIn(name, line.error_message)
        self.assertTrue(self.here("hr.department", 10))

    def test_an_optional_detail_of_a_person_is_said_too(self):
        """Not only the tolerances: any detail a step asks for by name."""
        self._guarded(fields={"hr.employee": {"job_title", "parent_id"}})

        self.assertIn("job_title", self._refused("hr.employee").error_message)
        self.assertIn("parent_id", self._refused("hr.employee").error_message)

    def test_a_detail_the_other_system_does_not_keep_is_not_said(self):
        """NEGATIVE: an older system lacks many of them, that is no refusal."""
        self._guarded()

        self.assertFalse(
            self.run_record.log_ids.filtered(lambda line: line.phase == "fields")
        )

    def test_a_kind_of_data_the_account_may_not_see_is_said(self):
        lines = self._guarded(models=("hr.job",))

        self.assertTrue(self.here("hr.employee", 100))
        self.assertNotIn("hr.job", {m for m in lines if lines[m]["imported_count"]})
        refused = self._refused("hr.job")
        self.assertEqual(refused.status, "partial")
        self.assertIn("not allowed to see this kind of data", refused.error_message)

    def test_a_kind_of_data_it_does_not_keep_is_not_said(self):
        """NEGATIVE: told apart from one that is refused."""
        self._guarded()
        self.assertFalse(self._refused("hr.rfid.zone"))
        self.assertFalse(self._refused("cctv.camera"))

    def test_what_was_refused_in_an_early_pass_is_in_the_end(self):
        """The departments are done long before the last pass."""
        source = type(
            "Guarded",
            (_GuardedSource,),
            {
                "hidden_fields": {"hr.department": {"color", *TOLERANCES}},
                "hidden_models": ("hr.rfid.workcode",),
            },
        )
        department = dict(
            self.department(10, "Assembly"), **dict.fromkeys(TOLERANCES, 0.5)
        )
        with (
            patch.object(type(self), "Source", source),
            mute_logger(BASE_LOGGER),
        ):
            self.transfer(
                {
                    "hr.department": [department],
                    "hr.employee": [self.person(100, "A"), self.person(101, "B")],
                    "res.partner": [],
                },
                one_by_one=True,
            )

        self.assertGreater(self.passes, 3)
        self.assertTrue(self._refused("hr.rfid.workcode"))
        if TOLERANCES[0] in self.env["hr.department"]._fields:
            self.assertIn(TOLERANCES[0], self._refused("hr.department").error_message)

    def test_a_field_is_asked_about_once_in_a_transfer(self):
        """A big transfer takes hundreds of passes; each question costs time."""
        asked = []
        ask = _GuardedSource._is_refused

        def count(source, model, names):
            asked.append((model, *names))
            return ask(source, model, names)

        with patch.object(_GuardedSource, "_is_refused", count):
            self._guarded(fields={"hr.employee": {"job_title"}}, one_by_one=True)

        self.assertGreater(self.passes, 3)
        self.assertEqual(asked.count(("hr.employee", "job_title")), 1)
        self.assertEqual(asked.count(("hr.employee", "id")), 1)
        self.assertNotIn(("hr.employee", "name"), asked, "that one was read")
        self.assertNotIn(("hr.employee", "department_id"), asked)
        self.assertIn("job_title", self._refused("hr.employee").error_message)

    def test_a_lost_connection_while_asking_undoes_nothing(self):
        """What the phase brought stays, and the question is asked again."""
        ask = _GuardedSource._is_refused
        lost = []

        def lose_the_first(source, model, names):
            if model == "hr.employee" and not lost:
                lost.append(names)
                raise ConnectionResetError("gone")
            return ask(source, model, names)

        with patch.object(_GuardedSource, "_is_refused", lose_the_first):
            self._guarded(fields={"hr.employee": {"job_title"}})

        self.assertTrue(lost)
        self.assertTrue(self.here("hr.employee", 100))
        self.assertIn("job_title", self._refused("hr.employee").error_message)

    # ── undone work leaves nothing behind ─────────────────────

    def test_a_step_that_was_undone_leaves_no_links_to_what_it_made(self):
        """The users are undone; the people must come without them."""
        data = {
            "hr.employee": [
                self.person(100, "One", user_id=[300, "u"]),
                self.person(101, "Two", user_id=[301, "v"]),
            ],
            "res.users": [
                self.user(300, "undone.one@example.com"),
                self.user(301, "undone.two@example.com"),
            ],
            "res.partner": [],
            "ir.model.data": [],
        }
        load = _StubbedSource._load_records

        def fall_over(source, model, data_list):
            if model == "res.users" and "two" in data_list[0]["values"]["login"]:
                raise SerializationFailure("busy")
            return load(source, model, data_list)

        with (
            patch.object(_StubbedSource, "_load_records", fall_over),
            mute_logger("odoo.addons.hr_rfid_odoo_import.models.importers.phase"),
        ):
            lines = self.transfer(data, import_users=True)

        self.assertEqual(lines["import users"]["status"], "error")
        self.assertFalse(self.here("res.users", 300))
        self.assertTrue(self.here("hr.employee", 100))
        self.assertFalse(self.here("hr.employee", 100).user_id)

    def test_a_user_that_cannot_be_made_is_named(self):
        load = _StubbedSource._load_records

        def refuse(source, model, data_list):
            if model == "res.users":
                # pylint: disable=translation-required
                raise UserError("Not a good login")
            return load(source, model, data_list)

        with patch.object(_StubbedSource, "_load_records", refuse):
            lines = self.transfer(
                {
                    "hr.employee": [self.person(100, "One", user_id=[300, "u"])],
                    "res.users": [self.user(300, "refused.one@example.com")],
                    "res.partner": [],
                    "ir.model.data": [],
                },
                import_users=True,
            )

        self.assertIn("refused.one@example.com", lines["res.users"]["error"])
        self.assertIn("Not a good login", lines["res.users"]["error"])
        self.assertTrue(self.here("hr.employee", 100))
