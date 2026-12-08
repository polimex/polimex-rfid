"""A controller's number on its module is one byte.

The module sends it in one byte: a number above 255 used to be cut and the
command ran on another controller; the firmware of 100.1 now refuses it. The
number is refused where it is entered.
"""

from odoo.exceptions import ValidationError
from odoo.tests.common import TransactionCase, tagged


@tagged("post_install", "-at_install", "rfid", "rfid_ctrl_number")
class TestAControllerNumberFitsOneByte(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.webstack = cls.env["hr.rfid.webstack"].create({
            "name": "Number WS", "serial": "991100", "key": "A1B2",
            "available": "a", "tz": "Europe/Sofia",
        })

    def _ctrl(self, number):
        return self.env["hr.rfid.ctrl"].create({
            "name": "Number %s" % number, "ctrl_id": number,
            "webstack_id": self.webstack.id,
        })

    def test_the_numbers_of_a_line_are_taken(self):
        self.assertEqual((self._ctrl(0).ctrl_id, self._ctrl(255).ctrl_id), (0, 255))

    def test_a_number_that_cannot_be_on_the_line_is_refused(self):
        for number in (256, 332, -1):
            with self.subTest(number=number), self.assertRaises(ValidationError):
                self._ctrl(number)

    def test_a_number_changed_beyond_the_line_is_refused(self):
        ctrl = self._ctrl(5)
        with self.assertRaises(ValidationError):
            ctrl.ctrl_id = 300
