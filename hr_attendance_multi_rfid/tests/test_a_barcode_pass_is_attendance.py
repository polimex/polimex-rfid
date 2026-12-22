# Copyright 2026 Polimex Holding Ltd.
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
"""An employee who passes with a barcode is at work like one with a card.

The module with the barcode readers asks, Odoo answers "open", and only when
the module says that the door has opened is the employee in. A door that stayed
shut, or an answer nobody confirmed, puts nobody at work.
"""

from odoo.tests.common import tagged

from odoo.addons.hr_rfid.tests.barcode import BarcodeCase

THE_ANSWER_CAME_TOO_LATE = 11


@tagged("post_install", "-at_install", "rfid", "rfid_attendance", "rfid_barcode")
class TestABarcodePassIsAttendance(BarcodeCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        door = cls._open_the_door_to_everybody()
        cls.env["hr.rfid.zone"].create(
            {
                "name": "Office",
                "company_id": cls.company.id,
                "attendance": True,
                "door_ids": [(6, 0, door.ids)],
            }
        )
        cls.code = cls.employee_card.barcode_number

    def _stays(self):
        return self.env["hr.attendance"].search(
            [("employee_id", "=", self.test_employee_id.id)]
        )

    def test_in_with_one_reader_and_out_with_the_other(self):
        entry = self._ask(self.code)
        self.assertFalse(self._stays(), "The door has not opened yet")
        self._report(entry)

        stay = self._stays()
        self.assertEqual(len(stay), 1)
        self.assertEqual(stay.check_in, self._scan_of(entry).scanned_at)
        self.assertFalse(stay.check_out)

        way_out = self._ask(self.code, reader=2)
        self._report(way_out)

        self.assertEqual(self._stays(), stay, "One stay, not two")
        self.assertEqual(stay.check_out, self._scan_of(way_out).scanned_at)

    def test_a_door_that_stayed_shut_puts_nobody_at_work(self):
        self._report(self._ask(self.code), THE_ANSWER_CAME_TOO_LATE)

        self.assertFalse(self._stays())

    def test_a_client_with_a_barcode_is_not_at_work(self):
        before = self.env["hr.attendance"].search_count([])

        self._report(self._ask(self.client_card.barcode_number))

        self.assertEqual(self.env["hr.attendance"].search_count([]), before)
