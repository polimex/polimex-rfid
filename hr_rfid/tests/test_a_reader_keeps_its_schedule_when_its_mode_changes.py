# Copyright 2026 Polimex Holding Ltd..
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
from odoo.addons.hr_rfid.tests.controller import RFIDController
from odoo.tests.common import HttpCase, tagged

# The controller's reply to "read reader mode" (F6) for the two readers of an
# iCON110: three bytes each - the mode, then the mode by time schedule and the
# schedule's number. Reader 1 works "card only" and switches by schedule 2;
# reader 2 has the factory schedule setting.
REPLY = '010402' '010100' '000000' '000000'


@tagged('standard', 'post_install', '-at_install', 'rfid', 'rfid_hardware')
class TestAReaderKeepsItsScheduleWhenItsModeChanges(RFIDController, HttpCase):
    """The installer sets on the controller's own web page that a reader works
    differently by a time schedule (e.g. card and PIN at night). Changing the
    reader's mode from Odoo must not wipe that: the operator changes one thing,
    the door keeps behaving as set everywhere else."""
    _registry_readonly_enabled = False

    def setUp(self):
        super().setUp()
        self._add_iCon110()
        self.ctrl = self.c_110
        # The reply the controller gave while it was being set up.
        self.ctrl.webstack_id.parse_response({'response': {'id': self.ctrl.ctrl_id, 'c': 'F6', 'd': REPLY, 'e': 0}},
                                             command=self._a_command('F6'))
        self.reader_1, self.reader_2 = self.ctrl.reader_ids.sorted('number')

    def _a_command(self, cmd):
        return self.env['hr.rfid.command'].create({
            'webstack_id': self.ctrl.webstack_id.id,
            'controller_id': self.ctrl.id,
            'cmd': cmd,
        })

    def _waiting(self, cmd):
        return self.env['hr.rfid.command'].search([
            ('controller_id', '=', self.ctrl.id), ('cmd', '=', cmd), ('status', 'in', ('Wait', 'Process'))])

    def test_a_new_mode_goes_out_with_the_schedule_the_controller_has(self):
        self.assertEqual(self.reader_1.schedule_setting, '0402')
        self._waiting('D6').unlink()

        self.reader_1.mode = '04'

        sent = self._waiting('D6')
        self.assertEqual(len(sent), 1)
        self.assertEqual(sent.cmd_data, '040402' '010100',
                         'both readers keep the schedule setting the controller reported')

    def test_a_mode_chosen_before_the_schedule_is_known_waits_for_it(self):
        # A controller set up before the system kept the schedule setting.
        self.ctrl.reader_ids.write({'schedule_setting': False})
        self._waiting('D6').unlink()
        self._waiting('F6').unlink()

        self.reader_1.mode = '02'

        self.assertFalse(self._waiting('D6'), 'nothing is sent that would wipe the schedule')
        self.assertEqual(len(self._waiting('F6')), 1, 'the readers are read first')
        self.assertEqual(self.reader_1.mode, '02')

        self.ctrl.webstack_id.parse_response({'response': {'id': self.ctrl.ctrl_id, 'c': 'F6', 'd': REPLY, 'e': 0}},
                                             command=self._waiting('F6'))

        self.assertEqual(self.reader_1.mode, '02', 'the reply does not undo the operator\'s choice')
        sent = self._waiting('D6')
        self.assertEqual(len(sent), 1)
        self.assertEqual(sent.cmd_data, '020402' '010100')
        self.assertFalse(any(self.ctrl.reader_ids.mapped('mode_waits_to_be_sent')))

    def test_the_controllers_reply_still_shows_its_mode(self):
        self._waiting('D6').unlink()

        self.ctrl.webstack_id.parse_response(
            {'response': {'id': self.ctrl.ctrl_id, 'c': 'F6', 'd': '040402' '010100' '000000' '000000', 'e': 0}},
            command=self._a_command('F6'))

        self.assertEqual(self.reader_1.mode, '04')
        self.assertFalse(self._waiting('D6'), 'a mode read from the controller is not sent back')
