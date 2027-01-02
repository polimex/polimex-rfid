import datetime
import json
from datetime import timedelta

from odoo.addons.hr_rfid.models.hr_rfid_door import HrRfidDoor
from odoo.addons.hr_rfid.controllers.polimex import bytes_to_num
from odoo import fields, models, api, exceptions, _, SUPERUSER_ID
from enum import Enum

import logging

_logger = logging.getLogger(__name__)
from odoo.addons.hr_rfid.controllers import polimex


class F0Parse(Enum):
    hw_ver = 0
    serial_num = 1
    sw_ver = 2
    inputs = 3
    outputs = 4
    time_schedules = 5
    io_table_lines = 6
    alarm_lines = 7
    mode = 8
    max_cards_count = 9
    max_events_count = 10


class HrRfidCommands(models.Model):
    # Commands we have queued up to send to the controllers
    _name = 'hr.rfid.command'
    _description = 'Command to controller'
    _inherit = 'balloon.mixin'
    _order = 'create_date desc, id desc'

    commands = [
        ('F0', 'Read System Information'),
        ('F1', 'Read/Search Card And Info'),
        ('F2', 'Read Group of Cards'),
        ('F3', 'Read Time Schedules'),
        ('F4', 'Read Holiday List'),
        ('F5', 'Read Controller Mode'),
        ('F6', 'Read Readers Mode'),
        ('F7', 'Read System Clock'),
        ('F8', 'Read Duress Mode'),
        ('F9', 'Read Input/Output Table'),
        ('FB', 'Read Inputs Flags'),
        ('FC', 'Read Anti-Passback Mode'),
        ('FD', 'Read Fire & Security Status'),
        ('FE', 'Read FireTime, Sound_Time'),
        ('FF', 'Read Output T/S Table'),
        ('D0', 'Write Controller ID'),
        ('D1', 'Add/Delete Card'),
        ('D2', 'Delete Card'),
        ('D3', 'Write Time Schedules'),
        ('D4', 'Write Holiday List'),
        ('D5', 'Write Controller Mode'),
        ('D6', 'Write Readers Mode'),
        ('D7', 'Write Controller System Clock'),
        ('D8', 'Write Duress Mode'),
        ('D9', 'Write Input/Output Table'),
        ('DA', 'Delete Last Event'),
        ('DB', 'Open Output'),
        ('DB2', 'Sending Balance To Vending Machine'),
        ('DC', 'System Initialization'),
        ('DD', 'Write Input Flags'),
        ('DE', 'Write Anti-Passback Mode'),
        ('DF', 'Write Outputs T/S Table'),
        ('B0', 'Read/Write Alarm Lines'),
        ('B1', 'Read/Write temperature range'),
        ('B3', 'Read Controller Status'),
        ('B4', 'Read/Write Hotel buttons sense'),
    ]

    statuses = [
        ('Wait', 'Command Waiting for Webstack Communication'),
        ('Process', 'Command Processing'),
        ('Success', 'Command Execution Successful'),
        ('Failure', 'Command Execution Unsuccessful'),
    ]

    errors = [
        ('-1', 'Unknown Error'),
        ('0', 'No Error'),
        ('1', 'I2C Error'),
        ('2', 'I2C Error'),
        ('3', 'RS485 Error'),
        ('4', 'Wrong Value/Parameter'),
        ('5', 'CRC Error'),
        ('6', 'Memory Error'),
        ('7', 'Cards Overflow'),
        ('8', 'Not Use'),
        ('9', 'Card Not Found'),
        ('10', 'No Cards'),
        ('11', 'Not Use'),
        ('12', 'Controller Busy, Local Menu Active or Master Card Mode in Use'),
        ('13', '1-Wire Error'),
        ('14', 'Unknown Command'),
        ('20', 'No Response from controller (WebSDK)'),
        ('21', 'Bad JSON Structure (WebSDK)'),
        ('22', 'Bad CRC from Controller (WebSDK)'),
        ('23', 'Bridge is Currently in Use (WebSDK)'),
        ('24', 'Internal Error, Try Again (WebSDK)'),
        ('30', 'No response from the Module'),
        ('31', 'Incorrect Data Response'),
        (polimex.ERROR_MODULE_NOT_ACTIVE, 'Not Sent: the Module Is Not Active in Odoo'),
    ]

    error_codes = list(map(lambda a: a[0], errors))

    name = fields.Char(
        compute='_compute_cmd_name',
        help='User-friendly name combining command code and description',
    )

    webstack_id = fields.Many2one(
        'hr.rfid.webstack',
        string='Module',
        help='The communication module (webstack) that connects to the physical controller. '
             'This module acts as a bridge between the system and the RFID hardware.',
        required=True,
        readonly=True,
        ondelete='cascade',
    )

    controller_id = fields.Many2one(
        'hr.rfid.ctrl',
        string='Controller',
        help='The physical RFID controller device that manages card readers and access control. '
             'This is the hardware unit installed at doors or access points.',
        required=True,
        readonly=True,
        ondelete='cascade',
        index=True,
    )

    cmd = fields.Selection(
        selection=commands,
        string='Command',
        help='The type of operation to perform on the controller. Commands starting with "F" read data '
             'from the controller, "D" commands write/modify data, and "B" commands handle special operations '
             'like alarms or status checks.',
        required=True,
        readonly=True,
        index=True,
    )

    cmd_data = fields.Char(
        string='Command data',
        help='Additional parameters or values sent with the command. This might include card numbers, '
             'time settings, or configuration values depending on the command type.',
        default='',
        readonly=True,
    )

    status = fields.Selection(
        selection=statuses,
        string='Status',
        help='Current execution state of the command:\n'
             '• Wait: Command is queued and waiting to be sent\n'
             '• Process: Command is being executed by the controller\n'
             '• Success: Command completed successfully\n'
             '• Failure: Command failed (check Error field for details)',
        default='Wait',
        index=True,
    )

    error = fields.Selection(
        selection=errors,
        string='Error',
        help='Detailed error information when a command fails. Common errors include:\n'
             '• Communication errors (module not responding)\n'
             '• Hardware errors (card reader issues)\n'
             '• Configuration errors (invalid parameters)\n'
             '• Controller busy (another operation in progress)',
        default='0'
    )
    create_date = fields.Datetime(index=True)

    ex_timestamp = fields.Datetime(
        string='Execution Time',
        help='The exact date and time when the controller completed processing this command '
             'and sent back a response. Empty if the command hasn\'t been executed yet.',
    )

    request = fields.Char(
        string='Request',
        help='Technical details: The raw JSON data sent to the module. This is mainly used '
             'for troubleshooting communication issues.',
    )

    response = fields.Char(
        string='Response',
        help='Technical details: The raw JSON response received from the module. '
             'Contains the result data or error information from the controller.',
    )

    card_number = fields.Char(
        string='Card',
        help='The RFID card number this command is related to. For example, when adding '
             'or removing access rights for a specific card.',
        # size=10,
        index=True,
    )

    retries = fields.Integer(
        string='Command retries',
        help='Number of times the system has attempted to resend this command after failures. '
             'Commands are automatically retried when communication issues occur.',
        default=0,
    )

    pin_code = fields.Char(
        string='Pin Code (debug info)',
        help='PIN code associated with the card for this command. Used for debugging purposes.',
    )
    ts_code = fields.Char(
        string='TS Code (debug info)', 
        size=8,
        help='Time Schedule code that defines when the card has access. Used for debugging purposes.',
    )

    rights_data = fields.Char(
        string='Rights Data (debug info)',
        help='Binary representation of access rights being granted. Used for debugging purposes.',
    )
    alarm_delays_asked = fields.Char(
        string='Alarm Delays to Write',
        help='Set on a command that reads the row "On Delay" or "Off Delay" of the IO table: the new delays, '
             'written once the controller has told which alarm lines are on. Empty when the row is only read.',
        # On a hotel RF189 with OUT8 before the delays, when its lines are switched.
        readonly=True,
    )

    rights_mask = fields.Char(
        string='Rights Mask (debug info)',
        help='Binary mask indicating which access rights are being modified. Used for debugging purposes.',
    )

    alarm_right = fields.Boolean(
        string='Alarm Data (debug info)', 
        default=False,
        help='Indicates if this command includes alarm-related access rights. Used for debugging purposes.',
    )

    @api.depends('cmd')
    def _compute_cmd_name(self):
        def find_desc(cmd):
            for it in HrRfidCommands.commands:
                if it[0] == cmd:
                    return it[1]

        for record in self:
            record.name = str(record.cmd) + ' ' + find_desc(record.cmd)

    # Who may pass and when: the rights of a card and a time schedule. Written
    # once, when they change, so nothing repeats them if they get lost. With
    # them stays the erasing of all cards (DC 0303) they were written after.
    _KEPT_UNTIL_DELIVERED = ('D1', 'D3')

    @api.autovacuum
    def _gc_clean_old_commands(self):
        """
        Clean up old command records in batches to prevent timeout.

        Only commands that are over are removed. A change that has not reached
        its controller yet (a card taken away while the module was out of
        touch) is kept however long it waits: deleted, the controller would
        go on letting that card in once the module is back, with nothing left
        here to say so (_KEPT_UNTIL_DELIVERED). Everything else goes: a door
        must not open weeks later.

        This method follows Odoo core patterns from:
        - ir.autovacuum: commit after each cleanup function
        - ir.property: use SQL when ORM overhead not needed
        - Standard batching pattern for large datasets

        Performance optimized to work with foreign key triggers on:
        - hr_rfid_event_user.command_id (with index=True)
        - hr_rfid_vending_event.command_id (with index=True)
        """
        batch_size = 2000
        max_batches = 50
        retention_days = 14

        cutoff_date = fields.Datetime.now() - timedelta(days=retention_days)

        total_deleted = 0
        batch_num = 0
        consecutive_errors = 0
        max_consecutive_errors = 3

        _logger.info(
            "Starting GC for hr.rfid.command records older than %s",
            cutoff_date
        )

        try:
            while batch_num < max_batches:
                batch_num += 1

                try:
                    # Use SQL for better performance (similar to ir.property pattern)
                    # Avoids ORM overhead and cache clearing
                    self._cr.execute("""
                        DELETE FROM hr_rfid_command
                        WHERE id IN (
                            SELECT id FROM hr_rfid_command
                            WHERE create_date < %s
                              AND NOT (
                                  COALESCE(status, '') IN ('Wait', 'Process')
                                  AND (cmd IN %s OR (cmd = 'DC' AND cmd_data = '0303'))
                              )
                            ORDER BY id
                            LIMIT %s
                        )
                    """, (cutoff_date, self._KEPT_UNTIL_DELIVERED, batch_size))

                    deleted_count = self._cr.rowcount

                    if deleted_count == 0:
                        _logger.info("Batch %d: No more old commands to delete", batch_num)
                        break

                    # Commit after each batch (ir.autovacuum pattern)
                    self._cr.commit()

                    total_deleted += deleted_count
                    consecutive_errors = 0

                    _logger.info(
                        "Batch %d: Deleted %d command records (total: %d)",
                        batch_num,
                        deleted_count,
                        total_deleted
                    )

                    # Stop if batch was not full (no more records)
                    if deleted_count < batch_size:
                        break

                except Exception as batch_error:
                    consecutive_errors += 1
                    _logger.error(
                        "Batch %d: Error deleting commands: %s",
                        batch_num,
                        str(batch_error),
                        exc_info=True
                    )
                    # Rollback this batch (ir.autovacuum pattern)
                    self._cr.rollback()

                    if consecutive_errors >= max_consecutive_errors:
                        _logger.error(
                            "Stopping GC after %d consecutive errors",
                            consecutive_errors
                        )
                        break

            _logger.info(
                "GC completed: deleted %d command records in %d batches",
                total_deleted,
                batch_num
            )

        except Exception as e:
            _logger.error(
                "Fatal error in GC: %s (deleted %d records before error)",
                str(e),
                total_deleted,
                exc_info=True
            )

    def _why_not_carried_out(self):
        """Why the command a person gave at a button is not carried out.

        :return: (whether it surely was not, a sentence for that person), or
            nothing when it was carried out
        """
        self.ensure_one()
        if self.status == 'Success':
            return None
        if not self.webstack_id.active:
            return True, self.env._('The module is not active in Odoo, so the command is not sent. Activate the module.')
        if self.status == 'Failure':
            if self.error in polimex.ERRORS_OUTCOME_UNKNOWN:
                return False, self.env._('No good answer came from the controller, so it is not known what it did. Check on the spot.')
            return True, self.env._('The controller did not carry out the command.')
        if self.error == '20':
            return False, self.env._('The controller does not answer the module. The command is given to it again when the module gets in touch. Check on the spot.')
        if self.webstack_id.behind_nat:
            return False, self.env._('The command waits for the module to get in touch.')
        return False, self.env._('The module did not confirm the command. The command waits for the module to get in touch.')

    def _surely_not_carried_out(self):
        undone = self._why_not_carried_out()
        return bool(undone and undone[0])

    @api.model
    def _what_is_not_carried_out(self, named_commands):
        """What to tell the person who gave several commands at once.

        :param named_commands: pairs of a name and the command given to it
        :return: a sentence for every reason with the names it is about; empty
            when all are carried out
        """
        names_by_reason = {}
        for name, command in named_commands:
            undone = command._why_not_carried_out()
            if undone:
                names_by_reason.setdefault(undone[1], []).append(name)
        return ' '.join(
            '%s: %s' % (', '.join(names), reason) for reason, names in names_by_reason.items())

    def resend_action(self):
        over = self.filtered(lambda cmd: cmd.status in ['Failure', 'Process'])
        # An old "give" sent after the card was taken away would open the door.
        replaced = over.filtered(lambda cmd: (
            cmd._newer_about_the_same() or cmd.cmd == 'DD' or cmd._goes_after_an_off() or cmd._is_the_off_before_an_on()
            or cmd._writes_over_alarm_state() or (cmd.alarm_delays_asked and cmd._newer_alarm_delays())
            or (cmd._switches_alarm_lines() and cmd.controller_id._keeps_alarm_state_in_io_table())))
        outdated = replaced.filtered(lambda cmd: not cmd._ask_again_what_still_holds())
        for c in over - replaced:
            c.write({
                'status': 'Wait',
                'retries': 0,
                'response': None,
                'error': 0,
                'pin_code': c._pin_code_now(),
            })
        if outdated:
            return self.balloon_warning(
                title=self.env._("Command resend"),
                message=self.env._("Not sent again: %s. Something newer was asked about the same cards or setting. "
                          "If the newer command has failed, send that one again. "
                          "To write all cards to the controller again, use \"Reload cards\".",
                          ', '.join(outdated.mapped('display_name'))),
            )
        return self.balloon_success(
            title=_("Command resend"),
            message=_("The command is marked for execution again.")
        )

    # Command to controller
    @api.model
    def read_controller_information_cmd(self, controller):
        return self.with_user(SUPERUSER_ID).create([{
            'webstack_id': controller.webstack_id.id,
            'controller_id': controller.id,
            'cmd': 'F0',
        }])

    @api.model
    def read_cards_cmd(self, controller, position=0, count=0):
        if count == 0:
            return self.with_user(SUPERUSER_ID).create([{
                'webstack_id': controller.webstack_id.id,
                'controller_id': controller.id,
                'cmd': 'F2',
                'cmd_data': '0000000000',
            }])
        else:
            if (controller.cards_count > 0) and (controller.cards_count >= position):
                if controller.cardCount < (position + polimex.READ_CARDS_BLOCK_SIZE):
                    count.push(controller.card_count - position + 1)
                else:
                    count.push(polimex.READ_CARDS_BLOCK_SIZE)
                return self.with_user(SUPERUSER_ID).create([{
                    'webstack_id': controller.webstack_id.id,
                    'controller_id': controller.id,
                    'cmd': 'F2',
                    'cmd_data': ''.join(['0%s' % d for d in ('%.5d' % position)]) + '%.2d' % count,
                }])
            else:
                pass

    @api.model
    def read_readers_mode_cmd(self, controller):
        return self.create([{
            'webstack_id': controller.webstack_id.id,
            'controller_id': controller.id,
            'cmd': 'F6',
        }])

    @api.model
    def read_anti_pass_back_mode_cmd(self, controller):
        return self.create([{
            'webstack_id': controller.webstack_id.id,
            'controller_id': controller.id,
            'cmd': 'FC',
        }])

    @api.model
    def _system_init(self, controller, data):
        '''
        Data = 1, 2, 3, 4 ..type of system event operation
        '''
        return self.create([{
            'webstack_id': controller.webstack_id.id,
            'controller_id': controller.id,
            'cmd': 'DC',
            'cmd_data': '%.2d%.2d' % (data, data),
        }])

    @api.model
    def delete_all_cards_cmd(self, controller):
        return self._system_init(controller, 3)

    @api.model
    def delete_all_events_cmd(self, controller):
        return self._system_init(controller, 4)

    @api.model
    def create_d1_cmd(self, ws_id, ctrl_id, card_num, pin_code, ts_code, rights_data, rights_mask, alarm_right):
        cmd_dict = {
            'webstack_id': ws_id,
            'controller_id': ctrl_id,
            'cmd': 'D1',
            'card_number': card_num,
            'pin_code': pin_code,
            'ts_code': ts_code,
            'rights_data': rights_data,
            'rights_mask': rights_mask,
            'alarm_right': alarm_right,
        }
        return self.create([cmd_dict])

    @api.model
    def _create_d1_cmd_relay(self, ws_id, ctrl_id, card_num, rights_data, rights_mask):
        self.create([{
            'webstack_id': ws_id,
            'controller_id': ctrl_id,
            'cmd': 'D1',
            'card_number': card_num,
            'rights_data': rights_data,
            'rights_mask': rights_mask,
        }])

    @api.model
    def add_remove_card(self, card_number, ctrl_id, pin_code, ts_code, rights_data, rights_mask, alarm_right):
        ctrl = self.env['hr.rfid.ctrl'].browse(ctrl_id)
        if not ctrl:
            return
        self._queue_card_change(
            ctrl, card_number, rights_data, rights_mask,
            alarm_right=alarm_right, pin_code=pin_code, ts_code=ts_code,
        )

    @api.model
    def _add_remove_card_relay(self, card_number, ctrl_id, rights_data, rights_mask):
        ctrl = self.env['hr.rfid.ctrl'].browse(ctrl_id)
        self._queue_card_change(ctrl, card_number, rights_data, rights_mask)

    @api.model
    def _queue_card_change(self, ctrl, card_number, rights_data, rights_mask,
                           alarm_right=False, pin_code=None, ts_code=None):
        """Queue a change of what a card may do at a controller.

        A command says which rights it is about (the mask) and what they
        become (the data); the controller carries the commands out in their
        order, so of each right the last word counts. What waits must end in
        the same state:

        * the change joins the last waiting command of the card, never an
          earlier one - what was decided in between would win over it;
        * taking a right away is always said. It does not cancel out with a
          waiting "give": the controller may have held the right before both;
        * a waiting command about nothing but rights settled again here is
          dropped, so a card changed many times while its module is out of
          touch does not pile up.

        A command with the alarm right also sets the rights over the alarm
        lines; one without it leaves them alone. The two are not joined.
        """
        # Who may not write commands gives nobody rights, also through a waiting one.
        self.check_access('create')
        if rights_mask == 0:
            return
        alarm_right = bool(alarm_right)
        commands = self.with_user(SUPERUSER_ID)
        # What waits ahead of an erasing of all cards is erased with them.
        erasing = commands.search([
            ('cmd', '=', 'DC'),
            ('cmd_data', '=', '0303'),
            ('status', 'in', ('Wait', 'Process')),
            ('controller_id', '=', ctrl.id),
            ('webstack_id', '=', ctrl.webstack_id.id),
        ], order='id desc', limit=1)
        waiting = commands.search([
            ('id', '>', erasing.id or 0),
            ('cmd', '=', 'D1'),
            ('status', '=', 'Wait'),
            ('card_number', '=', card_number),
            ('controller_id', '=', ctrl.id),
            ('webstack_id', '=', ctrl.webstack_id.id),
            # A temperature sensor is written with a D1 of its own, without rights.
            ('rights_mask', '!=', False),
        ], order='id asc')
        last = waiting[-1:]
        if last and last.alarm_right == alarm_right:
            old_mask = int(last.rights_mask)
            rights_data |= int(last.rights_data) & ~rights_mask
            values = {'rights_data': rights_data, 'rights_mask': old_mask | rights_mask}
            if ts_code:
                # One schedule per reader; a reader this change is not about keeps its own.
                old_ts = last.ts_code or '00000000'
                values['pin_code'] = pin_code
                values['ts_code'] = ''.join(
                    (ts_code if rights_mask >> i & 1 else old_ts)[i * 2:i * 2 + 2]
                    for i in range(4)
                )
            rights_mask |= old_mask
            last.write(values)
            waiting -= last
        elif ctrl.is_relay_ctrl():
            commands._create_d1_cmd_relay(ctrl.webstack_id.id, ctrl.id, card_number, rights_data, rights_mask)
        else:
            commands.create_d1_cmd(ctrl.webstack_id.id, ctrl.id, card_number,
                                   pin_code, ts_code, rights_data, rights_mask, alarm_right)
        settled = waiting.filtered(
            lambda c: not int(c.rights_mask) & ~rights_mask and (alarm_right or not c.alarm_right)
        )
        settled.unlink()

    @api.model
    def add_card(self, door_id, ts_id, pin_code, card_id, alarm_right):
        door = door_id and isinstance(door_id, HrRfidDoor) and door_id or self.env['hr.rfid.door'].browse(door_id)
        door = self.env['hr.rfid.door'].browse(door_id)
        time_schedule = self.env['hr.rfid.time.schedule'].browse(ts_id)
        card = self.env['hr.rfid.card'].browse(card_id)
        card_number = card.internal_number
        if not door.controller_id:
            return
        if door.controller_id.is_relay_ctrl():
            return self._add_card_to_relay(door_id, card_id)

        for reader in door.reader_ids:
            ts_code = [0, 0, 0, 0]
            ts_code[reader.number - 1] = time_schedule.number
            ts_code = '%02X%02X%02X%02X' % (ts_code[0], ts_code[1], ts_code[2], ts_code[3])
            self.add_remove_card(
                card_number=card_number,
                ctrl_id=door.controller_id.id,
                pin_code=pin_code,
                ts_code=ts_code,
                rights_data=1 << (reader.number - 1),
                rights_mask=1 << (reader.number - 1),
                alarm_right=alarm_right
            )

    @api.model
    def _add_card_to_relay(self, door_id, card_id):
        door = self.env['hr.rfid.door'].browse(door_id)
        card = self.env['hr.rfid.card'].browse(card_id)
        ctrl = door.controller_id

        if ctrl.mode == 1:
            rdata = 1 << (door.number - 1)
            rmask = rdata
        elif ctrl.mode == 2:
            rdata = 1 << (door.number - 1)
            # TODO Why this is here?!
            # if door.reader_ids.number == 2:
            #     rdata *= 0x10000
            rmask = rdata
        elif ctrl.mode == 3:
            rdata = door.number
            rmask = -1
        else:
            raise exceptions.ValidationError(_('Controller %s has mode=%d, which is not supported!')
                                             % (ctrl.name, ctrl.mode))

        self._add_remove_card_relay(card.internal_number, ctrl.id, rdata, rmask)

    @api.model
    def remove_card(self, door_id, pin_code, card_number=None, card_id=None):
        door = self.env['hr.rfid.door'].browse(door_id)
        if not door.controller_id:
            return
        if card_id is not None:
            card = self.env['hr.rfid.card'].browse(card_id)
            card_number = card.internal_number

        if door.controller_id.is_relay_ctrl():
            return self._remove_card_from_relay(door_id, card_number)

        for reader in door.reader_ids:
            self.add_remove_card(
                card_number=card_number,
                ctrl_id=door.controller_id.id,
                pin_code=pin_code,
                ts_code='00000000',
                rights_data=0,
                rights_mask=1 << (reader.number - 1),
                alarm_right=True)

    @api.model
    def _remove_card_from_relay(self, door_id, card_number):
        door = self.env['hr.rfid.door'].browse(door_id)
        ctrl = door.controller_id

        if ctrl.mode == 1:
            rmask = 1 << (door.number - 1)
        elif ctrl.mode == 2:
            rmask = 1 << (door.number - 1)
            # The doors of reader 2 are numbered from 17: the bit is already in
            # its half, as _add_card_to_relay gives it.
        elif ctrl.mode == 3:
            rmask = -1
        else:
            raise exceptions.ValidationError(_('Controller %s has mode=%d, which is not supported!')
                                             % (ctrl.name, ctrl.mode))

        self._add_remove_card_relay(card_number, ctrl.id, 0, rmask)

    @api.model
    def change_apb_flag(self, door, card, can_exit=True):
        if door.number == 1:
            rights = 0x40  # Bit 7
        else:
            rights = 0x20  # Bit 6
        card_door_rel_id = self.env['hr.rfid.card.door.rel'].search([
            ('card_id', '=', card.id),
            ('door_id', '=', door.id),
        ])
        self.add_remove_card(
            card_number=card.internal_number,
            ctrl_id=door.controller_id.id,
            pin_code=card.sudo().get_owner().hr_rfid_pin_code,
            ts_code='00000000',
            rights_data=rights if can_exit else 0,
            rights_mask=rights,
            alarm_right=card_door_rel_id.alarm_right
        )

    @api.model
    def _update_commands(self):
        failed_commands = self.search([
            ('status', '=', 'Process'),
            ('create_date', '<', str(fields.datetime.now() - timedelta(minutes=1)))
        ])

        for it in failed_commands:
            it.write({
                'status': 'Failure',
                'error': '30',
            })

        failed_commands = self.search([
            ('status', '=', 'Wait'),
            ('create_date', '<', str(fields.datetime.now() - timedelta(minutes=1)))
        ])

        for it in failed_commands:
            it.write({
                'status': 'Failure',
                'error': '30',
            })

    @api.model
    def _sync_clocks(self):
        ws_env = self.env['hr.rfid.webstack']

        ws_env.search([('active', '=', True)]).mapped('controllers').synchronize_clock_cmd()
        self.env['hr.rfid.ctrl']._send_inputs_still_waiting()

    @api.model
    def _read_statuses(self):
        self.env['hr.rfid.ctrl'].search([('read_b3_cmd', '=', True)]).read_status()

    def _check_save_comms(self, vals):
        save_comms = self.env['ir.config_parameter'].sudo().get_param('hr_rfid.save_webstack_communications') in [
            'true', 'True']
        if not save_comms:
            if 'request' in vals:
                vals.pop('request')
            if 'response' in vals:
                vals.pop('response')

    # Commands that set a state, and how many characters of their data say what
    # it is the state of: a schedule, a line of the I/O table, an output, or
    # whether the settings are written or read. 0: the controller has one.
    _SETS_A_STATE = {
        'D3': 2, 'D9': 2, 'DB': 2, 'B0': 2, 'B1': 2,
        'D5': 0, 'D6': 0, 'DD': 0, 'DE': 0, 'DF': 0,
    }

    @api.model
    def _what_it_sets(self, vals):
        """What a command sets, as the start of its data; None when nothing.

        An output opened for some seconds is not set, and the outputs of a
        relay controller never are: only a state that is to last counts.
        """
        length = self._SETS_A_STATE.get(vals['cmd'])
        data = vals.get('cmd_data')
        if length is None or not data:
            return None
        controller = self.env['hr.rfid.ctrl'].sudo().browse(vals['controller_id']).with_context(rfid_output_once=False)
        if vals['cmd'] == 'DB' and (
            data[-2:] not in ('00', '%02X' % controller._output_time(polimex.OUTPUT_STAYS_ON))
            and data[2:] != polimex.OUTPUT_OFF_BEFORE_ON
            or controller.is_relay_ctrl()
        ):
            return None
        return data[:length]

    @api.model
    def _about_domain(self, cmd, about):
        same = [('cmd_data', '=like', about + '%')]
        if cmd != 'D9':
            return same
        return [] if about == '00' else ['|', *same, ('cmd_data', '=like', '00%')]

    def _waiting_about_the_same_output(self, more):
        """What waits about the output or the I/O table line of this command,
        a door opened for a moment included."""
        self.ensure_one()
        if self.cmd not in ('DB', 'D9') or not self.cmd_data or self.controller_id.is_relay_ctrl():
            return self.browse()
        return self.sudo().search([
            ('webstack_id', '=', self.webstack_id.id),
            ('controller_id', '=', self.controller_id.id),
            ('cmd', '=', self.cmd),
            ('status', '=', 'Wait'),
            *self._about_domain(self.cmd, self.cmd_data[:2]),
            *more,
        ], order='id')

    def _waits_behind_another(self):
        """An older command about the same still waits: handed over after this
        one, it would undo it."""
        return bool(self._waiting_about_the_same_output([('id', '<', self.id)])) or self._waits_behind_alarm_rows()

    def _waits_behind_alarm_rows(self):
        """On a controller with alarm state in its I/O table what reads or
        changes the state goes in the order asked, not at once: the rows would
        be written with the state from before, or read before they are written."""
        if not self.controller_id._keeps_alarm_state_in_io_table():
            return False
        if self.alarm_delays_asked or self._writes_over_alarm_state():
            return True
        behind = {'F9': ('D9', 'F9'), 'B0': ('D9', 'F9'), 'B3': ('B0',)}.get(self.cmd)
        if not behind or (self.cmd == 'B0' and not self._switches_alarm_lines()):
            return False
        return any(
            c.alarm_delays_asked or c._switches_alarm_lines() or c._writes_over_alarm_state()
            or (self.cmd == 'F9' and c.cmd == 'D9')
            for c in self.sudo().search([
                ('id', '<', self.id),
                ('controller_id', '=', self.controller_id.id),
                ('cmd', 'in', behind),
                ('status', 'in', ('Wait', 'Process')),
            ])
        )

    def _note_in_the_controllers_log(self, description):
        """Write why this command was closed where an operator looks. The
        command stays closed even if the line cannot be written."""
        self.ensure_one()
        self.env.flush_all()
        try:
            with self.env.cr.savepoint():
                self.controller_id.report_sys_ev(description)
        except Exception:
            _logger.warning(
                'Command %s (%s) was closed, but the line for the log of controller %s could not be written.',
                self.id, self.cmd, self.controller_id.id, exc_info=True)

    def _switches_alarm_lines(self):
        return self.cmd == 'B0' and self.cmd_data != '01'

    def _after_what_waits_before(self):
        """These commands, each after the older ones about the same."""
        ordered = self.browse()
        for command in self:
            ordered |= command._waiting_about_the_same_output([('id', '<', command.id)]) | command
        return ordered

    def _is_the_last_word(self):
        """Nothing about the same waits after it, so asking again adds nothing."""
        return not self._waiting_about_the_same_output([('id', '>', self.id)]) and not (
            self.alarm_delays_asked and self._newer_alarm_delays()) and not (
            # The state is read after the alarm lines are switched.
            self.cmd == 'B3' and self.sudo().search_count([
                ('id', '>', self.id),
                ('controller_id', '=', self.controller_id.id),
                ('cmd', '=', 'B0'),
                ('cmd_data', '!=', '01'),
                ('status', '=', 'Wait'),
            ]))

    @api.model
    def _setting_the_same(self, vals, more):
        """The commands of the controller that set what ``vals`` sets, oldest first.

        Line 00 of the I/O table is the whole table: it is about every line.
        """
        about = self._what_it_sets(vals)
        if about is None:
            return self.browse()
        return self.sudo().search([
            ('controller_id', '=', vals['controller_id']),
            ('cmd', '=', vals['cmd']),
            *self._about_domain(vals['cmd'], about),
            *more,
        ], order='id asc').filtered(lambda c: c._what_it_sets(c._as_asked()) is not None)

    def _as_asked(self):
        self.ensure_one()
        return {
            'cmd': self.cmd,
            'cmd_data': self.cmd_data,
            'controller_id': self.controller_id.id,
        }

    def _newer_about_the_same(self):
        """What was asked after this command about the same rights or setting."""
        self.ensure_one()
        if self.cmd == 'D1' and self.rights_mask:
            return self.sudo().search([
                ('id', '>', self.id),
                ('cmd', '=', 'D1'),
                ('controller_id', '=', self.controller_id.id),
                ('card_number', '=', self.card_number),
                ('rights_mask', '!=', False),
            ]).filtered(lambda c: int(c.rights_mask) & int(self.rights_mask))
        if self.cmd == 'DC' and self.cmd_data == '0303':
            # Erasing now would take the cards written since with it.
            return self.sudo().search([
                ('id', '>', self.id),
                ('cmd', '=', 'D1'),
                ('controller_id', '=', self.controller_id.id),
                ('rights_mask', '!=', False),
            ])
        return self._setting_the_same(self._as_asked(), [('id', '>', self.id)])

    def _pin_code_now(self):
        """The PIN the card was last given at this controller. A command writes
        the PIN whichever rights it is about, so an old one brings the old PIN."""
        self.ensure_one()
        if self.cmd != 'D1' or not self.rights_mask:
            return self.pin_code
        return self.sudo().search([
            ('id', '>=', self.id),
            ('cmd', '=', 'D1'),
            ('controller_id', '=', self.controller_id.id),
            ('card_number', '=', self.card_number),
            ('rights_mask', '!=', False),
        ], order='id desc', limit=1).pin_code

    def _writes_over_alarm_state(self):
        """An I/O table, or a row of it, with the state the alarm lines had when
        it was asked: sent again it goes with the state they have now."""
        return self.cmd == 'D9' and self.controller_id._keeps_alarm_state_in_io_table() \
            and int(self.cmd_data[:2], 16) in (0, *polimex.ALARM_STATE_IO_LINES)

    def _alarm_delays_it_writes(self):
        """What was asked of the row this command writes: the reading before it
        tells whether the alarm lines were to be switched or only kept."""
        if self.cmd_data[:2] == '00':
            return ''
        asked = self.sudo().search([
            ('id', '<', self.id),
            ('controller_id', '=', self.controller_id.id),
            ('cmd', '=', 'F9'),
            ('cmd_data', '=', self.cmd_data[:2]),
            ('alarm_delays_asked', '!=', False),
        ], order='id desc', limit=1).alarm_delays_asked or ''
        wrote = self.controller_id._row_with_delays(self.cmd_data[2:], asked) if asked else ''
        return asked if wrote.upper() == self.cmd_data[2:].upper() else self.cmd_data[10:]

    def _newer_alarm_delays(self, line=None):
        """The last delays asked after this command for the same row of the I/O
        table, or for row ``line``."""
        return self.sudo().search([
            ('id', '>', self.id),
            ('controller_id', '=', self.controller_id.id),
            ('cmd', '=', 'F9'),
            ('cmd_data', '=', '%02X' % line if line else self.cmd_data[:2]),
            ('alarm_delays_asked', '!=', False),
        ], order='id desc', limit=1)

    def _is_the_off_before_an_on(self):
        """Half of "stay on" (_goes_after_an_off): sent again by itself it
        would close the door the other half has opened."""
        return self.cmd == 'DB' and (self.cmd_data or '')[2:] == polimex.OUTPUT_OFF_BEFORE_ON and bool(
            self.sudo().search_count([
                ('id', '>', self.id),
                ('cmd', '=', 'DB'),
                ('controller_id', '=', self.controller_id.id),
                ('cmd_data', '=like', self.cmd_data[:2] + '%'),
            ]))

    def _goes_after_an_off(self):
        """An output to stay on is asked again whole, with the "off" before it."""
        return self.cmd == 'DB' and bool(self.cmd_data) and not self.controller_id.is_relay_ctrl() \
            and self.controller_id._still_counts_when_told_to_stay_on(int(self.cmd_data[:2], 16), self.cmd_data)

    def _ask_again_what_still_holds(self):
        """Queue what of this command nothing newer has settled: the rights of
        a card, or the I/O table with the lines changed since.

        :return: whether there were any
        """
        self.ensure_one()
        if self.cmd == 'DD' and not self._newer_about_the_same():
            # All inputs go together: as they are set now, not as they were.
            if not self.controller_id._inputs_still_as_asked(self.cmd_data):
                return False
            if not self.controller_id._inputs_can_be_written():
                self.controller_id._inputs_wait_for_the_answer()
            self.controller_id.write_input_masks_cmd()
            return True
        if self._goes_after_an_off() and not self._newer_about_the_same():
            self.controller_id.change_output_state(int(self.cmd_data[:2], 16), 1, 0)
            return True
        if self._switches_alarm_lines() and not self._newer_about_the_same():
            # A command of its own: with its old number it would go before a
            # row of the I/O table already read, and that row switch it back.
            self.controller_id._base_command('B0', self.cmd_data)
            return True
        if self._writes_over_alarm_state() and self.cmd_data[:2] != '00' and not (
                self._newer_about_the_same() or self._newer_alarm_delays()):
            self.controller_id._ask_alarm_delays(int(self.cmd_data[:2], 16), self._alarm_delays_it_writes())
            return True
        if self.cmd == 'D9' and self._what_it_sets(self._as_asked()) == '00' and not any(
            newer.cmd_data[:2] == '00' for newer in self._newer_about_the_same()
        ):
            # Laid over what was asked, not over controller_id.io_table: a table
            # read from the controller meanwhile holds what this one was to change.
            table = self.cmd_data[2:]
            for newer in self._newer_about_the_same():
                start = 16 * (int(newer.cmd_data[:2], 16) - 1)
                table = table[:start] + newer.cmd_data[2:] + table[start + 16:]
            for line in polimex.ALARM_STATE_IO_LINES:
                delays = self._newer_alarm_delays(line).alarm_delays_asked
                if delays:
                    table = table[:16 * line - 8] + delays[-8:] + table[16 * line:]
            self.controller_id.write_io_table_cmd('00' + table)
            return True
        # Mask -1 (relay controller, mode 3) names one door by number, not bits.
        if self.cmd != 'D1' or int(self.rights_mask) < 0:
            return False
        rest = int(self.rights_mask)
        for newer in self._newer_about_the_same():
            rest &= ~int(newer.rights_mask)
        if not rest:
            return False
        self._queue_card_change(
            self.controller_id, self.card_number, int(self.rights_data) & rest, rest,
            alarm_right=self.alarm_right, pin_code=self._pin_code_now(), ts_code=self.ts_code,
        )
        return True

    def _queue_new(self, vals):
        """Write a command down; a setting still waiting that it changes again
        is dropped. Left there it could go out after this one and win."""
        settled = self._setting_the_same(vals, [
            ('webstack_id', '=', vals.get('webstack_id')),
            ('status', '=', 'Wait'),
        ])
        if vals['cmd'] == 'D9' and self._what_it_sets(vals) != '00':
            # One line settles that line, not the table waiting before it.
            settled = settled.filtered(lambda c: c.cmd_data[:2] != '00')
        if vals['cmd'] == 'DB' and (vals.get('cmd_data') or '')[2:4] == '01':
            # The "off" queued just before this "on" goes with it.
            settled = settled.filtered(lambda c: c.cmd_data[2:] != polimex.OUTPUT_OFF_BEFORE_ON)
        record = super().create([vals])
        settled.unlink()
        return record

    @api.model
    def _follow_moved_controllers(self, controllers):
        """Controllers now talk through another module: the rights and the
        settings still to be delivered go there with them."""
        undelivered = self.sudo().search([
            ('controller_id', 'in', controllers.ids),
            ('status', 'in', ('Wait', 'Process')),
        ]).filtered(
            lambda c: c.cmd in self._KEPT_UNTIL_DELIVERED
            or (c.cmd == 'DC' and c.cmd_data == '0303')
            or c._what_it_sets(c._as_asked()) is not None
            or c.alarm_delays_asked
            # What was changed on its inputs waits for this answer.
            or (c.cmd == 'FB' and not c.controller_id._inputs_can_be_written())
        )
        for controller in undelivered.controller_id:
            undelivered.filtered(lambda c, moved=controller: c.controller_id == moved).write({
                'webstack_id': controller.webstack_id.id,
                'status': 'Wait',
                'retries': 0,
            })

    @api.model
    def find_last_wait(self, vals):
        '''
        cmd:str - command code
        command:dict - command record dict
        '''
        domain = [
            ('webstack_id', '=', vals['webstack_id']),
            ('controller_id', '=', vals['controller_id']),
            ('cmd', '=', vals['cmd']),
            ('status', '=', 'Wait'),
        ]
        if self._what_it_sets(vals) is not None:
            # Set, changed and set back must end as it was set last.
            newest = self._setting_the_same(vals, [
                ('webstack_id', '=', vals['webstack_id']),
                ('status', '=', 'Wait'),
            ])[-1:]
            return self.browse(newest.filtered(
                lambda c: c.cmd_data == vals['cmd_data'] and c._is_the_last_word()).ids)
        if 'cmd_data' in vals.keys():
            domain.append(('cmd_data', '=', vals['cmd_data']))
        if vals.get('alarm_delays_asked'):
            domain.append(('alarm_delays_asked', '=', vals['alarm_delays_asked']))
        ret = self.search(domain)
        # Open, close, open: the first "open" waits before the "close".
        return ret[-1:].filtered(lambda c: c._is_the_last_word())

    @api.model
    def in_command_execution(self):
        pass

    @api.model_create_multi
    def create(self, vals_list: list):
        records = self.env['hr.rfid.command']
        for vals in vals_list:
            self._check_save_comms(vals)

            cmd = vals['cmd']

            if cmd not in ['DB', 'D9', 'D5', 'DE', 'D7', 'F0', 'FC', 'D6', 'B3']:
                records += self._queue_new(vals)
                continue

            res = self.find_last_wait(vals)

            if len(res) == 0:
                records += self._queue_new(vals)
                continue

            cmd_data = vals.get('cmd_data', False)

            if cmd == 'DB':
                if res.cmd_data[0] == cmd_data[0] and res.cmd_data[1] == cmd_data[1]:
                    res.cmd_data = cmd_data
                    continue
            elif cmd in ['D9', 'D5', 'DE', 'D6']:
                res.cmd_data = cmd_data
                continue
            elif cmd in ['D7', 'F0', 'FC', 'B3']:
                continue

            records += self._queue_new(vals)

            if records and len(
                    records) == 1 and not records.webstack_id.is_limit_executed_cmd_reached() and records.webstack_id.active:
                records.webstack_id.direct_execute(command_id=records)

        return records

    def write(self, vals):
        self._check_save_comms(vals)

        if 'error' in vals and vals['error'] not in self.error_codes:
            vals['error'] = '-1'

        unanswered = self.filtered(
            lambda c: c.status != 'Failure' and (c.alarm_delays_asked or c._writes_over_alarm_state())
        ) if vals.get('status') == 'Failure' else self.browse()
        res = super().write(vals)
        for command in unanswered:
            if command._newer_alarm_delays():
                continue
            if len(command.alarm_delays_asked or command._alarm_delays_it_writes()) > 8:
                command._note_in_the_controllers_log(self.env._(
                    'The alarm lines were not switched: the controller did not carry it out. Check the connection, '
                    'open the IO table, set Out8 of the row "On Delay" again and save.'))
            elif command.alarm_delays_asked:
                command._note_in_the_controllers_log(self.env._(
                    'The delays to leave and to enter the alarm lines were not saved: the controller did not '
                    'tell which alarm lines are on. Check the connection and save the IO table again.'))
        return res

    # Command Response Parsers
    def log_cmd_error_and_return_next(self, description, error, status_code, post_data='{}'):
        self.ensure_one()
        self.write({
            'status': 'Failure',
            'error': error,
            'ex_timestamp': fields.Datetime.now(),
            'response': json.dumps(post_data),
        })
        self.controller_id.report_sys_ev(description, post_data=post_data)
        return self.controller_id.webstack_id.check_for_unsent_cmd(status_code)

    @api.model
    def _parse_f0_cmd(self, data):
        return {
            F0Parse.hw_ver: str(bytes_to_num(data, 0, 2)),
            F0Parse.serial_num: str(bytes_to_num(data, 4, 4)),
            F0Parse.sw_ver: str(bytes_to_num(data, 12, 3)),
            F0Parse.inputs: bytes_to_num(data, 18, 3),
            F0Parse.outputs: bytes_to_num(data, 24, 3),
            F0Parse.time_schedules: bytes_to_num(data, 32, 2),
            F0Parse.io_table_lines: bytes_to_num(data, 36, 2),
            F0Parse.alarm_lines: bytes_to_num(data, 40, 1),
            F0Parse.mode: int(data[42:44], 16),
            F0Parse.max_cards_count: bytes_to_num(data, 44, 5),
            F0Parse.max_events_count: bytes_to_num(data, 54, 5),
        }

    def parse_f0_response(self, post_data: dict):
        self.ensure_one()
        ctrl_env = self.env['hr.rfid.ctrl'].with_user(SUPERUSER_ID)
        response = post_data['response']
        data = response['d']
        ctrl_mode = int(data[42:44], 16)
        external_db = (ctrl_mode & 0x20) > 0
        relay_time_factor = '1' if ctrl_mode & 0x40 else '0'
        interlocking_mode = (ctrl_mode & 0x10) > 0
        dual_person_mode = (ctrl_mode & 0x08) > 0
        ctrl_mode = ctrl_mode & 0x07

        f0_parse = self._parse_f0_cmd(data)

        hw_ver = f0_parse[F0Parse.hw_ver]

        if ctrl_mode < 1 or ctrl_mode > 4:
            return self.log_cmd_error_and_return_next('F0 command failure, controller sent '
                                                      'us a wrong mode', '31', 200, post_data=post_data)

        readers_count = int(data[30:32], 16)

        mode_reader_relation = {1: [1, 2], 2: [2, 4], 3: [4], 4: [4]}

        if hw_ver not in ['22', '30', '31', '32'] and \
                readers_count not in mode_reader_relation[ctrl_mode]:
            return self.log_cmd_error_and_return_next('F0 sent us a wrong reader-controller '
                                                      'mode combination', '31', 200, post_data=post_data)

        reader_env = self.env['hr.rfid.reader'].with_user(SUPERUSER_ID)
        door_env = self.env['hr.rfid.door'].with_user(SUPERUSER_ID)

        sw_ver = f0_parse[F0Parse.sw_ver]
        inputs = f0_parse[F0Parse.inputs]
        outputs = f0_parse[F0Parse.outputs]
        time_schedules = f0_parse[F0Parse.time_schedules]
        io_table_lines = f0_parse[F0Parse.io_table_lines]
        alarm_lines = f0_parse[F0Parse.alarm_lines]
        max_cards_count = f0_parse[F0Parse.max_cards_count]
        max_events_count = f0_parse[F0Parse.max_events_count]
        serial_num = f0_parse[F0Parse.serial_num]

        old_ctrl = ctrl_env.sudo().search([
            ('serial_number', '=', serial_num)
        ], limit=1)

        ctrl_already_existed = False
        if old_ctrl:
            if old_ctrl.webstack_id == self.controller_id.webstack_id:
                ctrl_already_existed = True
            else:
                # old_ctrl.webstack_id = self.controller_id.webstack_id
                self.controller_id.webstack_id.sys_log(
                    _('A controller with serial number %s is already registered in the system. '
                      'It is no possible to have 2 controllers wit same serial numbers.') % serial_num
                )
                self.controller_id.unlink()
                return

        old_reader_count = len(self.controller_id.reader_ids)
        old_door_count = len(self.controller_id.door_ids)
        new_reader_count = 0
        new_door_count = 0

        def create_door(name, number):
            # If the controller is a vending controller
            nonlocal old_door_count
            nonlocal new_door_count

            door_dict = {
                'name': name,
                'number': number,
                'controller_id': self.controller_id.id,
            }

            if new_door_count < old_door_count:
                new_door_count += 1
                _door = self.controller_id.door_ids[new_door_count - 1]
                door_dict.pop('name')
                _door.write(door_dict)
                return _door

            if self.controller_id.is_vending_ctrl(hw_ver):
                return None
            return door_env.create(door_dict)

        def create_reader(name, number, reader_type, door_id=None):
            create_dict = {
                'name': '%s (%s)' % (name, (reader_type == '0') and _('In') or _('Out')),
                'number': number,
                'reader_type': reader_type,
                'controller_id': self.controller_id.id,
            }

            nonlocal old_reader_count
            nonlocal new_reader_count

            if door_id is not None:
                create_dict['door_id'] = door_id

            if new_reader_count < old_reader_count:
                new_reader_count += 1
                _reader = self.controller_id.reader_ids[new_reader_count - 1]
                create_dict.pop('name')
                _reader.write(create_dict)
                return _reader

            return reader_env.create(create_dict)

        def add_door_to_reader(_reader, _door):
            _reader.door_ids += _door

        def gen_d_name(door_num, controller_id):
            name = _('Door %d of ctrl id %d (%s)') % (door_num, controller_id.ctrl_id, controller_id.name)
            return name

        if self.controller_id.is_relay_ctrl(hw_ver):
            if ctrl_mode == 1 or ctrl_mode == 3:
                reader = create_reader('R1', 1, '0')
                for i in range(outputs):
                    door = create_door(gen_d_name(i + 1, self.controller_id), i + 1)
                    add_door_to_reader(reader, door)
                for i in range(1, readers_count):
                    create_reader('R' + str(i + 1), i + 1, '0')
            elif ctrl_mode == 2:

                if outputs > 16 and readers_count < 2:
                    return self.log_cmd_error_and_return_next('F0 sent us too many outputs and not enough readers',
                                                              '31', 200, post_data=post_data)
                io_size = 8 if outputs % 8 == 0 else 10
                io_count = outputs // io_size
                reader1 = create_reader('R1', 1, '0')
                reader2 = create_reader('R2', 2, '0')
                if io_count == 1:
                    for i in range(io_size):
                        door = create_door(gen_d_name(i + 1, self.controller_id), i + 1)
                        add_door_to_reader(reader1, door)
                elif io_count == 2:
                    for i in range(io_size):
                        door = create_door(gen_d_name(i + 1, self.controller_id), i + 1)
                        add_door_to_reader(reader1, door)
                    # for i in range(io_size, io_size*io_count):
                    #     door = create_door(gen_d_name(i + 1, self.controller_id), i + 1) # !!!!!!!!!!!!!!!!!!
                    #     add_door_to_reader(reader2, door)
                    for i in range(io_size):
                        door = create_door(gen_d_name(io_size + i + 1, self.controller_id), 16 + i + 1)
                        add_door_to_reader(reader2, door)
                elif io_count == 3:
                    for i in range(min(io_size * 2, 16)):
                        door = create_door(gen_d_name(i + 1, self.controller_id), i + 1)
                        add_door_to_reader(reader1, door)
                    for i in range(16, 16 + io_size):
                        door = create_door(gen_d_name(i + 1, self.controller_id), i + 1)
                        add_door_to_reader(reader2, door)
                elif io_count == 4:
                    for i in range(min(io_size * 2, 16)):
                        door = create_door(gen_d_name(i + 1, self.controller_id), i + 1)
                        add_door_to_reader(reader1, door)
                    for i in range(min(io_size * 2, 16), min(io_size * io_count, 32)):
                        door = create_door(gen_d_name(i + 1, self.controller_id), i + 1)
                        add_door_to_reader(reader2, door)

            else:
                raise exceptions.ValidationError(_('Got controller mode=%d for hw_ver=%s???')
                                                 % (ctrl_mode, hw_ver))
        else:
            if ctrl_mode == 1 or ctrl_mode == 3:
                last_door = create_door(gen_d_name(1, self.controller_id), 1)
                last_door = last_door.id
                create_reader('R1', 1, '0', last_door)
                if readers_count > 1:
                    create_reader('R2', 2, '1', last_door)
            elif ctrl_mode == 2 and readers_count == 4:
                last_door = create_door(gen_d_name(1, self.controller_id), 1)
                last_door = last_door.id
                create_reader('R1', 1, '0', last_door)
                create_reader('R2', 2, '1', last_door)
                last_door = create_door(gen_d_name(2, self.controller_id), 2)
                last_door = last_door.id
                create_reader('R3', 3, '0', last_door)
                create_reader('R4', 4, '1', last_door)
            else:  # (ctrl_mode == 2 and readers_count == 2) or ctrl_mode == 4
                last_door = create_door(gen_d_name(1, self.controller_id), 1)
                if last_door:
                    last_door = last_door.id
                else:
                    last_door = None
                create_reader('R1', 1, '0', last_door)
                last_door = create_door(gen_d_name(2, self.controller_id), 2)
                if last_door:
                    last_door = last_door.id
                else:
                    last_door = None
                create_reader('R2', 2, '0', last_door)

            if ctrl_mode == 3:
                last_door = create_door(gen_d_name(2, self.controller_id), 2)
                last_door = last_door.id
                create_reader('R3', 3, '0', last_door)
                last_door = create_door(gen_d_name(3, self.controller_id), 3)
                last_door = last_door.id
                create_reader('R4', 4, '0', last_door)
            elif ctrl_mode == 4:
                last_door = create_door(gen_d_name(3, self.controller_id), 3)
                last_door = last_door.id
                create_reader('R3', 3, '0', last_door)
                last_door = create_door(gen_d_name(4, self.controller_id), 4)
                last_door = last_door.id
                create_reader('R4', 4, '0', last_door)

        if old_reader_count > new_reader_count:
            self.controller_id.reader_ids[new_reader_count: old_reader_count].unlink()
        if old_door_count > new_door_count:
            self.controller_id.door_ids[new_door_count: old_door_count].unlink()

        if self.controller_id.serial_number is False:
            self.controller_id.name = _('{hw_type} SN:{serial} ID:{id}').format(
                hw_type=self.controller_id.get_ctrl_model_name(hw_ver),
                serial=serial_num,
                id=self.controller_id.ctrl_id
            )

        ctrl_dict = {
            'hw_version': hw_ver,
            'serial_number': serial_num,
            'sw_version': sw_ver,
            'inputs': inputs,
            'outputs': outputs,
            'readers': readers_count,
            'time_schedules': time_schedules,
            'io_table_lines': io_table_lines,
            # 'io_table': self.controller_id.get_default_io_table(hw_ver, sw_ver, ctrl_mode),
            'alarm_lines': alarm_lines,
            'mode': ctrl_mode,
            'external_db': external_db,
            'relay_time_factor': relay_time_factor,
            'interlocking_mode': interlocking_mode,
            'dual_person_mode': dual_person_mode,
            'max_cards_count': max_cards_count,
            'max_events_count': max_events_count,
            'last_f0_read': fields.datetime.now(),
        }
        if (self.controller_id.hw_version, self.controller_id.serial_number) != (hw_ver, serial_num):
            # Another device in its place: what the old one said about its
            # hotel readers and its inputs does not hold for it.
            ctrl_dict.update({
                'hotel_readers': 0,
                'hotel_readers_card_presence': 0,
                'hotel_readers_buttons_pressed': 0,
                'outputs_turned': 0,
                'outputs_known': False,
            })
        other_firmware = ctrl_already_existed and self.controller_id.sw_version != sw_ver
        if other_firmware or (self.controller_id.hw_version, self.controller_id.serial_number) != (hw_ver, serial_num):
            # Another device, or a firmware that may read the same bytes about
            # its inputs in another way: it is asked how they are set.
            ctrl_dict['inputs_known'] = False
            if other_firmware and self.controller_id.inputs_known:
                # What was changed while it was known goes out as changed.
                self.controller_id._hold_back_inputs()
        if ctrl_mode != self.controller_id.mode and self.controller_id.mode is not None and ctrl_already_existed:
            # ctrl_dict['io_table'] = polimex.get_default_io_table(hw_ver, sw_ver, ctrl_mode)
            # The mode is what the controller reports: written as such, it is
            # not sent back to it as a new mode change (D5 + F0 again).
            self.controller_id.with_context(from_controller=True).write(ctrl_dict)
            new_io = polimex.get_default_io_table(int(hw_ver), ctrl_mode)
            if new_io:
                self.controller_id.change_io_table(new_io)
        else:
            self.controller_id.with_context({'from_controller': True}).write(ctrl_dict)
        if not self.controller_id.inputs_known:
            self.controller_id._hold_back_inputs()
            if ctrl_already_existed:
                self.controller_id._ask_for_the_inputs()

        cmd_env = self.env['hr.rfid.command'].sudo()

        if not ctrl_already_existed:
            if self.controller_id.alarm_lines > 0:
                self.controller_id._setup_alarm_lines()
                self.controller_id.read_alarm_lines_setup()
            self.controller_id.synchronize_clock_cmd()
            self.controller_id.delete_all_cards_cmd()
            self.controller_id.delete_all_events_cmd()
            if not self.controller_id.is_temperature_ctrl():
                self.controller_id.read_readers_mode_cmd()
            self.controller_id.read_io_table_cmd()
            self.controller_id.read_input_masks_cmd()
            if self.controller_id._keeps_output_schedules():
                self.controller_id.read_outputs_ts_cmd()
            self.controller_id.read_status()

        if self.controller_id.is_temperature_ctrl():
            self.controller_id.read_cards_cmd()
            self.controller_id.temp_range_cmd()
        if not self.controller_id.is_relay_ctrl() and \
                not self.controller_id.is_temperature_ctrl() and \
                ((self.controller_id.readers == 2 and ctrl_mode == 1) or \
                 (self.controller_id.readers > 2 and ctrl_mode < 4)) and \
                not ctrl_already_existed:
            self.controller_id.read_anti_pass_back_mode_cmd()

    # Communication Helpers
    def send_command(self, status_code):
        if len(self) > 1:
            command = self[0]
        else:
            command = self
        command.status = 'Process'
        cmd = {
            'cmd': {
                'id': command.controller_id.ctrl_id,
                'c': command.cmd[:2],
                'd': command.cmd_data,
            }
        }
        json_cmd = {
            'status': status_code,
            'cmd': cmd['cmd']
        }
        # Commands addons
        if command.cmd == 'D1':
            if command.controller_id.is_temperature_ctrl():
                sensor_uid = ''.join(["0" + c for c in command.card_number])
                json_cmd['cmd']['d'] = sensor_uid + "%.2d" % int(command.pin_code) + "%.2d" % int(command.ts_code)
                pass
            elif command.controller_id.is_relay_ctrl():
                card_num = ''.join(list('0' + ch for ch in command.card_number))
                rights_data = '%03d%03d%03d%03d' % (
                    (int(command.rights_data) >> (3 * 8)) & 0xFF,
                    (int(command.rights_data) >> (2 * 8)) & 0xFF,
                    (int(command.rights_data) >> (1 * 8)) & 0xFF,
                    (int(command.rights_data) >> (0 * 8)) & 0xFF,
                )
                if command.controller_id.mode == 3:
                    rights_mask = '255255255255'
                else:
                    rights_mask = '%03d%03d%03d%03d' % (
                        (int(command.rights_mask) >> (3 * 8)) & 0xFF,
                        (int(command.rights_mask) >> (2 * 8)) & 0xFF,
                        (int(command.rights_mask) >> (1 * 8)) & 0xFF,
                        (int(command.rights_mask) >> (0 * 8)) & 0xFF,
                    )
                rights_data = ''.join(list('0' + ch for ch in rights_data))
                rights_mask = ''.join(list('0' + ch for ch in rights_mask))
                json_cmd['cmd']['d'] = card_num + rights_data + rights_mask
            else:
                card_num = ''.join(list('0' + ch for ch in command.card_number))
                pin_code = ''.join(list('0' + ch for ch in command.pin_code))
                ts_code = str(command.ts_code)
                rights_data = '{:02X}'.format(int(command.rights_data))
                rights_mask = '{:02X}'.format(int(command.rights_mask))
                if command.controller_id.is_alarm_ctrl():
                    json_cmd['cmd']['d'] = card_num + pin_code + ts_code + rights_data + rights_mask + (
                            command.alarm_right and rights_data or '00') + (
                                                   command.alarm_right and rights_mask or '00')
                else:
                    json_cmd['cmd']['d'] = card_num + pin_code + ts_code + rights_data + rights_mask

        if command.cmd == 'D7':
            dt = datetime.datetime.now()
            dt += command.webstack_id._get_tz_offset()

            json_cmd['cmd']['d'] = '{:02}{:02}{:02}{:02}{:02}{:02}{:02}'.format(
                dt.second, dt.minute, dt.hour, dt.weekday() + 1, dt.day, dt.month, dt.year % 100
            )
        command.request = json.dumps(json_cmd)
        return json_cmd
