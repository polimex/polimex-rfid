import base64
import socket

import requests

from odoo import fields, models, api, _, exceptions, SUPERUSER_ID
import http.client

from ..controllers import polimex
from .command_right_mixin import RIGHT_ARM_DISARM, RIGHT_OPEN_CLOSE
from odoo.addons.hr_rfid.models.hr_rfid_card import HrRfidCard


class HrRfidDoor(models.Model):
    _name = 'hr.rfid.door'
    _description = 'Door'
    # The AI connector may find doors by their name.
    _mcp_search_by_name = True
    _inherit = ['mail.thread', 'balloon.mixin', 'hr.rfid.command.right.mixin']
    _order = "controller_id,number"

    name = fields.Char(
        string='Name',
        help='Enter a descriptive name for this door (e.g. "Main Entrance", "Server Room", "Warehouse Gate"). This name will be used throughout the system to identify this door.',
        required=True,
        index=True,
        tracking=True,
    )
    company_id = fields.Many2one(
        comodel_name="res.company",
        string="Company",
        help='The company that owns or manages this door. This is automatically determined from the webstack module.',
        compute='compute_company_id',
        store=True,
    )
    number = fields.Integer(
        string='Number',
        help='The door number as configured in the physical controller (1-4). This must match the door number set on the controller hardware.',
        required=True,
        index=True,
        tracking=True
    )

    card_type = fields.Many2one(
        comodel_name='hr.rfid.card.type',
        string='Card type',
        help='Select which type of RFID cards can open this door (e.g. Employee cards, Visitor badges). Only cards matching this type will be granted access, even if they are in an access group.',
        default=lambda self: self.env.ref('hr_rfid.hr_rfid_card_type_def').id,
        ondelete='set null',
        tracking=True,
    )

    apb_mode = fields.Boolean(
        string='APB Mode',
        help='Enable Anti-Passback (APB) mode to prevent card sharing. When active, a person must exit through the same door before they can enter again. This helps prevent unauthorized access by sharing cards.',
        default=False,
        tracking=True,
    )

    anti_passback_offered = fields.Boolean(
        compute='_compute_anti_passback_offered',
        help='The controller of the door can refuse a second entry without an exit. Computed '
             'from the type of the controller, not stored. A hotel controller cannot.',
    )

    controller_id = fields.Many2one(
        comodel_name='hr.rfid.ctrl',
        string='Controller',
        help='The physical RFID controller device that manages this door. This is set automatically when the door is created by the controller.',
        readonly=True,
        ondelete='cascade',
        tracking=True
    )

    hotel_readers = fields.Integer(
        related='controller_id.hotel_readers',
        help='Number of hotel-mode readers connected to the controller. Used for hotel room management features.'
    )

    access_group_ids = fields.One2many(
        comodel_name='hr.rfid.access.group.door.rel',
        inverse_name='door_id',
        string='Door Access Groups',
        help='Access groups that include this door. Members of these groups will have access to this door according to their time schedules. You can add this door to multiple access groups.',
    )

    reader_ids = fields.Many2many(
        comodel_name='hr.rfid.reader',
        relation='hr_rfid_reader_door_rel',
        column1='door_id',
        column2='reader_id',
        string='Readers',
        help='RFID card readers that control this door. Typically includes one reader on each side of the door (entry/exit). Cards presented to these readers will unlock this door if authorized.',
    )

    card_rel_ids = fields.One2many(
        comodel_name='hr.rfid.card.door.rel',
        inverse_name='door_id',
        string='Cards',
        help='All RFID cards that currently have access to this door. This list is automatically managed based on access groups and shows which cards can unlock this door.',
    )

    zone_ids = fields.Many2many(
        comodel_name='hr.rfid.zone',
        relation='hr_rfid_zone_door_rel',
        column1='door_id',
        column2='zone_id',
        string='Zones',
        help='Security zones that include this door. Zones are used to group doors by area (e.g. "Production Floor", "Office Area") for reporting and access control purposes.',
    )

    webstack_id = fields.Many2one(
        comodel_name='hr.rfid.webstack',
        string='Module',
        related='controller_id.webstack_id',
        help='The webstack module that connects this door\'s controller to the system. This manages the network communication with the physical hardware.',
    )

    lock_time = fields.Integer(
        string='Lock Time',
        help='How long the door stays unlocked after a valid card is presented (in seconds). Common values: 3-5 seconds for normal doors, 10-15 seconds for disabled access. Set to 0 for permanent unlock (not recommended).',
        compute='_compute_lock_time',
        inverse='_set_lock_time',
        tracking = True
    )
    lock_state = fields.Boolean(
        string='Lock State',
        help='Current state of the door lock. When checked, the door is unlocked. When unchecked, the door is locked. You can manually change this to remotely lock/unlock the door.',
        compute='_compute_lock_status',
        inverse='_set_lock_state',
        tracking = True
    )
    lock_output = fields.Integer(
        string='Lock Output',
        help='The physical output number on the controller that controls this door\'s lock mechanism. This is configured automatically based on the door and reader setup.',
        compute='_compute_lock_output'
    )
    alarm_line_ids = fields.One2many(
        comodel_name='hr.rfid.ctrl.alarm',
        inverse_name='door_id',
        string='Alarm Lines',
        # auto_join=True,
        help='Alarm sensors connected to this door (e.g. door forced open sensor, door held open sensor). These trigger security alerts when activated.'
    )
    alarm_state = fields.Selection(
        string='Alarm State',
        selection=[
            ('no_alarm', 'No Alarm functionality'),
            ('arm', 'Armed'),
            ('disarm', 'Disarmed'),
        ], 
        compute='_compute_alarm_state',
        help='Current alarm status of this door. Armed: alarms are active and will trigger alerts. Disarmed: alarms are disabled. No Alarm: this door has no alarm sensors installed.',
    )
    siren_state = fields.Boolean(
        string='Siren State',
        related='controller_id.siren_state',
        help='Indicates if the alarm siren is currently active. When checked, the siren is sounding. This is controlled at the controller level.'
    )
    emergency_state = fields.Selection(
        string='Emergency State',
        related='controller_id.emergency_state',
        help='Emergency unlock status. Off: normal operation. Soft: doors unlocked via software command. Hard: doors unlocked by physical emergency button. In emergency state, all doors remain open for evacuation.'
    )
    th_id = fields.One2many(
        comodel_name='hr.rfid.ctrl.th',
        inverse_name='door_id',
        string='Temperature/Humidity Sensor',
        help='Temperature and humidity sensor associated with this door. Used for environmental monitoring of sensitive areas.'
    )
    temperature = fields.Float(
        string='Temperature',
        related='th_id.temperature',
        help='Current temperature reading from the door\'s environmental sensor (in Celsius). Useful for monitoring server rooms or storage areas.'
    )
    humidity = fields.Float(
        string='Humidity',
        related='th_id.humidity',
        help='Current humidity reading from the door\'s environmental sensor (percentage). Important for climate-controlled areas.'
    )

    hb_dnd = fields.Boolean(
        string='DND button pressed',
        compute='_compute_hotel_buttons',
        inverse='_set_hb_dnd',
        help='Do Not Disturb status for hotel mode. When checked, indicates the room occupant does not want to be disturbed. Staff cards may override this setting.'
    )
    hb_clean = fields.Boolean(
        string='Clean button pressed',
        compute='_compute_hotel_buttons',
        inverse='_set_hb_clean',
        help='Room cleaning request for hotel mode. When checked, indicates the room occupant has requested cleaning service.'
    )
    hb_card_present = fields.Boolean(
        string='Present card in reader',
        compute='_compute_hotel_buttons',
        help='Hotel mode indicator showing if a card is currently inserted in the room\'s energy-saving card reader. Often used to control room electricity.'
    )

    access_group_count = fields.Integer(
        compute='_compute_counts',
        help='Number of access groups that include this door. Click to see all access groups.'
    )
    reader_count = fields.Integer(
        compute='_compute_counts',
        help='Number of card readers connected to this door. Typically 2 (one for entry, one for exit).'
    )
    card_count = fields.Integer(
        compute='_compute_counts',
        help='Total number of RFID cards that have access to this door. Click to see all authorized cards.'
    )
    zone_count = fields.Integer(
        compute='_compute_counts',
        help='Number of security zones this door belongs to. Click to see all zones.'
    )
    alarm_lines_count = fields.Integer(
        compute='_compute_counts',
        help='Number of alarm sensors connected to this door. Click to view alarm configuration.'
    )
    user_event_count = fields.Integer(
        compute='_compute_counts',
        help='Total number of user access events (card swipes, entries, exits) for this door. Click to view event history.'
    )
    system_event_count = fields.Integer(
        compute='_compute_counts',
        help='Total number of system events (alarms, errors, configuration changes) for this door. Click to view system logs.'
    )

    def _modules_of_the_doors(self):
        """The modules that open these doors: the one of the controller or, for
        the door of a module's barcode readers, which has no controller, the
        module the readers belong to. Empty for doors of neither."""
        return self.webstack_id | self.reader_ids.barcode_webstack_id

    def _module_of_the_door(self):
        self.ensure_one()
        return self._modules_of_the_doors()[:1]

    @api.depends('webstack_id', 'webstack_id.company_id',
                 'reader_ids.barcode_webstack_id.company_id')
    def compute_company_id(self):
        for door in self:
            door.company_id = door._module_of_the_door().company_id

    @api.depends('access_group_ids', 'reader_ids', 'card_rel_ids', 'zone_ids', 'alarm_line_ids')
    def _compute_counts(self):
        sees_zones = self.env['hr.rfid.zone'].has_access('read')
        for r in self:
            r.access_group_count = len(r.access_group_ids)
            r.reader_count = len(r.reader_ids)
            r.card_count = len(r.card_rel_ids)
            r.zone_count = len(r.zone_ids) if sees_zones else 0
            r.alarm_lines_count = len(r.alarm_line_ids)
            r.user_event_count = self.env['hr.rfid.event.user'].search_count([('door_id', '=', r.id)])
            r.system_event_count = self.env['hr.rfid.event.system'].search_count([('door_id', '=', r.id)])

    @api.depends('controller_id.hotel_readers_buttons_pressed', 'controller_id.hotel_readers_card_presence')
    def _compute_hotel_buttons(self):
        for d in self:
            d.hb_dnd = (d.controller_id.hotel_readers_buttons_pressed & 0b001) == 1
            d.hb_clean = (d.controller_id.hotel_readers_buttons_pressed & 0b010) == 2
            readers_bits = [int(pow(2, i.number - 1)) for i in d.reader_ids]
            d.hb_card_present = any(
                [(d.controller_id.hotel_readers_card_presence & bits) == bits for bits in readers_bits])

    def _set_hb_dnd(self):
        self._switch_the_room_button(20, 1, 'hb_dnd')

    def _set_hb_clean(self):
        self._switch_the_room_button(21, 2, 'hb_clean')

    def _switch_the_room_button(self, output, pressed, name):
        """Switch the light of a room button. It is shown so, unless the
        controller surely did not do it; then the person reads why."""
        self._check_command_right(RIGHT_OPEN_CLOSE)
        for d in self.filtered(lambda door: door.controller_id._has_hotel_buttons()):
            ctrl = d.controller_id
            command = d._command_of(ctrl.change_output_state(output, int(d[name]), 99))
            d._tell_what_is_not_done([(d.name, command)])
            if not d._surely_not_done(command):
                others = ctrl.hotel_readers_buttons_pressed & ~pressed
                ctrl.hotel_readers_buttons_pressed = others | (pressed if d[name] else 0)
            d.invalidate_recordset([name])

    @api.depends('alarm_line_ids.armed', 'alarm_line_ids.enableAC', 'alarm_line_ids.enabled')
    def _compute_alarm_state(self):
        for d in self:
            if d.alarm_line_ids and d.alarm_line_ids[0].enableAC and d.alarm_line_ids[0].enabled and d.controller_id:
                d.alarm_state = d.alarm_line_ids[0].armed
            else:
                d.alarm_state = 'no_alarm'

    @api.depends('controller_id.io_table')
    def _compute_lock_time(self):
        for d in self:
            io_line = None
            if d.reader_ids and d.controller_id:
                io_line = d._get_io_line(1, d.reader_ids[0].number)
            if io_line and d.controller_id:
                d.lock_time = io_line[0][1]
            else:
                d.lock_time = 0

    def _set_lock_time(self):
        for d in self:
            for r in d.reader_ids:
                io_line = d._get_io_line(1, r.number)
                io_line = [(i[0], d.lock_time) for i in io_line]
                d._set_io_line(1, io_line, r.number)

    @api.depends('reader_ids')
    def _compute_lock_output(self):
        for d in self:
            if d.controller_id:
                if d.controller_id.is_relay_ctrl():
                    d.lock_output = d.number
                else:
                    io_line = None
                    if d.reader_ids:
                        io_line = d._get_io_line(1, d.reader_ids[0].number)
                    if io_line:
                        d.lock_output = io_line[0][0]
                    else:
                        d.lock_output = 0
            else:
                d.lock_output = 0

    @api.depends('controller_id.outputs')
    def _compute_lock_status(self):
        for d in self:
            if d.lock_output > 0 and d.controller_id:
                d.lock_state = (d.controller_id.output_states & 2 ** (d.lock_output - 1)) == 2 ** (d.lock_output - 1)
            else:
                d.lock_state = False

    def _set_lock_state(self):
        self._check_command_right(RIGHT_OPEN_CLOSE)
        for d in self.filtered('controller_id'):
            d.controller_id.change_output_state(d.lock_output, int(d.lock_state), 99)

    def _get_io_line(self, event: int, reader_number: int):
        '''
        Read IO line based on reader events 1,2,3,4 (Card OK, Card Error, Card TS Error, Card APB Error)
        Return:
            Array of tuple (out number, time)
        '''
        self.ensure_one()
        if not self.controller_id:
            return []
        line_number = 3 + (reader_number - 1) * 4 + (event - 1)
        line = self.controller_id._get_io_line(line_number)
        out_time = []
        for i in range(8):
            if line and line[i] > 0:
                out_time.append((i + 1, line[i]))
        return out_time

    def _set_io_line(self, event: int, outs: [tuple], reader_number: int):
        '''
        Write IO Line based on reader event and array of tuple (out number, time)
        '''
        self.ensure_one()
        if not self.controller_id:
            return
        line_number = 3 + (reader_number - 1) * 4 + (event - 1)
        line = self.controller_id._get_io_line(line_number)
        for o in outs:
            line[o[0] - 1] = o[1]
        self.controller_id._set_io_line(line_number, line)

    def get_cards(self, access_groups=None, all=True):
        """
        Returns a list of tuples (card, time_schedule) for which the card potentially has access to this door

        :param all: also the cards of members whose access has not started, has
                    expired or has no visits left
        """
        if access_groups is None:
            acc_gr_rels = self.access_group_ids
        else:
            acc_gr_rels = self.env['hr.rfid.access.group.door.rel'].search([
                ('id', 'in', self.access_group_ids.ids),
                ('access_group_id', 'in', access_groups.ids),
            ])
        ret = []
        for rel in acc_gr_rels:
            ts_id = rel.time_schedule_id
            acc_gr = rel.access_group_id
            alarm_right = rel.alarm_rights
            employee_rels, contact_rels = acc_gr.all_employee_ids, acc_gr.all_contact_ids
            if not all:
                employee_rels, contact_rels = employee_rels._filter_active(), contact_rels._filter_active()
            employees = employee_rels.mapped('employee_id')
            contacts = contact_rels.mapped('contact_id')
            cards = employees.mapped('hr_rfid_card_ids') + contacts.mapped('hr_rfid_card_ids')
            for card in cards:
                ret.append((card, ts_id, alarm_right))
        return ret

    @api.model
    def _command_of(self, result):
        """The command an output change made, or nothing.

        A controller another module drives (a ZKTeco terminal) opens its
        door its own way and has no command here to show.
        """
        if isinstance(result, models.BaseModel) and result._name == 'hr.rfid.command':
            return result
        return None

    @api.model
    def _why_it_failed(self, command):
        """The reason a command Odoo handed over itself is already closed as
        failed, or nothing: a module Odoo reaches answers before the button is done."""
        command = command and command.sudo()
        if not command or command.status != 'Failure':
            return None
        errors = dict(command._fields['error']._description_selection(self.env))
        return errors.get(command.error) or errors['-1']

    def _failed_at_once(self, command, not_done, not_known):
        """The warning about a command that failed, or nothing.

        :param not_done: the title when the door surely stayed as it was
        :param not_known: the title when no good answer came: it may have moved
        """
        reason = self._why_it_failed(command)
        if not reason:
            return None
        return self.balloon_warning_sticky(
            title=not_known if self._may_have_moved(command) else not_done,
            message=f'{reason}. {self._who_can_put_it_right()}'.strip(),
            links=self._links_to(command)
        )

    @api.model
    def _may_have_moved(self, command):
        """Whether it is not known if the controller did what it was told."""
        return command.sudo().error in polimex.ERRORS_OUTCOME_UNKNOWN

    @api.model
    def _surely_not_done(self, command):
        """Whether the command has failed and changed nothing."""
        return bool(self._why_it_failed(command)) and not self._may_have_moved(command)

    @api.model
    def _who_can_put_it_right(self):
        """A guard opens doors but sees neither the commands nor the modules."""
        if self._may_read_the_commands():
            return ''
        return self.env._('Tell the administrator of the access control system.')

    @api.model
    def _may_read_the_commands(self):
        # Of the person: a button goes on with all rights.
        return self.env['hr.rfid.command'].sudo(False).has_access('read')

    @api.model
    def _what_failed(self, named_commands):
        """What the person is told about the commands that have already failed.

        :param named_commands: pairs of a name and the command given to it
        :return: a list of sentences, empty when none has failed
        """
        failed = []
        for name, command in named_commands:
            reason = self._why_it_failed(command)
            if reason:
                failed.append(f'{name} ({reason})')
        if not failed:
            return []
        return [
            self.env._('The command failed for: %(names)s.', names=', '.join(failed)),
            self._who_can_put_it_right(),
        ]

    @api.model
    def _tell_what_is_not_done(self, named_commands):
        """What has failed and what still waits, as a message on the screen of
        the person: saving the switch of a form has no answer of its own."""
        failed = self._what_failed(named_commands)
        said = failed + self._what_waits(named_commands)
        if not said:
            return
        if not failed:
            title = self.env._('The command waits')
        elif any(self._may_have_moved(command) for _name, command in named_commands if command):
            title = self.env._('Check on the spot: the command may not have been carried out')
        else:
            title = self.env._('The command was not carried out')
        self.env.user._bus_send('simple_notification', {
            'type': 'warning',
            'title': title,
            'message': ' '.join(filter(None, said)),
            'sticky': True,
        })

    @api.model
    def _what_waits(self, named_commands):
        """The same about the commands that wait for the module to get in touch."""
        waiting = [
            name for name, command in named_commands
            # Over the real-time channel it is there within a second.
            if command and command.sudo().status not in ('Success', 'Failure')
            and not command.sudo().webstack_id.ws_online
        ]
        if not waiting:
            return []
        return [self.env._(
            'The command waits for the module to get in touch: %(names)s.', names=', '.join(waiting))]

    @api.model
    def _links_to(self, command):
        """The link to a command, for a person who may open it."""
        if not command or not self._may_read_the_commands():
            return None
        return [{
            'label': command.name,
            'model': 'hr.rfid.command',
            'res_id': command.id,
            'action': 'hr_rfid.hr_rfid_command_action'
        }]

    def _waits_for_the_module_message(self):
        """What the operator is told when the command waits for the module."""
        return self.env._(
            'The module is behind NAT, so the command waits for the module to '
            'get in touch, which it normally does within seconds. If it has '
            'not gone out in %(seconds)d seconds it is closed and the door is '
            'left as it is.',
            seconds=polimex.MOMENT_COMMAND_WAIT_S)

    def _no_controller_to_command(self, title):
        """What the operator is told by a button of a door no controller drives:
        the door of a module's barcode readers, or of a camera."""
        if self.reader_ids.barcode_webstack_id:
            return self.balloon_warning(
                title=title,
                message=self.env._(
                    'This door opens only when a barcode or QR code is shown at its '
                    'reader, so it cannot be controlled from here. To let somebody in, '
                    'give them a barcode card with access to this door.')
            )
        return self.balloon_danger(
            title=title,
            message=self.env._(
                'This door is driven by a camera, so it cannot be controlled from here. '
                'To let somebody in, give them a card with their plate number and access '
                'to this door.')
        )

    def _bc_unlink_without_readers(self):
        """Delete those of the doors, made for the barcode readers of a module,
        that have no reader left."""
        self.exists().filtered(
            lambda door: not door.reader_ids and not door.controller_id
        ).unlink()

    def open_door(self):
        self.ensure_one()
        self._check_command_right(RIGHT_OPEN_CLOSE)
        if not self.controller_id:
            return self._no_controller_to_command(self.env._('Door open'))
        cmd_id = self._command_of(self.controller_id.with_context(rfid_output_once=True).change_output_state(
            self.lock_output, 1, self.lock_time))
        self.log_door_change(1, self.lock_time, cmd_id)
        failed = self._failed_at_once(
            cmd_id, self.env._('The door was not opened'), self.env._('Check the door: it may not be opened'))
        if failed:
            return failed
        webstack = self.controller_id.webstack_id
        if webstack.ws_online:
            # Real-time channel up: the command rides the socket and runs
            # within ~1 s. The "behind NAT, wait for the module to call us"
            # warning is wrong on WS - NAT is irrelevant while the socket is
            # up (owner, 2026-07-14).
            return self.balloon_success(
                title=_('Open door command success'),
                message=_('The door is opening.'),
            )
        if webstack.behind_nat:
            return self.balloon_warning_sticky(
                title=_('Open door command success'),
                message=self._waits_for_the_module_message(),
                links=self._links_to(cmd_id)
            )
        return self.balloon_success(
            title=_('Open door command success'),
            message=_('Success opening')
        )

    def close_door(self):
        self.ensure_one()
        self._check_command_right(RIGHT_OPEN_CLOSE)
        if not self.controller_id:
            return self._no_controller_to_command(self.env._('Door close'))
        cmd_id = self._command_of(self.controller_id.with_context(rfid_output_once=True).change_output_state(
            self.lock_output, 0, self.lock_time))
        self.log_door_change(0, self.lock_time, cmd_id)
        failed = self._failed_at_once(
            cmd_id, self.env._('The door was not closed'), self.env._('Check the door: it may not be closed'))
        if failed:
            return failed
        webstack = self.controller_id.webstack_id
        if webstack.ws_online:
            # Real-time channel up: delivered over the socket within ~1 s;
            # the NAT-poll warning is wrong here (owner, 2026-07-14).
            return self.balloon_success(
                title=_('Close door command success'),
                message=_('The door is closing.'),
            )
        if webstack.behind_nat:
            return self.balloon_warning_sticky(
                title=_('Close door command success'),
                message=self._waits_for_the_module_message(),
                links=self._links_to(cmd_id)
            )
        return self.balloon_success(
            title=_('Close door command success'),
            message=_('Closing success')
        )

    def arm_door(self):
        self._check_command_right(RIGHT_ARM_DISARM)
        if not self.controller_id:
            return self._no_controller_to_command(self.env._('Door Arm'))
        return self.sudo().alarm_line_ids.arm()

    def disarm_door(self):
        self._check_command_right(RIGHT_ARM_DISARM)
        if not self.controller_id:
            return self._no_controller_to_command(self.env._('Door Disarm'))
        return self.sudo().alarm_line_ids.disarm()

    def siren_off(self):
        return self._switch_the_sirens(0)

    def siren_on(self):
        return self._switch_the_sirens(1)

    def _switch_the_sirens(self, state):
        self._check_command_right(RIGHT_ARM_DISARM)
        controllers = self.sudo().controller_id
        if not controllers:
            return self._no_controller_to_command(self.env._('Siren Control'))
        return controllers._switch_the_sirens(state)

    def log_door_change(self, action: int, time: int, cmd: bool = False):
        """
        :param action: 1 for door open, 0 for door close
        :param time: Range: [0, 99]
        :param cmd: If the command was created instead of
        """
        self.ensure_one()
        if time > 0:
            if cmd is False:
                if action == 1:
                    self.message_post(body=_('Opened the door for %d seconds.') % time)
                else:
                    self.message_post(body=_('Closed the door for %d seconds.') % time)
            else:
                if action == 1:
                    self.message_post(body=_('Created a command to open the door for %d seconds.') % time)
                else:
                    self.message_post(body=_('Created a command to close the door for %d seconds.') % time)
        else:
            if cmd is False:
                if action == 1:
                    self.message_post(body=_('Opened the door for %d seconds.') % time)
                else:
                    self.message_post(body=_('Closed the door for %d seconds.') % time)
            else:
                if action == 1:
                    self.message_post(body=_('Created a command to open the door for %d seconds.') % time)
                else:
                    self.message_post(body=_('Created a command to close the door for %d seconds.') % time)

    @api.model_create_multi
    def create(self, vals_list):
        doors = super().create(vals_list)
        # The same as in write: no door takes a barcode reader by hand.
        self.env['hr.rfid.reader']._bc_refuse_added_by_hand(doors.sudo().reader_ids)
        return doors

    def write(self, vals):
        if 'reader_ids' not in vals:
            return self._write_and_send(vals)
        with self.env['hr.rfid.reader']._bc_links_kept(lambda: self.sudo().reader_ids):
            return self._write_and_send(vals)

    def _write_and_send(self, vals):
        cmd_env = self.env['hr.rfid.command']
        rel_env = self.env['hr.rfid.card.door.rel']
        for door in self:
            old_card_type = door.card_type
            old_apb_mode = door.apb_mode

            super(HrRfidDoor, door).write(vals)

            if old_card_type != door.card_type:
                rel_env.update_door_rels(door)

            # A door without a controller (of barcode readers, of a camera) has
            # nobody to be told.
            if old_apb_mode != door.apb_mode and door.controller_id and not self.env.context.get(
                    'no_hardware_commands'):
                # Guarded like every other command path here: bringing doors
                # across from another system changes this field on the way in,
                # and the controller must not be told about it mid-transfer.
                # Caught on a real Odoo 17 migration - one stray command in an
                # otherwise silent run.
                cmd_data = 0
                for door2 in door.controller_id.door_ids:
                    if door2.apb_mode and len(door2.reader_ids) > 1:
                        cmd_data += door2.number
                cmd_dict = {
                    'webstack_id': door.controller_id.webstack_id.id,
                    'controller_id': door.controller_id.id,
                    'cmd': 'DE',
                    'cmd_data': '%02d' % cmd_data,
                }
                cmd_env.create(cmd_dict)

        return True

    def button_act_window(self):
        self.ensure_one()
        view_mode = None
        res_model = self.env.context.get('res_model') or self._name
        if res_model == 'hr.rfid.access.group':
            name = _('Access groups with {}').format(self.name)
            domain = [('door_ids.door_id', '=', self.id)]
        elif res_model == 'hr.rfid.event.user':
            name = _('User Events on {}').format(self.name)
            domain = [('door_id', 'in', [self.id])]
        elif res_model == 'hr.rfid.event.system':
            name = _('System Events on {}').format(self.name)
            domain = [('door_id', 'in', [self.id])]
        elif res_model == 'hr.rfid.reader':
            name = _('Readers for {}').format(self.name)
            domain = [('door_ids', 'in', self.id)]
        elif res_model == 'hr.rfid.card':
            name = _('Cards for {}').format(self.name)
            domain = [('id', 'in', [rel.card_id.id for rel in self.card_rel_ids])]
        elif res_model == 'hr.rfid.zone':
            name = _('{} in zones').format(self.name)
            domain = [('door_ids', 'in', self.ids)]
        elif res_model == 'hr.rfid.ctrl.alarm':
            name = _('Alarm lines for {}').format(self.name)
            domain = [('door_id', 'in', [rel.door_id.id for rel in self.alarm_line_ids])]
        elif res_model == 'hr.rfid.ctrl.th.log':
            name = _('Temperature and Humidity Log for {}').format(self.name)
            domain = [('th_id', 'in', self.th_id.ids)]
            view_mode = 'graph,pivot,list'
        return {
            'name': name,
            'view_mode': view_mode or 'list,form',
            'res_model': res_model,
            'domain': domain,
            'type': 'ir.actions.act_window',
        }

    @api.depends('controller_id.hw_version', 'controller_id.hotel_readers')
    def _compute_anti_passback_offered(self):
        for door in self:
            # sudo: a guard sees the door and may not read its controller.
            controller = door.sudo().controller_id
            door.anti_passback_offered = not (controller and controller._is_hotel_ctrl())

    def _leave_anti_passback(self):
        """A zone lets go of these doors: they stop refusing a second entry,
        except where another zone with anti-passback still holds the door."""
        # sudo: a zone the user does not see holds its doors all the same.
        held = self.env['hr.rfid.zone'].sudo().search([
            ('anti_pass_back', '=', True), ('door_ids', 'in', self.ids),
        ]).door_ids
        self.filtered(lambda door: door.id not in held.ids).apb_mode = False

    @api.private
    def change_apb_flag(self, card, can_exit=True):
        for door in self:
            if not door.controller_id:
                continue
            if door.controller_id.is_relay_ctrl():
                # There these bits are relays: the flag would open other doors.
                continue
            if not door.anti_passback_offered and not door.apb_mode:
                continue
            if door.number == 1:
                rights = 0x40  # Bit 7
            else:
                rights = 0x20  # Bit 6
            card_door_rel_id = self.env['hr.rfid.card.door.rel'].search([
                ('card_id', '=', card.id),
                ('door_id', '=', door.id),
            ])
            # ignore doors without rights (optimisation)
            if door.id not in card_door_rel_id.mapped('door_id').ids:
                continue
            self.env['hr.rfid.command'].add_remove_card(
                card_number=card.internal_number,
                ctrl_id=door.controller_id.id,
                pin_code=card.sudo().get_owner().hr_rfid_pin_code,
                ts_code='00000000',
                rights_data=rights if can_exit else 0,
                rights_mask=rights,
                alarm_right=card_door_rel_id.alarm_right
            )


class HrRfidDoorOpenCloseWiz(models.TransientModel):
    _name = 'hr.rfid.door.open.close.wiz'
    _inherit = ['balloon.mixin']
    _description = 'Open or close door'

    def _default_doors(self):
        return self.env['hr.rfid.door'].browse(self.env.context.get('active_ids'))

    doors = fields.Many2many(
        'hr.rfid.door',
        string='Doors to open/close',
        help='The doors that will be opened or closed. You can select multiple doors to control them simultaneously.',
        required=True,
        default=_default_doors,
    )

    time = fields.Integer(
        string='Time',
        help='Duration in seconds for the door action. For opening: how long the door stays unlocked before automatically locking again. Common values are 3-5 seconds for normal access, 10-15 seconds for disabled access. Set to 0 to keep the door permanently open/closed (use with caution).',
        default=3,
        required=True,
    )

    def _doors_to_command(self):
        """The chosen doors, for a person who may command every one of them."""
        # Read as the person, a door of another company would only be missing
        # and the answer would say that the doors were opened.
        doors = self.sudo().doors.with_env(self.env)
        doors._check_command_right(RIGHT_OPEN_CLOSE)
        return doors

    def _command_the_doors(self, state):
        """Open (1) or close (0) the chosen doors.

        :return: what is said about the doors whose command has already failed,
            and whether some of these doors may have moved all the same
        """
        given = []
        unsure = False
        for door in self._doors_to_command().filtered('controller_id'):
            command = door._command_of(door.controller_id.with_context(rfid_output_once=True).change_output_state(
                door.lock_output, state, time=self.time))
            given.append((door.name, command))
            if door._why_it_failed(command) and door._may_have_moved(command):
                unsure = True
        return self.env['hr.rfid.door']._what_failed(given), unsure

    def _not_all_of_them(self, state, not_done, not_known):
        """Command the chosen doors. The warning about those that were not
        commanded or whose command failed; nothing when there are none.

        :param not_done: the title when they surely stayed as they were
        :param not_known: the title when some of them may have moved
        """
        failed, unsure = self._command_the_doors(state)
        said = list(failed)
        others = self.doors.filtered(lambda door: not door.controller_id)
        if others:
            said.append(self.env._(
                'These doors cannot be controlled from here and are left as they are: '
                '%s. A door with a barcode reader opens only when a code is shown at it.',
                ', '.join(others.mapped('name'))))
        if not said:
            return None
        return self.balloon_warning(
            title=not_known if unsure else not_done, message=' '.join(filter(None, said)), sticky=bool(failed))

    def open_doors(self):
        return self._not_all_of_them(
            1,
            self.env._('Some doors are not opened'),
            self.env._('Check the doors: some may not be opened'),
        ) or self.balloon_success(
            title=_('Doors opened'),
            message=_('Doors successfully opened')
        )

    def close_doors(self):
        return self._not_all_of_them(
            0,
            self.env._('Some doors are not closed'),
            self.env._('Check the doors: some may not be closed'),
        ) or self.balloon_success(
            title=_('Doors closed'),
            message=_('Doors successfully closed')
        )

class HrRfidCardDoorRel(models.Model):
    _name = 'hr.rfid.card.door.rel'
    _description = 'Card and door relation model'

    # Looked up for every pair of a card and a door, and by the card alone.
    _card_door_idx = models.Index('(card_id, door_id)')

    card_id = fields.Many2one(
        'hr.rfid.card',
        string='Card',
        help='The RFID card that has access to this door. This relationship is automatically managed by the system.',
        required=True,
    )

    door_id = fields.Many2one(
        'hr.rfid.door',
        string='Door',
        help='The door that this card can access. When the card is presented to this door\'s readers, access will be granted according to the time schedule.',
        required=True,
        ondelete='cascade',
        index=True,
    )

    time_schedule_id = fields.Many2one(
        'hr.rfid.time.schedule',
        string='Time Schedule',
        help='Defines when this card can access this door. For example, "Business Hours" might allow access Monday-Friday 8AM-6PM, while "24/7" allows access at all times.',
        required=True,
        ondelete='cascade',
    )
    alarm_right = fields.Boolean(
        string='Alarm Rights',
        help='When enabled, this card can arm/disarm the alarm system for this door. Typically given to security personnel or managers who need to control the alarm system.',
        required=True,
        default=False
    )

    def get_ts_code_string(self):
        """The card's schedule for each of the controller's four readers.

        Every reader of the door gets the schedule - the entry and the exit
        alike. The array used to be cleared for each reader, so only the last
        one carried it. The card write itself does not read this (add_card
        sends one command per reader, merged per slot), so no card went out
        that way; the helper now answers the same as the write does.
        """
        self.ensure_one()
        ts_code = [0, 0, 0, 0]
        for reader in self.door_id.reader_ids:
            ts_code[reader.number - 1] = self.time_schedule_id.number
        return '%02X%02X%02X%02X' % (ts_code[0], ts_code[1], ts_code[2], ts_code[3])

    def _remove_cards(self, card_ids, door_ids):
        self.search([('card_id', 'in', card_ids.mapped('id')), ('door_id', 'in', door_ids.mapped('id'))]).unlink()

    @api.model
    def update_card_rels(self, card_id: HrRfidCard, access_group: models.Model = None):
        """
         Checks all card-door relations and updates them
         :param card_id: Card for which the relations to be checked
         :param access_group: Which access groups to go through when searching for the doors. If None will
         go through all access groups the owner of the card is in
         """
        potential_doors = card_id.get_potential_access_doors(access_group)
        for door, ts, alarm_right in potential_doors:
            self.check_relevance_fast(card_id, door, ts, alarm_right)

    @api.model
    def update_door_rels(self, door_id: models.Model, access_group: models.Model = None):
        """
        Checks all card-door relations and updates them
        :param door_id: Door for which the relations to be checked
        :param access_group: Which access groups to go through when searching for the cards. If None will
        go through all the access groups the door is in
        """
        potential_cards = door_id.get_cards(access_group, all=False)
        for card, ts, alarm_right in potential_cards:
            self.check_relevance_fast(card, door_id, ts, alarm_right)

    @api.model
    def reload_door_rels(self, door_id: models.Model):
        door_id.card_rel_ids.unlink(create_cmd=False)
        self.update_door_rels(door_id)

    @api.model
    def check_relevance_slow(self, card_id: HrRfidCard, door_id: models.Model, ts_id: models.Model = None):
        """
        Check if card has access to door. If it does, create relation or do nothing if it exists,
        and if not remove relation or do nothing if it does not exist.
        :param card_id: Recordset containing a single card
        :param door_id: Recordset containing a single door
        :param ts_id: Optional parameter. If supplied, the relation will be created quicker.
        """
        card_id.ensure_one()
        door_id.ensure_one()

        if not card_id.card_ready():
            return

        potential_doors = list(filter(lambda pd: pd[0] == door_id, card_id.get_potential_access_doors()))
        found_door = False

        for door, ts, alarm_right in potential_doors:
            if ts_id and ts_id != ts:
                raise exceptions.ValidationError(
                    'This should never happen. Please contact the developers. (%s != %s)' % (str(ts_id), str(ts))
                )
            ts_id = ts
            found_door = True
            break

        if found_door and self._check_compat_n_rdy(card_id, door_id):
            self.create_rel(card_id, door_id, ts_id, alarm_right)
        else:
            self._remove_cards(card_id, door_id)

    @api.model
    def check_relevance_fast(self, card_id: HrRfidCard, door_id: models.Model, ts_id: models.Model = None,
                             alarm_right: bool = False):
        """
        Check if card is compatible with the door. If it is, create relation or do nothing if it exists,
        and if not remove relation or do nothing if it does not exist.
        :param card_id: Recordset containing a single card
        :param door_id: Recordset containing a single door
        :param ts_id: Optional parameter. If supplied, the relation will be created quicker.
        """
        card_id.ensure_one()
        door_id.ensure_one()
        if self._check_compat_n_rdy(card_id, door_id):
            self.create_rel(card_id, door_id, ts_id, alarm_right)
        else:
            self.search([('card_id', '=', card_id.id), ('door_id', '=', door_id.id)]).unlink()

    @api.model
    def create_rel(self, card_id: HrRfidCard, door_id: models.Model, ts_id: models.Model = None,
                   alarm_right: bool = False):
        ret = self.search([
            ('card_id', '=', card_id.id),
            ('door_id', '=', door_id.id),
        ])
        if len(ret) == 0 and self._check_compat_n_rdy(card_id, door_id):
            if ts_id is None:
                acc_grs = card_id.get_owner().mapped('hr_rfid_access_group_ids').mapped('access_group_id')
                door_rels = acc_grs.mapped('all_door_ids')
                door_rel = None
                for rel in door_rels:
                    if rel.door_id == door_id:
                        door_rel = rel
                        break
                if door_rel is None:
                    raise exceptions.ValidationError('No way this card has access to this door??? 17512849')
                ts_id = door_rel.time_schedule_id

            self.create([{
                'card_id': card_id.id,
                'door_id': door_id.id,
                'time_schedule_id': ts_id.id,
                'alarm_right': alarm_right,
            }])

    def check_rel_relevance(self):
        for rel in self:
            self.check_relevance_slow(rel.card_id, rel.door_id)

    def time_schedule_changed(self, new_ts):
        self.time_schedule_id = new_ts

    @api.private
    def pin_code_changed(self):
        # Who may change cards need not write commands: queued as in create().
        self.with_user(SUPERUSER_ID)._create_add_card_command()

    @api.private
    def card_number_changed(self, old_number):
        for rel in self.with_user(SUPERUSER_ID):
            if old_number != rel.card_id.internal_number:
                rel._create_remove_card_command(old_number)
                rel._create_add_card_command()

    @api.private
    def reload_add_card_command(self):
        self._create_add_card_command()

    @api.model
    def _check_compat_n_rdy(self, card_id, door_id):
        return card_id.door_compatible(door_id) and card_id.card_ready()

    def _create_add_card_command(self):
        if self.env.context.get('no_hardware_commands'):
            return
        for rel in self:
            door_id = rel.door_id.id
            ts_id = rel.time_schedule_id.id
            pin_code = rel.card_id.sudo().pin_code
            card_id = rel.card_id.id
            alarm_right = rel.alarm_right
            self.env['hr.rfid.command'].add_card(door_id, ts_id, pin_code, card_id, alarm_right)

    def _create_remove_card_command(self, number: str = None, door_id: int = None):
        if self.env.context.get('no_hardware_commands'):
            return
        for rel in self:
            if door_id is None:
                door_id = rel.door_id.id
            pin_code = rel.card_id.sudo().pin_code
            if number is None:
                # number = rel.card_id.number[:]
                self.env['hr.rfid.command'].remove_card(door_id, pin_code, card_id=rel.card_id.id)
            else:
                self.env['hr.rfid.command'].remove_card(door_id, pin_code, card_number=number)
    @api.constrains('door_id')
    def _door_constrains(self):
        for rel in self:
            if len(rel.door_id.access_group_ids) == 0:
                raise exceptions.ValidationError('Door must be part of an access group!')

    @api.constrains('card_id', 'door_id')
    def _check_shared_module_card_collision(self):
        """On a module shared between companies the controller stores bare
        card numbers with no company attached, so two granted cards carrying
        the same number would make events impossible to attribute. Block the
        duplicate at grant time - this runs for every creation path,
        including the superuser-driven ones."""
        for rel in self:
            webstack = rel.door_id._module_of_the_door()
            # sudo: the M2M read is filtered by the reader's company
            # visibility - the guard must see the REAL sharing list, or an
            # owner-side grant would silently skip the collision check.
            if not webstack or not webstack.sudo().shared_company_ids:
                continue
            twin = self.sudo().search([
                *webstack._rel_of_its_doors_domain(),
                ('card_id', '!=', rel.card_id.id),
                ('card_id.internal_number', '=', rel.card_id.internal_number),
                ('card_id.company_id', '!=', rel.card_id.company_id.id),
            ], limit=1)
            if twin:
                raise exceptions.ValidationError(self.env._(
                    'Card number %(number)s is already in use on this shared module '
                    'by another company (door "%(door)s"). Use a different card '
                    'number for this person.',
                    number=rel.card_id.number, door=twin.door_id.name))

    @api.model_create_multi
    def create(self, vals_list):
        records = self.env['hr.rfid.card.door.rel']

        for vals in vals_list:
            rel = super().create([vals])
            records += rel
            rel.with_user(SUPERUSER_ID)._create_add_card_command()

        return records

    def write(self, vals):
        for rel in self.with_user(SUPERUSER_ID):
            old_door = rel.door_id
            old_card = rel.card_id
            old_ts_id = rel.time_schedule_id

            super().write(vals)

            new_door = rel.door_id
            new_card = rel.card_id
            new_ts_id = rel.time_schedule_id

            if old_door.controller_id or new_door.controller_id:
                if (old_door != new_door or old_card != new_card):
                    rel._create_remove_card_command(number=old_card.number, door_id=old_door.id)
                    rel._create_add_card_command()
                elif old_ts_id != new_ts_id:
                    rel._create_add_card_command()

    def unlink(self, create_cmd=True):
        if create_cmd:
            for rel in self:
                if rel.door_id.controller_id:
                    # Delivering the change to the controller is a server-side
                    # effect of dropping the grant, not a user operation on the
                    # queue - mirror the SUPERUSER handling of the add-card
                    # command in create(). On a shared module the queue belongs
                    # to the owner company, so a sharing company revoking its
                    # own grant would otherwise be denied.
                    rel.with_user(SUPERUSER_ID)._create_remove_card_command()
        return super().unlink()
