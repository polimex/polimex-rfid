# Copyright 2026 Polimex Holding Ltd..
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
from odoo.addons.hr_rfid.tests.controller import RFIDController
from odoo.tests.common import HttpCase, tagged


@tagged('standard', 'at_install', 'rfid', 'rfid_hardware')
class TestAModeChangeIsSentOnce(RFIDController, HttpCase):
    """The operator changes a controller's mode once; the controller is told
    once. Its reply carries the new mode, and that reply must not be taken for
    another change and sent back to it (a second mode change, then a second
    read, every time)."""
    readonly_enabled = False

    def test_the_controllers_reply_is_not_sent_back_as_a_new_change(self):
        self._add_iCon110()

        self._change_mode(self.c_110, 1)

        self.assertEqual(self.c_110.mode, 1)
        sent_again = self.env['hr.rfid.command'].search([
            ('controller_id', '=', self.c_110.id),
            ('cmd', 'in', ('D5', 'F0')),
            ('status', 'in', ('Wait', 'Process')),
        ])
        self.assertFalse(sent_again.mapped('cmd'),
                         'the mode the controller reported is not sent back to it')
