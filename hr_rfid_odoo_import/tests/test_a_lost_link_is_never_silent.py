# Copyright 2026 Polimex Holding Ltd.
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
"""A record that arrives without one of its links is not a finished transfer.

An access group points at its departments, a zone at its doors, a camera at
its readers. When one of those is not here, the record used to arrive with
the links it could keep, and the protocol said "done": the group looked
complete, and had lost a department. Nobody goes looking for what a clean
protocol does not mention.

The business rule (the migration of the cloud, 30.11.2026): a link that
cannot be made is counted, named in the protocol and in the log, and the
step it belongs to is reported as failed - so the transfer ends as failed
and the operator knows where to look. A member the operator chose to leave
out is their decision and fails nothing.
"""

from odoo.tests.common import TransactionCase, tagged

from .test_company_scope import _FakeSource

DOOR = "hr.rfid.door"


@tagged("post_install", "-at_install", "rfid_import", "rfid_import_links")
class TestALostLinkIsNeverSilent(TransactionCase):
    def setUp(self):
        super().setUp()
        self.company = self.env["res.company"].create({"name": "Links Tenant"})
        self.importer = _FakeSource(self.env, {101: self.company.id}, {}, {})
        # Two doors of the other system that did come across.
        self.importer._set_target_id(DOOR, 11, 5001)
        self.importer._set_target_id(DOOR, 12, 5002)

    def _line(self, source=3, imported=3):
        return self.importer._make_result("hr.rfid.zone", source, imported)

    def test_a_link_with_no_match_fails_the_step_and_is_named(self):
        """Three zones arrived, one of them without door №13 of the other
        system: the step is not done, and the line says which door."""
        with self.assertLogs(
            "odoo.addons.hr_rfid_odoo_import.models.importers.base_importer",
            level="WARNING",
        ) as logged:
            mapped = self.importer._map_m2m(DOOR, [11, 12, 13])

        self.assertEqual(mapped, [(6, 0, [5001, 5002])])
        self.assertIn("13", " ".join(logged.output))
        line = self._line()
        self.assertEqual(line["status"], "error")
        self.assertIn("№13", line["error"])
        self.assertIn("1 link(s) were left out", line["error"])

    def test_every_lost_link_is_counted(self):
        """The same missing door in two zones, and another one: three links."""
        self.importer._map_m2m(DOOR, [11, 13])
        self.importer._map_m2m(DOOR, [13, 14])

        line = self._line()

        self.assertIn("3 link(s) were left out", line["error"])
        self.assertIn("№13 (2 link(s))", line["error"])
        self.assertIn("№14 (1 link(s))", line["error"])

    def test_a_step_with_every_link_made_is_done(self):
        """NEGATIVE: nothing missing, nothing reported."""
        self.importer._map_m2m(DOOR, [11, 12])

        line = self._line()

        self.assertEqual((line["status"], line["error"]), ("done", ""))

    def test_what_the_operator_left_out_fails_nothing(self):
        """NEGATIVE: a door the operator chose not to bring is not a loss."""
        self.importer._set_target_id(DOOR, 15, None)

        mapped = self.importer._map_m2m(DOOR, [11, 15])

        self.assertEqual(mapped, [(6, 0, [5001])])
        self.assertEqual(self._line()["status"], "done")

    def test_a_link_outside_what_was_brought_is_named_and_stops_nothing(self):
        """Who is in a zone, who is told about a door: such people may lie
        outside what the operator chose to bring. The line names them and
        reads "partly" - the transfer is not failed for a choice."""
        mapped = self.importer._map_m2m(DOOR, [11, 13], may_be_outside=True)

        self.assertEqual(mapped, [(6, 0, [5001])])
        line = self._line()
        self.assertEqual(line["status"], "partial")
        self.assertIn("№13", line["error"])
        self.assertIn("outside what this transfer brings", line["error"])

    def test_a_fault_is_not_softened_by_a_choice_next_to_it(self):
        """NEGATIVE: both kinds in one step - the step is failed, and the
        line names each kind for what it is."""
        self.importer._map_m2m(DOOR, [13])
        self.importer._map_m2m(DOOR, [14], may_be_outside=True)

        line = self._line()

        self.assertEqual(line["status"], "error")
        self.assertIn("did not come across: Door №13", line["error"])
        self.assertIn("brings and were left out: Door №14", line["error"])

    def test_a_step_that_fell_over_leaves_nothing_for_the_next_one(self):
        """NEGATIVE: what a failed step had noted is undone with it."""
        self.importer._map_m2m(DOOR, [13])
        self.importer._map_m2m(DOOR, [14], may_be_outside=True)

        self.importer.forget_pending_notes()

        self.assertEqual((self._line()["status"], self._line()["error"]), ("done", ""))

    def test_a_lost_link_is_reported_once_with_its_own_step(self):
        """NEGATIVE: the step after it is not blamed for it."""
        self.importer._map_m2m(DOOR, [13])
        self.assertEqual(self._line()["status"], "error")

        self.assertEqual(self._line()["status"], "done")

    def test_a_step_that_already_failed_keeps_its_own_reason_too(self):
        self.importer._map_m2m(DOOR, [13])

        line = self.importer._make_result(
            "hr.rfid.zone", 3, 0, status="error", error="the database said no"
        )

        self.assertEqual(line["status"], "error")
        self.assertIn("the database said no", line["error"])
        self.assertIn("№13", line["error"])
