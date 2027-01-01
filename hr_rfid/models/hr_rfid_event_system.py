import json
from datetime import timedelta

from odoo import _, api, exceptions, fields, models
from odoo.tools import SQL

from .event_attachments import unlink_orphan_attachments
from .event_cleanup import delete_old_events, unlink_orphan_correspondence

# Deterministic seed + guard flag for the demo system-event generator, so every
# fresh demo DB renders the same "Security and Devices" dashboard and a demo
# reload never duplicates events.

# A repeating identical system event within this many seconds of the existing
# row's LAST occurrence is the same ongoing incident (grouped via occurrences);
# after a longer quiet gap the repeat is a NEW incident and gets its own row,
# so e.g. a forced door today never disappears into last week's record.
SYS_EV_DEDUP_WINDOW_SECONDS = 300

# A report kept because it could not be handled is kept up to this length. A
# real report is a few hundred characters; the limit is there so that a
# malformed one cannot grow the log without bound.
KEPT_REPORT_MAX_CHARS = 20000

action_selection = [
        ('0', 'Unknown Event?'),
        ('1', 'DuressOK'),
        ('2', 'DuressError'),
        ('3', 'R1 Card OK'),  # User Event
        ('4', 'R1 Card Error'),  # User Event
        ('5', 'R1 T/S Error'),  # User Event
        ('6', 'R1 APB Error'),  # User Event
        ('7', 'R2 Card OK'),  # User Event
        ('8', 'R2 Card Error'),  # User Event
        ('9', 'R2 T/S Error'),  # User Event
        ('10', 'R2 APB Error'),  # User Event
        ('11', 'R3 Card OK'),  # User Event
        ('12', 'R3 Card Error'),  # User Event
        ('13', 'R3 T/S Error'),  # User Event
        ('14', 'R3 APB Error'),  # User Event
        ('15', 'R4 Card Ok'),  # User Event
        ('16', 'R4 Card Error'),  # User Event
        ('17', 'R4 T/S Error'),  # User Event
        ('18', 'R4 APB Error'),  # User Event
        ('19', 'Fire/Emergency'),
        ('20', 'Siren ON/OFF'),
        ('21', 'Exit button'),
        ('22', 'OpenDoor2 from In2'),  # deprecated
        ('23', 'OpenDoor3 from In3'),  # deprecated
        ('24', 'OpenDoor4 from In4'),  # deprecated
        ('25', 'Door Overtime'),
        ('26', 'Forced Door Open'),
        ('27', 'DELAY ZONE ON (if out) Z4,Z3,Z2,Z1'),
        ('28', 'DELAY ZONE OFF (if in) Z4,Z3,Z2,Z1'),
        ('29', 'External Control'),
        ('30', 'Power On event'),
        ('31', 'Open/Close Door From PC'),
        ('32', 'reserved'),
        ('33', 'Zone Arm/Disarm Denied'),  # User Event
        ('34', 'Zone Status'),
        ('35', 'Zone Arm/Disarm'),  # User Event
        ('36', 'Inserted Card'),  # User Event
        ('37', 'Ejected Card'),  # User Event
        ('38', 'Hotel Button Pressed'),  # User Event
        ('39', 'Unknown Plate'),  # System Event
        ('45', '1-W ERROR (wiring problems)'),
        ('47', 'Vending Purchase Complete'),
        ('48', 'Vending Error1'),
        ('49', 'Vending Error2'),
        ('50', 'Vending collect to card'),
        ('51', 'Temperature High'),
        ('52', 'Temperature Normal'),
        ('53', 'Temperature Low'),
        ('54', 'Temperature Error'),
        ('64', 'Cloud Card Request'),  # User Event
        ('99', 'System Event'),
        # The fire panel gives numbers of its own meaning (hr.rfid.ctrl._fire_panel_event).
        ('fire', 'Fire Alarm'),
        ('fire_fault', 'Fire Panel Fault'),
        ('fire_line', 'Fire Line Changed'),
        ('fire_command', 'Fire Panel Command'),
        ('fire_supply', 'Fire Panel Power Supply'),
    ]

class HrRfidSystemEvent(models.Model):
    _name = 'hr.rfid.event.system'
    _inherit = ['hr.rfid.event', 'mail.thread']
    _description = 'RFID System Event'
    _order = 'timestamp desc'

    # Every new event asks whether its module said the same a moment ago
    # (_check_duplicate_sys_ev).
    _webstack_last_occurrence_idx = models.Index('(webstack_id, last_occurrence)')
    # The list opens in this order (_order_field_to_sql).
    _last_occurrence_idx = models.Index('(last_occurrence DESC NULLS LAST)')

    name = fields.Char(
        compute='_compute_sys_ev_name',
        # It says where it happened also to those who may not open the module.
        compute_sudo=True,
        help="Auto-generated system event description combining event type and location"
    )

    webstack_id = fields.Many2one(
        'hr.rfid.webstack',
        string='Module',
        help="The RFID webstack module (network interface) where this system event occurred. Webstacks manage communication between controllers and the server.",
        ondelete='cascade',
    )

    controller_id = fields.Many2one(
        'hr.rfid.ctrl',
        string='Controller',
        help="The RFID controller device that generated this system event. Controllers manage doors, readers, and alarms.",
        ondelete='cascade',
        index='btree_not_null',
    )

    door_id = fields.Many2one(
        'hr.rfid.door',
        string='Door',
        help="The specific door involved in this system event (e.g., forced open, overtime). May be empty for controller-wide events.",
        ondelete='cascade',
        index='btree_not_null',
    )

    alarm_line_id = fields.Many2one(
        'hr.rfid.ctrl.alarm',
        string='Alarm line',
        help="The alarm input/output line that triggered this event. Used for security sensors, fire alarms, and emergency systems.",
        ondelete='cascade',
    )

    siren = fields.Boolean(
        help="Indicates whether the siren/alarm is currently active. True = Siren ON (alarm condition), False = Siren OFF (normal state).",
        default=False
    )

    timestamp = fields.Datetime(
        string='Timestamp',
        help="Exact date and time when this system event was detected. Critical for security audits and troubleshooting.",
        required=True,
        index=True,
    )

    occurrences = fields.Integer(
        string='Occurrences',
        help="Count of how many times this identical event has occurred. System groups repeated events to reduce log clutter.",
        default=1,
    )

    last_occurrence = fields.Datetime(
        string='Last occurrence',
        help="Date and time of the most recent occurrence when the same event happened multiple times."
    )

    event_nums = list(map(lambda a: a[0], action_selection))

    event_action = fields.Selection(
        selection=action_selection,
        string='Event Type',
        default='99',
        help="Type of system event:\n• Power On: Controller started\n• Door Overtime: Door held open too long\n• Forced Door: Door opened without authorization\n• Fire/Emergency: Emergency alarm triggered\n• Exit Button: Manual door release\n• Temperature: Environmental monitoring\n• Wiring Error: Hardware malfunction\n• Unknown Card/Plate: Unregistered access attempt"
    )

    error_description = fields.Char(
        string='Description',
        help="Detailed explanation of the error or event condition. Provides context for troubleshooting system issues.",
    )

    card_number = fields.Char(
        string='Card number from this event',
        readonly=True,
        help="RFID card number that triggered this system event. Only populated for card-related errors (unknown card, etc.)."
    )

    waits_for_type = fields.Boolean(
        readonly=True,
        copy=False,
        help="The report came before the controller said what type it is, and what it means depends on the type. It is "
             "read again when the controller answers.",
    )

    input_js = fields.Char(
        string='Input JSON',
        help="Raw JSON data received from the controller. Contains technical details for debugging. Only stored when system debugging is enabled."
    )

    is_card_event = fields.Boolean(
        compute='_compute_is_card_event',
        help="Indicates if this system event is related to an unknown/denied card, allowing card registration from the event."
    )

    @api.depends('event_action')
    def _compute_is_card_event(self):
        for e in self:
            e.is_card_event = e.event_action in ['4', '8', '12', '16', '64']

    @api.autovacuum
    def _gc_files_of_deleted_events(self):
        """Remove the files left behind by events that are no longer here."""
        return unlink_orphan_attachments(self)

    @api.autovacuum
    def _gc_mail_of_deleted_events(self):
        """Remove the messages left behind by events that are no longer here."""
        return unlink_orphan_correspondence(self)

    @api.autovacuum
    def _gc_events_life(self):
        """Delete the system events older than their company keeps its events.

        A row that still repeats is as old as its last repeat. A row of no
        module (a camera's) stays: its company is not here.
        """
        return delete_old_events(
            self,
            lambda company, cutoff: SQL(
                """
                SELECT e.id
                  FROM hr_rfid_event_system e
                  JOIN hr_rfid_webstack w ON w.id = e.webstack_id
                 WHERE COALESCE(e.last_occurrence, e.timestamp) < %s
                   AND w.company_id IS NOT DISTINCT FROM %s
                """, cutoff, company.id or None))

    @api.depends('webstack_id.name', 'controller_id.name', 'timestamp')
    def _compute_sys_ev_name(self):
        for record in self:
            key_val_dict = dict(record._fields['event_action'].selection)
            where = '/'.join(filter(None, (record.webstack_id.name, record.controller_id.name)))
            record.name = ' on '.join(filter(None, (key_val_dict[record.event_action], where)))
            #               ' at ' + str(record.timestamp)

    @api.model
    def _report_without_key(self, raw):
        """A report as the module sent it, without the module's key.

        The kept copy is read by the people who watch the events. The key is
        what a module proves itself with, and nothing in a failed report needs
        it to be understood. Anything that is not a report with a key (text
        that is not JSON, another shape) is returned as it came.

        :param raw: the report as JSON text; the vending route hands it over
                    already as text, so it may be JSON inside JSON
        """
        try:
            report = json.loads(raw)
            if isinstance(report, str):
                report = json.loads(report)
        except ValueError:
            return raw
        if not isinstance(report, dict) or 'key' not in report:
            return raw
        return json.dumps({name: value for name, value in report.items() if name != 'key'})

    def _check_save_comms(self, vals):
        """Drop what the module sent, unless the site keeps its communication.

        Except for a report that could not be handled (``keep_report`` in the
        context): there the raw report is not a debugging aid, it is the only
        copy. An old module is answered "accepted" either way and forgets the
        event, so without this a passage that failed here was gone for good -
        the log kept where it failed and threw away what it was.
        """
        if self.env.context.get('keep_report'):
            if isinstance(vals.get('input_js'), str):
                vals['input_js'] = self._report_without_key(vals['input_js'])[:KEPT_REPORT_MAX_CHARS]
            return
        save_comms = self.env['ir.config_parameter'].sudo().get_param('hr_rfid.save_webstack_communications') in [
            'true', 'True']
        if not save_comms:
            if 'input_js' not in vals:
                return

            if 'error_description' in vals and vals['error_description'] == 'Could not find the card':
                try:
                    js = json.loads(vals['input_js'])
                    vals['input_js'] = js['event']['card']
                finally:
                    return
            else:
                vals.pop('input_js')

    def _order_field_to_sql(self, alias, field_name, direction, nulls, query):
        # Old and imported rows may not say when they were last, and the
        # database would put them above everything new.
        if field_name == 'last_occurrence' and not nulls:
            nulls = SQL('NULLS LAST')
        return super()._order_field_to_sql(alias, field_name, direction, nulls, query)

    def _check_duplicate_sys_ev(self, vals):
        """Group a repeating identical system event into its existing row.

        "Identical" = same module, controller, door, alarm line, action,
        description and raw payload. A repeat within
        SYS_EV_DEDUP_WINDOW_SECONDS of the row's last occurrence is the same
        ongoing incident: bump ``occurrences``, slide ``last_occurrence`` and
        return the EXISTING row so ``create()`` can hand it to the caller
        (a door held open pings every few seconds -> one row). A repeat after
        a longer quiet gap is a NEW incident and must get its own row.

        The window is as long before the row's first occurrence: a module that
        was out of touch sends what happened yesterday, and that is not the
        incident of today. Reports of one incident may come out of order, so
        the row lasts from the earliest of them to the latest.

        The payload of a refused module (``rfid_any_payload`` in the context)
        is not compared: it counts its own reports, so no two are the same.

        Note: the previous implementation compared the new door/alarm line
        against the candidate's CONTROLLER id and matched only the single
        newest event of the module, with no time limit - door-level events
        (forced/held door) were never grouped, and fixing the field comparison
        alone would have let a new break-in silently vanish into an old row.
        """
        if 'webstack_id' not in vals or not vals.get('timestamp'):
            return False
        happened = fields.Datetime.to_datetime(vals['timestamp'])
        window = timedelta(seconds=SYS_EV_DEDUP_WINDOW_SECONDS)
        same = [
            ('webstack_id', '=', vals['webstack_id']),
            ('controller_id', '=', vals.get('controller_id', False)),
            ('door_id', '=', vals.get('door_id', False)),
            ('alarm_line_id', '=', vals.get('alarm_line_id', False)),
            ('event_action', '=', vals.get('event_action', False)),
            ('error_description', '=', vals.get('error_description', False)),
            ('last_occurrence', '>=', happened - window),
            ('timestamp', '<=', happened + window),
        ]
        if not self.env.context.get('rfid_any_payload'):
            same.append(('input_js', '=', vals.get('input_js', False)))
        dupe = self.env['hr.rfid.event.system'].search(same, limit=1, order='last_occurrence desc')

        if not dupe:
            return dupe

        dupe.write({
            'timestamp': min(dupe.timestamp, happened),
            'last_occurrence': max(dupe.last_occurrence, happened),
            'occurrences': dupe.occurrences + 1,
        })
        return dupe

    @api.model_create_multi
    def create(self, vals_list):
        records = self.env['hr.rfid.event.system']

        for vals in vals_list:
            if 'event_action' in vals and vals['event_action'] not in self.event_nums:
                vals['event_action'] = '0'

            self._check_save_comms(vals)

            # Where each event is a change of its own, the caller asks for a
            # row for each.
            dupe = not self.env.context.get('sys_ev_own_row') and self._check_duplicate_sys_ev(vals)
            if dupe:
                # grouped into an existing row: keep create()'s contract and
                # hand the caller that row instead of dropping it
                records += dupe
                continue

            if 'last_occurrence' not in vals:
                vals['last_occurrence'] = vals['timestamp']
            # Without core's note "created": the event says itself when it came.
            record = super(HrRfidSystemEvent, self.with_context(mail_create_nolog=True)) \
                .create([vals]).with_env(self.env)
            if record.door_id and record.door_id.zone_ids:
                record.door_id.zone_ids.process_event(record)
            elif not record.door_id and record.controller_id and record.controller_id.door_ids:
                zone_ids = record.controller_id.door_ids and record.controller_id.door_ids.zone_ids
                zone_ids.process_event(record)
            records += record

            if 'siren' in vals and 'event_action' in vals and vals.get('event_action') == '20':
                for e in records.with_context(no_output=True):
                    e.controller_id.siren_state = vals.get('siren')

        return records

    def zone_process_event(self):
        for rec in self:
            zones = rec.door_id.zone_ids if rec.door_id else None
            if zones:
                zones.process_event(rec)
            elif not rec.door_id and rec.controller_id and rec.controller_id.door_ids:
                zone_ids = rec.controller_id.door_ids.zone_ids
                zone_ids.process_event(rec)

    def write(self, vals):
        self._check_save_comms(vals)
        return super(HrRfidSystemEvent, self).write(vals)


class HrRfidSystemEventWizard(models.TransientModel):
    _name = 'hr.rfid.event.sys.wiz'
    _description = 'Add card to employee/contact'

    def _default_sys_ev(self):
        return self.env['hr.rfid.event.system'].browse(self.env.context.get('active_ids'))

    def _default_card_number(self):
        sys_ev = self._default_sys_ev()

        if type(sys_ev.card_number) != type(''):
            raise exceptions.ValidationError(_('System event does not have a card number in it'))

        if sys_ev.card_number:
            return sys_ev.card_number
        try:
            js = json.loads(sys_ev.input_js)
            card_number = js['event']['card']
            return card_number
        except :
            raise exceptions.ValidationError(_('System event does not have a card number in it'))

    sys_ev_id = fields.Many2one(
        'hr.rfid.event.system',
        string='System event',
        required=True,
        default=_default_sys_ev,
        ondelete='cascade',
        help="The system event containing the unknown card information to be registered."
    )

    employee_id = fields.Many2one(
        'hr.employee',
        string='Card owner (employee)',
        help="Select the employee who will own this card. Choose either an employee OR a contact, not both."
    )

    contact_id = fields.Many2one(
        'res.partner',
        string='Card owner (contact)',
        help="Select the external contact (visitor/contractor) who will own this card. Choose either a contact OR an employee, not both."
    )

    card_number = fields.Char(
        string='Card Number',
        default=_default_card_number,
        help="The RFID card number extracted from the system event. This will be registered in the system."
    )

    card_type = fields.Many2one(
        'hr.rfid.card.type',
        string='Card type',
        help="Select the card technology type (e.g., Mifare, EM, HID). Only doors configured for this card type will accept it.",
        default=lambda self: self.env.ref('hr_rfid.hr_rfid_card_type_def').id,
    )

    activate_on = fields.Datetime(
        string='Activate on',
        help="Date and time when the card becomes active. Set to a future date for scheduled activation.",
        default=lambda self: fields.Datetime.now(),
    )

    deactivate_on = fields.Datetime(
        string='Deactivate on',
        help="Optional expiration date for the card. Leave empty for permanent cards. Useful for temporary visitors or contractors.",
    )

    active = fields.Boolean(
        string='Active',
        help="Enable this card immediately. Uncheck to create an inactive card that can be activated later.",
        default=True,
    )

    cloud_card = fields.Boolean(
        string='Cloud Card',
        help="Cloud cards are managed centrally by the server. They work with online controllers but not with standalone/external database controllers.",
        default=True,
        required=True,
    )

    def add_card(self):
        self.ensure_one()

        if len(self.contact_id) == len(self.employee_id):
            raise exceptions.ValidationError(
                'Card cannot have both or neither a contact owner and an employee owner.'
            )

        card_env = self.env['hr.rfid.card']
        new_card = {
            'number': self.card_number,
            'card_type': self.card_type.id,
            'activate_on': self.activate_on,
            'deactivate_on': self.deactivate_on,
            'active': self.active,
            'cloud_card': self.cloud_card,
        }
        if len(self.contact_id) > 0:
            new_card['contact_id'] = self.contact_id.id
        else:
            new_card['employee_id'] = self.employee_id.id
        card_env.create(new_card)
