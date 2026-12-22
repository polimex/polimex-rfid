# Copyright 2026 Polimex Holding Ltd.
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
"""Both exit buttons of a two-door iCON110 open their own door."""

from odoo.tests.common import TransactionCase, tagged

from odoo.addons.hr_rfid.controllers.polimex import get_default_io_table

# Row 21 is the exit button of door 1, row 22 the one of door 2; the last
# byte of a row is output 1, the one before it output 2, in seconds.
EXIT_BUTTON_1 = 21
EXIT_BUTTON_2 = 22


@tagged("post_install", "-at_install", "rfid_io_table")
class TestExitButtonsOfTwoDoors(TransactionCase):
    def _row(self, hw_version, mode, number):
        table = get_default_io_table(hw_version, mode, as_string=False)
        return table[(number - 1) * 8 : number * 8]

    def test_each_button_opens_its_own_door(self):
        self.assertEqual(self._row(6, 2, EXIT_BUTTON_1), [0, 0, 0, 0, 0, 0, 0, 3])
        self.assertEqual(self._row(6, 2, EXIT_BUTTON_2), [0, 0, 0, 0, 0, 0, 3, 0])

    def test_one_door_has_no_second_button(self):
        """NEGATIVE: with one door the controller does not read it."""
        self.assertEqual(self._row(6, 1, EXIT_BUTTON_2), [0] * 8)
