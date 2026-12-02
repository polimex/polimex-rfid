# Copyright 2026 Polimex Holding Ltd.
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
"""A second run says what it brought and what it found already here.

The protocol is what the operator reads to judge a transfer. A step that
writes its records through their external IDs refreshes the ones a previous
run brought - nothing is made twice - but it used to COUNT each of them as
newly brought. A second run over a finished transfer then read like a first
one: thousands "imported" where nothing new had arrived, and a real
newcomer among them could not be seen.

The business rule (the migration of the cloud, 30.11.2026): a record that
was already here is counted as matched with the one here, a record that was
not is counted as brought, and the two add up to what the step handled.
"""

from odoo.tests.common import TransactionCase, tagged

from ..models.importers.base_importer import BaseImporter
from .test_company_scope import _FakeSource

KIND = "res.partner.category"
PREFIX = "res_partner_category"


@tagged("post_install", "-at_install", "rfid_import", "rfid_import_counts")
class TestASecondRunCountsWhatWasAlreadyHere(TransactionCase):
    def setUp(self):
        super().setUp()
        self.company = self.env["res.company"].create({"name": "Counting Tenant"})

    def _run(self, source_ids):
        """One run of a step that writes each record through its external ID
        and counts what it wrote as brought - the way such steps do."""
        importer = _FakeSource(self.env, {101: self.company.id}, {}, {})
        brought = 0
        for source_id in source_ids:
            written = importer._load_records(
                KIND,
                [
                    {
                        "xml_id": importer._xml_id(PREFIX, source_id),
                        "values": {"name": "Kind %s" % source_id},
                        "noupdate": True,
                    }
                ],
            )
            if written:
                brought += 1
        return importer._make_result(KIND, len(source_ids), brought)

    def test_the_first_run_brings_them(self):
        line = self._run([1, 2, 3])

        self.assertEqual((line["imported_count"], line["linked_count"]), (3, 0))
        self.assertEqual(line["status"], "done")

    def test_the_second_run_finds_them_here(self):
        self._run([1, 2, 3])

        line = self._run([1, 2, 3])

        self.assertEqual(
            (line["imported_count"], line["linked_count"]),
            (0, 3),
            "records that were already here were counted as newly brought",
        )
        self.assertEqual(line["status"], "done")
        self.assertEqual(self.env[KIND].search_count([("name", "=like", "Kind %")]), 3)

    def test_a_newcomer_in_a_second_run_is_seen(self):
        self._run([1, 2, 3])

        line = self._run([1, 2, 3, 4])

        self.assertEqual((line["imported_count"], line["linked_count"]), (1, 3))

    def test_a_record_deleted_here_is_brought_again(self):
        """NEGATIVE: an external ID whose record is gone is not "already here"."""
        self._run([1, 2])
        self.env[KIND].search([("name", "=", "Kind 2")]).unlink()

        line = self._run([1, 2])

        self.assertEqual((line["imported_count"], line["linked_count"]), (1, 1))

    def test_the_count_of_one_kind_is_not_moved_to_another(self):
        """NEGATIVE: what was found here of one kind says nothing about the
        line of another kind reported after it."""
        self._run([1, 2])
        importer = _FakeSource(self.env, {101: self.company.id}, {}, {})
        importer._load_records(
            KIND,
            [
                {
                    "xml_id": importer._xml_id(PREFIX, 1),
                    "values": {"name": "Kind 1"},
                    "noupdate": True,
                }
            ],
        )

        other = importer._make_result("res.partner.title", 2, 2)

        self.assertEqual((other["imported_count"], other["linked_count"]), (2, 0))


@tagged("post_install", "-at_install", "rfid_odoo_import", "rfid_import_second_run")
class TestValuesThatAreAlreadyAsThere(TransactionCase):
    """A step that sets values on records counts only what it changed."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.department = cls.env["hr.department"].create({"name": "Second Run Dept"})
        cls.groups = cls.env["hr.rfid.access.group"].create(
            [{"name": "Second Run AG 1"}, {"name": "Second Run AG 2"}]
        )
        cls.base = BaseImporter.__new__(BaseImporter)
        cls.base.env = cls.env

    def test_a_record_that_differs_is_written_and_counted(self):
        vals = {
            "hr_rfid_default_access_group": self.groups[0].id,
            "hr_rfid_allowed_access_groups": [(6, 0, self.groups.ids)],
        }
        self.assertTrue(self.base.write_what_differs(self.department, vals))
        self.assertEqual(self.department.hr_rfid_default_access_group, self.groups[0])
        self.assertEqual(self.department.hr_rfid_allowed_access_groups, self.groups)

    def test_a_record_already_as_there_is_not_counted_again(self):
        vals = {
            "hr_rfid_default_access_group": self.groups[0].id,
            "hr_rfid_allowed_access_groups": [(6, 0, self.groups.ids)],
        }
        self.base.write_what_differs(self.department, vals)
        self.assertFalse(
            self.base.write_what_differs(self.department, vals),
            "a second run counted a record it did not change",
        )

    def test_one_value_that_changed_over_there_is_seen(self):
        """NEGATIVE: the comparison is not a way to stop refreshing."""
        self.base.write_what_differs(
            self.department,
            {"hr_rfid_allowed_access_groups": [(6, 0, self.groups.ids)]},
        )
        self.assertTrue(
            self.base.write_what_differs(
                self.department,
                {"hr_rfid_allowed_access_groups": [(6, 0, self.groups[0].ids)]},
            )
        )
        self.assertEqual(self.department.hr_rfid_allowed_access_groups, self.groups[0])
