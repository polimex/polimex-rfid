# Copyright 2026 Polimex Holding Ltd.
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
"""With the fire panel on, every door of the controller opens.

The default table of an iCON130 with two doors opened outputs 1 and 2, while its
doors are on 1 and 3: the second one stayed closed.
"""

from odoo.tests.common import TransactionCase, tagged

from odoo.addons.hr_rfid.controllers import polimex

CARD_OPENS = (3, 7, 11, 15)
DURESS, EMERGENCY = 1, 19
OPEN_FOR_GOOD = 0x63


@tagged("post_install", "-at_install", "rfid", "rfid_io_table")
class TestEveryDoorOpensInAnEmergency(TransactionCase):
    def _outputs(self, hw_version, mode, number):
        """{output: value} of a row; its last number is output 1."""
        [table] = [
            line[2]
            for line in polimex.DEFAULT_IO_TABLES
            if line[0] == hw_version and line[1] == mode
        ]
        row = table[(number - 1) * 8 : number * 8]
        return {8 - i: value for i, value in enumerate(row) if value}

    def test_the_doors_a_card_opens_open_in_an_emergency(self):
        for hw_version in (10, 17):
            for mode, doors in (
                (2, {1, 3}),
                (3, {1, 3, 4}),
                (4, {1, 2, 3, 4}),
            ):
                with self.subTest(hw_version=hw_version, mode=mode):
                    opened_by_card = set()
                    for number in CARD_OPENS:
                        opened_by_card.update(self._outputs(hw_version, mode, number))
                    self.assertEqual(opened_by_card, doors)
                    self.assertEqual(
                        self._outputs(hw_version, mode, EMERGENCY),
                        dict.fromkeys(doors, OPEN_FOR_GOOD),
                    )
                    self.assertEqual(
                        set(self._outputs(hw_version, mode, DURESS)), doors
                    )
