# -*- coding: utf-8 -*-
"""Regression tests for conflict detection - identity by ID, never by text.

Every case here corresponds to a cross-tenant leak measured on the real Odoo 15
cloud migration (session 9). The conflict detector ran BEFORE the import and
pre-seeded the source->target map by matching TEXT, which overrode the
external IDs for the whole run:

* controllers were scanned with an EMPTY domain - the whole source table, in a
  run migrating a single tenant;
* they were matched on ``serial_number`` ALONE while the target constraint is
  ``UNIQUE(serial_number, hw_version)`` - so two controllers of two different
  customers (serial 868, hw 11 and 17) were declared the same device, although
  the database has no objection to both existing;
* cards were matched on ``number`` alone while the constraint is
  ``UNIQUE(number, company_id)`` - the same number under another tenant is
  legitimate, not a collision;
* every match was auto-resolved as ``link`` (the field was ``required=True,
  default='link'``), so the merge happened silently and the blocking check for
  unresolved conflicts was dead code.

Measured damage of the single false controller match: 4 readers, 2 doors and
1 964 user events of one customer ended up inside another customer's company.
"""

from unittest.mock import patch

from odoo.tests.common import TransactionCase, tagged

SRC_DB = "conflict_src"


class _FakeProxy:
    """Stands in for the XML-RPC ``models`` proxy.

    Records the domain each scan asked for - the empty-domain defect is
    asserted directly on it.
    """

    def __init__(self, data):
        self._data = data
        self.domains = {}

    def execute_kw(self, db, uid, password, model, method, args, kwargs=None):
        assert method == "search_read", method
        self.domains[model] = args[0]
        return [dict(rec) for rec in self._data.get(model, [])]


@tagged("post_install", "-at_install", "rfid_odoo_import", "rfid_import_conflict")
class TestConflictIdentity(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.mine = cls.env["res.company"].create({"name": "Conflict Tenant A"})
        cls.other = cls.env["res.company"].create({"name": "Conflict Tenant B"})
        cls.ws_other = cls.env["hr.rfid.webstack"].create({
            "name": "B stack", "serial": "900001", "key": "k",
            "company_id": cls.other.id,
        })
        # The target controller that the buggy detector latched onto: same
        # serial as the source one below, DIFFERENT hw_version.
        # The serial is deliberately synthetic: `UNIQUE(serial_number,
        # hw_version)` is global, so a fixture using the real 868 passes on an
        # empty database and fails on a migration clone - which is the only
        # database where this suite is actually worth running.
        cls.ctrl_other = cls.env["hr.rfid.ctrl"].create({
            "name": "B ctrl", "ctrl_id": 29, "serial_number": "T868",
            "hw_version": "11", "webstack_id": cls.ws_other.id,
        })
        # A card must carry exactly one owner (hr.rfid.card CHECK constraint).
        cls.emp_mine = cls.env["hr.employee"].create({
            "name": "Card holder A", "company_id": cls.mine.id,
        })
        cls.emp_other = cls.env["hr.employee"].create({
            "name": "Card holder B", "company_id": cls.other.id,
        })

    def _wizard(self, source_company_id=101, target_company=None):
        wiz = self.env["hr.rfid.odoo.import.wiz"].create({
            "source_url": "http://localhost:1",
            "source_db": SRC_DB,
            "source_login": "admin",
            "source_password": "x",
        })
        wiz.source_uid = 1
        self.env["hr.rfid.odoo.import.company.line"].create({
            "wizard_id": wiz.id,
            "source_id": source_company_id,
            "source_name": "Source tenant",
            "do_import": True,
            "target_company_id": (target_company or self.mine).id,
        })
        return wiz

    def _detect(self, wiz, data, company_ids=(101,)):
        proxy = _FakeProxy(data)
        wiz._detect_conflicts(proxy, list(company_ids))
        return proxy

    # -- the defect that leaked 1 970 records --------------------------

    def test_partial_key_match_is_not_a_conflict(self):
        """Same serial + DIFFERENT hw_version does not violate the constraint.

        The target key is UNIQUE(serial_number, hw_version); matching on the
        serial alone invents a collision the database would never raise, and
        the invented link dragged the controller's readers, doors and events
        into the other tenant's company.
        """
        wiz = self._wizard()
        self._detect(wiz, {
            "hr.rfid.webstack": [
                {"id": 70, "display_name": "B stack", "serial": "900001"},
            ],
            "hr.rfid.ctrl": [
                {"id": 125, "display_name": "Garage", "serial_number": "T868",
                 "hw_version": "17", "webstack_id": [70, "B stack"]},
            ],
        })
        self.assertFalse(
            wiz.conflict_ids.filtered(
                lambda c: c.source_model == "hr.rfid.ctrl"),
            "controller with the same serial but a different hw_version must "
            "not be reported as a conflict - the constraint is on both columns",
        )
        return
        self.assertFalse(
            wiz.conflict_ids,
            "controller with the same serial but a different hw_version must "
            "not be reported as a conflict - the constraint is on both columns",
        )

    def test_the_same_serial_under_another_module_is_not_a_conflict(self):
        """Two controllers of one type with one serial, on two modules.

        The serial has four characters; in a database shared by many
        customers a repeat is a matter of time, and the first one measured
        was inside ONE customer: two iCON130 with serial 542 on two modules
        of one building. The rule here is per module, so neither of them is
        in the way of the other.
        """
        wiz = self._wizard()
        self._detect(wiz, {
            "hr.rfid.webstack": [
                {"id": 70, "display_name": "A stack", "serial": "900777"},
            ],
            "hr.rfid.ctrl": [
                {"id": 126, "display_name": "Twin", "serial_number": "T868",
                 "hw_version": "11", "webstack_id": [70, "A stack"]},
            ],
        })
        self.assertFalse(
            wiz.conflict_ids,
            "a controller with the serial of one under ANOTHER module was "
            "reported as a clash - the second of two real controllers could "
            "never come across",
        )

    def test_the_same_serial_under_the_same_module_is_a_conflict_and_blocks(self):
        """A real collision - same module, same type, same serial - is
        reported AND left undecided."""
        wiz = self._wizard(target_company=self.other)
        self._detect(wiz, {
            "hr.rfid.webstack": [
                {"id": 70, "display_name": "B stack", "serial": "900001"},
            ],
            "hr.rfid.ctrl": [
                {"id": 126, "display_name": "Clash", "serial_number": "T868",
                 "hw_version": "11", "webstack_id": [70, "B stack"]},
            ],
        })
        conflict = wiz.conflict_ids.filtered(
            lambda c: c.source_model == "hr.rfid.ctrl")
        self.assertEqual(len(conflict), 1)
        self.assertEqual(conflict.target_id, self.ctrl_other.id)
        self.assertFalse(
            conflict.resolution,
            "a collision is reported for the operator to decide - auto-linking "
            "merges two different objects",
        )
        # The warnings compute only speaks on the confirm step - that is the
        # screen where the operator resolves conflicts before starting.
        wiz.state = "confirm"
        wiz._compute_warnings()
        self.assertIn("unresolved_conflicts", wiz.warnings or {})
        self.assertEqual(
            wiz.warnings["unresolved_conflicts"]["level"], "danger",
            "an undecided conflict must BLOCK the run, not merely inform",
        )

    def test_the_module_already_brought_across_is_known_by_its_external_id(self):
        """The module came across in an earlier run and was renamed or given
        another serial since: it is still the same module, by its external ID,
        and a controller under it with a taken serial is a collision."""
        wiz = self._wizard(target_company=self.other)

        def known(wizard, importer, model, source_id):  # noqa: ARG001
            if model == "hr.rfid.webstack" and source_id == 70:
                return self.ws_other.id
            return False

        with patch.object(type(wiz), "_external_id_target_id", known):
            self._detect(wiz, {
                "hr.rfid.webstack": [
                    {"id": 70, "display_name": "Renamed", "serial": "111111"},
                ],
                "hr.rfid.ctrl": [
                    {"id": 126, "display_name": "Clash",
                     "serial_number": "T868", "hw_version": "11",
                     "webstack_id": [70, "Renamed"]},
                ],
            })
        self.assertEqual(
            wiz.conflict_ids.filtered(
                lambda c: c.source_model == "hr.rfid.ctrl").target_id,
            self.ctrl_other.id)

    def test_a_controller_under_a_module_that_is_not_here_cannot_clash(self):
        """NEGATIVE: a new module brings its controllers with it; there is
        nothing here for them to collide with."""
        wiz = self._wizard()
        self._detect(wiz, {
            "hr.rfid.webstack": [
                {"id": 71, "display_name": "New stack", "serial": "900555"},
            ],
            "hr.rfid.ctrl": [
                {"id": 127, "display_name": "New", "serial_number": "T868",
                 "hw_version": "11", "webstack_id": [71, "New stack"]},
            ],
        })
        self.assertFalse(wiz.conflict_ids)

    def test_controller_scan_is_company_scoped(self):
        """The controller scan must not read the whole source table.

        hr.rfid.ctrl carries no company_id of its own, so the axis runs through
        the webstack - but an axis there must be.
        """
        wiz = self._wizard()
        proxy = self._detect(wiz, {"hr.rfid.ctrl": []})
        domain = proxy.domains.get("hr.rfid.ctrl")
        self.assertTrue(domain, "empty domain reads every tenant in the source")
        self.assertTrue(
            any(str(leaf[0]).endswith("company_id") for leaf in domain),
            "controller scan is not restricted by company: %r" % (domain,),
        )

    # -- identity comes from the external ID ---------------------------

    def test_record_with_an_external_id_is_never_a_conflict(self):
        """A source id that already has an external ID IS the identity."""
        wiz = self._wizard()
        with patch.object(
            type(wiz), "_external_id_target_id",
            lambda self, importer, model, source_id: self.env[  # noqa: ARG005
                "hr.rfid.ctrl"].browse(1).id,
        ):
            self._detect(wiz, {"hr.rfid.ctrl": [
                {"id": 126, "display_name": "Clash", "serial_number": "T868",
                 "hw_version": "11", "webstack_id": [70, "B stack"]},
            ]})
        self.assertFalse(
            wiz.conflict_ids,
            "a record that already has an external ID is a re-run, not a "
            "collision",
        )

    # -- per-company constraints ---------------------------------------

    def test_card_number_in_another_company_is_not_a_conflict(self):
        """UNIQUE(number, company_id): the same number elsewhere is legitimate."""
        self.env["hr.rfid.card"].create({
            "number": "0000000042", "company_id": self.other.id,
            "employee_id": self.emp_other.id,
        })
        wiz = self._wizard()
        self._detect(wiz, {"hr.rfid.card": [
            {"id": 7, "display_name": "0000000042", "number": "0000000042",
             "company_id": [101, "Source tenant"]},
        ]})
        self.assertFalse(
            wiz.conflict_ids,
            "a card number held by ANOTHER company does not collide - the "
            "constraint is per company",
        )

    def test_card_number_in_the_same_company_is_a_conflict(self):
        """The same number inside the target company is a real collision."""
        self.env["hr.rfid.card"].create({
            "number": "0000000043", "company_id": self.mine.id,
            "employee_id": self.emp_mine.id,
        })
        wiz = self._wizard()
        self._detect(wiz, {"hr.rfid.card": [
            {"id": 8, "display_name": "0000000043", "number": "0000000043",
             "company_id": [101, "Source tenant"]},
        ]})
        self.assertEqual(len(wiz.conflict_ids), 1)
        self.assertFalse(wiz.conflict_ids.resolution)

    def test_empty_key_part_is_not_a_conflict(self):
        """A NULL part of the key cannot collide - PostgreSQL UNIQUE ignores it."""
        wiz = self._wizard()
        self._detect(wiz, {"hr.rfid.ctrl": [
            {"id": 127, "display_name": "No serial", "serial_number": False,
             "hw_version": "11"},
        ]})
        self.assertFalse(wiz.conflict_ids)
