from odoo import fields, models, api, exceptions, _, SUPERUSER_ID
from odoo.addons.hr_rfid.controllers import polimex
from .command_right_mixin import RIGHT_ARM_DISARM, RIGHT_EMERGENCY, RIGHT_OPEN_CLOSE
from .cut_char import CutChar

import json
import logging
from datetime import timedelta

from odoo.exceptions import ValidationError
from odoo.fields import Domain
from odoo.tools import SQL

_logger = logging.getLogger(__name__)

# A turnstile that never says whether its arms turned is reported at most
# once in this many hours, not on every card.
TURNSTILE_NO_TURN_REPORT_HOURS = 24


class HrRfidControllerOutputTS(models.Model):
    _name = 'hr.rfid.ctrl.output.ts'
    _description = 'Output TS for Controllers'
    _controller_output_unique = models.Constraint(
        'UNIQUE(controller_id, output_number)',
        'Output must be unique!'
    )
    output_number = fields.Integer(
        string="Output number",
        default=1,
        required=True,
        help="Physical output number on the controller (1, 2, 3, etc.). Each output can control different devices like door locks, alarms, or lights."
    )
    time_schedule_id = fields.Many2one(
        comodel_name='hr.rfid.time.schedule',
        required=True,
        help="Time schedule that controls when this output will be active. The output will automatically turn on/off based on the schedule."
    )
    controller_id = fields.Many2one(
        comodel_name='hr.rfid.ctrl',
        required=True,
        ondelete='cascade',
        help="Controller that owns this output-to-time-schedule binding. Cascade on delete - the row disappears with its controller.",
    )
    output_count = fields.Integer(
        compute='_compute_output_count',
        help="How many outputs of the controller can follow a time schedule: at most the first eight. Computed "
             "from the controller, not stored. Used to validate that output_number stays in range.",
    )
    max_ts = fields.Integer(
        related='controller_id.time_schedules',
        help="Highest time-schedule slot the controller supports. Used to validate that the assigned schedule fits the controller's capacity.",
    )
    time_schedule_number = fields.Integer(
        related='time_schedule_id.number',
        help="Numeric slot of the linked time schedule, shown for quick reference in lists.",
    )

    @api.depends('controller_id.outputs')
    def _compute_output_count(self):
        for rel in self:
            rel.output_count = rel.controller_id._outputs_with_schedule()

    @api.constrains('output_number', 'time_schedule_id')
    def _constrains_output_number_ts(self):
        if self.env.context.get('from_controller'):
            return  # What a controller does is written down as it is.
        for rel in self:
            if not 1 <= rel.output_number <= rel.output_count:
                raise exceptions.ValidationError(
                    _('Output number %(out)d not in range from 1 to %(to)d', out=rel.output_number,
                      to=rel.output_count))
            if not 1 <= rel.time_schedule_id.number <= rel.max_ts:
                raise exceptions.ValidationError(
                    _('Time Schedule number  %(ts)d not in range from 1 to %(to)d', ts=rel.time_schedule_id.number,
                      to=rel.max_ts))

    @api.depends('output_number', 'time_schedule_id.name')
    def _compute_display_name(self):
        for rel in self:
            rel.display_name = rel.env._(
                'Output %(output)d working with TS %(schedule)s',
                # sudo: a viewer sees when the output works, not the schedules themselves.
                output=rel.output_number, schedule=rel.sudo().time_schedule_id.name or '',
            )


class HrRfidCtrlInputMask(models.Model):
    _name = 'hr.rfid.ctrl.input.mask'
    _description = 'Input Mask for Controllers'
    _order = 'i_number'
    _controller_input_mask_unique = models.Constraint(
        'UNIQUE(controller_id, i_number)',
        'Input must be unique!'
    )

    i_number = fields.Integer(
        string='Number', 
        required=True, 
        readonly=True,
        help="Physical input number on the controller. Each input can monitor different sensors or switches."
    )
    i_mask = fields.Boolean(
        string='Mask (NC/NO)', 
        required=True,
        help="Checked (as from the factory): the input is active when its contact closes - for a normally open (NO) "
             "button or sensor. Unchecked: the input is active when its contact opens or nothing is connected - "
             "for a normally closed (NC) one."
    )
    controller_id = fields.Many2one(
        comodel_name='hr.rfid.ctrl',
        required=True,
        ondelete='cascade',
        help="Controller that owns this input-mask row. Cascade on delete - the row disappears with its controller.",
    )
    input_count = fields.Integer(
        related='controller_id.inputs',
        help="Total number of physical inputs on the controller - used to display only the masks the hardware actually has.",
    )
    waits_to_be_sent = fields.Boolean(
        readonly=True,
        help="Changed before the controller had said how its inputs are set: sent as soon as it answers.",
    )

    @api.model
    def _generate_input_masks(self, ctrl_id, masks):
        im_ids = self.search([('controller_id', '=', ctrl_id.id)])
        if im_ids:
            im_ids.filtered(lambda im: not im.waits_to_be_sent)._update_input_masks(masks)
        else:
            self.sudo().create([{
                'i_number': i + 1,
                'controller_id': ctrl_id.id,
                'i_mask': masks & (1 << i) != 0} for i in range(ctrl_id.inputs)])

    def _update_input_masks(self, masks):
        for im in self:
            im.i_mask = masks & im._bit() != 0

    def _bit(self):
        """The place of this input in the mask of its controller."""
        self.ensure_one()
        return 1 << (self.i_number - 1)

    def write(self, vals):
        res = super().write(vals)
        if not self.env.context.get('from_controller', False):
            self.filtered(lambda im: not im.controller_id._inputs_can_be_written()).with_context(
                from_controller=True).write({'waits_to_be_sent': True})
            self.controller_id.write_input_masks_cmd()
        return res

class HrRfidController(models.Model):
    _name = 'hr.rfid.ctrl'
    _inherit = ['mail.thread', 'balloon.mixin', 'hr.rfid.command.right.mixin']
    _description = 'Controller'
    # The AI connector may find controllers by their name.
    _mcp_search_by_name = True
    # Within one module, not in the whole database. A controller's serial
    # number has four characters, so in a database shared by many sites two
    # controllers of one type with one serial are a matter of time - the first
    # ones met were two iCON130 with serial 542 on two modules of one
    # building. Nothing finds a controller by its serial: reports and commands
    # go by the module and the controller's address on its line.
    _rfid_controller_unique = models.Constraint(
        'UNIQUE(webstack_id, serial_number, hw_version)',
        'A module cannot have two controllers of the same type with the same serial number.'
    )
    _order = 'webstack_id, ctrl_id'

    name = fields.Char(
        string='Name',
        help='A descriptive name for this controller (e.g., "Main Entrance Controller", "2nd Floor Access Control"). This helps identify the controller quickly in lists and reports.',
        required=True,
        index=True,
        tracking=True,
    )

    ctrl_id = fields.Integer(
        string='ID behind IP Module',
        help='Unique identifier for this controller when multiple controllers are connected to the same IP module. Usually 0-7 for RS485 connections. This allows up to 8 controllers per IP module.',
        index=True,
    )

    hw_version = fields.Selection(
        selection=polimex.HW_TYPES,
        string='Hardware Type',
        help='Hardware model of the controller. Different models support different features: door access control, alarm systems, relay control, temperature monitoring, turnstiles, or vending machines.',
    )

    serial_number = CutChar(
        string='Serial',
        help='Factory-assigned unique serial number. This 4-character code is used for hardware identification and warranty tracking.',
        size=4,
        tracking=True,
    )

    sw_version = CutChar(
        string='Version',
        help='Firmware version running on the controller. Format: X.YZ where X is major version, Y is minor version, Z is patch. Higher versions may support additional features.',
        size=3,
        tracking=True,
    )

    inputs = fields.Integer(
        string='Inputs',
        help='Number of physical input connections available on this controller. Inputs are used to connect sensors, buttons, switches, or alarm detectors.',
    )
    inputs_mask = fields.Integer(
        help='Binary mask that defines the type of each input (NC/NO). Each bit represents one input: 1 = active when closed (NO contact), 0 = active when open (NC contact).',
    )
    input_mask_ids = fields.One2many(
        comodel_name='hr.rfid.ctrl.input.mask',
        inverse_name='controller_id',
        string='Input Masks',
        help="Per-input NC/NO configuration. One row per physical input. Toggling a row sends a write_input_masks command to the controller.",
    )
    inputs_known = fields.Boolean(
        readonly=True,
        copy=False,
        help="The controller has said how its inputs are set. Until then a change of an input waits for its answer: "
             "all inputs are written together, and one written without knowing it could open the doors.",
    )
    outputs_turned = fields.Integer(
        readonly=True,
        copy=False,
        export_string_translation=False,
        help="The outputs the controller works the other way round: on when they should be off. One bit for each "
             "output, the lowest for output 1. Set with another program and read from the controller, so that a "
             "change of its inputs, which carries the outputs too, leaves them as they are.",
    )
    outputs_known = fields.Boolean(
        readonly=True,
        copy=False,
        export_string_translation=False,
        help="The controller has said which of its outputs are turned over. Until then a change of an input waits for "
             "its answer: the two are written together.",
    )
    another_one_answers = fields.Boolean(
        readonly=True,
        copy=False,
        export_string_translation=False,
        help="At the address of this controller answered another device: one that is registered on another module, or "
             "one that is not managed from Odoo. Until this one answers again, it is asked who it is instead of how "
             "its inputs are set, and no inputs are written.",
    )
    not_managed = fields.Boolean(
        readonly=True,
        copy=False,
        help="The controller said it is of a type that is not managed from Odoo (fire, temperature, power or "
             "input-output). It has no doors here, and only the question what it is goes to it.",
    )
    not_managed_type = fields.Char(
        readonly=True,
        copy=False,
        help="The number of the type said by the device at this address that is not managed from Odoo. Its events are "
             "read by it. Empty for a controller that is managed.",
    )
    leaves_a_door_closed = fields.Boolean(
        string="Leaves a Door Closed",
        compute='_compute_leaves_a_door_closed',
        help="The I/O table still has the old factory rows of an iCON130 with two or three doors: the last door does "
             "not open with the emergency input and the duress code. Computed from the I/O table, not stored.",
    )
    door_correction_waits = fields.Boolean(
        string="Correction on Its Way",
        compute='_compute_leaves_a_door_closed',
        help="The rows that open the last door in an emergency were sent and the controller has not confirmed them "
             "yet. Computed from the commands of the controller, not stored.",
    )
    keeps_output_schedules = fields.Boolean(
        compute='_compute_keeps_output_schedules',
        help="The controller can switch its outputs by time schedules. Computed from its type, not stored.",
    )
    relay_output_mask_waits = fields.Boolean(
        readonly=True,
        copy=False,
        help="The relay output setting was changed before the controller had said how its inputs are set: "
             "sent as soon as it answers.",
    )
    emergency_input = fields.Integer(
        compute='_compute_emergency_input',
        help="The number of the input the fire panel is connected to on this controller; 0 when the model has none "
             "or its firmware does not turn that input over.",
    )
    emergency_input_when_open = fields.Boolean(
        compute='_compute_emergency_input',
        help="The emergency input is set to be active when its contact opens: with nothing connected to it, "
             "the doors open and stay open.",
    )
    input_states = fields.Integer(
        help='Current state of all inputs as a binary value. Each bit represents one input: 1 = Active/Triggered, 0 = Inactive. Used to monitor real-time sensor states.',
    )
    outputs = fields.Integer(
        string='Outputs',
        help='Number of physical output connections (relays) available on this controller. Outputs control devices like door locks, alarms, lights, or other equipment.',
    )
    output_states = fields.Integer(
        help='Current state of all outputs as a binary value. Each bit represents one output: 1 = On/Active, 0 = Off/Inactive. Shows which devices are currently activated.',
    )
    output_ts_ids = fields.One2many(
        comodel_name='hr.rfid.ctrl.output.ts',
        inverse_name='controller_id',
        string="Output's Time schedules",
        help="Control the Output's Time schedules of the controller.\n"
             "You can add PLC-like logic for all controller's outputs.\n"
             "Choose the output number and the Time Schedule code.\n"
             "The relay will open working hours and closed in non-working hours",
    )
    relay_output_mask = fields.Boolean(
        help='Relay output configuration for relay controllers. When enabled, relay outputs operate in Normally Closed (NC) mode - they are closed when inactive. When disabled, they operate in Normally Open (NO) mode - they are open when inactive.',
        default=False,
    )
    readers = fields.Integer(
        string='Readers',
        help='Number of RFID card readers that can be connected to this controller. Each reader can scan access cards at different locations (e.g., entry/exit points).'
    )

    time_schedules = fields.Integer(
        string='Time Schedules',
        help='Maximum number of time schedules this controller can store. Time schedules define when access is allowed, when outputs activate, or when certain rules apply.',
    )

    io_table_lines = fields.Integer(
        string='IO Table Lines',
        help='Number of programmable logic lines in the I/O table. Each line can contain rules that link inputs to outputs, creating automated responses (e.g., "if door sensor triggered, activate alarm").',
    )

    alarm_lines = fields.Integer(
        string='Alarm Lines',
        help='Number of dedicated alarm zone inputs on this controller. Each zone can monitor different areas or sensors for security purposes.',
        default=0
    )

    alarm_line_states = fields.Char(
        string='Alarm Line States',
        help='Real-time status of each alarm zone as hexadecimal values. Shows if zones are armed/disarmed, triggered, normal, or in fault condition.',
    )

    alarm_lines_setup = fields.Char(
        help='Configuration data for alarm zones in hexadecimal format. Defines which zones are enabled, their AC/DC monitoring settings, and sensor event reporting.',
        default='000000'
    )

    alarm_sensor_events = fields.Boolean(
        string='Alarm Sensor Events',
        help='When enabled, the controller reports all sensor state changes as events, even when the alarm is disarmed. Useful for monitoring sensor activity for maintenance or security analysis.',
        default=False,
        tracking=True,
    )

    # ignore_alarm_line_states_event_on_disarm = fields.Boolean(
    #     string='Ignore Alarm Line States Event on Disarm',
    #     help='If the controller uses the "Alarm Sensor Events" feature, the system will not store event on every alarm line state change when the line is disarmed.',
    #
    siren_state = fields.Boolean(
        help='Current state of the alarm siren. True = Siren is active/sounding, False = Siren is silent. Automatically controlled by alarm triggers.',
        compute='_compute_siren_state',
        inverse='_set_siren_state',
        tracking=True
    )

    emergency_group_id = fields.Many2one(
        comodel_name='hr.rfid.ctrl.emergency.group',
        tracking=True,
        help='Emergency group this controller belongs to. When any controller in the group enters emergency mode, all controllers in the group will also activate emergency mode.'
    )

    emergency_state = fields.Selection([
        ('off', 'No Emergency'),
        ('soft', 'Group Emergency'),
        ('hard', 'Hardware Emergency'),
    ], compute='_compute_emergency_state',
        tracking=True,
        inverse='_inverse_emergency_state',
        help='Emergency mode status:\n- No Emergency: Normal operation\n- Group Emergency: Activated by software/group trigger, all doors unlock\n- Hardware Emergency: Activated by physical emergency button, cannot be overridden remotely')

    emergency_asked_from = fields.Integer(
        string='Emergency Being Checked',
        readonly=True,
        copy=False,
        help='Set while the controller is being asked whether its hardware emergency still lasts: '
             'the number of the first status reading that can tell. 0 when there is nothing to ask.'
    )
    emergency_not_confirmed = fields.Boolean(
        string='Waiting for an Answer',
        readonly=True,
        copy=False,
        help='The emergency was switched on or off from Odoo and the controller has not confirmed it yet. '
             'Until it does, its doors may be other than what is shown.'
    )
    cards_rewrite = fields.Selection([
        ('erasing', 'Erasing the old ones'),
        ('writing', 'Writing them again'),
        ('not_erased', 'The old ones were not erased'),
    ], string='Renewal of the Cards',
        readonly=True,
        copy=False,
        index='btree_not_null',
        help='After a change of the mode all cards are erased from the controller and then written again for the '
             'doors as they are now. "Reload cards" and the first reading of a new controller erase them too: '
             'when the controller does not confirm it, that is shown here. Empty when there is nothing to renew.'
    )
    cards_written_to = fields.Integer(
        string='Cards Renewed To',
        readonly=True,
        copy=False,
        help='The last card written so far, while all cards are being written again.'
    )

    mode = fields.Integer(
        string='Controller Mode',
        help='Operating mode that defines how many doors/devices this controller manages and how they are configured. Different hardware models support different modes.',
        tracking=True
    )

    mode_selection = fields.Selection(
        string='Controller mode',
        selection=[('0', 'Unknown'), ('1', 'One door'), ('2', 'Two doors')],
        required=True,
        compute='_compute_controller_mode',
        inverse='_inverse_controller_mode',
        help='Door control mode for standard access controllers. One door mode uses all resources for a single door, two door mode splits resources between two doors.'
    )

    mode_selection_4 = fields.Selection(
        string='Doors mode',
        selection=[('0', 'Unknown'), ('2', 'Two doors'), ('3', 'Three doors'), ('4', 'Four doors')],
        required=True,
        compute='_compute_controller_mode',
        inverse='_inverse_controller_mode_4',
        help='Door control mode for advanced access controllers that support up to 4 doors. Each door can have independent access rules and schedules.'
    )

    mode_selection_31 = fields.Selection(
        string='Relays mode',
        selection=[('0', 'Unknown'), ('1', '1 x 32 Relays'), ('2', '2 x 16 Relays'), ('3', 'Expansion boards (up to 1000 relays)')],
        readonly=False,
        required=True,
        compute='_compute_controller_mode_31',
        inverse='_inverse_controller_mode_31',
        help='Relay configuration mode:\n- 1 x 32: Single bank of 32 relays\n- 2 x 16: Two independent banks of 16 relays each\n- Expansion boards: relay expansion boards connected to the controller, up to 1000 relays in total'
    )

    external_db = fields.Boolean(
        string='External DB',
        help='External database mode. When on, the controller does not keep the '
             'card list in its own memory - on every card it asks the server in '
             'real time whether to allow or deny access. Use it for large '
             'installations where access is managed centrally.',
        default=False,
        tracking=True
    )

    turnstile_reports_passage = fields.Boolean(
        string='Reports the arms turned',
        copy=False,
        default=False,
        tracking=True,
        help='Ticked by itself the first time this turnstile reports that its '
             'arms really turned after an accepted card. While ticked, a card '
             'that is accepted but nobody passes is recorded as "Card Granted '
             '(no entry)" and is not counted as a passage. While unticked, '
             'every accepted card counts as a passage. Untick it when you '
             'replace the turnstile or its limit switch broke: it is ticked '
             'again by the next real turn of the arms.',
    )

    turnstile_no_turn_reported_at = fields.Datetime(
        string='Last told it does not report the arms',
        readonly=True,
        copy=False,
        help='When the system events last said that this turnstile does not '
             'report whether its arms turned. It is said at most once a day.',
    )

    relay_time_factor = fields.Selection(
        [('0', '1 second'), ('1', '0.1 seconds')],
        string='Relay Time Factor',
        default='0',
        tracking=True,
        help='Time unit for relay activation duration. When set to "1 second", relay timers count in seconds. When set to "0.1 seconds", timers count in deciseconds for more precise control.'
    )

    dual_person_mode = fields.Boolean(
        string='Dual Person Mode',
        default=False,
        tracking=True,
        help='Two authorized persons must badge within a short time for the door to open, '
             'for high-security areas like server rooms or vaults. Available on iCON130 '
             '(firmware 7.36 or newer) and on the relay iCON115 (firmware 7.52 or newer).'
    )
    can_dual_person_mode = fields.Boolean(
        string='Can Ask for Two Persons',
        compute='_compute_can_dual_person_mode',
        help='The model and the firmware of this controller can open a door only for two persons '
             'together. Computed from the two; Dual Person Mode is offered only then.'
    )

    interlocking_mode = fields.Boolean(
        string='Interlocking Mode',
        default=False,
        tracking=True,
        help='Interlocking (mantrap): only one of the controller\'s doors may be '
             'open at a time - a second door stays locked until the first one is '
             'closed. Available on iCON115 and iCON130 (firmware V7.44 or newer). '
             'On legacy iCON50 firmware the same setting controlled the '
             'now-removed Master Card mode.'
    )

    refused_event_key = fields.Char(
        string='Event Being Refused',
        readonly=True,
        copy=False,
        help='The event of this controller whose handling failed here and which '
             'its module was told to keep and send again: its place in the '
             'controller memory and the controller\'s own date and time of it. '
             'Empty when no event is being refused.',
    )
    refused_event_count = fields.Integer(
        string='Times Refused',
        readonly=True,
        copy=False,
        default=0,
        help='How many times in a row the module was told to keep that event. '
             'After the limit the event is accepted and written down in the system '
             'events as failed, so that the controller\'s other events can come.',
    )

    max_cards_count = fields.Integer(
        string='Maximum Cards',
        help='Maximum number of access cards this controller can store in its internal memory. Depends on the controller model and memory capacity. External DB mode bypasses this limit.',
    )

    cards_count = fields.Integer(
        help='Current number of access cards stored in the controller\'s memory. When this approaches the maximum, consider enabling external DB mode or removing unused cards.',
        default=0
    )
    cards_counted_at = fields.Datetime(
        string='Cards Counted On',
        readonly=True,
        copy=False,
        help='When the controller last said how many cards it holds. A controller with doors is asked once a day '
             'and after its cards are reloaded. Empty until its first answer.',
    )
    cards_difference = fields.Integer(
        string='Difference in Cards',
        readonly=True,
        copy=False,
        help='The cards the controller holds less the cards that have access to its doors, when they were last '
             'counted. Below zero: cards are missing and their holders may not be let in. Above zero: the '
             'controller also holds cards without access. "Reload cards" in the Actions menu puts it right. Not '
             'shown while cards were still on their way to the controller.',
    )
    cards_difference_told = fields.Integer(
        readonly=True,
        copy=False,
        help='The difference in cards last written in the system events of the controller, so that the same one is '
             'not written every day. Back to zero when the cards are there or are reloaded.',
    )

    max_events_count = fields.Integer(
        string='Maximum Events',
        help='Maximum number of access events (card swipes, door openings, alarms) the controller can store before overwriting old events. Events should be regularly downloaded to prevent data loss.',
    )

    hotel_readers = fields.Integer(
        string='Hotel readers',
        help='Number of hotel-style card readers connected. These readers support card insertion detection and guest service buttons (e.g., "Do Not Disturb", "Make Up Room").',
        default=0
    )
    hotel_readers_card_presence = fields.Integer(
        string='Hotel readers card presence',
        help='Binary representation of which hotel readers currently have a card inserted. Each bit represents one reader: 1 = card present, 0 = no card. Used for energy saving systems.',
        default=0
    )
    hotel_readers_buttons_pressed = fields.Integer(
        string='Hotel readers buttons pressed',
        help='Binary representation of which service buttons are currently pressed on hotel readers. Each bit represents a button state. Typically used for guest service requests.',
        default=0
    )

    # Warning, don't change this field manually unless you know how to create a
    # command to change the io table for the controller or are looking to avoid exactly that.
    # You can use the change_io_table method to automatically create a command
    io_table = fields.Char(
        string='Input/Output Table',
        help='Programmable logic table in hexadecimal format. Defines automated responses linking inputs to outputs (e.g., "when input 1 triggers, activate output 3 for 5 seconds"). Advanced feature for custom automation.',
    )

    webstack_id = fields.Many2one(
        'hr.rfid.webstack',
        string='Module',
        help='IP communication module (webstack) this controller is connected to. The webstack provides network connectivity and manages communication between the server and controllers.',
        required=True,
        readonly=True,
        ondelete='cascade',
    )

    door_ids = fields.One2many(
        comodel_name='hr.rfid.door',
        inverse_name='controller_id',
        string='Controlled Doors',
        help='Doors managed by this controller. Each door has its own reader, lock, and access rules. The number of doors depends on the controller mode.'
    )

    reader_ids = fields.One2many(
        comodel_name='hr.rfid.reader',
        inverse_name='controller_id',
        string='Controlled Readers',
        help='RFID card readers connected to this controller. Readers scan access cards and send the data to the controller for access decisions. Usually 1-2 readers per door (entry/exit).',
    )

    alarm_line_ids = fields.One2many(
        comodel_name='hr.rfid.ctrl.alarm',
        inverse_name='controller_id',
        string='Controlled Alarm Lines',
        help='Security alarm zones monitored by this controller. Each line can connect to different sensors (motion, door contact, glass break, etc.) and trigger appropriate responses.',
    )
    read_b3_cmd = fields.Boolean(
        string='Read Controller Status',
        default=False,
        index=True,
        help='When enabled, the system will periodically read the controller status (inputs, outputs, alarms). Useful for real-time monitoring but increases network traffic.'
    )
    sensor_ids = fields.One2many(
        comodel_name='hr.rfid.ctrl.th',
        inverse_name='controller_id',
        string='Sensors',
        help='Temperature and humidity sensors connected to this controller. Used for environmental monitoring in server rooms, warehouses, or other climate-sensitive areas.',
    )

    temperature = fields.Float(
        string='Temperature',
        default=0,
        help='Current temperature reading from the controller\'s internal or primary external sensor in Celsius. Updated when status is read.'
    )

    humidity = fields.Float(
        string='Humidity',
        default=0,
        help='Current relative humidity percentage from the controller\'s internal or primary external sensor. Updated when status is read.'
    )

    # Temperature Controller
    event_interval = fields.Integer(
        help="Interval in minutes for automatic temperature/humidity event reporting. Set to 0 to disable automatic reporting. Valid range: 0-99 minutes. The controller will send readings at this interval.",
        compute="_compute_event_interval",
        inverse="_inverse_event_interval"
    )

    def _inverse_event_interval(self):
        # Before the table goes to the controller: the constraint itself runs
        # after this method, when the command may already have been carried out.
        self._check_event_interval()
        for c in self.filtered(lambda ctrl: ctrl.hw_version == '22'):
            io_line = c._get_io_line(1)
            io_line[4] = c.event_interval
            c._set_io_line(1, io_line)

    @api.depends('io_table')
    def _compute_event_interval(self):
        for c in self.filtered(lambda ctrl: ctrl.hw_version == '22'):
            io_line = c._get_io_line(1)
            c.event_interval = len(io_line) > 0 and io_line[4] or 0

    @api.constrains('ctrl_id')
    def _check_ctrl_id_fits_the_line(self):
        """A controller's number on the module's line is one byte (0-255).

        The module carries it in one byte: 100.1 refuses a command for any
        other number (e 31) since its firmware of 08.12.2026, and before that
        it cut the number and another controller ran the command (332 ran on
        76). A number that cannot be on the line is refused here, where it is
        typed in.
        """
        for ctrl in self:
            if not 0 <= ctrl.ctrl_id <= 255:
                raise ValidationError(self.env._(
                    "The controller's number on its module must be from 0 to 255, "
                    "not %(number)s (controller %(name)s).",
                    number=ctrl.ctrl_id, name=ctrl.display_name))

    @api.constrains('event_interval')
    def _check_event_interval(self):
        if any(not 0 <= ctrl.event_interval <= 99 for ctrl in self):
            raise ValidationError(_('Valid interval range is 0-99 min.'))

    # The two limits and the hysteresis are checked when a person sets them. What
    # the controller itself reports (`readed`) is a fact and is recorded as it
    # is - refusing it would lose the controller's answer.
    high_temperature = fields.Float(
        help="Upper temperature threshold in Celsius. When exceeded, the controller triggers a high temperature alarm event. Valid range: -55 to 125°C. Use for overheating protection."
    )

    @api.constrains('high_temperature')
    def _check_high_temperature(self):
        if self.env.context.get('readed'):
            return
        if any(not -55 <= ctrl.high_temperature <= 125 for ctrl in self):
            raise ValidationError(_('Valid High Temperature range is -55 .. 125 ℃'))

    low_temperature = fields.Float(
        help="Lower temperature threshold in Celsius. When temperature drops below this value, the controller triggers a low temperature alarm event. Valid range: -55 to 125°C. Use for freeze protection."
    )

    @api.constrains('low_temperature')
    def _check_low_temperature(self):
        if self.env.context.get('readed'):
            return
        if any(not -55 <= ctrl.low_temperature <= 125 for ctrl in self):
            raise ValidationError(_('Valid Low Temperature range is -55 .. 125 ℃'))

    hysteresis = fields.Float(
        help="Temperature hysteresis (dead band) in Celsius to prevent alarm flickering. The temperature must change by this amount before the alarm state changes. Valid range: 0.5 to 9°C. Example: If high temp is 30°C with 2°C hysteresis, alarm triggers at 30°C but clears only when temp drops below 28°C."
    )

    temperature_limits_size = fields.Integer(
        string='Length of the Temperature Limits',
        readonly=True,
        help="How many bytes this controller uses for its temperature limits, as it last answered. "
             "Its firmware decides it, and the limits are sent back to it the same way. "
             "Zero until the controller has been asked for its limits."
    )

    @api.constrains('hysteresis')
    def _check_hysteresis(self):
        if self.env.context.get('readed'):
            return
        for ctrl in self:
            # Only a temperature controller has one; on any other it is 0.
            if 0.5 <= ctrl.hysteresis <= 9 or (not ctrl.hysteresis and not ctrl.is_temperature_ctrl()):
                continue
            raise ValidationError(self.env._('Valid Hysteresis range is 0.5 .. 9 ℃'))

    system_voltage = fields.Float(
        string='System Voltage',
        default=0,
        help='Current voltage level of the controller\'s internal power supply in VDC. Normal range is typically 11-14V for 12V systems. Low voltage may indicate power supply issues.'
    )

    input_voltage = fields.Float(
        string='Input Voltage',
        default=0,
        help='Voltage level supplied to the controller from the external power source in VDC. Should match the controller\'s specifications (usually 12-24V). Monitor for power stability.'
    )

    holidays_written = fields.Char(
        readonly=True,
        copy=False,
        export_string_translation=False,
        help="The public holidays as last sent to this controller; empty when none were ever sent, '?' when they "
             "or a time schedule did not reach it: the daily job sends them again.",
    )

    last_f0_read = fields.Datetime(
        string='Last System Information Update',
        help='Date and time when the controller\'s system information (hardware details, capabilities, firmware version) was last retrieved. Updates when F0 command is executed.'
    )

    commands_count = fields.Integer(
        string='Commands count', 
        compute='_compute_counts',
        help='Total number of commands (pending and executed) for this controller. High numbers may indicate communication issues if commands are not being processed.'
    )
    system_event_count = fields.Integer(
        string='System Events count', 
        compute='_compute_counts',
        help='Number of system events (errors, status changes, communication issues) logged by this controller. Review these events to monitor controller health.'
    )
    user_event_count = fields.Integer(
        string='User events count', 
        compute='_compute_counts',
        help='Number of user access events (card swipes, access granted/denied, door forced) recorded by this controller\'s readers. Shows access activity level.'
    )
    readers_count = fields.Integer(
        string='Readers count', 
        compute='_compute_counts',
        help='Number of card readers configured for this controller. Typically matches the number of doors multiplied by 2 (one reader per side of each door).'
    )
    doors_count = fields.Integer(
        string='Doors count', 
        compute='_compute_counts',
        help='Number of doors managed by this controller. Depends on the controller mode: single door, two doors, or up to four doors for advanced models.'
    )
    alarm_line_count = fields.Integer(
        string='Alarm line count', 
        compute='_compute_counts',
        help='Number of alarm zones configured for this controller. Each zone can monitor different security sensors and trigger specific responses.'
    )

    default_io_table = fields.Char(
        compute='_compute_default_io_table',
        help='Factory default I/O table configuration for this controller model and mode. Used as a template when resetting or initializing the I/O logic table.'
    )

    @api.constrains('mode')
    def _check_mode(self):
        for ctrl in self:
            if ctrl.mode == 0:
                raise exceptions.ValidationError(_('The controller mode value is invalid. Please check it!'))

    @api.depends('hw_version', 'sw_version', 'input_mask_ids.i_mask', 'input_mask_ids.i_number')
    def _compute_emergency_input(self):
        for c in self:
            number, since = polimex.EMERGENCY_INPUT_BY_HW_VERSION.get(c.hw_version, (0, 0))
            if int(c.sw_version or 0) < since:
                number = 0
            c.emergency_input = number
            c.emergency_input_when_open = any(
                im.i_number == number and not im.i_mask for im in c.input_mask_ids)

    @api.depends('input_states', 'inputs', 'hw_version')
    def _compute_emergency_state(self):
        for c in self:
            if c.inputs > 0:
                soft = c._get_input_state(polimex.EMERGENCY_FROM_ODOO_INPUT)
                hard = c._held_by_its_own_input()
                c.emergency_state = (soft and 'soft') or (hard and 'hard') or 'off'
            else:
                c.emergency_state = 'off'

    def _inverse_emergency_state(self):
        self._check_command_right(RIGHT_EMERGENCY)
        for c in self.with_user(SUPERUSER_ID):
            if c.emergency_state == 'hard':
                continue
            on = int(c.emergency_state == 'soft')
            if not c._takes_emergency_from_odoo():
                # Nothing is sent, so nothing is shown as open.
                c._has_no_emergency_from_odoo(on)
            elif not on and c._waits_for_its_fire_alarm():
                # Told to end it, every controller locks its doors for a moment
                # before it looks at the input again
                # (RL115_m123_747_1_DC.asm:8687, RF115_747_2.asm:9805).
                c.report_sys_ev(self.env._(
                    'The emergency was not switched off: the fire alarm connected to the controller was still on '
                    'when it last reported, so its doors stay open. Once the alarm is over, switch the emergency '
                    'off again.'))
                c.read_status()
            else:
                c._switch_the_emergency(on)
            c.invalidate_recordset(['emergency_state'])

    def _has_no_emergency_from_odoo(self, asked_for):
        self.ensure_one()
        self._update_input_state(polimex.EMERGENCY_FROM_ODOO_INPUT, 0)
        self.emergency_not_confirmed = False
        if asked_for:
            self.report_sys_ev(self.env._(
                'The controller cannot be switched to emergency from here: its firmware does '
                'not support it. Its doors stay as they are, open them on site.'))

    def _stop_managing(self):
        """From now on it is only asked what it is. What waited for it, asked
        for before that was known, does not go out."""
        for ctrl in self:
            ctrl.not_managed = True
            ctrl._has_no_emergency_from_odoo(ctrl._get_input_state(polimex.EMERGENCY_FROM_ODOO_INPUT))
        self.env['hr.rfid.command'].sudo().search([
            ('controller_id', 'in', self.ids), ('status', '=', 'Wait'), ('cmd', '!=', 'F0'),
        ]).unlink()

    def _switch_the_emergency(self, on):
        """Shown at once, and as not confirmed until the controller answers."""
        self.ensure_one()
        asked_last = self._emergency_on_its_way()[-1:]
        # Before it is sent: a module Odoo reaches answers at once.
        self._emergency_is_asked_for(on)
        if asked_last and int(asked_last.cmd_data[2:4], 16) == on:
            return
        if self.is_relay_ctrl():
            self._base_command('DB', '%s%02X%s' % (
                polimex.EMERGENCY_COMMAND_START, on, polimex.RELAY_EMERGENCY_UNUSED_BYTES))
        else:
            self.change_output_state(polimex.EMERGENCY_OUTPUT, on)
        if not self._emergency_commands():
            # Carried out in a way of its own, without the queue.
            self.emergency_not_confirmed = False

    def _emergency_is_asked_for(self, on):
        self.ensure_one()
        self.emergency_not_confirmed = True
        self._update_input_state(polimex.EMERGENCY_FROM_ODOO_INPUT, on)

    def _emergency_commands(self, *more):
        self.ensure_one()
        commands = self.env['hr.rfid.command'].sudo()
        return commands.search(
            commands._emergency_domain() & Domain([('controller_id', '=', self.id), *more]), order='id')

    def _emergency_on_its_way(self):
        """The emergency asked for and not answered yet, on or off."""
        return self._emergency_commands(('status', 'in', ('Wait', 'Process')))

    def _held_by_its_own_input(self):
        """The fire alarm connected to the controller opens its doors."""
        self.ensure_one()
        return self.hw_version not in polimex.NO_EMERGENCY_HW_VERSIONS and self.inputs > 0 \
            and self._get_input_state(self.inputs)

    def _waits_for_its_fire_alarm(self):
        """Its own fire alarm holds the doors, and it will say when that ends.

        One that never says it is told to close instead: left to its alarm, its
        doors would stay open for good. With the alarm still on it opens them
        again at once and reports it (TURN131_747_1.asm:9508, 3073)."""
        return self._held_by_its_own_input() \
            and self._firmware_since(polimex.EMERGENCY_END_TOLD_SINCE_BY_HW_VERSION)

    def _emergency_was_switched(self, command):
        """The controller has carried the emergency out, on or off."""
        self.ensure_one()
        if command._newer_about_the_same():
            return
        self._update_input_state(polimex.EMERGENCY_FROM_ODOO_INPUT, command.cmd_data[2:4] == '01')
        self.emergency_not_confirmed = False

    def _emergency_was_not_switched(self, command):
        """Refused, or no answer came. Shown is what was before it, until the
        controller tells how it is."""
        self.ensure_one()
        on = command.cmd_data[2:4] == '01'
        if self.not_managed:
            # On its way when it said what it is.
            self._has_no_emergency_from_odoo(on)
            return
        self.emergency_not_confirmed = True
        self._update_input_state(polimex.EMERGENCY_FROM_ODOO_INPUT, not on)
        command._note_in_the_controllers_log(self.env._(
            'The emergency was not switched on: the controller did not confirm it. Its doors may still be '
            'locked, open them on site. After that check the connection and switch the emergency on again.'
        ) if on else self.env._(
            'The emergency was not switched off: the controller did not confirm it. Its doors may still be open. '
            'Check the connection and switch the emergency off again.'))
        self.read_status()

    def _firmware_since(self, versions, hw_version=None, sw_version=None):
        """The firmware is not older than the one ``versions`` names for this
        hardware. False for a hardware that is not in it.

        :param hw_version: with ``sw_version``, what the controller has just said
        """
        self.ensure_one()
        since = versions.get(hw_version or self.hw_version)
        return bool(since) and int(sw_version or self.sw_version or 0) >= since

    def _takes_emergency_from_odoo(self):
        self.ensure_one()
        if self.is_relay_ctrl():
            return self._firmware_since(polimex.RELAY_EMERGENCY_SINCE_BY_HW_VERSION)
        return not self.not_managed and self.hw_version not in polimex.NO_EMERGENCY_HW_VERSIONS

    def _emergency_in_event_19(self, number, software, dt):
        """What a report of an emergency says.

        :param number: the number in the reader byte, 0 at the end of an
            emergency - on every controller but the relay one, which sends 3
            whatever happened and tells in the second number of ``dt``: 3 on,
            0 off, 64 more when Odoo asked for it
        :return: (from Odoo, on, it may just as well be the end)
        """
        self.ensure_one()
        if not self._firmware_since(polimex.RELAY_EMERGENCY_SINCE_BY_HW_VERSION):
            return software, number > 0, False
        digits = (dt or '')[6:12]
        if len(digits) != 6 or not digits.isdigit():
            return software, number > 0, False
        told = int(digits[1::2])
        software = bool(told & 64)
        return (
            software, bool(told & 7),
            not software and self.mode == polimex.RELAY_MODE_EMERGENCY_END_LIKE_START,
        )

    def _ask_whether_the_emergency_lasts(self):
        """Read the status; the answer is taken by _settle_the_emergency."""
        for c in self.with_user(SUPERUSER_ID):
            out = self.env['hr.rfid.command'].sudo().search([
                ('controller_id', '=', c.id), ('cmd', '=', 'B3'), ('status', '=', 'Process'),
            ], order='id desc', limit=1)
            # Before the reading: a module Odoo reaches answers at once. One
            # already out may have been answered before the report.
            c.emergency_asked_from = out.id + 1
            c.read_status()

    def _settle_the_emergency(self, command):
        """The controller told its inputs: if it was asked whether its hardware
        emergency lasts, end the one of its group when it does not."""
        self.ensure_one()
        if not self.emergency_asked_from or command.id < self.emergency_asked_from:
            return
        if self._get_input_state(polimex.EMERGENCY_FROM_ODOO_INPUT):
            # Opened from Odoo it does not show its own input
            # (RL115_m123_747_1_DC.asm:10734): asked again later.
            return
        self.emergency_asked_from = 0
        if self.emergency_state == 'hard':
            return
        self.report_sys_ev(self.env._('Emergency from Hardware Deactivated'), sys_ev_dict={
            'timestamp': fields.Datetime.now(), 'event_action': '19',
        })
        self.emergency_group_id._end_with_the_last_one()

    @api.depends('mode')
    def _compute_controller_mode(self):
        for c in self:
            if c.mode <= 2:
                c.mode_selection = str(c.mode)
                c.mode_selection_4 = '2'  # Fake
            else:
                c.mode_selection = '1'  # Fake
                c.mode_selection_4 = str(c.mode)

    @api.depends('mode')
    def _compute_controller_mode_31(self):
        for c in self:
            if c.is_relay_ctrl():
                c.mode_selection_31 = str(c.mode)
            else:
                c.mode_selection_31 = '1'

    def _inverse_controller_mode_31(self):
        for ctrl in self:
            ctrl.change_controller_mode(int(ctrl.mode_selection_31))

    def _inverse_controller_mode_4(self):
        for ctrl in self:
            ctrl.change_controller_mode(int(ctrl.mode_selection_4))

    def _inverse_controller_mode(self):
        for ctrl in self:
            ctrl.change_controller_mode(int(ctrl.mode_selection))

    @api.depends('reader_ids', 'door_ids', 'alarm_line_ids')
    def _compute_counts(self):
        commands = self.env['hr.rfid.command']
        sees_commands = commands.has_access('read')
        for a in self:
            a.commands_count = commands.search_count([('controller_id', '=', a.id)]) if sees_commands else 0
            a.system_event_count = self.env['hr.rfid.event.system'].search_count([('controller_id', '=', a.id)])
            a.readers_count = len(a.reader_ids)
            a.doors_count = len(a.door_ids)
            a.alarm_line_count = len(a.alarm_line_ids)
            a.user_event_count = self.env['hr.rfid.event.user'].search_count(
                [('reader_id', 'in', a.reader_ids.mapped('id'))])

    def _siren_output(self):
        self.ensure_one()
        return 4 if self.alarm_lines == 1 else 10

    @api.depends('output_states')
    def _compute_siren_state(self):
        for c in self:
            c.siren_state = c._get_output_state(c._siren_output())

    def _set_siren_state(self):
        if not self.env.context.get('no_output', False):
            self._check_command_right(RIGHT_ARM_DISARM)
        for c in self:
            if self.env.context.get('no_output', False):
                c._update_output_state(c._siren_output(), c.siren_state)
            else:
                self.env['hr.rfid.door']._tell_what_is_not_done([(c.name, c._command_the_siren(int(c.siren_state)))])
            c.invalidate_recordset(['siren_state'])

    def _command_the_siren(self, state):
        """Switch the siren on (1) or off (0). It is shown so, unless the
        controller surely did not do it.

        :return: the command
        """
        self.ensure_one()
        Door = self.env['hr.rfid.door']
        output = self._siren_output()
        command = Door._command_of(self.change_output_state(output, state, 99))
        if not Door._surely_not_done(command):
            self._update_output_state(output, state)
        return command

    def siren_off(self):
        self._check_command_right(RIGHT_ARM_DISARM)
        return self.sudo()._switch_the_sirens(0)

    def siren_on(self):
        self._check_command_right(RIGHT_ARM_DISARM)
        return self.sudo()._switch_the_sirens(1)

    def _switch_the_sirens(self, state):
        """The same for a person at a button, who is told how it went."""
        Door = self.env['hr.rfid.door']
        given = [(c.name, c._command_the_siren(state)) for c in self]
        said = Door._what_failed(given) + Door._what_waits(given)
        if said:
            unsure = any(Door._may_have_moved(command) for _name, command in given if command)
            balloon = self.balloon_warning_sticky(
                title=self.env._('Check the sirens: some may not be switched') if unsure
                else self.env._('Some sirens are not switched'),
                message=' '.join(filter(None, said)))
        else:
            balloon = self.balloon_success(
                title=self.env._('Siren Control'),
                message=self.env._('Siren turned On successful') if state
                else self.env._('Siren turned Off successful'),
            )
        return self._and_show_the_new_state(balloon)

    @api.depends('hw_version')
    def _compute_default_io_table(self):
        for c in self:
            empty_io_table = ''.join(['0000000000000000' for i in range(0, c.io_table_lines)])
            default_io_table = polimex.get_default_io_table(int(c.hw_version), int(c.mode))
            c.default_io_table = default_io_table or empty_io_table

    def return_action_to_open(self):
        """ This opens the xml view specified in xml_id for the current app """
        self.ensure_one()
        xml_id = self.env.context.get('xml_id')
        dom = self.env.context.get('dom')
        key = self.env.context.get('key')
        op = self.env.context.get('op')
        if dom:
            domain = dom
        elif key and op:
            domain = [(key, op, self.id)]
        elif xml_id == 'hr_rfid_event_user_action':
            domain = [('reader_id', 'in', self.reader_ids.mapped('id'))]
        else:
            domain = [('controller_id', '=', self.id)]
        model = 'hr_rfid'
        if xml_id:
            res = self.env['ir.actions.act_window']._for_xml_id(model + '.' + xml_id)
            res.update(
                context=dict(self.env.context, default_controller_id=self.id, group_by=False),
                domain=domain
            )
            return res
        return False

    @api.private
    @api.model
    def update_ctrl_alarm_lines(self):
        ctrl_ids = self.env['hr.rfid.ctrl'].sudo().search([('alarm_lines', '>', 0), ('alarm_line_ids', '=', False)])
        ctrl_ids._setup_alarm_lines()
        ctrl_ids.read_alarm_lines_setup()
        return True

    def button_reload_cards(self):
        # Empties the controller, as the superuser: asked before it is sent.
        self.check_access('write')
        if self and all(c.not_managed for c in self):
            return self.balloon_warning(
                title=self.env._('Reload cards'),
                message=self.env._('This controller is not managed from Odoo: it has no doors here and nothing is sent to it.'))
        for c in self:
            Rel = self.env['hr.rfid.card.door.rel']
            if c.cards_rewrite:
                # The rights are brought up to date, the cards go in portions.
                Rel = Rel.with_context(no_hardware_commands=True)
                for door in c.door_ids.with_env(Rel.env):
                    Rel.reload_door_rels(door)
                c._write_all_cards_again()
            else:
                # The cards only: 0404 would empty the events not yet reported.
                c._base_command('DC', '0303')
                for door in c.door_ids:
                    Rel.reload_door_rels(door)
                c._ask_how_many_cards(renewed=True)
        return self.balloon_success(
            title=_("Controller cards reload"),
            message=_("This will take time. For more information check controller's commands")
        )

    def _write_all_cards_again(self):
        """Every card again, for the doors as the controller serves them now.

        The controller keeps the rights of a card by reader (by relay on a
        relay controller) and does not turn them over when its mode changes
        (command D5, RF180_749_3_DC.asm:15010): they would open other doors.
        So they are erased first; _cron_write_the_cards writes them after that.
        """
        for c in self.with_user(SUPERUSER_ID):
            # What waits is for the doors as they were, and is erased anyway.
            self.env['hr.rfid.command'].sudo().search([
                ('controller_id', '=', c.id), ('status', '=', 'Wait'),
                '|', '&', ('cmd', '=', 'D1'), ('rights_mask', '!=', False),
                '&', *self.env['hr.rfid.command']._erasing_domain(),
            ]).unlink()
            c.write({'cards_rewrite': 'erasing', 'cards_written_to': 0})
            c.with_context(rfid_only_queue=True).delete_all_cards_cmd()

    def _cards_were_erased(self, command):
        """The controller answered the erasing: now the cards can be written."""
        self.ensure_one()
        if self.cards_rewrite not in ('erasing', 'not_erased') or command._newer_erasing():
            return
        self.write({'cards_rewrite': 'writing', 'cards_written_to': 0})
        self._wake_the_writing_of_the_cards()

    def _keeps_cards_for_its_doors(self):
        """Cards left in the controller may open a door.

        Not where there is no door (a vending machine), nor where the controller
        itself says that it holds no cards (T/RH, T_RH_io44_V2_746.asm:5688). A
        temperature controller keeps its sensors in their place. How many cards
        one holds is not known before it has described itself."""
        self.ensure_one()
        return bool(self.door_ids) and not self.is_temperature_ctrl() \
            and not (self.last_f0_read and not self.max_cards_count)

    def _cards_were_not_erased(self, command):
        """The erasing asked for after a change of the mode, by "Reload cards"
        or for a new controller was refused or not answered. After a change of
        the mode nothing is written before it: the cards would only be added to
        the old rights. With the other two the cards were queued behind it and
        still go out."""
        self.ensure_one()
        self.cards_rewrite = 'not_erased'
        command._note_in_the_controllers_log(self.env._(
            'The old cards were not erased from the controller, so they may still open its doors, also doors they '
            'have no access to. Check the connection and press "Reload cards" in the Actions menu of the controller.'))

    @api.model
    def _wake_the_writing_of_the_cards(self):
        job = self.env.ref('hr_rfid.hr_rfid_write_cards_cron', raise_if_not_found=False)
        if job:
            job.sudo()._trigger()
        else:
            _logger.warning(
                'The job hr_rfid.hr_rfid_write_cards_cron is missing: the cards are erased from a controller '
                'and are not written again.')

    def _wait_for_the_portion_being_written(self):
        """A change of a card and a portion of the cards written at the same
        moment do not see each other. Both touch the controller, so the later
        one is run again and sees what the other did."""
        for c in self:
            if c.cards_rewrite:
                c.flush_recordset(['cards_written_to'])
                self.env.cr.execute(SQL(
                    'UPDATE hr_rfid_ctrl SET cards_written_to = cards_written_to WHERE id = %s', c.id))

    @api.model
    def _cron_write_the_cards(self):
        """Write the cards of the controllers that have erased them, in
        portions: each is kept as soon as it is ready."""
        cron = self.env['ir.cron']
        controllers = self.sudo().search([('cards_rewrite', '=', 'writing')], order='id')
        left = len(controllers)
        cron._commit_progress(remaining=left)
        for c in controllers:
            while c.cards_rewrite == 'writing':
                try:
                    c._write_a_portion_of_cards()
                    done = c.cards_rewrite != 'writing'
                    left -= done
                    in_time = cron._commit_progress(processed=int(done), remaining=left)
                except polimex.RUN_AGAIN_ERRORS as error:
                    self.env.cr.rollback()
                    _logger.info(
                        'The cards of controller %s are written at the next run: it was changed meanwhile (%s).',
                        c.id, error)
                    self._wake_the_writing_of_the_cards()
                    break
                if not in_time:
                    # The scheduler runs the rest right after.
                    return

    def _write_a_portion_of_cards(self):
        """The next cards of the controller, every one with all its doors."""
        self.ensure_one()
        Rel = self.env['hr.rfid.card.door.rel'].with_context(ws_no_publish=True)
        of_this_one = [('door_id', 'in', self.door_ids.ids)]
        # A many2one compared with 0 is compared with NULL and finds nothing.
        after = [('card_id', '>', self.cards_written_to)] if self.cards_written_to else []
        rels = Rel.search(
            [*of_this_one, *after],
            order='card_id.id, id', limit=polimex.CARDS_IN_A_PORTION)
        last = rels[-1:].card_id
        # First of all: from here on nobody changes a card of it beside us.
        self.write({
            'cards_written_to': last.id or 0,
            'cards_rewrite': 'writing' if len(rels) == polimex.CARDS_IN_A_PORTION else False,
        })
        self.env.flush_all()
        rels |= Rel.search([*of_this_one, ('card_id', '=', last.id)])
        for card, its_rels in rels.grouped('card_id').items():
            try:
                with self.env.cr.savepoint():
                    its_rels._create_add_card_command()
            except polimex.RUN_AGAIN_ERRORS:
                raise
            except Exception:
                _logger.exception('Card %s cannot be written to controller %s.', card.id, self.id)
                self.report_sys_ev(self.env._(
                    'Card %(card)s was not written to the controller, so it does not open its doors. Check the '
                    'card and its access groups, then press "Reload cards" in the Actions menu of the controller.',
                    card=card.internal_number))
        self._ask_how_many_cards(renewed=True)
        self.webstack_id._ws_publish_next_command()

    @api.model
    def _cron_count_the_cards(self):
        controllers = self.sudo().search([
            ('webstack_id.active', '=', True), ('webstack_id.last_update', '=', True),
        ])
        for module, of_it in controllers.grouped('webstack_id').items():
            try:
                with self.env.cr.savepoint():
                    of_it._ask_how_many_cards()
            except polimex.RUN_AGAIN_ERRORS as error:
                _logger.info(
                    'The cards behind module %s are counted tomorrow: it was changed meanwhile (%s).',
                    module.id, error)

    def _ask_how_many_cards(self, renewed=False):
        """Behind all that waits for the controller, so the cards on their way are counted.

        :param renewed: its cards were just written again; a difference left
            after that is news, also when it is the same
        """
        asked = self.sudo().filtered(
            lambda c: c._keeps_cards_for_its_doors() and not c._cards_are_being_renewed())
        if renewed:
            # A question that waits stands before the cards just queued.
            self.env['hr.rfid.command'].sudo().search([
                ('controller_id', 'in', asked.ids), ('status', '=', 'Wait'),
                *self.env['hr.rfid.command']._how_many_cards_domain(),
            ]).unlink()
            asked.cards_difference_told = 0
        asked.with_context(rfid_only_queue=True).read_cards_cmd()

    def _cards_were_counted(self, count):
        """The controller said how many cards it holds.

        It is compared with the cards that should be there only when none is on
        its way. A difference is told once, not at every count.
        """
        self.ensure_one()
        keeps_cards = self._keeps_cards_for_its_doors()
        compared = keeps_cards and not self._cards_are_being_renewed() and not self._cards_are_on_their_way()
        expected = self._cards_it_should_hold() if compared else count
        difference = count - expected
        told = self.cards_difference_told
        values = {'cards_count': count, 'cards_counted_at': fields.Datetime.now()}
        # Written only when changed: the open screens are refreshed by it.
        if difference != self.cards_difference:
            values['cards_difference'] = difference
        if difference != told and (compared or not keeps_cards):
            values['cards_difference_told'] = difference
        self.write(values)
        if not compared or difference == told:
            return
        if difference < 0:
            self.report_sys_ev(self.env._(
                'The controller holds %(held)s cards and should hold %(expected)s. Cards are missing, so their '
                'holders may not be let in. Press "Reload cards" in the Actions menu of the controller.',
                held=count, expected=expected))
        elif difference:
            self.report_sys_ev(self.env._(
                'The controller holds %(held)s cards and should hold %(expected)s. It also holds cards without '
                'access, and they may open its doors. Press "Reload cards" in the Actions menu of the controller.',
                held=count, expected=expected))

    def _cards_are_being_renewed(self):
        """Not when they could not be erased: nothing more is on its way then."""
        self.ensure_one()
        return self.cards_rewrite in ('erasing', 'writing')

    def _cards_are_on_their_way(self):
        self.ensure_one()
        return bool(self.env['hr.rfid.command'].sudo().search_count([
            ('controller_id', '=', self.id), ('status', 'in', ('Wait', 'Process')),
            '|', ('cmd', '=', 'D1'), '&', *self.env['hr.rfid.command']._erasing_domain(),
        ], limit=1))

    def _cards_it_should_hold(self):
        """A card with several doors of the controller is one record in it."""
        self.ensure_one()
        # A door without a reader gets no cards; a relay needs none of its own.
        doors = self.door_ids if self.is_relay_ctrl() else self.door_ids.filtered('reader_ids')
        [(cards,)] = self.env['hr.rfid.card.door.rel'].sudo()._read_group(
            [('door_id', 'in', doors.ids)], aggregates=['card_id:count_distinct'])
        return cards

    def _get_alarm_line_state(self, zone_number):
        self.ensure_one()
        # zone_states = [
        #     'unknown',
        #     'disabled'
        #     'short',
        #     'normal',
        #     's1',
        #     's2',
        #     's12',
        #     'open',
        #     'arm',
        #     'disarm',
        #     'no_alarm',
        # ]
        if not self.alarm_line_states or self.alarm_line_states == '0':
            return 'no_alarm', 'unknown'
        try:
            state = int(self.alarm_line_states[(zone_number - 1) * 2:(zone_number - 1) * 2 + 2], 16)
        except Exception:
            _logger.warning(
                "Could not parse alarm line state for %s zone %s",
                self.name, zone_number, exc_info=True,
            )
            return 'no_alarm', 'unknown'
        res_state = 'disabled'
        if state & 1 == 1: res_state = 'short'
        if state & 2 == 2: res_state = 'normal'
        if state & 4 == 4: res_state = 's1'
        if state & 8 == 8: res_state = 's2'
        if state & 16 == 16: res_state = 's12'
        if state & 32 == 32: res_state = 'open'

        if state & 64 == 64:
            return 'arm', res_state
        else:
            return 'disarm', res_state

    def _get_io_line(self, line_number: int):
        self.ensure_one()
        if not self.is_relay_ctrl() and self.io_table:
            if not (0 < line_number < self.io_table_lines + 1):
                raise ValidationError(_('Invalid IO line number'))
            line = polimex.io_table_row(self.io_table, line_number)
            return [int(line[i * 2:i * 2 + 2], 16) for i in reversed(range(0, 8))]
        else:
            return []

    def _set_io_line(self, line_number: int, line: [int]):
        self.ensure_one()
        if not (0 < line_number < self.io_table_lines + 1):
            raise ValidationError(_('Invalid IO line number'))
        self.change_io_table(''.join([f"{line[i]:02X}" for i in reversed(range(0, 8))]), line_number)

    @api.private
    def change_io_table(self, new_io_table, line=0, no_command=False, alarm_lines=''):
        """
        :param alarm_lines: OUT8 of row 27, given only when the person changed
            it on a controller whose alarm lines are switched there
        """
        # The line number is a byte, as in write_io_table_cmd: line 11 is 0B. Written
        # as "11" it would be line 17 - another event, opening the door of this one.
        cmd_data = f"{line:02X}" + new_io_table
        for ctrl in self:
            if ctrl.io_table == new_io_table and not ctrl._alarm_delays_waiting() \
                    and ctrl._io_table_with_delays_asked() == new_io_table:
                continue

            if ((ctrl.io_table_lines * 8 * 2) != len(new_io_table) and line == 0) or (
                    line != 0 and len(new_io_table) != 16):
                pass
                raise exceptions.ValidationError(
                    _('IO table lengths are different, this should never happen????')
                )
            if line == 0:
                shown = new_io_table
                unknown = not ctrl.io_table
                if not no_command and len(ctrl.io_table or '') == len(new_io_table):
                    for kept in ctrl._io_lines_shown_once_written():
                        shown = polimex.with_io_table_row(shown, kept, polimex.io_table_row(ctrl.io_table, kept))
                ctrl.io_table = shown
                if not no_command:
                    ctrl.write_io_table_cmd(cmd_data, alarm_lines)
                    if unknown and ctrl._door_corrections():
                        # Refused, nobody would know what it held.
                        ctrl.read_io_table_cmd()
            else:  # line != 0 !!!
                ctrl.io_table = ctrl.io_table or ctrl.default_io_table
                asked = ctrl.io_table if no_command else ctrl._io_table_with_delays_asked()
                if polimex.io_table_row(asked, line) == new_io_table:
                    continue
                if no_command or line not in ctrl._door_corrections():
                    ctrl.io_table = polimex.with_io_table_row(ctrl.io_table, line, new_io_table)
                if not no_command:
                    ctrl.write_io_table_cmd(cmd_data)

    def is_alarm_ctrl(self, hw_version=None):
        if hw_version:
            return hw_version in ['10', '11']
        elif self:
            self.ensure_one()
            return self.alarm_lines > 0

    def is_relay_ctrl(self, hw_version=None):
        if hw_version:
            return hw_version in ['30', '31', '32']
        elif self:
            self.ensure_one()
            return self.hw_version in ['30', '31', '32']

    def _refuses_a_failed_event(self, event):
        """Count one more failure of this event; say whether the module keeps it.

        Asked when the handling of an event of this controller failed here,
        for a module that repeats the event it was refused (the 10.3). It
        repeats the one at the head of the controller's memory, so one event
        and one count per controller are all there is to remember.

        :param event: the ``event`` part of the module's report
        :return: True while the module is to be told "not delivered"; False
                 once the event has been refused
                 polimex.FAILED_EVENT_REFUSALS_MAX times, and for a report
                 that cannot be told from another (it is accepted, as before)
        """
        self.ensure_one()
        try:
            place, moment = self.env['hr.rfid.ws.dedup']._event_key(event)
            # As text the database takes whatever a device may send (a NUL in
            # the date, say), and compares it as it was written.
            key = json.dumps([place, moment])
        except (AttributeError, TypeError, ValueError, OverflowError):
            return False
        if not moment.strip():
            # No date and time: two different events could not be told apart.
            return False
        refused = self.refused_event_count + 1 if self.refused_event_key == key else 1
        if refused > polimex.FAILED_EVENT_REFUSALS_MAX:
            self.sudo().write({'refused_event_key': False, 'refused_event_count': 0})
            return False
        self.sudo().write({'refused_event_key': key, 'refused_event_count': refused})
        return True

    def _card_schedule_max(self):
        """The highest time schedule a card on this controller can be given.

        None where the model has no known limit (polimex.CARD_SCHEDULE_MAX).
        """
        self.ensure_one()
        return polimex.CARD_SCHEDULE_MAX.get(self.hw_version)

    def _working_card_schedule_max(self):
        """The highest one it also carries out (polimex.WORKING_CARD_SCHEDULE_MAX)."""
        self.ensure_one()
        return polimex.WORKING_CARD_SCHEDULE_MAX.get(self.hw_version, self._card_schedule_max())

    def _misreads_card_schedule(self):
        """Whether this firmware build is known to read a card's schedule wrongly.

        It takes the card and then lets it in at hours the schedule does not
        allow (polimex.CARD_SCHEDULE_MISREAD_BY).
        """
        self.ensure_one()
        return (self.hw_version, self.sw_version) in polimex.CARD_SCHEDULE_MISREAD_BY

    def _misread_permissions(self):
        """The doors in access groups whose schedule this firmware reads wrongly.

        The same two cases a new choice is refused for
        (hr.rfid.access.group.door.rel._check_schedule_fits_the_controller).
        """
        self.ensure_one()
        permissions = self.env['hr.rfid.access.group.door.rel']
        if not self._misreads_card_schedule():
            return permissions
        permissions = permissions.search([('door_id.controller_id', '=', self.id)])
        return permissions.filtered(
            lambda rel: rel.time_schedule_id.number > polimex.CARD_SCHEDULE_MISREAD_MAX
            or any(
                other.door_id != rel.door_id and other.time_schedule_id != rel.time_schedule_id
                for other in rel._on_the_same_cards() & permissions))

    def _tell_schedules_are_misread(self):
        """Name the access groups set up before a new choice of the kind was refused.

        Nothing is changed: which hours are right is for a person to say.
        """
        for ctrl in self:
            groups = ctrl._misread_permissions().access_group_id
            if not groups:
                continue
            ctrl = ctrl.with_env(ctrl.webstack_id._bc_in_company_lang().env)
            ctrl.report_sys_ev(ctrl.env._(
                'This controller has firmware %(version)s, which reads the time schedule of a card wrongly. The cards '
                'of these access groups may open its doors at hours the schedule does not allow: %(groups)s. In each '
                'of them give the doors of this controller one and the same schedule, numbered 0 to %(highest)d. Two '
                'groups that one person has must also have the same one.',
                version=ctrl._firmware_version_name(),
                groups=', '.join(sorted(groups.mapped('name'))),
                highest=polimex.CARD_SCHEDULE_MISREAD_MAX))

    def _model_name(self):
        """The controller's model as its form shows it, for a message."""
        self.ensure_one()
        models_by_code = dict(self._fields['hw_version']._description_selection(self.env))
        return models_by_code.get(self.hw_version, self.hw_version)

    def _firmware_version_name(self):
        """The firmware version as it is printed: "7.44" for a stored "744"."""
        self.ensure_one()
        version = self.sw_version or ''
        return '%s.%s' % (version[0], version[1:]) if len(version) == 3 else version

    def is_vending_ctrl(self, hw_version=None):
        if hw_version:
            return hw_version in polimex.VENDING_HW_VERSIONS
        elif self:
            self.ensure_one()
            return self.hw_version in polimex.VENDING_HW_VERSIONS

    @api.depends('hw_version')
    def _compute_keeps_output_schedules(self):
        for ctrl in self:
            ctrl.keeps_output_schedules = ctrl.hw_version not in polimex.NO_OUTPUT_SCHEDULES_HW_VERSIONS

    @api.depends('hw_version', 'mode', 'io_table')
    def _compute_leaves_a_door_closed(self):
        for ctrl in self:
            ctrl.leaves_a_door_closed = bool(ctrl._rows_to_correct(ctrl.io_table))
            ctrl.door_correction_waits = ctrl.leaves_a_door_closed \
                and not ctrl._rows_to_correct(ctrl._io_table_with_delays_asked())

    def _door_corrections(self):
        """{row: (the factory rows that leave a door closed, what it should hold)}"""
        self.ensure_one()
        return polimex.rows_leaving_a_door_closed(self.hw_version, self.mode)

    def _rows_to_correct(self, table):
        return {
            line: right for line, (wrong, right) in self._door_corrections().items()
            if polimex.io_table_row(table, line) in wrong
        }

    def _tell_a_door_stays_closed(self):
        for ctrl in self:
            ctrl = ctrl.with_env(ctrl.webstack_id._bc_in_company_lang().env)
            ctrl.report_sys_ev(ctrl.env._(
                'The last door of this controller stays closed when the emergency input is on or a duress code is '
                'entered. Open the controller and press "Correct the I/O Table".'))

    def action_open_every_door_in_emergency(self):
        """Only the wrong rows are written; the rest of the table may be the
        client's own."""
        self._check_command_right('hr_rfid.hr_rfid_group_manager')  # as the I/O table editor
        for ctrl in self:
            for line, right in ctrl._rows_to_correct(ctrl.io_table).items():
                ctrl.change_io_table(right, line)

    def _io_rows_were_written(self, command):
        """The controller took a table or a row of it (D9)."""
        self.ensure_one()
        for line, row in self._io_rows_carried(command).items():
            self.change_io_table(row, line, no_command=True)

    def _io_rows_carried(self, command):
        """{row: content}, of the rows shown once they are written."""
        first, data = int(command.cmd_data[:2] or '0', 16), command.cmd_data[2:]
        if not first and self._keeps_alarm_state_in_io_table():
            return {}
        rows = {
            line: data if first else polimex.io_table_row(data, line)
            for line in self._io_lines_shown_once_written() if first in (0, line)
        }
        return {line: row for line, row in rows.items() if len(row) == 16}

    def _io_rows_were_refused(self, command):
        """The rest of what a person asked is in the list of commands; a door
        that stays closed in an emergency is said."""
        self.ensure_one()
        carried = self._io_rows_carried(command)
        if any(carried.get(line) == right for line, right in self._rows_to_correct(self.io_table).items()):
            self._tell_a_door_stays_closed()

    def _outputs_with_schedule(self):
        return min(self.outputs, polimex.OUTPUTS_WITH_SCHEDULE)

    def _is_hotel_ctrl(self):
        """Also an older hotel firmware, which says it is an ordinary iCON115 or
        iCON180: only the hotel readers in its status tell it apart."""
        self.ensure_one()
        return self.hw_version in polimex.HOTEL_HW_VERSIONS or self.hotel_readers > 0

    def _report_a_wrong_clock(self, event):
        """Once a day: one that reports often would fill the list."""
        self.ensure_one()
        text = self.env._(
            'The clock of the controller is wrong. What it reported is written with the time of the server.')
        told = self.env['hr.rfid.event.system'].sudo().search_count([
            ('controller_id', '=', self.id), ('error_description', '=', text),
            ('last_occurrence', '>', fields.Datetime.subtract(fields.Datetime.now(), days=1)),
        ], limit=1)
        if not told:
            self.with_context(keep_report=True).report_sys_ev(text, sys_ev_dict={'input_js': json.dumps(event)})

    def _refuses_for_an_open_door(self):
        self.ensure_one()
        return self.interlocking_mode and self.mode == polimex.INTERLOCK_MODE_BY_HW_VERSION.get(self.hw_version)

    def is_turnstile_ctrl(self, hw_version=None):
        if hw_version:
            return hw_version in ['9']
        elif self:
            self.ensure_one()
            return self.hw_version in ['9']

    def _turnstile_granted_action(self, arms_turned, post_data, door=None):
        """The user event action of a card this turnstile accepted.

        The turnstile sets bit 6 of the reader byte only when its arms really
        turned. One that has sent it once can be believed when it does not:
        the card was accepted and nobody passed ('6'). One that has never sent
        it may have no limit switch wired, so every accepted card stays a
        passage ('1') and the operator is told, once a day at most. A module
        that sends no reader byte (0) says nothing about the arms: the card
        stays a passage and nothing else changes.

        :param arms_turned: bit 6 of the reader byte of the event, or None
            when the module sent no reader byte
        :param post_data: the event as the controller sent it
        :param door: the door of the reader, if known
        :return: '1' (Card Granted) or '6' (Card Granted (no entry))
        """
        self.ensure_one()
        if arms_turned is None:
            return '1'
        from_controller = self.with_context(from_controller=True)
        if arms_turned:
            if not self.turnstile_reports_passage:
                from_controller.turnstile_reports_passage = True
            return '1'
        if self.turnstile_reports_passage:
            return '6'
        now = fields.Datetime.now()
        last = self.turnstile_no_turn_reported_at
        if not last or now - last >= timedelta(hours=TURNSTILE_NO_TURN_REPORT_HOURS):
            # Written on the controller's row before the report: a second
            # request for the same controller waits for this one.
            from_controller.turnstile_no_turn_reported_at = now
            self.report_sys_ev(
                self.env._('This turnstile does not report whether its arms '
                           'turned, so every accepted card is counted as a '
                           'passage. Check the wiring of the limit switch of '
                           'the arms.'),
                post_data=post_data,
                sys_ev_dict={
                    'door_id': door and door.id or False,
                    'event_action': '99',
                })
        return '1'

    def _recognised_as(self, hw_version, managed=False):
        """The device at this address said what it is. What was reported before
        that and depends on the type was kept as it came, and is read now."""
        self.ensure_one()
        self.not_managed_type = not managed and hw_version
        for row in self.env['hr.rfid.event.system'].sudo().search([
            ('controller_id', '=', self.id), ('waits_for_type', '=', True),
        ]):
            kind, said, _readable = self._fire_panel_event(json.loads(row.input_js)['event'], hw_version)
            if kind:
                read = {'event_action': kind, 'error_description': said, 'siren': kind == 'fire'}
            else:
                read = {'error_description': self.env._(
                    'Reported before the controller said what it is. It is not a fire panel, so this is not an alarm of a fire line.')}
            row.with_context(keep_report=True).write({**read, 'waits_for_type': False})

    def _fire_panel_event(self, event, hw_version=None):
        """What the fire panel reports by an event whose number means something
        else for the other controllers (protocol team, 31.12.2026, from the
        firmware F_210_741_8).

        The reader byte says which line or which part, the second byte of the
        data its state. The only alarm is event 20: event 40 of the same line
        comes right after it, and also for each line when the panel starts.

        :param hw_version: the type it has just said, before it is written
        :return: (event type, text, whether all of it was read); the type is
            None when the event is read as usual
        """
        number = event.get('event_n')
        hw_version = hw_version or self.not_managed_type or self.hw_version
        if number not in polimex.FIRE_PANEL_EVENTS or hw_version != polimex.FIRE_PANEL_HW_VERSION:
            return None, None, True
        try:
            what, state = int(event['reader']), int(event['dt'][2:4], 16)
        except (KeyError, TypeError, ValueError):
            what = state = None
        # An old module does not send the reader byte: it comes as 0.
        if not what:
            _logger.warning('%s: a report of a fire panel cannot be read: %s', self.name, event)
            # A fire is a fire, whatever else could not be read.
            if number == 20:
                return 'fire', self.env._('Fire alarm, the module does not say on which line'), False
            return 'fire_fault', self.env._(
                'The panel reported a change, and the module does not say of what. Look at the panel.'), False
        read = {
            20: self._fire_alarm, 31: self._fire_command, 39: self._fire_supply, 40: self._fire_line,
        }[number]
        return *read(what, state, event), True

    def _fire_alarm(self, line, state, _event):
        if state & 0x10 and not state & 0x02:
            return 'fire', self.env._('Fire alarm on line %(line)s: a short circuit to the shield of the cable', line=line)
        return 'fire', self.env._('Fire alarm on line %(line)s', line=line)

    def _fire_line(self, line, state, _event):
        states = (
            (0x02, 'fire_line', self.env._('fire alarm')),
            (0x10, 'fire_fault', self.env._('short circuit to the shield of the cable')),
            (0x01, 'fire_fault', self.env._('short circuit')),
            (0x08, 'fire_fault', self.env._('broken wire')),
            (0x04, 'fire_line', self.env._('normal')),
        )
        kind, said = next(
            ((kind, said) for bit, kind, said in states if state & bit),
            ('fire_line', f'0x{state:02X}'))
        return kind, self.env._('Line %(line)s: %(state)s', line=line, state=said)

    def _fire_command(self, what, state, _event):
        said = {
            1: self.env._('Siren'),
            2: self.env._('Relay'),
            3: self.env._('Programmable output'),
            4: self.env._('Muting of the siren'),
            5: self.env._('Muting of the buzzer'),
        }.get(what, f'0x{what:02X}')
        if state:
            return 'fire_command', self.env._('Switched on by a command: %(what)s', what=said)
        return 'fire_command', self.env._('Switched off by a command: %(what)s', what=said)

    def _fire_supply(self, what, state, event):
        if (what == 3 or (what, state) == (2, 1)) and self._has_just_started(event):
            # At the start the firmware writes "connected" without measuring,
            # and the result of the test the other way round.
            return 'fire_supply', (
                self.env._('The battery was tested at the start of the panel') if what == 3
                else self.env._('The battery is not measured yet: the panel has just started'))
        said = {
            (1, 0): self.env._('The mains power is lost'),
            (1, 1): self.env._('The mains power is back'),
            (2, 0): self.env._('The battery is disconnected or discharged'),
            (2, 1): self.env._('The battery is connected'),
            (3, 0): self.env._('The battery failed the test'),
            (3, 1): self.env._('The battery passed the test'),
            (4, 0): self.env._('The 24 V supply is low'),
            (4, 1): self.env._('The 24 V supply is normal'),
            (6, 0): self.env._('The internal supply is lost'),
            (6, 1): self.env._('The internal supply is back'),
        }.get((what, state))
        if said:
            return ('fire_supply' if state else 'fire_fault'), said
        if what == 5:
            return 'fire_supply', self.env._('The line of the siren changed: %(state)s', state=f'0x{state:02X}')
        return 'fire_supply', self.env._(
            'The power supply changed: %(what)s, %(state)s', what=what, state=f'0x{state:02X}')

    def _has_just_started(self, event):
        """Whether the controller was switched on in the minute before this event."""
        happened = fields.Datetime.to_datetime(self.webstack_id._time_of_report(event))
        return bool(self.env['hr.rfid.event.system'].sudo().search_count([
            ('controller_id', '=', self.id),
            ('event_action', '=', '30'),
            ('last_occurrence', '>=', happened - timedelta(minutes=1)),
            ('last_occurrence', '<=', happened),
        ], limit=1))

    def is_temperature_ctrl(self, hw_version=None):
        if hw_version:
            return hw_version in ['22']
        elif self:
            self.ensure_one()
            return self.hw_version in ['22']

    def get_ctrl_model_name(self, hw_id):
        tmp = -1
        if hw_id:
            tmp = hw_id
        elif self:
            self.ensure_one()
            tmp = self.hw_version
        for m in polimex.HW_TYPES:
            if m[0] == tmp:
                return m[1]
        return _('Unknown')

    @api.private
    def re_read_ctrl_info(self):
        for ctrl in self:
            ctrl.read_controller_information_cmd(ctrl)
        return self.balloon_success(
            title=_("Refresh Controller information"),
            message=_("This will take time. For more information check controller's commands")
        )

    def write(self, vals):
        from_controller = self.env.context.get('from_controller', False)
        if not from_controller and 'relay_output_mask' in vals:
            # Before the write: an input saved with it may bring the answer.
            self.filtered(lambda c: not c.inputs_known).with_context(
                from_controller=True).write({'relay_output_mask_waits': True})
        for ctrl in self:
            old_ext_db = ctrl.external_db
            old_alarm_lines_setup = ctrl.alarm_lines_setup
            super(HrRfidController, ctrl).write(vals)
            new_ext_db = ctrl.external_db
            if not from_controller and 'alarm_sensor_events' in vals.keys():
                ctrl.write_alarm_line_setup()
            if 'alarm_lines_setup' in vals.keys() and vals['alarm_lines_setup'] != old_alarm_lines_setup:
                ctrl.update_alarm_lines_setup()
            if 'alarm_line_states' in vals.keys():
                ctrl.alarm_line_ids._compute_states()

            # if old_ext_db != new_ext_db or 'dual_person_mode' in vals.keys() or 'relay_time_factor' in vals.keys():
            if not from_controller and (
                    'external_db' in vals.keys() or 'relay_time_factor' in vals.keys()
                    or 'interlocking_mode' in vals.keys()
                    or ('dual_person_mode' in vals.keys() and ctrl._does_dual_person_mode())):
                ctrl.write_controller_mode()
            if ctrl.is_temperature_ctrl() and (
                    'high_temperature' in vals or 'low_temperature' in vals or 'hysteresis' in vals) and not self.env.context.get(
                'readed', False):
                ctrl.temp_range_cmd(
                    ctrl.high_temperature,
                    ctrl.low_temperature,
                    ctrl.hysteresis
                )
        if not from_controller and 'output_ts_ids' in vals.keys():
            self.write_output_ts()
        if not from_controller and ("input_mask_ids" in vals.keys() or "relay_output_mask" in vals.keys()):
            self.write_input_masks_cmd()

    def sys_event(self, error_description, event_action, input_json):
        for ctrl in self:
            self.env['hr.rfid.event.system'].sudo().create({
                'webstack_id': ctrl.webstack_id.id,
                'controller_id': ctrl.id,
                'timestamp': fields.Datetime.now(),
                'event_action': event_action,
                'error_description': error_description,
                'input_js': input_json,
            })

    def enabled_alarm_lines(self):
        return self.alarm_line_ids.filtered(lambda l: l.state != 'disabled')

    #  Helper functionality

    def _setup_alarm_lines(self):
        for ctrl in self.filtered(lambda c: (len(c.alarm_line_ids) == 0) and (c.alarm_lines > 0)):
            line_ids = self.env['hr.rfid.ctrl.alarm'].sudo().create([
                {
                    'line_number': i + 1,
                    'name': _('Alarm Line {} on {}').format(i + 1, ctrl.name),
                    'controller_id': ctrl.id,
                    'control_output': ctrl.alarm_lines == 1 and (4 + i + 1) or (10 + i + 1),
                } for i in range(ctrl.alarm_lines)]
            )
            ctrl.sudo().write({'alarm_line_ids': [(4, line, 0) for line in line_ids.mapped('id')]})
            if ctrl.alarm_lines == 1:
                ctrl.door_ids[0].write({'alarm_line_ids': [(4, line_ids[0].id, 0)]})
            else:
                if ctrl.mode == 2:
                    ctrl.door_ids[0].write({'alarm_line_ids': [(4, line_ids[0].id, 0), (4, line_ids[1].id, 0)]})
                    ctrl.door_ids[1].write({'alarm_line_ids': [(4, line_ids[2].id, 0), (4, line_ids[3].id, 0)]})
                if ctrl.mode == 3:
                    ctrl.door_ids[0].write({'alarm_line_ids': [(4, line_ids[0].id, 0), (4, line_ids[1].id, 0)]})
                    ctrl.door_ids[1].write({'alarm_line_ids': [(4, line_ids[2].id, 0)]})
                    ctrl.door_ids[2].write({'alarm_line_ids': [(4, line_ids[3].id, 0)]})
                if ctrl.mode == 4:
                    ctrl.door_ids[0].write({'alarm_line_ids': [(4, line_ids[0].id, 0)]})
                    ctrl.door_ids[1].write({'alarm_line_ids': [(4, line_ids[1].id, 0)]})
                    ctrl.door_ids[2].write({'alarm_line_ids': [(4, line_ids[2].id, 0)]})
                    ctrl.door_ids[3].write({'alarm_line_ids': [(4, line_ids[3].id, 0)]})

    def _get_input_state(self, input_number):
        self.ensure_one()
        return (self.input_states & pow(2, input_number - 1)) == pow(2, input_number - 1)

    def _update_input_state(self, input_number, state: bool):
        bit = 1 << (input_number - 1)
        for c in self.with_user(SUPERUSER_ID):
            if state:
                c.input_states |= bit
            else:
                c.input_states &= ~bit

    def _get_output_state(self, output_number):
        self.ensure_one()
        return self.output_states & (2 ** (output_number - 1)) == (2 ** (output_number - 1))

    def _update_output_state(self, output_number, state):
        '''
        Output Number from 1
        State 0 or 1, True or False
        '''
        # One bit per output; the column holds outputs 1-31.
        if not 1 <= output_number <= 31:
            return
        bit = 1 << (output_number - 1)
        for c in self.with_user(SUPERUSER_ID):
            if state:  # !=0
                c.output_states |= bit
            else:
                c.output_states &= ~bit

    def convert_int_to_cmd_data_for_output_control(self, data):
        self.ensure_one()
        if not self.is_relay_ctrl():
            cmd_data = '{:02X}'.format(data)
        else:
            cmd_data = '%03d%03d%03d%03d' % (
                (data >> (3 * 8)) & 0xFF,
                (data >> (2 * 8)) & 0xFF,
                (data >> (1 * 8)) & 0xFF,
                (data >> (0 * 8)) & 0xFF,
            )
            cmd_data = ''.join(['0' + ch for ch in cmd_data])
        return cmd_data

    def create_output_data_for_relay_control(self, out_number: int):
        self.ensure_one()
        if self.is_relay_ctrl():
            if self.mode in [1, 2]:
                data = 1 << (out_number - 1)
                # if self.reader_ids.number == 2 and self.mode == 2:
                #     data *= 0x10000
            elif self.mode == 3:
                data = out_number
            else:
                raise exceptions.ValidationError(_('Controller %s has mode=%d, which is not supported!')
                                                 % (self.name, self.mode))
        else:
            data = out_number

        return self.convert_int_to_cmd_data_for_output_control(data)

    def _find_th_sensor(self, sensor_number: int = None, internal_number: int = None):
        self.ensure_one()
        if sensor_number is None and internal_number is None:
            return
        th_id = None
        if sensor_number is not None:
            th_id = self.env['hr.rfid.ctrl.th'].with_context(active_test=False).search([
                ('controller_id', '=', self.id),
                ('sensor_number', '=', sensor_number),
            ])
        elif internal_number is not None:
            th_id = self.env['hr.rfid.ctrl.th'].with_context(active_test=False).search([
                ('controller_id', '=', self.id),
                ('internal_number', '=', internal_number),
            ])
        return th_id

    def update_th(self, sensor_number: int = None, internal_number: int = None, data_dict: dict = {}):
        '''
        sensor_number:int any number!. system sensor(integrated) number 0
        data_dict: expect {'t':float, 'h':float}
        '''
        for c in self:
            th_id = c._find_th_sensor(sensor_number, internal_number)
            if not th_id and sensor_number is not None:
                th_id = self.env['hr.rfid.ctrl.th'].create([{
                    'name': _('T&H Sensor {} on {}').format(sensor_number, c.name),
                    'controller_id': c.id,
                    'sensor_number': sensor_number
                }])

            if not th_id:
                _logger.error('Receiving data for Temperature and/or Humidity but can not find the sensor in DB')
                return

            new_dict = {}
            if 't' in data_dict:
                new_dict['temperature'] = data_dict['t']
            if 'h' in data_dict:
                new_dict['humidity'] = data_dict['h']
            # One write, not one per reading: each assignment is a separate
            # write() and the controller mirrors these on every 5-minute poll.
            if new_dict:
                c.write(new_dict)
            if new_dict:
                th_id.write(new_dict)
                return th_id

    def _names_the_reader_in_event_64(self):
        self.ensure_one()
        return self.hw_version in polimex.RELAY_HW_VERSIONS_NAMING_THE_READER

    def _reader_asking_in_event_64(self, reported, dt):
        """The number of the reader where the card was shown.

        The relay iCON115 and the iCON EL elevator send the same "reader" for
        both of their readers and name the real one in the second of the four
        numbers in ``dt`` (save_event64_r1 and _r2 of the firmware).
        """
        self.ensure_one()
        if not self._names_the_reader_in_event_64():
            return reported
        named = {'01': 1, '02': 2}.get(self._four_numbers_of_card_event(reported, dt)[10:12])
        return named if named in self.reader_ids.mapped('number') else reported

    def _four_numbers_of_card_event(self, reported, dt):
        """The four numbers of three digits a relay controller sends with a
        card event, from their first digit on.

        Some builds send them before the reader byte (command_fa of iCON EL
        7.39 and of relay iCON115 7.40). Their first digit, a 0, is then in the
        place of the reader and the rest comes one byte earlier. Told by that
        0: no other build of this hardware reports a card at reader 0. The
        software version does not tell it, 7.40 is seen in both orders.
        """
        self.ensure_one()
        shifted = self._names_the_reader_in_event_64() and not reported
        return ('00' if shifted else '') + (dt or '')

    def _doors_answering_to(self, reader):
        """The doors a card shown at ``reader`` can open.

        In modes 1 and 3 all relays answer to both readers, while they are
        kept under reader 1 only.
        """
        self.ensure_one()
        if self._names_the_reader_in_event_64() and self.mode in (1, 3):
            return self.door_ids
        return reader.door_ids

    def _relay_answer_to_event_64(self, reader, card, doors):
        """The data of the DB command which opens ``doors``, or refuses the
        card when there are none."""
        self.ensure_one()
        relays = sum(1 << (door.number - 1) for door in doors)
        if not self._names_the_reader_in_event_64():
            verdict = 0
        else:
            verdict = (3 if doors else 4) + 4 * (reader.number - 1)
            if self.mode == 3:
                # One relay, by its number: bits for relay 3 open relay 4.
                # The controller keeps one door per card type.
                doors = doors.sorted('number')
                same_type = doors.filtered(lambda door: door.card_type == card.card_type)
                relays = (same_type or doors)[:1].number
        return '40%02X' % verdict + self.convert_int_to_cmd_data_for_output_control(relays)

    def _door_named_by_event(self, event, reader, card):
        """The door whose relay a relay controller names in ``dt`` of an
        event: by its number in mode 3, by a bit in modes 1 and 2. No door
        when the event does not tell one for certain."""
        self.ensure_one()
        no_door = self.door_ids.browse()
        action = event['event_n']
        if action == 64:  # names the reader
            return no_door
        is_passage = action in range(3, 19)
        if is_passage and not event['reader'] and (self.mode != 3 or self._names_the_reader_in_event_64()):
            # The builds that send the numbers before the reader byte (see
            # _four_numbers_of_card_event) keep in them what was left after
            # counting off the relay boards: floor 10 comes as 2. In mode 3 a
            # card opens one relay of its type, so its rights tell the door.
            if self.mode != 3 or not card:
                return no_door
            doors = card.get_owner().get_doors().filtered(
                lambda door: door in self.door_ids and door.card_type == card.card_type)
            return doors if len(doors) == 1 else no_door
        try:
            number = self.decode_door_number_for_relay(event['dt'] or '')
        except ValueError:
            return no_door
        if self.mode != 3:
            if self.mode == 2 and is_passage:
                # The bits of both readers come; only its own relays opened.
                number &= 0xFFFF0000 if reader.number == 2 else 0xFFFF
            number = number.bit_length() if number & (number - 1) == 0 else 0
        return self.door_ids.filtered(lambda door: door.number == number)

    def decode_door_number_for_relay(self, data):
        self.ensure_one()
        pcs_str = [data[i * 6:i * 6 + 6] for i in range(4)]  # ['000000', '000000', '000000', '000101']
        pcs_int = []
        for pcs in pcs_str:
            pcs_int.append(int(''.join(str(int(pcs[i * 2: i * 2 + 2])) for i in range(3))))
        # As convert_int_to_cmd_data_for_output_control writes it: relay 300 is 001 044.
        number = 0
        for value in pcs_int:
            number = number * 256 + value
        return number

    def update_alarm_lines_setup(self, new_data=None):
        for c in self.filtered(lambda ctrl: ctrl.alarm_lines_setup != '').with_context({'from_controller':True}):
            ctrlB0 = []
            data = new_data or c.alarm_lines_setup
            if len(data) == 6:
                c.alarm_sensor_events = bool(int(data[4:6], 16) & 0x10)
                for number in range(c.alarm_lines):
                    ctrlB0.append({
                        'enableAC': not bool(1 if (int(data[0:2], 16) & (1 << number)) == (1 << number) else 0),
                        'enableDC': not bool(1 if (int(data[2:4], 16) & (1 << number)) == (1 << number) else 0),
                        'enabled': bool(1 if (int(data[4:6], 16) & (1 << number)) == (1 << number) else 0),
                    })
                    if number < len(c.alarm_line_ids):
                        c.alarm_line_ids[number].write(ctrlB0[number])

    # Commands to controllers
    def _commanded_with(self, cmd):
        """Those the command may go to: one that is not managed from here does
        not know our commands and is only asked what it is."""
        return self if cmd == 'F0' else self.filtered(lambda c: not c.not_managed)

    def _base_command(self, cmd: str, cmd_data: str = None, cmd_dict: dict = None,
                      single_attempt=False):
        """Queue a command for each controller and hand it over at once where Odoo reaches the module.

        :param single_attempt: the command is meant for this moment (a door
            opened from the screen): left without an answer it is closed, never
            handed over again later (hr.rfid.command.single_attempt)
        """
        commands = self.env['hr.rfid.command']
        # Generate commands
        asked = (cmd_dict or {}).get('cmd', cmd)
        for c in self._commanded_with(asked):
            new_cmd = dict(cmd_dict) if cmd_dict else {'webstack_id': c.webstack_id.id,
                                                       'controller_id': c.id,
                                                       'cmd': cmd,
                                                       }
            if cmd and not cmd_dict and cmd_data:
                new_cmd.update({'cmd_data': cmd_data})
            # Routine upkeep is sent once anyway (hr.rfid.command.create).
            new_cmd['single_attempt'] = bool(single_attempt or new_cmd.get('single_attempt')) \
                or new_cmd.get('cmd') in polimex.ROUTINE_COMMANDS
            # Only a waiting command of the same kind is reused: the second
            # click on "Open" is the same moment, a state to keep is not.
            waiting = self.env['hr.rfid.command'].find_last_wait(new_cmd)
            if waiting:
                # The same button pressed again while the command still
                # waits: its moment is now, not the first press.
                waiting.sudo().asked_at = fields.Datetime.now()
            commands += waiting or self.env[
                'hr.rfid.command'].with_user(SUPERUSER_ID).create([new_cmd])
        # Execute commands, an older one about the same first: handed over
        # later it would undo the new one.
        for c in commands._after_what_waits_before():
            # When the module holds a live real-time socket (ws_online), the
            # command is already published on the bus by hr_rfid_command_ws
            # (create hook). Firing direct_execute here too would send the SAME
            # command a second time over the /sdk/cmd.json WebSDK path, which
            # contends with the active WS session on the module's UART bridge
            # ("Internal Error, Try Again" / "Bridge in Use"). So the direct
            # (WebSDK) path is for modules WITHOUT a live socket only.
            if (not c.webstack_id.is_limit_executed_cmd_reached() and not c.webstack_id.behind_nat
                    and c.webstack_id.active and not c.webstack_id.ws_online
                    and not c._waits_behind_another() and not c._held_by_the_line()
                    and not self.env.context.get('rfid_only_queue')):
                try:
                    c.webstack_id.direct_execute({}, c)
                except Exception as e:
                    _logger.error('Direct execute failed for %s: %s', c.controller_id.name, e)
                    if c._meant_for_the_moment():
                        c._close_unanswered()
                        continue
                    if c.status == 'Process':
                        c.status = 'Wait'
                        c.retries += 1
                    if c.retries >= 3:
                        c.status = 'Failure'
                        c.error = str(e)[:200]

        return commands

    def _output_time(self, time):
        """The time of an output command as this controller reads it.

        Until changed is asked with 0, and with 99 too unless it is an opening
        (``rfid_output_once`` in the context), which counts 99 as seconds.
        """
        stays_on_at_99 = self.hw_version in polimex.OUTPUT_STAYS_ON_AT_99_HW_VERSIONS
        if time == 0 or (time == polimex.OUTPUT_STAYS_ON and not self.env.context.get('rfid_output_once')):
            return polimex.OUTPUT_STAYS_ON if stays_on_at_99 else 0
        if not 0 <= time <= polimex.OUTPUT_LONGEST:
            raise ValidationError(self.env._('A door can be opened for up to 255 seconds.'))
        if stays_on_at_99 and time in (polimex.OUTPUT_TURNS_OVER, polimex.OUTPUT_STAYS_ON):
            return polimex.OUTPUT_TURNS_OVER - 1
        return time

    def _output_was_switched(self, number, state, time):
        """The controller has carried out an output command.

        An output switched on for a time is off after it, also one that was on
        before, and nobody tells Odoo: it is shown as switched off.

        :param time: as sent, so as this controller reads it (_output_time)
        """
        lasts = time in (0, self._output_time(0))
        self._update_output_state(number, state and lasts)

    def _still_counts_when_told_to_stay_on(self, out_number, cmd_data):
        """A door output of a controller that goes on counting an opening after
        it is told to stay on: it is switched off first. Not the siren and the
        alarm lines, which count nothing and would be disarmed by it."""
        if cmd_data[2:] != '0100':
            return False
        if self.hw_version == polimex.TURNSTILE_HW_VERSION:
            return out_number == polimex.TURNSTILE_COUNTING_OUTPUT
        first_alarm_output = 4 if self.alarm_lines == 1 else 9
        return (0 < out_number < first_alarm_output
                and self.hw_version in polimex.OUTPUT_KEEPS_COUNTING_HW_VERSIONS)

    def _right_to_switch(self, cmd_data):
        """The right a person needs for a DB command with this data.

        An output that is not the emergency, the siren or an alarm line opens
        something: a lock, a relay, a light of the hotel.
        """
        self.ensure_one()
        # Every controller takes its emergency the same way, one with relays too.
        if (cmd_data or '').startswith(polimex.EMERGENCY_COMMAND_START):
            return RIGHT_EMERGENCY
        if self.is_relay_ctrl():
            return RIGHT_OPEN_CLOSE
        try:
            output = int((cmd_data or '')[:2], 16)
        except ValueError:
            return RIGHT_OPEN_CLOSE
        alarm_outputs = self.alarm_line_ids.mapped('control_output')
        if self.alarm_lines or alarm_outputs:
            alarm_outputs.append(self._siren_output())
        return RIGHT_ARM_DISARM if output in alarm_outputs else RIGHT_OPEN_CLOSE

    @api.private
    def change_output_state(self, out_number: int, out_state: int, time: int = 0):
        """
        :param out_state: 1 opens the door (the output on), 0 closes it
        :param time: how long, 1-255; 0, and 99 of a state that is to last, is until changed

        With ``rfid_output_once`` in the context the change is meant for this
        moment and is never handed over again without an answer; the door's
        Open and Close buttons and "Open / close doors" set it. A state the
        output is to keep (the door kept unlocked, a hotel button, an alarm or
        siren output, the emergency) is sent without it, again until it is
        taken. A context key and not an argument: other modules override this
        method with its old signature (a ZKTeco controller opens its door its
        own way).
        """
        _logger.info('Change Output %d state to %d for %d seconds.', out_number, out_state, time)
        self.ensure_one()
        cmd = {
            'cmd': {
                'id': self.ctrl_id,
                'c': 'DB',
            }
        }
        if self.is_relay_ctrl():
            # 1 byte - 64(0x40), Event Number(1 byte), 12 byte card data
            # 1 byte - 31(0x1F), Reader number(1 byte), 12 byte output number (card data)
            # mode 1 and 3- any reader, mode 2- 1..16(R1), 17..32(R2)
            if self.mode == 2:
                reader = (out_number < 17) and 1 or 2
            else:
                reader = 1
            cmd_data = ('1F%02X' % reader) + self.create_output_data_for_relay_control(out_number)
        else:
            # Off is off at once: no controller reads the time then.
            cmd_data = '%02x%02X%02X' % (out_number, out_state, out_state and self._output_time(time))

        once = bool(self.env.context.get('rfid_output_once'))
        # The screens link to the command it made (open_door / close_door).
        # The key goes no further: what answering it brings is not "once".
        sender = self.with_context(rfid_output_once=False).with_user(SUPERUSER_ID)
        if self._still_counts_when_told_to_stay_on(out_number, cmd_data):
            sender._base_command('DB', cmd_data[:2] + polimex.OUTPUT_OFF_BEFORE_ON, single_attempt=once)
        return sender._base_command('DB', cmd_data, single_attempt=once)

    def read_controller_information_cmd(self):
        return self._base_command('F0')

    def read_status(self):
        return self._base_command('B3')

    @api.private
    def read_alarm_lines_setup(self):
        return self._base_command('B0', '01')

    @api.private
    def synchronize_clock_cmd(self):
        return self._base_command('D7')

    @api.private
    def delete_all_cards_cmd(self):
        return self._base_command('DC', '0303')

    @api.private
    def delete_all_events_cmd(self):
        return self._base_command('DC', '0404')

    def read_io_table_cmd(self):
        if self.webstack_id.is_10_3():
            return [self._base_command('F9', '%02X' % (i + 1)) for i in range(self.io_table_lines)]
        else:
            return self._base_command('F9', '00')

    def _keeps_alarm_state_in_io_table(self):
        return self.hw_version in polimex.ALARM_STATE_IN_IO_TABLE_HW_VERSIONS

    def _io_lines_shown_once_written(self):
        """Rows whose old content matters while the controller still works by
        it: which alarm lines are on, which doors open in an emergency."""
        self.ensure_one()
        if self._keeps_alarm_state_in_io_table():
            return polimex.ALARM_STATE_IO_LINES
        return tuple(self._door_corrections())

    def _with_rows_still_waiting(self, table, first=1, unconfirmed=False):
        """What the controller answered, from row ``first`` on, with the rows
        changed since the reading was asked: they are about to be written.

        :param unconfirmed: also the rows kept as the controller tells them,
            until it takes the new ones (_io_lines_shown_once_written).
        """
        rows = {}
        kept = () if unconfirmed else self._io_lines_shown_once_written()
        for command in self.env['hr.rfid.command'].sudo().search([
            ('controller_id', '=', self._origin.id),
            ('cmd', '=', 'D9'),
            ('status', 'in', ('Wait', 'Process')),
        ], order='id'):
            line, data = max(int(command.cmd_data[:2], 16), 1), command.cmd_data[2:]
            for i in range(0, len(data), 16):
                if line + i // 16 not in kept:
                    rows[line + i // 16] = data[i:i + 16]
        return ''.join(rows.get(first + i // 16, table[i:i + 16]) for i in range(0, len(table), 16))

    def _io_table_with_delays_asked(self):
        """The I/O table with the delays that still wait to be written: saved
        again with another row changed, they must not be taken back."""
        table = self.io_table
        if table and self._io_lines_shown_once_written():
            table = self._with_rows_still_waiting(table, unconfirmed=True)
        for command in self._alarm_delays_waiting():
            line = int(command.cmd_data, 16)
            row = self._row_with_delays(polimex.io_table_row(table, line), command.alarm_delays_asked)
            table = polimex.with_io_table_row(table, line, row)
        return table

    @api.model
    def _row_with_delays(self, row, asked):
        """Row 27 or 28 with what was asked of it (alarm_delays_asked)."""
        return asked[:-8] + row[len(asked) - 8:8] + asked[-8:]

    def _has_hotel_buttons(self):
        """The hotel iCON180 has card readers only: no buttons beside the door,
        and it refuses to switch their outputs. A door that a camera or a
        barcode reader opens has no controller to switch anything."""
        return bool(self) and self.hw_version not in ('10', '14')

    def _keep_hotel_state(self, event_number, reader_number, state):
        """A card in a hotel reader (36), out of it (37), or a button (38).

        Taken from the report itself: the event it leaves behind may be of an
        unknown card, or may be dropped as a repetition of another one.
        """
        self.ensure_one()
        if event_number == 38:  # the number is the button: 1 do not disturb, 2 clean
            name, bit, is_on = 'hotel_readers_buttons_pressed', reader_number, state
        else:  # a card without the right is in the reader too
            name, bit, is_on = 'hotel_readers_card_presence', 1 << (reader_number - 1), event_number == 36
        self[name] = self[name] | bit if is_on else self[name] & ~bit

    def _switches_alarm_lines_in_io_table(self):
        # A hotel controller of older firmware says it is an iCON180; only the
        # hotel readers in its status tell it apart.
        return self.hw_version in polimex.ALARM_LINES_SWITCHED_IN_IO_TABLE_HW_VERSIONS \
            or (self.hw_version == '10' and self.hotel_readers > 0)

    def _alarm_delays_waiting(self):
        return self.env['hr.rfid.command'].sudo().search([
            ('controller_id', '=', self.id),
            ('alarm_delays_asked', '!=', False),
            ('status', 'in', ('Wait', 'Process')),
        ], order='id')

    def _ask_alarm_delays(self, line, delays):
        """Rows 27 and 28 hold the state of the alarm lines beside the delays:
        the row is read first and written with the state it has then
        (_write_alarm_delays). Not read, it is not written.

        :param delays: OUT4 - OUT1 of the row, with OUT8 before them when the
            alarm lines are to be switched too
        """
        self.ensure_one()
        if len(delays) == 8:
            # Lines asked to be switched and not written yet are still wanted.
            for waiting in self._alarm_delays_waiting().filtered(lambda c: int(c.cmd_data, 16) == line)[-1:]:
                delays = waiting.alarm_delays_asked[:-8] + delays
        return self.with_context(rfid_only_queue=True)._base_command('F9', cmd_dict={
            'webstack_id': self.webstack_id.id,
            'controller_id': self.id,
            'cmd': 'F9',
            'cmd_data': '%02X' % line,
            'alarm_delays_asked': delays,
        })

    def _write_alarm_delays(self, command):
        """The row was read: write the delays asked with it, if they differ."""
        self.ensure_one()
        if command._newer_alarm_delays():
            return
        line, delays = int(command.cmd_data, 16), command.alarm_delays_asked
        waits = self.env['hr.rfid.command'].sudo().search_count([
            ('controller_id', '=', self.id),
            ('cmd', '=', 'B0'),
            ('cmd_data', '!=', '01'),
            ('status', 'in', ('Wait', 'Process')),
        ])
        if waits:
            # An alarm line is about to be switched: read the row after it.
            self._ask_alarm_delays(line, delays)
            return
        row = polimex.io_table_row(self.io_table, line)
        wanted = self._row_with_delays(row, delays)
        if row.upper() != wanted.upper():
            # Kept in io_table once the controller has taken it: not taken,
            # the screen must not show the lines as switched.
            self.write_io_table_cmd('%02X' % line + wanted)

    @api.private
    def write_io_table_cmd(self, cmd_data, alarm_lines=''):
        if self._keeps_alarm_state_in_io_table() and int(cmd_data[:2], 16) in (0, *polimex.ALARM_STATE_IO_LINES):
            # In the order asked, never handed over at once: a row read or
            # written ahead of the others would carry an old alarm state.
            queue = self.with_context(rfid_only_queue=True)
            if cmd_data[:2] != '00':
                return queue._base_command('D9', cmd_data)
            rows = [cmd_data[i:i + 16] for i in range(2, len(cmd_data), 16)]
            commands = [
                queue._base_command('D9', '%02X' % line + row)
                for line, row in enumerate(rows, start=1) if line not in polimex.ALARM_STATE_IO_LINES
            ]
            for line in polimex.ALARM_STATE_IO_LINES:
                if line <= len(rows):
                    switched = alarm_lines if line == polimex.ALARM_LINES_IO_LINE else ''
                    commands.append(self._ask_alarm_delays(line, switched + rows[line - 1][8:]))
            return commands
        if self.webstack_id.is_10_3() and len(cmd_data) > (2 + 16):
            return [self._base_command('D9', '%02X' % (i + 1) + cmd_data[2 + i * 16:2 + i * 16 + 16]) for i in
                    range(self.io_table_lines)]
        else:
            return self._base_command('D9', cmd_data)

    @api.private
    def read_readers_mode_cmd(self):
        return self._base_command('F6')

    def _send_readers_mode(self):
        """Send the mode of every reader of the controller (command D6).

        Each reader takes three bytes: its mode, then its schedule setting
        (the mode by time schedule and the schedule's number), which only the
        controller knows. It is sent back as the controller reported it; while
        it is not known the readers are read first, and the mode chosen here
        follows the controller's reply (hr.rfid.webstack.parse_response, F6).
        """
        self.ensure_one()
        readers = self.reader_ids.sorted('number')
        if not all(readers.mapped('schedule_setting')):
            readers.write({'mode_waits_to_be_sent': True})
            return self.read_readers_mode_cmd()
        readers.filtered('mode_waits_to_be_sent').write({'mode_waits_to_be_sent': False})
        return self.env['hr.rfid.command'].with_user(SUPERUSER_ID).create({
            'webstack_id': self.webstack_id.id,
            'controller_id': self.id,
            'cmd': 'D6',
            'cmd_data': ''.join(str(r.mode) + r.schedule_setting for r in readers),
        })

    @api.private
    def read_anti_pass_back_mode_cmd(self):
        return self._base_command('FC')

    def read_input_masks_cmd(self):
        return self._base_command('FB')

    def _ask_for_the_inputs(self):
        """Read the inputs of the controllers not asked already.

        Where another controller answered, who is there comes first: the right
        one is asked about its inputs when it says so (parse_f0_response).
        """
        result = self.env['hr.rfid.command']
        for c in self:
            cmd = 'F0' if c.another_one_answers else 'FB'
            if not result.sudo().search_count([
                ('webstack_id', '=', c.webstack_id.id), ('controller_id', '=', c.id),
                ('cmd', '=', cmd), ('status', 'in', ('Wait', 'Process')),
            ], limit=1):
                result += c._base_command(cmd)
        return result

    def _inputs_can_be_written(self):
        """Whether all that is written together with an input is known."""
        self.ensure_one()
        return self.inputs_known and (self.outputs_known or self.is_relay_ctrl())

    def _input_masks_on_the_screen(self):
        """The mask as the rows of the inputs say it.

        What has no row (the inputs of a board attached to a relay controller)
        stays as the controller reported it.
        """
        self.ensure_one()
        shown = chosen = 0
        for im in self.input_mask_ids:
            shown |= im._bit()
            chosen |= im._bit() if im.i_mask else 0
        return chosen | (self.inputs_mask & ~shown)

    @api.private
    def write_input_masks_cmd(self, masks: int = None):
        """Send how the inputs are set, all of them in one command (DD).

        While the controller has not said how they are (inputs_known) it is
        asked first, and what was changed follows its answer
        (process_input_masks): a zero sent for an input nobody chose turns it
        over, and an emergency input turned over opens the doors. The same
        command says which outputs are turned over: as the controller has them.
        """
        result = self.env['hr.rfid.command']
        for c in self:
            if masks is None and not c._inputs_can_be_written():
                result += c._ask_for_the_inputs()
                continue
            m = c._input_masks_on_the_screen() if masks is None else masks
            inputs, outputs = (
                [mask >> (i * polimex.INPUTS_IN_A_MASK_BYTE) & 0x7F for i in range(polimex.INPUT_MASK_BYTES)]
                for mask in (m, c.outputs_turned))
            if c.is_relay_ctrl():
                outputs = [0x7F if c.relay_output_mask else 0] * 2
            elif c.hw_version in polimex.TURNED_OUTPUTS_IN_SECOND_BYTE_HW_VERSIONS:
                inputs[1] = outputs[0]
            cmd_masks = inputs + outputs
            cmd_data = ''.join(['%02X' % d for d in cmd_masks])
            result += c._base_command('DD', cmd_data)
            c.inputs_mask = m
            sent = c.with_context(from_controller=True)
            sent.input_mask_ids.filtered('waits_to_be_sent').write({'waits_to_be_sent': False})
            if c.relay_output_mask_waits:
                sent.relay_output_mask_waits = False
        return result

    def _another_one_answered(self):
        """Another device answers at the address of this controller: nothing
        about the inputs of the old one goes to it."""
        self._hold_back_inputs()
        self.with_context(from_controller=True).write({'inputs_known': False, 'another_one_answers': True})

    def _hold_back_inputs(self):
        """What is not delivered yet about the inputs waits for the answer of
        the controller: the command was made from inputs that are not its own.

        :return: the controllers something was held back for
        """
        undelivered = self.env['hr.rfid.command'].sudo().search([
            ('controller_id', 'in', self.ids), ('cmd', '=', 'DD'), ('status', 'in', ('Wait', 'Process')),
        ])
        changed = undelivered.controller_id
        changed._inputs_wait_for_the_answer()
        undelivered.unlink()
        return changed

    def _inputs_wait_for_the_answer(self):
        """The inputs as the screen has them go out once the controller answers.

        Above the seventh only a checked one, unless the controller had
        answered already: unchecked is what an older reading left there, and it
        opens the doors on an emergency input.
        """
        changed = self.with_context(from_controller=True)
        changed.input_mask_ids.filtered(
            lambda i: i.i_number <= 7 or i.i_mask or i.controller_id.inputs_known).write({'waits_to_be_sent': True})
        changed.filtered(lambda c: c.is_relay_ctrl()).write({'relay_output_mask_waits': True})

    def _inputs_still_as_asked(self, cmd_data):
        """Whether the inputs are still what a command that failed asked for.

        One with every input above the seventh unchecked says nothing of them:
        that is how they were always written before (_inputs_wait_for_the_answer).
        """
        self.ensure_one()
        asked = polimex.input_masks_from_bytes(bytes.fromhex(cmd_data or ''))
        now = self._input_masks_on_the_screen()
        if self.hw_version in polimex.TURNED_OUTPUTS_IN_SECOND_BYTE_HW_VERSIONS:
            # Its outputs are in the second byte.
            asked &= 0x7F
        if asked <= 0x7F:
            now &= 0x7F
        return asked == now

    @api.model
    def _send_inputs_still_waiting(self):
        """Ask again the controllers that never answered how their inputs are
        set, where somebody has changed them meanwhile - and send what was
        changed at the very moment the answer was being read."""
        self.search([
            ('webstack_id.active', '=', True),
            '|', ('relay_output_mask_waits', '=', True), ('input_mask_ids.waits_to_be_sent', '=', True),
        ]).write_input_masks_cmd()

    @api.private
    def write_alarm_line_setup(self):
        # _logger.info('Write Alarm Line Setup')
        result = self.env['hr.rfid.command']
        for ctrl in self:
            enableAC = enableDC = enabled = 0
            for line in range(4):
                if len(ctrl.alarm_line_ids)>=(line+1):
                    enableAC += int(not ctrl.alarm_line_ids[line].enableAC) << line
                    enableDC += int(not ctrl.alarm_line_ids[line].enableDC) << line
                    enabled += int(ctrl.alarm_line_ids[line].enabled) << line
            enabled += int(ctrl.alarm_sensor_events) << 4
            cmd_data = '00%02X%02X%02X' % (enableAC, enableDC, enabled)
            result += ctrl._base_command('B0', cmd_data)
            result += ctrl.read_status()
            ctrl.read_b3_cmd = False
        return result

    @api.private
    def process_input_masks(self, masks, output_relay_mask):
        """The controller said how its inputs are set. What was changed before
        it did (waits_to_be_sent) is kept, and sent now."""
        for c in self.with_context(from_controller=True):
            rows = self.env['hr.rfid.ctrl.input.mask'].with_context(from_controller=True)
            rows._generate_input_masks(c, masks)
            waiting = c.input_mask_ids.filtered('waits_to_be_sent')
            send = waiting or c.relay_output_mask_waits
            vals = {
                'inputs_mask': masks, 'inputs_known': True, 'relay_output_mask_waits': False,
                'outputs_turned': polimex.turned_outputs_from_bytes(
                    output_relay_mask or b'', masks, c.hw_version, before=c.outputs_turned),
                'outputs_known': True,
            }
            if output_relay_mask and not c.relay_output_mask_waits:
                vals['relay_output_mask'] = 0x7F in output_relay_mask
            c.write(vals)
            waiting.write({'waits_to_be_sent': False})
            if send:
                c.write_input_masks_cmd()

    @api.private
    def read_outputs_ts_cmd(self):
        return self._base_command('FF')

    @api.private
    def temp_range_cmd(self, high_temp=None, low_tempt=None, hyst=None):
        if high_temp is None:
            return self._base_command('B1', '01')
        else:
            # 00 0100 0090 0010       00 0001 5a00 0a00
            return self._base_command('B1', polimex.write_temperature_limits(
                self.high_temperature, self.low_temperature, self.hysteresis,
                self._temperature_limits_size()))

    def _temperature_limits_size(self):
        """How long this controller's limits are: as it answered, or else by its firmware."""
        self.ensure_one()
        if self.temperature_limits_size in polimex.TEMPERATURE_LIMITS_SIZES:
            return self.temperature_limits_size
        version = int(self.sw_version or 0)
        return next(
            (size for since, size in polimex.TEMPERATURE_LIMITS_SIZE_SINCE if version >= since),
            polimex.TEMPERATURE_LIMITS_SIZE)

    @api.private
    def read_cards_cmd(self, position=0, count=0):
        if count == 0:
            return self._base_command(
                cmd='F2',
                cmd_data=''.join(['0%s' % d for d in ('%.5d' % position)]) + '%.2d' % count,
            )
        else:
            if (self.cards_count > 0) and (self.cards_count >= position):
                if self.cards_count < (position + polimex.READ_CARDS_BLOCK_SIZE):
                    cmd_count = self.cards_count - position + 1
                else:
                    cmd_count = polimex.READ_CARDS_BLOCK_SIZE
                first_command = self._base_command(
                    cmd='F2',
                    cmd_data=''.join(['0%s' % d for d in ('%.5d' % position)]) + '%.2d' % cmd_count,
                )
                if count - cmd_count > 0:
                    self.read_cards_cmd(position=position + cmd_count, count=count - cmd_count)
                return first_command
            else:
                pass

    @api.private
    def create_d1_cmd(self, card_num, pin_code, ts_code, rights_data, rights_mask):
        commands = []
        for controller in self:
            commands.append(
                self.env['hr.rfid.command'].with_user(SUPERUSER_ID).create([{
                    'webstack_id': controller.webstack_id.id,
                    'controller_id': controller.id,
                    'cmd': 'D1',
                    'card_number': card_num,
                    'pin_code': pin_code,
                    'ts_code': ts_code,
                    'rights_data': rights_data,
                    'rights_mask': rights_mask,
                }])
            )
        if len(commands) == 1:
            return commands[0]
        else:
            return commands

    def _create_d1_cmd_relay(self, card_num, rights_data, rights_mask):
        commands = []
        for controller in self:
            commands.append(
                self.env['hr.rfid.command'].with_user(SUPERUSER_ID).create([{
                    'webstack_id': controller.webstack_id.id,
                    'controller_id': controller.id,
                    'cmd': 'D1',
                    'card_number': card_num,
                    'rights_data': rights_data,
                    'rights_mask': rights_mask,
                }])
            )
        if len(commands) == 1:
            return commands[0]
        else:
            return commands

    @api.private
    def add_remove_card(self, card_number, pin_code, ts_code, rights_data, rights_mask):
        commands = []
        commands_env = self.env['hr.rfid.command'].with_user(SUPERUSER_ID)
        for controller in self:
            old_cmd = commands_env.search([
                ('cmd', '=', 'D1'),
                ('status', '=', 'Wait'),
                ('card_number', '=', card_number),
                ('controller_id', '=', controller.id),
            ], limit=1)

            if not old_cmd:
                if rights_mask != 0:
                    commands += controller.create_d1_cmd(card_number, pin_code, ts_code, rights_data, rights_mask)
            else:
                new_ts_code = ''
                if str(ts_code) != '':
                    for i in range(4):
                        num_old = int(old_cmd.ts_code[i * 2:i * 2 + 2], 16)
                        num_new = int(ts_code[i * 2:i * 2 + 2], 16)
                        if num_new == 0:
                            num_new = num_old
                        new_ts_code += '%02X' % num_new
                else:
                    new_ts_code = old_cmd.ts_code
                write_dict = {
                    'pin_code': pin_code,
                    'ts_code': new_ts_code,
                }

                new_rights_data = (rights_data | old_cmd.rights_data)
                new_rights_data ^= (rights_mask & old_cmd.rights_data)
                new_rights_data ^= (rights_data & old_cmd.rights_mask)
                new_rights_mask = rights_mask | old_cmd.rights_mask
                new_rights_mask ^= (rights_mask & old_cmd.rights_data)
                new_rights_mask ^= (rights_data & old_cmd.rights_mask)

                write_dict['rights_mask'] = new_rights_mask
                write_dict['rights_data'] = new_rights_data

                if new_rights_mask == 0:
                    old_cmd.unlink()
                else:
                    old_cmd.write(write_dict)
        if len(commands) == 1:
            return commands[0]
        else:
            return commands

    def _add_remove_card_relay(self, card_number, rights_data, rights_mask):
        commands = []
        commands_env = self.env['hr.rfid.command'].with_user(SUPERUSER_ID)
        for controller in self:
            old_cmd = commands_env.search([
                ('cmd', '=', 'D1'),
                ('status', '=', 'Wait'),
                ('card_number', '=', card_number),
                ('controller_id', '=', controller.id),
            ])

            if not old_cmd:
                commands += self._create_d1_cmd_relay(card_number, rights_data, rights_mask)
            else:
                if controller.mode == 3:
                    new_rights_data = rights_data
                    new_rights_mask = rights_mask
                else:
                    new_rights_data = (rights_data | old_cmd.rights_data)
                    new_rights_data ^= (rights_mask & old_cmd.rights_data)
                    new_rights_data ^= (rights_data & old_cmd.rights_mask)
                    new_rights_mask = rights_mask | old_cmd.rights_mask
                    new_rights_mask ^= (rights_mask & old_cmd.rights_data)
                    new_rights_mask ^= (rights_data & old_cmd.rights_mask)
                # TODO Check if result is usless and delete command as previos function
                old_cmd.write({
                    'rights_mask': new_rights_mask,
                    'rights_data': new_rights_data,
                })
        if len(commands) == 1:
            return commands[0]
        else:
            return commands

    @api.depends('hw_version', 'sw_version')
    def _compute_can_dual_person_mode(self):
        for ctrl in self:
            ctrl.can_dual_person_mode = ctrl._does_dual_person_mode()

    def _does_dual_person_mode(self, hw_version=None, sw_version=None):
        """Whether it lets two persons in only together; the versions, when it has just said them."""
        return (hw_version or self.hw_version) in polimex.DUAL_PERSON_HW_VERSIONS or self._firmware_since(
            polimex.RELAY_DUAL_PERSON_SINCE_BY_HW_VERSION, hw_version, sw_version)

    @api.private
    def write_controller_mode(self, new_mode: int = None, new_ext_db: bool = None, new_dual_person_mode: bool = None, new_relay_factor: int = None, new_interlocking_mode: bool = None):
        if new_mode is None:
            new_mode = self.mode
        if new_ext_db is None:
            new_ext_db = self.external_db
        if new_relay_factor is None:
            new_relay_factor = self.relay_time_factor
        if new_dual_person_mode is None:
            new_dual_person_mode = self.dual_person_mode
        # Bit 3 means dual person mode only on the controllers that carry it
        # out; anywhere else it breaks something or the write is refused.
        new_dual_person_mode = bool(new_dual_person_mode) and self._does_dual_person_mode()
        if new_interlocking_mode is None:
            new_interlocking_mode = self.interlocking_mode

        # contr_mode byte: bit6 relay factor, bit5 external DB, bit4 interlocking
        # (master card on legacy iCON50 fw), bit3 dual person, bits0-2 mode.
        cmd_data = '%02X' % (int(new_relay_factor) * 0x40 + int(new_ext_db) * 0x20 + int(new_interlocking_mode) * 0x10 + int(new_dual_person_mode) * 0x08 + int(new_mode))
        cmd = self._base_command('D5', cmd_data)
        self.read_controller_information_cmd()
        return cmd

    @api.private
    def write_ts(self, ts_data: str):
        return self._base_command('D3', ts_data)

    def _keeps_holidays(self):
        self.ensure_one()
        return self.hw_version not in polimex.NO_HOLIDAYS_HW_VERSIONS

    def _write_schedule(self, ts):
        """Write a time schedule (D3), after the days its Holiday row is for."""
        if ts.use_holidays:
            self._write_holidays()
        for ctrl in self:
            ctrl.write_ts(ts._for_the_controller(ctrl))

    def _write_holidays(self):
        """Write the public holidays of the company where they changed (D4)."""
        schedules = self.env['hr.rfid.time.schedule'].sudo()
        by_company = self.sudo().filtered(lambda c: c._keeps_holidays()).grouped(lambda c: c.webstack_id.company_id)
        for company, controllers in by_company.items():
            days = schedules._public_holidays(company)[:polimex.HOLIDAYS_IN_A_LIST]
            data = ('%02X' % polimex.HOLIDAY_LIST_NUMBER) + ''.join(
                '%02d%02d' % (day.day, day.month) for day in days).ljust(polimex.HOLIDAYS_IN_A_LIST * 4, '0')
            for ctrl in controllers:
                if ctrl.holidays_written == data:
                    continue
                schedules_too = ctrl.holidays_written in (False, '', '?')
                # Before the command: a module Odoo reaches answers at once,
                # and a refusal leaves its mark here.
                ctrl.holidays_written = data
                ctrl._base_command('D4', data)
                if schedules_too:
                    # Never sent: the schedules used to go without the byte that
                    # says which list they go by, and what is there now must not
                    # be ours. Not taken the last time: it may be one of them.
                    for ts in ctrl._schedules_it_goes_by():
                        ts.controller_ids = [(4, ctrl.id, 0)]
                        ctrl.write_ts(ts._for_the_controller(ctrl))

    def _schedules_it_goes_by(self):
        """hr.rfid.time.schedule._controllers_that_go_by_it, the other way round."""
        self.ensure_one()
        return self.env['hr.rfid.time.schedule'].sudo().search([
            ('number', '!=', 0),
            # The numbers in a controller belong to the company that owns it.
            ('company_id', 'in', [self.sudo().webstack_id.company_id.id, False]),
            '|', '|',
            ('controller_ids', 'in', self.id),
            ('access_group_door_ids.door_id.controller_id', '=', self.id),
            ('id', 'in', self.sudo().output_ts_ids.time_schedule_id.ids),
        ])

    @api.model
    def _cron_write_holidays(self):
        """The days that passed go, the next ones come, and what did not reach
        a controller goes again, a schedule switched off as well."""
        controllers = self.env['hr.rfid.time.schedule'].search([
            ('use_holidays', '=', True)])._controllers_that_go_by_it()
        controllers |= self.search([('holidays_written', '=', '?')])
        controllers.filtered('webstack_id.active')._write_holidays()

    @api.private
    def write_ts_id(self, ts_id):
        if self.env.context.get('no_hardware_commands'):
            return
        # One without hours as well: it lets nobody in, whatever hours the
        # controller has under this number from before.
        if ts_id and ts_id.number != 0:
            for ctrl in self.filtered(lambda c: c.id not in ts_id.controller_ids.mapped('id')):
                ctrl._write_schedule(ts_id)
                ts_id.sudo().write({'controller_ids': [(4, ctrl.id, 0)]})

    def delete_ts_id(self, ts_id):
        if self.env.context.get('no_hardware_commands'):
            return
        if ts_id and ts_id.number != 0:
            for ctrl in self.filtered(lambda c: c.id in ts_id.controller_ids.mapped('id')):
                ts_used = self.env['hr.rfid.access.group.door.rel'].search([
                    ('door_id', 'in', ctrl.door_ids.mapped('id')),
                    ('time_schedule_id', '=', ts_id.id),
                ])
                if not ts_used:
                    ts_id.sudo().write({'controller_ids': [(3, ctrl.id, 0)]})

    @api.private
    def change_controller_mode(self, new_mode):
        for c in self:
            c.write_controller_mode(new_mode)

    @api.private
    def write_output_ts(self):
        for ctrl in self.filtered('keeps_output_schedules'):
            cmd_data = ''
            ts_for_send = []
            for out in range(ctrl._outputs_with_schedule()):
                out_ts = ctrl.output_ts_ids.filtered(lambda rel: rel.output_number == out + 1)
                cmd_data += '%02X' % (out_ts and out_ts.time_schedule_id.number or 0)
                if out_ts and out_ts.time_schedule_id.number > 0:
                    ts_for_send.append(out_ts.time_schedule_id)
            ctrl._base_command('DF', cmd_data)
            if ts_for_send:
                [ctrl.write_ts_id(ts) for ts in ts_for_send]

    # Command parsers

    def cp_input_masks(self, response):
        pass

    def cp_outputs_ts(self, response):
        pass

    # Communication helpers
    def report_sys_ev(self, description, post_data=None, sys_ev_dict: dict = None):
        '''
        Create System event
        Dict = {
            'webstack_id': id,
            'controller_id': id,
            'timestamp': timestamp,
            'event_action': a key of action_selection (hr.rfid.event.system),
            'error_description': str,
            'input_js': str Input JSON
        }
        Return the events.
        '''
        events = self.env['hr.rfid.event.system']
        for ctrl in self:
            events += ctrl.webstack_id.report_sys_ev(description, post_data, ctrl, sys_ev_dict)
        return events
