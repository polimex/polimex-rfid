import json
import re
from datetime import timedelta

from odoo.addons.hr_rfid.models.hr_rfid_door import HrRfidDoor
from odoo.addons.hr_rfid.controllers.polimex import bytes_to_num
from odoo import fields, models, api, exceptions, _, SUPERUSER_ID
from odoo.fields import Domain
from enum import Enum

from .command_right_mixin import RIGHT_ARM_DISARM

import logging

_logger = logging.getLogger(__name__)
from odoo.addons.hr_rfid.controllers import polimex

HEX_DATA = re.compile('[0-9A-Fa-f]*')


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
        ('15', 'Firmware Is Being Written to a Controller (WebSDK)'),
        ('20', 'No Response from controller (WebSDK)'),
        ('21', 'Bad JSON Structure (WebSDK)'),
        ('22', 'Bad CRC from Controller (WebSDK)'),
        ('23', 'Bridge is Currently in Use (WebSDK)'),
        ('24', 'Internal Error, Try Again (WebSDK)'),
        ('30', 'No response from the Module'),
        ('31', 'Incorrect Data Response'),
        ('32', 'Not Sent to the Module in Time'),
        ('95', 'Answer Came Without Its Data'),
        (polimex.ERROR_LOGIN_REFUSED, 'The Module Refused the Password'),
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

    asked_at = fields.Datetime(
        help='When the command was last asked for: when it was created, when the same button '
             'was pressed again while it was still waiting, or when it was marked to be sent '
             'again. A door opened or closed from the screen that has not gone out within a '
             'minute of this is closed and is not sent later.',
        # No default: it would be written into every command already there
        # when the column is added. create() sets it; an older command has
        # none and is read by its creation date (_close_past_their_moment).
        readonly=True,
        copy=False,
    )

    sent_at = fields.Datetime(
        help='When the command was last handed to the module. A command that gets no answer '
             'shortly after that is handed over again, or closed as failed.',
        readonly=True,
        copy=False,
    )

    sent_on_channel = fields.Boolean(
        string='Sent in Real Time',
        help='Set when the command was last handed to the module over its real-time connection. '
             'The module knows such a command by its number, so it can be handed over again right '
             'after a reconnect without being carried out twice. A command handed over in the '
             'reply to a report of the module has no number the module knows.',
        readonly=True,
        copy=False,
    )

    delay_told_at = fields.Datetime(
        string='Delay Reported',
        help='When the system events of the controller said that this emergency has not been confirmed yet. '
             'It is said once each time the emergency is asked for.',
        readonly=True,
        copy=False,
    )

    alarm_delays_asked = fields.Char(
        string='Alarm Delays to Write',
        help='Set on a command that reads the row "On Delay" or "Off Delay" of the IO table: the new delays, '
             'written once the controller has told which alarm lines are on. Empty when the row is only read.',
        # On a hotel RF189 with OUT8 before the delays, when its lines are switched.
        readonly=True,
    )

    single_attempt = fields.Boolean(
        string='Sent Once',
        help='Set on a command that is handed to the module only once: an answer to something '
             'the controller asked at that moment (may this card open the door, how much credit '
             'does it have), a door opened or closed from the screen, or routine upkeep that its '
             'schedule repeats anyway. Left without an answer, it is closed as failed instead of '
             'being sent again later.',
        readonly=True,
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
    rights_mask = fields.Char(
        string='Rights Mask (debug info)',
        help='Binary mask indicating which access rights are being modified. Used for debugging purposes.',
    )

    alarm_right = fields.Boolean(
        string='Alarm Data (debug info)', 
        default=False,
        help='Indicates if this command includes alarm-related access rights. Used for debugging purposes.',
    )

    def _explain_a_refused_card_schedule(self):
        """Say in words why a controller refused to take a card.

        The controller answers a card write whose schedule it cannot hold with
        "wrong value" (e=4), and the whole card stays off it. On the models with
        a known limit (polimex.CARD_SCHEDULE_MAX) that cause is certain when the
        command carried a schedule above it, so the controller's log names the
        card, the schedule and the numbers the controller takes.
        """
        for command in self.filtered(lambda c: c.cmd == 'D1' and c.error == '4'):
            controller = command.controller_id
            highest = controller._card_schedule_max()
            code = command.ts_code or ''
            numbers = [int(code[i:i + 2], 16) for i in range(0, len(code) - 1, 2)]
            if highest is None or not numbers or max(numbers) <= highest:
                continue
            controller.report_sys_ev(self.env._(
                'Card %(card)s was not written to the controller: its time '
                'schedule is number %(number)d, and this controller takes time '
                'schedules numbered 0 to %(highest)d for a card.',
                card=command.card_number, number=max(numbers), highest=highest))

    @api.depends('cmd')
    def _compute_cmd_name(self):
        def find_desc(cmd):
            for it in HrRfidCommands.commands:
                if it[0] == cmd:
                    return it[1]

        for record in self:
            record.name = str(record.cmd) + ' ' + find_desc(record.cmd)

    # Who may pass and when: the rights of a card, a time schedule and the public
    # holidays it goes by. Written once, when they change, so nothing repeats
    # them while they wait (the holidays: only after they failed). With
    # them stays the erasing of all cards (DC 0303) they were written after.
    _KEPT_UNTIL_DELIVERED = ('D1', 'D3', 'D4')

    @api.autovacuum
    def _gc_clean_old_commands(self):
        """
        Clean up old command records in batches to prevent timeout.

        Only commands that are over are removed. A change that has not reached
        its controller yet (a card taken away while the module was out of
        touch) is kept however long it waits: deleted, the controller would
        go on letting that card in once the module is back, with nothing left
        here to say so (_KEPT_UNTIL_DELIVERED). So is an emergency, on or off
        (_emergency_domain): it goes out however late, as it was told in the
        log. Everything else goes: a door must not open weeks later.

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
        has_more = False  # Track if we hit max batch limit (for re-queue)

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
                    self.env.cr.execute("""
                        DELETE FROM hr_rfid_command
                        WHERE id IN (
                            SELECT id FROM hr_rfid_command
                            WHERE create_date < %s
                              AND NOT (
                                  COALESCE(status, '') IN ('Wait', 'Process')
                                  AND (cmd IN %s OR (cmd = 'DC' AND cmd_data = '0303')
                                       OR (cmd = 'DB' AND cmd_data LIKE %s AND single_attempt IS NOT TRUE))
                              )
                            ORDER BY id
                            LIMIT %s
                        )
                    """, (cutoff_date, self._KEPT_UNTIL_DELIVERED,
                          polimex.EMERGENCY_COMMAND_START + '%', batch_size))

                    deleted_count = self.env.cr.rowcount

                    if deleted_count == 0:
                        _logger.info("Batch %d: No more old commands to delete", batch_num)
                        break

                    # Commit after each batch (ir.autovacuum pattern)
                    self.env.cr.commit()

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
                    self.env.cr.rollback()

                    if consecutive_errors >= max_consecutive_errors:
                        _logger.error(
                            "Stopping GC after %d consecutive errors",
                            consecutive_errors
                        )
                        break

            # Check if we hit max batches (may have more records to delete)
            if batch_num >= max_batches:
                has_more = True
                _logger.info(
                    "Hit max batch limit (%d), may have more old commands",
                    max_batches
                )

            _logger.info(
                "GC completed: deleted %d command records in %d batches (has_more=%s)",
                total_deleted,
                batch_num,
                has_more
            )

        except Exception as e:
            _logger.error(
                "Fatal error in GC: %s (deleted %d records before error)",
                str(e),
                total_deleted,
                exc_info=True
            )

        # Return tuple for Odoo 19 autovacuum re-queue support
        # If has_more is True, this method will be re-queued for another run
        return total_deleted, has_more

    def _right_it_needs(self, again=False):
        """The right a person needs to send this command, or None.

        :param again: asked for the button that sends a command again. A row
            with the delays of an alarm line then goes out with the state the
            lines have now, so it needs the right only when it was to switch
            them.

        The commands that move something at the site: an output (a lock, the
        siren, an alarm line, the emergency) and what switches alarm lines on
        or off. Reading and setting up the controller need none of the three,
        and B0 is that: its first byte says whether the set-up of the alarm
        lines is read (01) or written (00); the firmware takes nothing else.
        """
        self.ensure_one()
        # Two characters are what send_command puts on the wire: DB2 is a DB.
        if (self.cmd or '')[:2] == 'DB':
            return self.controller_id._right_to_switch(self.cmd_data)
        delays = self.alarm_delays_asked or ''
        if self._writes_over_alarm_state():
            if not again or self.cmd_data[:2] == '00':
                return RIGHT_ARM_DISARM
            delays = self._alarm_delays_it_writes()
        if len(delays) > 8:
            return RIGHT_ARM_DISARM
        return None

    def _check_right_to_send(self, again=False):
        """Refuse a person who puts in the queue what a button would refuse.

        The buttons check the right themselves and queue as the superuser.
        """
        if self.env.su:
            return
        for command in self.sudo():
            right = command._right_it_needs(again)
            if right:
                command.controller_id.with_env(self.env)._check_command_right(right)

    def _check_data_can_be_read(self):
        """Refuse a person whose data the controller could not read."""
        if self.env.su:
            return
        for command in self.sudo():
            if not HEX_DATA.fullmatch(command.cmd_data or ''):
                raise exceptions.ValidationError(self.env._(
                    'The data "%(data)s" of the command cannot be sent to a controller. '
                    'Write it only with the digits 0-9 and the letters A-F, without spaces.',
                    data=command.cmd_data))

    def resend_action(self):
        self._check_right_to_send(again=True)
        over = self.filtered(lambda cmd: cmd.status in ['Failure', 'Process'])
        # An old "give" sent after the card was taken away would open the door.
        replaced = over.filtered(lambda cmd: (
            cmd._newer_about_the_same() or cmd.cmd == 'DD' or cmd._goes_after_an_off() or cmd._is_the_off_before_an_on()
            or cmd._writes_over_alarm_state() or (cmd.alarm_delays_asked and cmd._newer_alarm_delays())
            or (cmd._switches_alarm_lines() and cmd.controller_id._keeps_alarm_state_in_io_table())))
        outdated = replaced.filtered(lambda cmd: not cmd._ask_again_what_still_holds())
        for c in over - replaced:
            if c._is_emergency():
                c.sudo().controller_id._emergency_is_asked_for(c.cmd_data[2:4] == '01')
            c.write({
                'status': 'Wait',
                'retries': 0,
                'response': None,
                'error': '0',
                'pin_code': c._pin_code_now(),
                # Sending it again is asking for it now: its moment starts over.
                'asked_at': fields.Datetime.now(),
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
    @api.private
    @api.model
    def read_controller_information_cmd(self, controller):
        return self.with_user(SUPERUSER_ID).create([{
            'webstack_id': controller.webstack_id.id,
            'controller_id': controller.id,
            'cmd': 'F0',
        }])

    @api.private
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

    @api.private
    @api.model
    def read_readers_mode_cmd(self, controller):
        return self.create([{
            'webstack_id': controller.webstack_id.id,
            'controller_id': controller.id,
            'cmd': 'F6',
        }])

    @api.private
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

    @api.private
    @api.model
    def delete_all_cards_cmd(self, controller):
        return self._system_init(controller, 3)

    @api.private
    @api.model
    def delete_all_events_cmd(self, controller):
        return self._system_init(controller, 4)

    @api.private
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

    @api.private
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
        ctrl._wait_for_the_portion_being_written()
        commands = self.with_user(SUPERUSER_ID)
        # What waits ahead of an erasing of all cards is erased with them.
        erasing = commands.search([
            *self._erasing_domain(),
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
        # The module answers a command it was once sent from memory, whatever is
        # in it now: nothing is added to one of those.
        if last and last.alarm_right == alarm_right and not last.sent_at:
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

    @api.private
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

    @api.private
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

    @api.private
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

    # ------------------------------------------------------------------
    # The queue: which command is next, and when one is given up
    # ------------------------------------------------------------------
    @api.model
    def _next_waiting(self, webstack):
        """The next command to hand to this module: the oldest one that waits.

        In the order they were asked for - the set-up of a controller is a
        sequence, and so is what happens to one card. Two go before the rest:
        an emergency (_next_about_an_emergency), and then a door opened or
        closed from the screen: somebody stands there,
        and behind the cards of a large change it would wait past its moment
        and be closed unsent. One rule for both deliveries: the answer to a
        module's report and the real-time channel ask it here.
        """
        self._close_past_their_moment(webstack)
        urgent = self._next_about_an_emergency(webstack)
        if urgent:
            return urgent
        waiting = Domain([
            ('webstack_id', '=', webstack.id),
            ('status', '=', 'Wait'),
        ]) & self._still_in_time_domain()
        doors = self.search(
            waiting & Domain('single_attempt', '=', True)
            & Domain('cmd', 'not in', polimex.ROUTINE_COMMANDS), order='id asc')
        # Not past an older command about the same output: handed over after
        # this one, that would undo it.
        door = doors.filtered(lambda c: not c._waits_behind_another())[:1]
        if door or webstack._line_rests():
            # A door is tried also while the line rests: whether it is free by
            # now, only the module knows.
            return door
        command = self.search(waiting, order='id asc', limit=1)
        if not command and webstack.line_taken_until:
            # Nothing waits for the line any more: the next time it is taken
            # is a new one, with its own line in the log.
            webstack.sudo().line_taken_until = False
        return command

    @api.model
    def _next_about_an_emergency(self, webstack):
        """The emergency that waits for this module, on or off, and then the
        reading that tells whether one has ended.

        One tried already goes after the others: a controller that does not
        answer must not keep the doors of the rest shut.
        """
        waiting = Domain([('webstack_id', '=', webstack.id), ('status', '=', 'Wait')])
        for command in self.search(waiting & self._emergency_domain(), order='retries asc, id asc'):
            if not command._held_by_the_line() and not command._waits_behind_another():
                return command
        if webstack._line_rests():
            return self.browse()
        return self.search(waiting & Domain('cmd', '=', 'B3'), order='id asc').filtered(
            lambda c: c._decides_an_emergency() and not c._waits_behind_another())[:1]

    @api.model
    def _emergency_domain(self):
        """The emergency of a controller called or ended from Odoo: what
        _is_emergency says of one command."""
        return Domain([
            ('cmd', '=', 'DB'), ('single_attempt', '=', False),
            ('cmd_data', '=like', polimex.EMERGENCY_COMMAND_START + '%'),
        ])

    def _is_emergency(self):
        """The emergency of a controller called or ended from Odoo."""
        self.ensure_one()
        return self.cmd == 'DB' and not self.single_attempt \
            and (self.cmd_data or '').startswith(polimex.EMERGENCY_COMMAND_START)

    @api.model
    def _tell_of_emergencies_that_wait(self):
        """Say once in the log of a controller that its emergency has not been
        confirmed for a minute: the module is out of touch, or its line is
        taken. The command stays in the queue. Called every minute.
        """
        since = fields.Datetime.now() - timedelta(seconds=polimex.EMERGENCY_WAITS_S)
        waiting = self.sudo().search(
            self._emergency_domain() & Domain('status', 'in', ('Wait', 'Process')) & (
                Domain('asked_at', '<=', since)
                | (Domain('asked_at', '=', False) & Domain('create_date', '<=', since))
            ), order='id')
        for command in waiting:
            told = command.delay_told_at
            if told and told >= (command.asked_at or command.create_date) or command._newer_about_the_same():
                continue
            try:
                with self.env.cr.savepoint():
                    command.delay_told_at = fields.Datetime.now()
                    command.controller_id.report_sys_ev(self.env._(
                        'The controller has not confirmed the emergency yet, so its doors may still be locked. '
                        'Open them on site. The emergency is sent by itself as soon as the module takes commands.'
                    ) if command.cmd_data[2:4] == '01' else self.env._(
                        'The controller has not confirmed the end of the emergency yet, so its doors may still be '
                        'open. It is sent by itself as soon as the module takes commands.'))
            except Exception:
                # Tried again at the next minute; the others are told now.
                _logger.warning(
                    'Controller %s has not confirmed its emergency, and the line for its log could not be written.',
                    command.controller_id.id, exc_info=True)

    def _decides_an_emergency(self):
        """This reading of the status is waited for to know whether there is one."""
        self.ensure_one()
        ctrl = self.controller_id
        return ctrl.emergency_not_confirmed or 0 < ctrl.emergency_asked_from <= self.id

    def _gives_way_to_an_emergency(self):
        """This one went without an answer. Before it is handed over again: an
        emergency that waits goes first, and an emergency lets the others pass.

        :return: whether it was put back to wait
        """
        self.ensure_one()
        if not self._is_emergency() and not self._next_about_an_emergency(self.webstack_id):
            return False
        self.status = 'Wait'
        return True

    def _held_by_the_line(self):
        """Not to be handed over now: the module's line is taken and this can wait."""
        self.ensure_one()
        if not self.webstack_id._line_rests() or self._meant_for_the_moment():
            return False
        # An emergency is tried all the same, but not again a moment later.
        return not self._is_emergency() or self._is_still_awaited()

    def _finds_the_line_taken(self, error):
        """The module did not even try: its line to the controllers is in use.

        A module that had no room for the command time after time is taken for
        one whose line is taken: nothing reached the controller either way,
        and a change of access must not be dropped for it.
        """
        self.ensure_one()
        return error in polimex.ERRORS_LINE_TAKEN or (
            error == polimex.ERROR_NO_ROOM
            and not self.single_attempt and not self._may_be_sent_again())

    def _wait_for_the_line(self, error, post_data):
        """Put the command back in its place and let the module's queue rest.

        Not an attempt: nothing was sent to the controller. What was meant for
        the moment is closed instead, with its line in the log, and so is
        routine upkeep, which its schedule repeats.
        """
        self.ensure_one()
        module = self.webstack_id.sudo()
        begins = not module.line_taken_until
        # Pending writes go first: a savepoint sends them as it begins, and a
        # conflict of THOSE is not one about the rest.
        self.env.cr.flush()
        try:
            with self.env.cr.savepoint():
                module.line_taken_until = fields.Datetime.now() + timedelta(
                    seconds=polimex.LINE_TAKEN_PAUSE_S)
                module.flush_recordset(['line_taken_until'])
        except polimex.RUN_AGAIN_ERRORS:
            # The module reported at this very moment. Run again, the request
            # would send a door command twice; without the rest the queue is
            # only refused once more.
            module.invalidate_recordset(['line_taken_until'], flush=False)
            _logger.info('The rest of module %s was not kept: it reported meanwhile.', module.serial)
        vals = {'status': 'Wait', 'response': json.dumps(post_data)}
        if error == polimex.ERROR_NO_ROOM:
            # Those attempts never reached the controller.
            vals['retries'] = 0
        if self.single_attempt:
            vals.update({
                'status': 'Failure',
                'error': error,
                'ex_timestamp': fields.Datetime.now(),
            })
        self.write(vals)
        if begins:
            # Once, not at every offer until the line is free.
            if error == polimex.ERROR_LINE_WRITES_FIRMWARE:
                description = self.env._(
                    'The module is writing firmware to one of its controllers and takes no other commands '
                    'meanwhile. Changes of cards and settings wait and go out by themselves after that.')
            elif error == polimex.ERROR_LINE_IS_BRIDGED:
                description = self.env._(
                    'A program is connected to the controllers through the module, so the module takes no other '
                    'commands. Changes of cards and settings wait and go out by themselves once it disconnects.')
            else:
                description = self.env._(
                    'The module does not take commands for its controllers now. Changes of cards and settings '
                    'wait and are offered to it again every minute. If this goes on, check whether a program '
                    'is connected to the controllers through the module.')
            self._note_in_the_controllers_log(description)
        self._say_the_moment_passed()

    def _say_the_moment_passed(self):
        """The module did not take a door command: say so where the operator looks."""
        self.ensure_one()
        if not self._meant_for_the_moment():
            return
        cmd_names = dict(self._fields['cmd']._description_selection(self.env))
        self._note_in_the_controllers_log(self.env._(
            '"%(command)s" was not carried out: the line to the controllers is in use, so nothing was '
            'changed. It is not sent later, because it was meant for that moment. Try again once the '
            'line is free.',
            command=cmd_names.get(self.cmd, self.cmd)))

    @api.model
    def _moment_started_before(self):
        return fields.Datetime.now() - timedelta(
            seconds=polimex.MOMENT_COMMAND_WAIT_S)

    @api.model
    def _still_in_time_domain(self):
        """Commands that may still go out: all but those past their moment.

        Whoever picks a waiting command (_next_waiting, find_last_wait) asks
        with this, so a command past its moment is never handed over or taken
        up again - also in the instant before it has been closed.
        """
        since = self._moment_started_before()
        return (
            Domain('single_attempt', '=', False)
            | Domain('cmd', 'in', polimex.ROUTINE_COMMANDS)
            | Domain('asked_at', '>=', since)
            # A command from before asked_at was kept has none: its creation
            # is when it was asked for.
            | (Domain('asked_at', '=', False) & Domain('create_date', '>=', since))
        )

    @api.model
    def _close_past_their_moment(self, webstack=None):
        """Close what was meant for a moment and has waited past it unsent.

        A door opened from the screen for a module that only calls in (behind
        NAT, or with its real-time connection down) waits for the module's
        next report. A module out of touch for an hour used to open the door
        an hour late. Now the command is closed once it has waited
        polimex.MOMENT_COMMAND_WAIT_S, with a line in the controller's log.

        Asked wherever a waiting command is picked and every minute by the
        scheduler, so the operator is told while the module is still silent.
        The closing is bookkeeping: what keeps a late command from going out
        is _still_in_time_domain. So when another transaction is closing the
        same command at the same moment, this one leaves it to the other -
        a scheduler's run is not replayed, and must not be undone for every
        module because of one command.

        :param webstack: only this module's commands; all modules without it
        """
        since = self._moment_started_before()
        domain = Domain([
            ('status', '=', 'Wait'),
            ('single_attempt', '=', True),
            ('cmd', 'not in', polimex.ROUTINE_COMMANDS),
        ]) & (
            Domain('asked_at', '<', since)
            | (Domain('asked_at', '=', False) & Domain('create_date', '<', since))
        )
        if webstack is not None:
            domain &= Domain('webstack_id', '=', webstack.id)
        late = self.sudo().search(domain)
        if not late:
            return
        try:
            with self.env.cr.savepoint():
                late._close_not_sent()
        except polimex.RUN_AGAIN_ERRORS:
            _logger.info(
                'Commands %s are past their moment and are being closed by '
                'another transaction; left to it.', late.ids)

    def _close_not_sent(self):
        """Give up commands that never went out, and say so in the log.

        Unlike _close_unanswered nothing reached the module, so the door is
        known to be as it was; the line says that. Why it did not go out is
        not known here - the module was out of touch, or it was busy with
        the commands queued before this one - so the line names both.
        """
        cmd_names = dict(self._fields['cmd']._description_selection(self.env))
        for command in self.filtered(lambda c: c.status == 'Wait'):
            command.write({
                'status': 'Failure',
                'error': polimex.ERROR_NOT_SENT,
                'ex_timestamp': fields.Datetime.now(),
            })
            description = self.env._(
                '"%(command)s" was not sent: the module did not take it '
                'within %(seconds)d seconds. It is not sent later, because it '
                'was meant for that moment, so nothing was changed. Check that '
                'the module is in touch; if other commands are waiting for '
                'it, try again once they have gone out.',
                command=cmd_names.get(command.cmd, command.cmd),
                seconds=polimex.MOMENT_COMMAND_WAIT_S)
            command._note_in_the_controllers_log(description)

    def _is_still_awaited(self):
        """Handed over so recently that the module may still be carrying it out.

        A command from before this was recorded has no time of sending; it is
        treated as long overdue, which is how it was treated until now. So is
        one whose time of sending lies ahead of the clock by more than the
        patience itself: a server clock that was set back must not hold the
        queue until it catches up.
        """
        self.ensure_one()
        patience = timedelta(seconds=polimex.CMD_ANSWER_TIMEOUT_S)
        now = fields.Datetime.now()
        return bool(self.sent_at) and now - patience < self.sent_at < now + patience

    def _may_be_sent_again(self):
        self.ensure_one()
        return not self.single_attempt and self.retries < polimex.CMD_MAX_RETRIES

    def _meant_for_the_moment(self):
        """Sent once because it belongs to a moment - not routine upkeep.

        Routine upkeep (the clock, the status reading) is sent once too, but a
        late delivery of it harms nobody; a door released minutes late does.
        """
        self.ensure_one()
        return self.single_attempt and self.cmd not in polimex.ROUTINE_COMMANDS

    def _brought_no_data(self, response):
        """A read answered without what was read: "done" with nothing in it,
        or the module's own word that it did not keep the answer."""
        self.ensure_one()
        return self.cmd in polimex.READS_THAT_BRING_DATA and (
            str(response['e']) == polimex.ERROR_ANSWER_NOT_KEPT
            or (response['e'] == 0 and not response.get('d')))

    def _read_again_under_a_new_number(self, post_data):
        """Close this read and ask for the same with a command of its own.

        The module knows a command by its number and answers one it has
        carried out from memory. Handed over again, this one would bring the
        same answer without data every time; a new one is read from the
        controller. The attempts are counted on, so it ends.
        """
        self.ensure_one()
        self.response = json.dumps(post_data)
        if not self._may_be_sent_again():
            self._close_unanswered(polimex.ERROR_ANSWER_NOT_KEPT)
            return
        # Delays asked after these are what holds: read again at the end of the
        # queue, these would be written over them.
        if not (self.alarm_delays_asked and self._newer_alarm_delays()):
            # Not published on creation: this one still holds the one place a
            # module has for a command. Whoever read the answer moves the
            # queue on.
            self.with_context(ws_no_publish=True).create([{
                'webstack_id': self.webstack_id.id,
                'controller_id': self.controller_id.id,
                'cmd': self.cmd,
                'cmd_data': self.cmd_data,
                'alarm_delays_asked': self.alarm_delays_asked,
                'retries': self.retries + 1,
                'asked_at': self.asked_at,
            }])
        self.write({
            'status': 'Failure',
            'error': polimex.ERROR_ANSWER_NOT_KEPT,
            'ex_timestamp': fields.Datetime.now(),
        })

    def _not_delivered_directly(self, refused=None):
        """Odoo could not hand the command to a module it reaches.

        It waits for the module's next report, like any queued command -
        unless it was meant for that moment: then it is closed here, with its
        line in the controller's log, and never goes out later.

        :param refused: what the module said, when it refused Odoo's password
        """
        for command in self:
            if command._meant_for_the_moment():
                command._close_unanswered(
                    polimex.ERROR_LOGIN_REFUSED if refused else polimex.ERROR_NO_ANSWER, refused)
            else:
                command.status = 'Wait'
                if refused:
                    command._say_once_that_the_password_is_refused(refused)

    def _say_once_that_the_password_is_refused(self, refused):
        """The changes wait and go out with the module's next report, but nobody
        would learn why they are late. Once a day, not once for every card."""
        self.ensure_one()
        description = self.env._('Commands are not taken at once and wait. %(why)s', why=refused)
        if not self.env['hr.rfid.event.system'].sudo().search_count([
            ('controller_id', '=', self.controller_id.id),
            ('error_description', '=', description),
            ('timestamp', '>', fields.Datetime.now() - timedelta(days=1)),
        ], limit=1):
            self._note_in_the_controllers_log(description)

    def _close_unanswered(self, error=polimex.ERROR_NO_ANSWER, refused=None):
        """Give up commands that got no answer, and say so.

        The reason goes on the command, and the controller's log gets a line
        an operator can act on: a change of somebody's access that never
        reached the controller must not be something they find only by opening
        the list of commands. Routine upkeep repeats on its schedule, so it
        gets its line once - when the controller stops answering - and not
        again for every clock setting after that.

        The line says what is known: no answer came. Whether the controller
        carried the command out is not known here.

        The command is closed whatever happens to that line: a queue must not
        stay stuck because a note about it could not be written.

        :param error: the code from ``errors`` - '30' when the module never
                      answered, '20' when it said the controller was silent,
                      '22' when its answers came damaged, '95' when the answer
                      to a read came without its data, '401' when the module
                      refused Odoo's password
        :param refused: with '401', what a person has to do about it
        """
        cmd_names = dict(self._fields['cmd']._description_selection(self.env))
        # Only a command that is still open: one already finished is not
        # closed, or reported, a second time.
        for command in self.filtered(lambda c: c.status in ('Wait', 'Process')):
            # Asked every day too.
            count = command._asks_how_many_cards()
            routine = count or command.cmd in polimex.ROUTINE_COMMANDS
            was_answering = command._controller_was_answering(error)
            command.write({
                'status': 'Failure',
                'error': error,
                'ex_timestamp': fields.Datetime.now(),
            })
            if (routine and not was_answering) or command._its_failure_is_told_apart():
                continue
            attempts = command.retries + 1
            what = cmd_names.get(command.cmd, command.cmd)
            if error == polimex.ERROR_LOGIN_REFUSED:
                description = self.env._(
                    '"%(command)s" was not carried out. %(why)s', command=what, why=refused)
            elif count and error == polimex.ERROR_ANSWER_NOT_KEPT:
                description = self.env._(
                    'The controller was asked how many cards it holds, but the number did not arrive. A number '
                    'shown on its form is from an earlier count. It is asked again tomorrow.')
            elif count and error == polimex.ERROR_ANSWER_DAMAGED:
                description = self.env._(
                    'The controller was asked how many cards it holds, but its answers came damaged. Check the '
                    'cable between the module and the controller. It is asked again tomorrow.')
            elif error == polimex.ERROR_ANSWER_NOT_KEPT:
                description = self.env._(
                    '"%(command)s" was answered without the data after '
                    '%(attempts)d attempts, so what is shown here about the '
                    'controller was not renewed. Ask for it again from the '
                    'Actions menu of the controller.',
                    command=what, attempts=attempts)
            elif error == polimex.ERROR_ANSWER_DAMAGED and command.single_attempt:
                description = self.env._(
                    'The answer to "%(command)s" came damaged, so it is not '
                    'known whether it was carried out. It is not sent again. '
                    'Check the cable between the module and the controller.',
                    command=what)
            elif error == polimex.ERROR_ANSWER_DAMAGED and command.card_number:
                description = self.env._(
                    'The answers to "%(command)s" for card %(card)s came damaged '
                    'in %(attempts)d attempts, so it may not have been carried '
                    'out. Check the cable between the module and the controller.',
                    command=what, card=command.card_number, attempts=attempts)
            elif error == polimex.ERROR_ANSWER_DAMAGED:
                description = self.env._(
                    'The answers to "%(command)s" came damaged in %(attempts)d '
                    'attempts, so it may not have been carried out. Check the '
                    'cable between the module and the controller.',
                    command=what, attempts=attempts)
            elif routine:
                description = self.env._(
                    'No answer came to "%(command)s". Check that the module is '
                    'in touch and that the controller answers it.',
                    command=what)
            elif command.single_attempt:
                description = self.env._(
                    'No answer came to "%(command)s", so it may not have been '
                    'carried out. It is not sent again, because it was meant '
                    'for that moment. Check that the module is in touch and '
                    'that the controller answers it.',
                    command=what)
            elif command.card_number:
                description = self.env._(
                    'No answer came to "%(command)s" for card %(card)s after '
                    '%(attempts)d attempts, so it may not have been carried out. '
                    'Check that the module is in touch and that the controller '
                    'answers it.',
                    command=what, card=command.card_number, attempts=attempts)
            else:
                description = self.env._(
                    'No answer came to "%(command)s" after %(attempts)d attempts, '
                    'so it may not have been carried out. Check that the module '
                    'is in touch and that the controller answers it.',
                    command=what, attempts=attempts)
            command._note_in_the_controllers_log(description)

    def _note_in_the_controllers_log(self, description):
        """Write why this command was closed where an operator looks.

        The command stays closed whatever happens to the line: a queue must
        not stay stuck because a note about it could not be written.
        """
        self.ensure_one()
        # What is already written - the closing of this command first of all -
        # goes to the database before the line is tried. A savepoint sends
        # the pending writes as it begins; inside the "try" a failure of
        # THOSE would be taken for a failure of the line, and the
        # transaction would go on aborted.
        self.env.cr.flush()
        try:
            with self.env.cr.savepoint():
                self.controller_id.report_sys_ev(description)
        except Exception:
            _logger.warning(
                'Command %s (%s) was closed, but the line for the log of '
                'controller %s could not be written.',
                self.id, self.cmd, self.controller_id.id,
                exc_info=True)

    def _controller_was_answering(self, error=polimex.ERROR_NO_ANSWER):
        """Did the controller answer the last command before this one?

        True also when there is none before it. Used to tell the moment a
        controller goes silent from the silence that follows it.

        :param error: what this command is closed for. An answer without its
            data is not silence: it is compared with another one like it, so
            that a controller that goes silent after it is still reported
        """
        self.ensure_one()
        before = [
            ('controller_id', '=', self.controller_id.id),
            ('id', '<', self.id),
            ('status', 'in', ('Success', 'Failure')),
        ]
        alike = (polimex.ERROR_NO_ANSWER, polimex.ERROR_CONTROLLER_SILENT)
        if error in (polimex.ERROR_ANSWER_NOT_KEPT, polimex.ERROR_ANSWER_DAMAGED):
            alike = (error,)
            if self._asks_how_many_cards():
                # Compared with how the count before this one ended: its own
                # earlier attempts were asked at the same moment.
                before += [*self._how_many_cards_domain(), ('asked_at', '<', self.asked_at)]
        previous = self.sudo().search(before, order='id desc', limit=1)
        return not (previous.status == 'Failure' and previous.error in alike)

    @api.model
    def _sync_clocks(self):
        ws_env = self.env['hr.rfid.webstack']

        ws_env.search([('active', '=', True)]).mapped('controllers').synchronize_clock_cmd()
        self.env['hr.rfid.ctrl']._send_inputs_still_waiting()

    @api.model
    def _read_statuses(self):
        self.env['hr.rfid.ctrl'].search([
            '|', '|', ('read_b3_cmd', '=', True), ('emergency_asked_from', '>', 0),
            ('emergency_not_confirmed', '=', True)]).read_status()

    def _check_save_comms(self, vals):
        save_comms = self.env['ir.config_parameter'].sudo().get_param('hr_rfid.save_webstack_communications') in [
            'true', 'True']
        if not save_comms:
            if 'request' in vals:
                vals.pop('request')
            if 'response' in vals:
                vals.pop('response')

    # Commands that set a state, and how many characters of their data say what
    # it is the state of: a schedule, a list of holidays, a line of the I/O table, an output, or
    # whether the settings are written or read. 0: the controller has one.
    _SETS_A_STATE = {
        'D3': 2, 'D4': 2, 'D9': 2, 'DB': 2, 'B0': 2, 'B1': 2,
        'D5': 0, 'D6': 0, 'DD': 0, 'DE': 0, 'DF': 0,
    }

    @api.model
    def _what_it_sets(self, vals):
        """What a command sets, as the start of its data; None when nothing.

        An output opened for some seconds is not set, and the outputs of a
        relay controller never are, only its emergency: a state that is to
        last counts.
        """
        length = self._SETS_A_STATE.get(vals['cmd'])
        data = vals.get('cmd_data')
        if length is None or not data:
            return None
        if vals['cmd'] == 'DB' and (
            vals.get('single_attempt')
            or self._opens_relays(self.env['hr.rfid.ctrl'].sudo().browse(vals['controller_id']), data)
        ):
            return None
        return data[:length]

    @api.model
    def _opens_relays(self, ctrl, data):
        """A DB of a relay controller that is not its emergency opens relays,
        or answers for a card: it sets nothing that lasts."""
        return ctrl.is_relay_ctrl() and not data.startswith(polimex.EMERGENCY_COMMAND_START)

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
        if self.cmd not in ('DB', 'D9') or not self.cmd_data or self._opens_relays(self.controller_id, self.cmd_data):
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
            ])) and not (
            # What the controller is, is read after its mode is changed.
            self.cmd == 'F0' and self.sudo().search_count([
                ('id', '>', self.id),
                ('controller_id', '=', self.controller_id.id),
                ('cmd', '=', 'D5'),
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
            'single_attempt': self.single_attempt,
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
        if self._erases_the_cards():
            # Erasing now would take the cards written since with it.
            return self.sudo().search([
                ('id', '>', self.id),
                ('cmd', '=', 'D1'),
                ('controller_id', '=', self.controller_id.id),
                ('rights_mask', '!=', False),
            ])
        return self._setting_the_same(self._as_asked(), [('id', '>', self.id)])

    @api.model
    def _erasing_domain(self):
        return [('cmd', '=', 'DC'), ('cmd_data', '=', '0303')]

    @api.model
    def _how_many_cards_domain(self):
        return [('cmd', '=', 'F2'), ('cmd_data', '=', polimex.HOW_MANY_CARDS)]

    def _asks_how_many_cards(self):
        """Not of a temperature controller, which answers with its sensors."""
        self.ensure_one()
        return bool(self.filtered_domain(self._how_many_cards_domain())) \
            and self.controller_id._keeps_cards_for_its_doors()

    def _erases_the_cards(self):
        return self.cmd == 'DC' and self.cmd_data == '0303'

    def _newer_erasing(self):
        """The cards were to be erased once more after this command."""
        self.ensure_one()
        return self.sudo().search([
            ('id', '>', self.id),
            ('controller_id', '=', self.controller_id.id),
            *self._erasing_domain(),
        ], limit=1)

    def _its_failure_is_told_apart(self):
        """An emergency not carried out, or cards not erased, the last asked
        for: the log says what it means for the doors (write)."""
        self.ensure_one()
        if self._is_emergency():
            return not self._newer_about_the_same()
        return self._erases_the_cards() and self.controller_id._keeps_cards_for_its_doors() \
            and not self._newer_erasing()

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
        return self.cmd == 'D9' and bool(self.cmd_data) and self.controller_id._keeps_alarm_state_in_io_table() \
            and self.cmd_data[:2].upper() in ['%02X' % line for line in (0, *polimex.ALARM_STATE_IO_LINES)]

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
            self.controller_id.with_context(rfid_output_once=self.single_attempt).change_output_state(
                int(self.cmd_data[:2], 16), 1, 0)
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
            or c._erases_the_cards()
            or c._what_it_sets(c._as_asked()) is not None
            or c.alarm_delays_asked
            # What was changed on its inputs waits for this answer.
            or (c.cmd in ('FB', 'F0') and not c.controller_id._inputs_can_be_written())
        )
        for controller in undelivered.controller_id:
            undelivered.filtered(lambda c, moved=controller: c.controller_id == moved).write({
                'webstack_id': controller.webstack_id.id,
                'status': 'Wait',
                'retries': 0,
                'sent_at': False,
                'sent_on_channel': False,
            })

    @api.model
    def find_last_wait(self, vals):
        '''
        cmd:str - command code
        command:dict - command record dict
        '''
        # A command that waited past its moment is not one to reuse: the
        # second click on "Open" a minute later is a new moment.
        self._close_past_their_moment(
            self.env['hr.rfid.webstack'].browse(vals['webstack_id']))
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
        if 'single_attempt' in vals:
            # A command of the moment and a state to keep are not one command,
            # even with the same data (an open for 99 seconds and "stay
            # unlocked" are; a relay output ignores state and time): merged,
            # one would take the other's retries or lose its own.
            domain.append(('single_attempt', '=', bool(vals['single_attempt'])))
        if vals.get('alarm_delays_asked'):
            domain.append(('alarm_delays_asked', '=', vals['alarm_delays_asked']))
        ret = self.search(Domain(domain) & self._still_in_time_domain())
        # Open, close, open: the first "open" waits before the "close".
        return ret[-1:].filtered(lambda c: c._is_the_last_word())

    @api.model
    def in_command_execution(self):
        pass

    @api.model_create_multi
    def create(self, vals_list: list):
        records = self.env['hr.rfid.command']
        if not self.env.su:
            for vals in vals_list:
                command = self.sudo().new(self._add_missing_default_values(vals)).with_env(self.env)
                command._check_right_to_send()
                command._check_data_can_be_read()
        for vals in vals_list:
            self._check_save_comms(vals)

            cmd = vals['cmd']
            vals.setdefault('single_attempt', cmd in polimex.ROUTINE_COMMANDS)
            vals.setdefault('asked_at', fields.Datetime.now())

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
                    # Asked again while it waits: this is its moment now.
                    res.write({'cmd_data': cmd_data, 'asked_at': fields.Datetime.now()})
                    continue
            elif cmd in ['D9', 'D5', 'DE', 'D6']:
                res.cmd_data = cmd_data
                continue
            elif cmd in ['D7', 'F0', 'FC', 'B3']:
                continue

            records += self._queue_new(vals)

            # Skip the direct (WebSDK /sdk/cmd.json) push when the module has a
            # live real-time socket: over WS the command already rides the bus
            # (hr_rfid_command_ws), and a parallel direct send contends with the
            # WS session on the module UART bridge. Direct is the no-socket path.
            if (records and len(records) == 1
                    and not records.webstack_id.is_limit_executed_cmd_reached()
                    and records.webstack_id.active and not records.webstack_id.ws_online
                    and not records._held_by_the_line()):
                records.webstack_id.direct_execute(command_id=records)

        return records

    def write(self, vals):
        self._check_right_to_send()
        self._check_save_comms(vals)

        if 'error' in vals and vals['error'] not in self.error_codes:
            vals['error'] = '-1'

        unanswered = self.filtered(
            lambda c: c.status != 'Failure' and (c.alarm_delays_asked or c._writes_over_alarm_state())
        ) if vals.get('status') == 'Failure' else self.browse()
        failing = self.filtered(lambda c: c.status != 'Failure') if vals.get('status') == 'Failure' else self.browse()
        res = super().write(vals)
        # Turned into another command, or sent to another controller.
        self._check_right_to_send()
        self._check_data_can_be_read()
        if vals.get('status') == 'Failure':
            self._holidays_did_not_arrive()
        for command in failing.filtered(lambda c: c._its_failure_is_told_apart()).with_user(SUPERUSER_ID):
            if command._is_emergency():
                command.controller_id._emergency_was_not_switched(command)
            else:
                command.controller_id._cards_were_not_erased(command)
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

    def _holidays_did_not_arrive(self):
        """The controller did not take the public holidays, or a schedule that
        is to go by them or no longer: the daily job sends them all again."""
        controllers = self.filtered(lambda c: c.cmd in ('D3', 'D4')).controller_id.sudo()
        controllers.filtered('holidays_written').holidays_written = '?'

    # Command Response Parsers
    @api.private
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

    def _is_a_controller_of_another_module(self, module, serial_num, hw_ver):
        """A controller new to this module that is on record under another one.

        Two controllers of one type may carry one serial number, and the
        database keeps both (hr.rfid.ctrl, _rfid_controller_unique). But a
        controller that turns up on a module with the type and serial of one
        on ANOTHER module of the same company is nearly always that very
        controller: its module was replaced, or it was moved to another line.
        Setting it up as a new one would erase the cards in it and close its
        doors to everybody. So it is not taken in by itself: the module's log
        says what was found and how the controllers of a replaced module are
        moved. Real twins of one company are brought in with their serial
        numbers already on record (a transfer from another system, a survey
        of the hardware) and never come this way.

        A controller of another company with the same serial is nobody's
        twin here: what another company has is not this one's to read, and
        is no reason to refuse.

        :return: True when the controller must not be set up
        """
        twin = self.env['hr.rfid.ctrl'].sudo().search([
            ('serial_number', '=', serial_num),
            ('hw_version', '=', hw_ver),
            ('webstack_id', '!=', module.id),
            ('webstack_id.company_id', '=', module.company_id.id),
        ], limit=1)
        if not twin:
            return False
        module.sys_log(self.env._(
            'A controller with serial number %(serial)s answered on this '
            'module, and one of the same type and serial number is registered '
            'as "%(controller)s" on module "%(module)s". It was not added '
            'here, so that the cards in it are kept. If this module replaces '
            'that one, use "Get controllers from ..." in the Actions menu of '
            'this module.',
            serial=serial_num, controller=twin.name,
            module=twin.webstack_id.name))
        return True

    def _name_a_controller_not_managed(self, hw_ver, f0_parse, post_data):
        """Its type is not written: it would be taken for one with doors, and
        commands it does not know would go to it."""
        controller = self.controller_id
        serial = f0_parse[F0Parse.serial_num]
        known = controller.serial_number
        if known and (controller.hw_version, known) != (hw_ver, serial):
            if not controller.another_one_answers:
                controller.report_sys_ev(self.env._(
                    'Another device answers at the address of this controller: %(hw_type)s SN:%(serial)s. It is not '
                    'managed from Odoo, so the doors of this controller do not work until it is back. Check the '
                    'addresses on the line, then press "Reload Controller Information".',
                    hw_type=controller.get_ctrl_model_name(hw_ver), serial=serial), post_data=post_data)
            controller._another_one_answered()
            return
        if controller.not_managed:
            return
        controller._stop_managing()
        name = self.env._(
            '%(hw_type)s SN:%(serial)s ID:%(id)s (not managed)',
            hw_type=controller.get_ctrl_model_name(hw_ver), serial=serial, id=controller.ctrl_id)
        if controller.name == polimex.NEW_CONTROLLER_NAME:
            controller.name = name
        controller.report_sys_ev(self.env._(
            'The controller was recognised: %(name)s, firmware %(version)s. It has no readers and '
            'is not managed from Odoo, so no doors are made for it and nothing is sent to it.',
            name=name, version=f0_parse[F0Parse.sw_ver]), post_data=post_data)

    @api.private
    def parse_f0_response(self, post_data: dict):
        self.ensure_one()
        ctrl_env = self.env['hr.rfid.ctrl'].with_user(SUPERUSER_ID)
        response = post_data['response']
        data = response['d']
        f0_parse = self._parse_f0_cmd(data)
        hw_ver = f0_parse[F0Parse.hw_ver]
        if hw_ver in polimex.NOT_MANAGED_HW_VERSIONS and not int(data[30:32], 16):
            self._name_a_controller_not_managed(hw_ver, f0_parse, post_data)
            self.controller_id._recognised_as(hw_ver)
            return
        # Whatever comes of the rest, the one at this address is of this type.
        self.controller_id._recognised_as(hw_ver, managed=True)
        ctrl_mode = int(data[42:44], 16)
        external_db = (ctrl_mode & 0x20) > 0
        relay_time_factor = '1' if ctrl_mode & 0x40 else '0'
        interlocking_mode = (ctrl_mode & 0x10) > 0
        dual_person_mode = (ctrl_mode & 0x08) > 0
        ctrl_mode = ctrl_mode & 0x07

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

        # Known already to its own module, or describing itself for the first
        # time. Asked within the module only: the same serial under another
        # module is another controller (hr.rfid.ctrl, _rfid_controller_unique).
        module = self.controller_id.webstack_id
        ctrl_already_existed = bool(ctrl_env.sudo().search_count([
            ('serial_number', '=', serial_num),
            ('hw_version', '=', hw_ver),
            ('webstack_id', '=', module.id),
        ], limit=1))
        if not ctrl_already_existed and self._is_a_controller_of_another_module(
                module, serial_num, hw_ver):
            # Not set up: setting a controller up erases the cards in it.
            # Only the empty record made for a new address goes; one that
            # was a working controller keeps its doors and its events, and so
            # does one that is not managed: a fire panel has its fires there.
            if not (self.controller_id.serial_number or self.controller_id.not_managed):
                self.controller_id.unlink()
            else:
                self.controller_id._another_one_answered()
            return

        old_reader_count = len(self.controller_id.reader_ids)
        old_door_count = len(self.controller_id.door_ids)
        # Before the doors that are gone take their cards with them.
        has_cards = bool(self.controller_id.door_ids.card_rel_ids)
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
                # A vending machine has no door. An empty recordset, not None:
                # the callers read `.id` or add it to a reader's doors, in
                # every mode (mode 1 too, which 20 and 21 accept).
                return door_env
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
            name = self.env._(
                'Door %(door)d of ctrl id %(ctrl)d (%(name)s)',
                door=door_num, ctrl=controller_id.ctrl_id, name=controller_id.name,
            )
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
            'max_cards_count': max_cards_count,
            'max_events_count': max_events_count,
            'last_f0_read': fields.Datetime.now(),
            'another_one_answers': False,
            'not_managed': False,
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
                'holidays_written': False,
            })
        misread_before = self.controller_id._misreads_card_schedule()
        other_firmware = ctrl_already_existed and self.controller_id.sw_version != sw_ver
        if other_firmware or (self.controller_id.hw_version, self.controller_id.serial_number) != (hw_ver, serial_num):
            # Another device, or a firmware that may read the same bytes about
            # its inputs in another way: it is asked how they are set.
            ctrl_dict['inputs_known'] = False
            # So are its temperature limits, which it may give in another length.
            ctrl_dict['temperature_limits_size'] = 0
            if other_firmware and self.controller_id.inputs_known:
                # What was changed while it was known goes out as changed.
                self.controller_id._hold_back_inputs()
        # Bit 3 is dual person mode only where the controller carries it out
        # (iCON50 reports its anti-passback there); elsewhere the saved choice
        # stays as it is.
        if self.controller_id._does_dual_person_mode(hw_ver, sw_ver):
            ctrl_dict['dual_person_mode'] = dual_person_mode
        if ctrl_mode != self.controller_id.mode and self.controller_id.mode is not None and ctrl_already_existed:
            # ctrl_dict['io_table'] = polimex.get_default_io_table(hw_ver, sw_ver, ctrl_mode)
            self.controller_id.with_context({'from_controller': True}).write(ctrl_dict)
            new_io = polimex.get_default_io_table(int(hw_ver), ctrl_mode)
            if new_io:
                self.controller_id.change_io_table(new_io)
            # A temperature controller keeps its sensors where the others keep
            # cards, and they are not doors to be given.
            if (has_cards or self.controller_id.cards_rewrite) and not self.controller_id.is_temperature_ctrl():
                self.controller_id._write_all_cards_again()
        else:
            self.controller_id.with_context({'from_controller': True}).write(ctrl_dict)
        if not misread_before:
            self.controller_id._tell_schedules_are_misread()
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
            if self.controller_id.keeps_output_schedules:
                self.controller_id.read_outputs_ts_cmd()
            self.controller_id.read_status()

        if self.controller_id.is_temperature_ctrl():
            self.controller_id.read_cards_cmd()
            self.controller_id.temp_range_cmd()
        # Anti-passback guards doors; a vending machine has none.
        if not self.controller_id.is_relay_ctrl() and \
                not self.controller_id.is_temperature_ctrl() and \
                not self.controller_id.is_vending_ctrl() and \
                ((self.controller_id.readers == 2 and ctrl_mode == 1) or \
                 (self.controller_id.readers > 2 and ctrl_mode < 4)) and \
                not ctrl_already_existed:
            self.controller_id.read_anti_pass_back_mode_cmd()

    # Communication Helpers
    @api.private
    def send_command(self, status_code, on_channel=False):
        """Hand the command over: mark it as out and build what goes on the wire.

        :param status_code: what the module is told about its own report
        :param on_channel: it goes out over the real-time connection, with its
            number; otherwise in the reply to a report of the module
        """
        if len(self) > 1:
            command = self[0]
        else:
            command = self
        command.write({
            'status': 'Process',
            'sent_at': fields.Datetime.now(),
            'sent_on_channel': on_channel,
        })
        if command.single_attempt and command._is_the_off_before_an_on():
            # Its moment goes on with the "on": past it, only the off is left.
            command._waiting_about_the_same_output([
                ('id', '>', command.id),
                ('cmd_data', '=', command.cmd_data[:2] + '0100'),
                ('single_attempt', '=', True),
            ]).asked_at = fields.Datetime.now()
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
            dt = command.webstack_id._local_now()

            json_cmd['cmd']['d'] = '{:02}{:02}{:02}{:02}{:02}{:02}{:02}'.format(
                dt.second, dt.minute, dt.hour, dt.weekday() + 1, dt.day, dt.month, dt.year % 100
            )
        cmd_json_len = len(json.dumps(json_cmd))
        if cmd_json_len > 400:
            _logger.warning(
                'Command %s data exceeds WebSDK 400-byte limit (%d bytes), '
                'controller %s may reject it',
                command.cmd, cmd_json_len, command.controller_id.name,
            )
        command.request = json.dumps(json_cmd)
        return json_cmd
