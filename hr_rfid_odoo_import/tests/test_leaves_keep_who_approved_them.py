"""An absence comes across with who approved it and the kind of leave as it was.

The transfer brought the absences, but an approved one arrived with nobody as
its approver, and a kind of leave arrived with this system's defaults for
everything the transfer did not read: whether it is unpaid, whether it asks
for a document, who approves it, whether public holidays count in it.

What is promised:

- an approved absence says who approved it - the same person, as an employee
  here - and its second approver likewise;
- an approver who is not among the employees brought here is left empty, and
  the result says how many there were;
- an allocation says who approved it;
- a kind of leave keeps what it said under the same name on both sides;
- "public holidays are left out" over there arrives as "public holidays do
  not count" here - the same answer, asked the other way round;
- the Time Off Officer is 'officer' over there and 'hr' here;
- a word for "who approves" that this transfer does not know stops the
  transfer instead of becoming the default.
"""

from odoo.tests.common import TransactionCase, tagged

from ..models.importers.leave_importer import LeaveImporter
from .test_company_scope import _FakeSource

PERSON, APPROVER, SECOND, STRANGER = 71, 72, 73, 99


@tagged(
    "post_install",
    "-at_install",
    "rfid_odoo_import",
    "rfid_import_leaves",
    "rfid_import_leave_approvers",
)
class TestLeavesKeepWhoApprovedThem(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        if "hr.leave" not in cls.env:
            raise cls.skipTest(cls, "hr_holidays is not installed")
        cls.company = cls.env.company
        Employee = cls.env["hr.employee"]
        cls.person, cls.approver, cls.second = (
            Employee.create({"name": name, "company_id": cls.company.id})
            for name in ("Approved Person", "First Approver", "Second Approver")
        )

    def _importer(self, data):
        imp = _FakeSource(
            self.env,
            {901: self.company.id},
            {"import_leaves": True, "import_people": True},
            data,
        )
        for source_id, employee in (
            (PERSON, self.person),
            (APPROVER, self.approver),
            (SECOND, self.second),
        ):
            imp._set_target_id("hr.employee", source_id, employee.id)
        return imp

    def _data(self, leave_type=None, leave=None, allocation=None):
        return {
            "hr.leave.type": [
                dict(
                    {
                        "id": 11,
                        "name": "Carried Leave",
                        "active": True,
                        "requires_allocation": "no",
                    },
                    **(leave_type or {}),
                )
            ],
            "hr.leave.allocation": [allocation] if allocation else [],
            "hr.leave": [
                dict(
                    {
                        "id": 31,
                        "employee_id": PERSON,
                        "holiday_status_id": 11,
                        "state": "validate",
                        "date_from": "2026-07-01 06:00:00",
                        "date_to": "2026-07-03 15:00:00",
                        "request_date_from": "2026-07-01",
                        "request_date_to": "2026-07-03",
                        "number_of_days": 3.0,
                        "name": "Summer",
                    },
                    **(leave or {}),
                )
            ],
        }

    def _run(self, data):
        results = LeaveImporter(self._importer(data)).run(None)
        return results

    def _leave(self):
        return self.env["hr.leave"].search([("employee_id", "=", self.person.id)])

    def _type(self):
        return self.env["hr.work.entry.type"].search([("name", "=", "Carried Leave")])

    def _note_of(self, results, model):
        return " ".join(
            str(result.get("error") or "")
            for result in results
            if result.get("model") == model
        )

    def test_an_approved_absence_says_who_approved_it(self):
        self._run(
            self._data(
                leave={"first_approver_id": APPROVER, "second_approver_id": SECOND}
            )
        )

        leave = self._leave()
        self.assertEqual(leave.state, "validate")
        self.assertEqual(leave.first_approver_id, self.approver)
        self.assertEqual(leave.second_approver_id, self.second)

    def test_an_approved_absence_keeps_its_days_and_hours(self):
        """History is not counted again by the working schedule of this system.

        A Sunday worked by people on shifts is no working day of the default
        schedule here; counted again, the day off taken on it becomes zero.
        """
        self._run(
            self._data(
                leave={
                    "date_from": "2025-10-12 04:30:00",
                    "date_to": "2025-10-12 13:30:00",
                    "request_date_from": "2025-10-12",
                    "request_date_to": "2025-10-12",
                    "number_of_days": 1.0,
                }
            )
        )

        leave = self._leave()
        self.assertEqual(leave.number_of_days, 1.0)
        self.assertEqual(str(leave.date_from), "2025-10-12 04:30:00")
        self.assertEqual(str(leave.date_to), "2025-10-12 13:30:00")
        # ... and stays so when the record is read again from the database.
        self.env.flush_all()
        self.env.invalidate_all()
        self.assertEqual(leave.number_of_days, 1.0)
        self.assertEqual(str(leave.date_from), "2025-10-12 04:30:00")

    def test_an_absence_of_a_day_and_a_half_keeps_its_days(self):
        self._run(
            self._data(
                leave={
                    "date_from": "2026-07-01 06:00:00",
                    "date_to": "2026-07-02 10:00:00",
                    "request_date_from": "2026-07-01",
                    "request_date_to": "2026-07-02",
                    "number_of_days": 1.5,
                }
            )
        )

        self.assertEqual(self._leave().number_of_days, 1.5)

    def test_an_approver_who_was_not_brought_is_left_empty_and_counted(self):
        """NEGATIVE: nobody is better than another name."""
        results = self._run(self._data(leave={"first_approver_id": STRANGER}))

        leave = self._leave()
        self.assertEqual(len(leave), 1)
        self.assertFalse(leave.first_approver_id)
        self.assertIn("1 approval(s)", self._note_of(results, "hr.leave"))

    def test_an_allocation_says_who_approved_it(self):
        self._run(
            self._data(
                leave_type={"requires_allocation": "yes"},
                allocation={
                    "id": 21,
                    "employee_id": PERSON,
                    "holiday_status_id": 11,
                    "state": "validate",
                    "name": "Yearly",
                    "number_of_days": 20.0,
                    "date_from": "2026-01-01",
                    "approver_id": APPROVER,
                },
            )
        )

        allocation = self.env["hr.leave.allocation"].search(
            [("employee_id", "=", self.person.id)]
        )
        self.assertEqual(allocation.state, "validate")
        self.assertEqual(allocation.approver_id, self.approver)

    def test_a_kind_of_leave_keeps_what_it_said(self):
        self._run(
            self._data(
                leave_type={
                    "unpaid": True,
                    "support_document": True,
                    "create_calendar_meeting": False,
                    "sequence": 7,
                }
            )
        )

        leave_type = self._type()
        self.assertTrue(leave_type.unpaid)
        self.assertTrue(leave_type.support_document)
        self.assertFalse(leave_type.create_calendar_meeting)
        self.assertEqual(leave_type.sequence, 7)

    def test_holidays_left_out_there_do_not_count_here(self):
        self._run(self._data(leave_type={"exclude_public_holidays": True}))

        self.assertFalse(self._type().include_public_holidays_in_duration)

    def test_holidays_not_left_out_there_count_here(self):
        self._run(self._data(leave_type={"exclude_public_holidays": False}))

        self.assertTrue(self._type().include_public_holidays_in_duration)

    def test_the_officer_over_there_is_hr_here(self):
        self._run(
            self._data(
                leave_type={
                    "leave_validation_type": "manager",
                    "allocation_validation_type": "officer",
                }
            )
        )

        leave_type = self._type()
        self.assertEqual(leave_type.leave_validation_type, "manager")
        self.assertEqual(leave_type.allocation_validation_type, "hr")

    def test_an_unknown_word_for_who_approves_stops_the_transfer(self):
        """NEGATIVE: it does not become the default."""
        results = self._run(
            self._data(leave_type={"leave_validation_type": "committee"})
        )

        types = [r for r in results if r.get("model") == "import leave types"]
        self.assertEqual([r.get("status") for r in types], ["error"], results)
        self.assertIn("committee", types[0]["error"])
        self.assertIn("Carried Leave", types[0]["error"])
        self.assertFalse(self._type())
        self.assertFalse(self._leave())
