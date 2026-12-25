"""A whole transfer over an invented other system, for the tests that say what
a person finds here afterwards.

Every transfer is a real run record worked on by the real background worker
code, pass after pass; only the reading side is stood in for. Every pass gets a
new reader with an empty memory, which is what it really is.
"""

import json
from unittest.mock import patch

from odoo.tests.common import TransactionCase

from ..models import import_run
from ..models.importers import base_importer
from ..models.importers.phase import registry
from .test_second_run_changes_nothing import SOURCE_DB, _StubbedSource

#: The one company of the invented other system.
SOURCE_COMPANY = 101

SOURCE_MODULES = {
    "hr_rfid",
    "hr_attendance_multi_rfid",
    "hr_attendance_late",
    "hr_holidays",
    "hr_rfid_vending",
}

OPTIONS = {
    "import_hardware": True,
    "import_people": True,
    "import_all_employees": True,
}


PHASE_NAMES = {phase.NAME for phase in registry()}


class TransferCase(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env = cls.env(context=dict(cls.env.context, lang="en_US"))
        cls.company = cls.env["res.company"].create({"name": "Receiving Company"})
        cls.env.user.company_ids |= cls.company
        cls.there = [SOURCE_COMPANY, "Receiving Company"]

    #: What stands in for the other system.
    Source = _StubbedSource

    #: What the other system has installed.
    source_modules = SOURCE_MODULES

    def transfer(self, data, one_by_one=False, **options):
        """One complete run. Returns {protocol line: its result}.

        :param one_by_one: every pass runs out of time after a single record
                           of the long reads, so each takes many passes
        """
        options = dict(OPTIONS, **options)
        run = self.env["hr.rfid.odoo.import.run"].create(
            {
                "source_url": "http://localhost:1",
                "source_db": SOURCE_DB,
                "source_login": "admin",
                "source_password": "x",
                "options_json": json.dumps(options),
                "installed_modules_json": json.dumps(sorted(self.source_modules)),
                "company_map_json": json.dumps({SOURCE_COMPANY: self.company.id}),
            }
        )
        return self.work_off(run, data, one_by_one)

    def work_off(self, run, data, one_by_one=False):
        """The background worker, until that transfer is over."""

        def reader(env, company_map, options, **_connection):
            self.source = self.Source(env, data, company_map, options)
            return self.source

        read_all = base_importer.BaseImporter._read_all

        def one_record(source, *args, **kwargs):
            return read_all(source, *args, **dict(kwargs, batch_size=1))

        with (
            patch.object(self.env.cr, "commit", lambda: None),
            patch.object(type(run), "_wake_the_worker", lambda records: None),
            patch.object(base_importer, "BaseImporter", reader),
            patch.object(import_run, "PASS_SECONDS", -1 if one_by_one else 3600),
            patch.object(
                _StubbedSource, "_read_all", one_record if one_by_one else read_all
            ),
        ):
            for self.passes in range(1, 200):
                run._process_pass()
                if run.state not in ("queued", "running"):
                    break
        self.run_record = run
        self.assertIn(run.state, ("done", "failed"))
        crashed = run.log_ids.filtered(
            lambda line: line.status == "error" and line.model in PHASE_NAMES
        )
        self.assertFalse(crashed.mapped("error_message"), "a whole phase fell over")
        lines = {
            line.model: {
                "status": line.status,
                "error": line.error_message or "",
                "source_count": line.source_count,
                "imported_count": line.imported_count,
                "linked_count": line.linked_count,
                "skipped_count": line.skipped_count,
            }
            for line in run.log_ids.sorted("id")
            if line.status != "skipped" or line.model not in PHASE_NAMES
        }
        self.assertTrue(lines, "no phase ran at all - the test would prove nothing")
        self.env.flush_all()
        self.env.invalidate_all()
        return lines

    def here(self, model, source_id):
        """The record here that a record of the other system became."""
        target = self.source._resolve_from_imd(model, source_id)
        records = self.env[model].sudo().with_context(active_test=False)
        return records.browse(target).exists() if target else records.browse()

    def person(self, source_id, name, **values):
        return dict(
            {
                "id": source_id,
                "name": name,
                "company_id": self.there,
                "active": True,
                "department_id": False,
                "user_id": False,
                "job_id": False,
                "job_title": False,
                "parent_id": False,
                "coach_id": False,
                "leave_manager_id": False,
            },
            **values,
        )

    def department(self, source_id, name, **values):
        return dict(
            {
                "id": source_id,
                "name": name,
                "company_id": self.there,
                "parent_id": False,
                "manager_id": False,
                "color": 0,
                "note": False,
            },
            **values,
        )

    def user(self, source_id, login, **values):
        return dict(
            {
                "id": source_id,
                "name": login,
                "login": login,
                "active": True,
                "partner_id": False,
                "groups_id": [],
                "share": False,
                "company_id": self.there,
            },
            **values,
        )
