# Copyright 2026 Polimex Holding Ltd.
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
"""Whose passes are in the file, when a door is opened with a barcode or QR code.

A barcode reader has no controller: the company of the pass is the one of the
module the reader is on. The layouts of the payroll systems are in modules of
their own, so this one asks for the rows and not for a file.
"""

from datetime import date

from odoo.tests.common import TransactionCase, tagged

from odoo.addons.hr_attendance_multi_rfid.tests.common import in_sofia, one_door

from .common import set_passes_aside

DAY = date(2026, 11, 10)


@tagged("post_install", "-at_install", "rfid_payroll_export", "rfid_barcode")
class TestPassesAtABarcodeDoor(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        set_passes_aside(cls.env)
        cls.company = cls.env.company
        cls.other_company = cls.env["res.company"].create({"name": "Branch employer"})
        cls.person = cls.env["hr.employee"].create(
            {"name": "Barcode Person", "tz": "Europe/Sofia"}
        )
        cls.profile = cls.env["hr.rfid.payroll.export"].new(
            {"company_id": cls.company.id, "source": "passes"}
        )

    def _a_barcode_module(self, serial, company):
        return self.env["hr.rfid.webstack"].create(
            {
                "name": "Barcode %s" % serial,
                "serial": serial,
                "key": "1A2B",
                "company_id": company.id,
                "available": "a",
                "tz": "Europe/Sofia",
                "active": True,
            }
        )

    def _passes(self, reader, hour, action="1"):
        return self.env["hr.rfid.event.user"].create(
            {
                "employee_id": self.person.id,
                "door_id": reader.door_ids[:1].id,
                "reader_id": reader.id,
                "event_time": in_sofia(DAY, hour),
                "event_action": action,
            }
        )

    def _rows(self):
        return [
            (row["employee"], row["time"].hour, row["direction"])
            for row in self.profile._rows_passes(DAY, DAY)
        ]

    def test_the_day_of_a_person_with_a_barcode_card(self):
        """In at the barcode reader, out at an ordinary door: both are there."""
        module = self._a_barcode_module("481701", self.company)
        _door, _reader_in, reader_out = one_door(self.env, "Payroll", 4371, 7)
        self._passes(module._bc_reader(1), 8)
        self._passes(module._bc_reader(1), 9, action="2")
        self._passes(module._bc_reader(2), 12)
        self._passes(reader_out, 17)

        self.assertEqual(
            self._rows(),
            [
                (self.person, 8, "in"),
                (self.person, 12, "out"),
                (self.person, 17, "out"),
            ],
        )

    def test_a_pass_at_the_module_of_another_company_is_not_ours(self):
        """NEGATIVE: also with a module of no company beside it."""
        theirs = self._a_barcode_module("481702", self.other_company)
        nobodys = self._a_barcode_module("481703", self.env["res.company"])
        self.assertFalse(nobodys.company_id)
        self._passes(theirs._bc_reader(1), 8)
        self._passes(nobodys._bc_reader(1), 9)

        self.assertEqual(self._rows(), [])
