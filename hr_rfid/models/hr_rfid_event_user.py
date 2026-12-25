import logging
from datetime import datetime, timedelta

from odoo import _, api, fields, models
from odoo.fields import Domain

from .event_attachments import unlink_attachments_of, unlink_orphan_attachments

_logger = logging.getLogger(__name__)

# Deterministic seed for the demo event generator so every fresh demo DB
# renders the same distribution (reproducible dashboards).

# Events the vending machine reports with no card at all: a purchase paid in
# cash, and card data it could not read. Both are ordinary operation, so an
# event of these kinds is not missing a person - it never had one.
ANONYMOUS_EVENT_ACTIONS = ('47', '-1')
# How far back an "End last action" work code looks for what it ends.
WORKCODE_MEMORY_HOURS = 12


action_selection = [
        ('1', 'Card Granted'),
        ('2', 'Card Denied'),
        ('3', 'Card Denied T/S'),
        ('4', 'Card Denied APB'),
        ('5', 'Zone Arm Denied'),
        ('6', 'Card Granted (no entry)'),
        ('7', 'Card Granted Insert'),
        ('8', 'Card Denied Insert'),
        ('9', 'Card Ejected'),
        ('10', 'Zone Arm'),
        ('11', 'Zone Disarm'),
        ('12', 'Hotel Button Pressed'),
        ('15', 'Zone Disarm Denied'),
        ('64', 'Request Instructions'),
    ]

class HrRfidUserEvent(models.Model):
    _name = 'hr.rfid.event.user'
    _inherit = ['hr.rfid.event', 'mail.thread']
    _description = "RFID User Event"
    _rec_names_search = ['name', 'event_time', 'employee_id', 'contact_id', 'door_id', 'reader_id', 'event_action']
    _order = 'event_time desc'

    name = fields.Char(
        compute='_compute_user_ev_name',
        search='_search_name',
        help="Auto-generated event description combining person name, action, and location"
    )

    ctrl_addr = fields.Integer(
        string='Controller ID',
        help="Unique identifier for the controller within its webstack network. Used for internal communication and device identification."
    )

    workcode = fields.Char(
        string='Workcode (Raw)',
        help="Raw workcode number received from the RFID reader. This appears when the workcode hasn't been configured in the system. Configure workcodes in Settings > RFID > Workcodes to see meaningful labels instead.",
        default='-',
        readonly=True,
    )

    workcode_id = fields.Many2one(
        comodel_name='hr.rfid.workcode',
        string='Workcode',
        help="Associated workcode defining the type of work activity (e.g., start work, break, stop work). Used for time tracking and attendance management.",
        readonly=True,
    )

    employee_id = fields.Many2one(
        'hr.employee',
        string='Employee',
        help="The employee who triggered this access event. Automatically populated from the card assignment.",
        ondelete='cascade',
        index=True,
    )

    contact_id = fields.Many2one(
        'res.partner',
        string='Contact',
        help="The external contact (visitor, contractor) who triggered this access event. Used for non-employee access tracking.",
        ondelete='cascade',
        index=True,
    )

    department_id = fields.Many2one(
        'hr.department',
        string='Department',
        related='employee_id.department_id',
        store=True,
        index=True,
        help="Department of the employee at the time this event was recorded. Stored copy lets us filter and group events by department directly.",
    )

    door_id = fields.Many2one(
        'hr.rfid.door',
        string='Door',
        help="The access door where this event occurred. Represents the physical entry/exit point.",
        ondelete='cascade',
    )

    reader_id = fields.Many2one(
        'hr.rfid.reader',
        string='Reader',
        help="The RFID card reader device that captured this event. Can be an entry or exit reader.",
        required=True,
        ondelete='cascade',
    )

    alarm_line_id = fields.Many2one(
        'hr.rfid.ctrl.alarm',
        string='Alarm line',
        help="The alarm input/output line involved in this event. Used for security zone arming/disarming operations.",
        ondelete='cascade',
    )

    card_id = fields.Many2one(
        'hr.rfid.card',
        string='Card',
        help="The RFID card used to trigger this event. Links to the card's configuration and access rights.",
        ondelete='set null',
    )

    card_number = fields.Char(
        related='card_id.number',
        string='Card Number',
        help="The unique identification number of the RFID card used in this event."
    )

    command_id = fields.Many2one(
        'hr.rfid.command',
        string='Response',
        help="System command sent in response to this event (e.g., open door, deny access). Used for audit trail.",
        readonly=True,
        ondelete='set null',
        index=True,
    )

    event_time = fields.Datetime(
        string='Timestamp',
        help="Exact date and time when the access event occurred at the reader. Used for attendance tracking and security logs.",
        required=True,
        index=True,
    )

    event_action = fields.Selection(
        selection=action_selection,
        string='Action',
        help="The type of access event:\n• Card Granted: Access allowed\n• Card Denied: Access blocked (invalid rights)\n• Card Denied T/S: Access blocked (outside time schedule)\n• Card Denied APB: Anti-passback violation\n• Zone Arm/Disarm: Security zone control\n• Card Insert/Eject: Card reader operations\n• Request Instructions: Cloud card verification",
        required=True,
    )

    action_string = fields.Char(
        compute='_compute_user_ev_action_str',
        help="Human-readable description of the event action for display purposes."
    )

    more_json = fields.Char(
        string='More info about event in JSON',
        help="Additional technical details about the event in JSON format. Used for debugging and advanced analysis."
    )

    @api.autovacuum
    def _gc_files_of_deleted_events(self):
        """Remove the files left behind by events that are no longer here."""
        return unlink_orphan_attachments(self)

    def _count_the_visit(self, reader):
        """Count one visit of a granted pass on ONE of the holder's access groups.

        Shared by every path that records a granted pass (the controllers'
        reports and the barcode scans), so that all of them count visits the
        same way. Only an entry (an "In" reader) counts, and only for a
        holder whose membership of an access group for this door is active.

        When several of them open the door, one entry is still one visit: a
        membership with no limit of visits is used before any that has one,
        and of the limited ones the one that ends first.

        A pass repeated within seconds is not recorded a second time
        (``create`` returns no event for it): there is no visit to count.
        """
        if not self:
            return
        self.ensure_one()
        if self.event_action != '1' or not self.contact_id:
            return
        if not reader or reader.reader_type != '0':
            return
        # At the moment of the pass: a module that was cut off reports it later,
        # and the stored state is of now, up to a minute old.
        to_the_door = self.contact_id.hr_rfid_access_group_ids.filter_by_door(self.door_id, False)
        # With nothing open then, what is open now: the clock of the module may
        # be behind, and the access may have begun a moment ago.
        ag_rel = to_the_door._filter_active(self.event_time) or to_the_door._filter_active()
        if not ag_rel:
            # Let in although their time or visits are over: the module does
            # not know it yet.
            _logger.log(
                logging.WARNING if to_the_door else logging.INFO,
                'No visit counted for event %s: contact %s had no access to door "%s" at %s',
                self.id, self.contact_id.id, self.door_id.name, self.event_time)
        ag_rel.sorted(lambda rel: (
            rel._has_a_visit_limit(),
            rel.expiration or datetime.max,
            rel.id,
        ))[:1].inc_visits()

    @api.autovacuum
    def _gc_user_events_life(self):
        """
        Clean up old user event records per company based on event_lifetime setting.

        Follows Odoo 19 core patterns:
        - Direct SQL for performance (similar to res.users._gc_user_logs)
        - Batching with commits (similar to ir.autovacuum pattern)
        - Per-company processing with error isolation
        - Returns (done, remaining) tuple for re-queue support

        Returns:
            tuple: (total_deleted, has_more) - if has_more is True, method will be re-queued
        """
        batch_size = 1000
        max_batches_per_company = 20

        companies = self.env['res.company'].search([])
        total_deleted = 0
        has_more = False  # Track if any company hit max batch limit

        _logger.info(
            "[USER EVENTS] Starting GC across %d companies",
            len(companies)
        )

        for company in companies:
            if company.event_lifetime is None:
                _logger.debug(
                    "[USER EVENTS] Company %s has no event_lifetime set, skipping",
                    company.name
                )
                continue

            try:
                cutoff_date = fields.Datetime.now() - timedelta(days=int(company.event_lifetime))
                company_deleted = 0
                batch_num = 0

                _logger.info(
                    "[USER EVENTS] Company %s (ID: %d) - deleting events older than %s (%d days)",
                    company.name,
                    company.id,
                    cutoff_date,
                    company.event_lifetime
                )

                while batch_num < max_batches_per_company:
                    batch_num += 1

                    try:
                        # Company comes from: event.reader_id -> reader.controller_id -> controller.webstack_id -> webstack.company_id
                        # (a barcode reader has no controller: its module is on the reader itself)
                        self.env.cr.execute("""
                            DELETE FROM hr_rfid_event_user
                            WHERE id IN (
                                SELECT e.id
                                FROM hr_rfid_event_user e
                                INNER JOIN hr_rfid_reader r ON e.reader_id = r.id
                                LEFT JOIN hr_rfid_ctrl c ON r.controller_id = c.id
                                INNER JOIN hr_rfid_webstack w ON w.id = COALESCE(c.webstack_id, r.barcode_webstack_id)
                                WHERE e.event_time < %s
                                  AND w.company_id = %s
                                ORDER BY e.id
                                LIMIT %s
                            )
                            RETURNING id
                        """, (cutoff_date, company.id, batch_size))

                        deleted_ids = [row[0] for row in self.env.cr.fetchall()]
                        deleted_count = len(deleted_ids)
                        # Their files go with them (a camera's snapshot of
                        # the passage): a deletion in the database does not
                        # take them along by itself.
                        # The model is named as the table above is: the vending
                        # events inherit this method, and their ids are others.
                        unlink_attachments_of(
                            self.env, 'hr.rfid.event.user', deleted_ids)

                        if deleted_count == 0:
                            break

                        # Commit after each batch (ir.autovacuum pattern)
                        self.env.cr.commit()

                        company_deleted += deleted_count
                        total_deleted += deleted_count

                        _logger.info(
                            "[USER EVENTS] Company %s batch %d: Deleted %d events (company total: %d)",
                            company.name,
                            batch_num,
                            deleted_count,
                            company_deleted
                        )

                        if deleted_count < batch_size:
                            break

                    except Exception as batch_error:
                        _logger.error(
                            "[USER EVENTS] Company %s batch %d error: %s",
                            company.name,
                            batch_num,
                            str(batch_error),
                            exc_info=True
                        )
                        self.env.cr.rollback()
                        break

                # Check if we hit max batches (may have more records to delete)
                if batch_num >= max_batches_per_company:
                    has_more = True
                    _logger.info(
                        "[USER EVENTS] Company %s hit max batch limit (%d), may have more events",
                        company.name,
                        max_batches_per_company
                    )

                if company_deleted > 0:
                    _logger.info(
                        "[USER EVENTS] Company %s completed: %d events deleted in %d batches",
                        company.name,
                        company_deleted,
                        batch_num
                    )

            except Exception as company_error:
                _logger.error(
                    "[USER EVENTS] Company %s fatal error: %s",
                    company.name,
                    str(company_error),
                    exc_info=True
                )
                self.env.cr.rollback()

        _logger.info(
            "[USER EVENTS] GC completed: %d total events deleted across %d companies (has_more=%s)",
            total_deleted,
            len(companies),
            has_more
        )

        # Return tuple for Odoo 19 autovacuum re-queue support
        # If has_more is True, this method will be re-queued for another run
        return total_deleted, has_more

    @api.depends('employee_id.name', 'contact_id.name', 'door_id.name', 'event_action')
    def _compute_user_ev_name(self):
        for record in self:
            if record.employee_id:
                name = record.employee_id.name or ''
            elif record.contact_id:
                name = record.contact_id.name or ''
            else:
                name = record.door_id.name or ''
            name += ' - ' if name != '' else ''
            if record.event_action != '64':
                name += record.get_event_action_text()
            else:
                name += _('Request Instructions')
            if record.door_id:
                name += ' @ ' + record.door_id.name
            record.name = name

    def _search_name(self, operator, value):
        """Search the name by the parts it is built from.

        The name is worked out when it is shown, not kept (see
        _compute_user_ev_name): the person - or, without one, the contact or
        the door - then the action, then the door. It is the first field of
        the events' search box and part of their name search, so a search by
        it is answered from those parts. ``=`` and "is set" reach this method
        as ``in`` (odoo/orm/domains.py); a negative operator is left to the
        ORM, which searches the positive one and inverts it.
        """
        if operator in ('like', 'ilike'):
            return self._search_name_containing(operator, value)
        if operator == 'in':
            # Every event has a name - the action is always in it - so
            # "no name" (False) matches none.
            return Domain.OR(self._search_name_equal(name) for name in value if name)
        return NotImplemented

    def _search_name_equal(self, name):
        """The events whose name is exactly ``name``, read back from its parts."""
        labels = self._fields['event_action']._description_selection(self.env)
        matches = []
        for key, label in labels:
            action = Domain('event_action', '=', key)
            if name == label:
                matches.append(action & Domain('employee_id', '=', False)
                               & Domain('contact_id', '=', False)
                               & Domain('door_id', '=', False))
                continue
            at_door = ' - %s @ ' % label
            if at_door in name:
                who, _sep, door = name.partition(at_door)
                matches.append(action & Domain('door_id.name', '=', door)
                               & self._search_name_owner(who))
            elif name.endswith(' - ' + label):
                who = name[:-len(' - ' + label)]
                matches.append(action & Domain('door_id', '=', False)
                               & self._search_name_owner(who))
        return Domain.OR(matches)

    @api.model
    def _search_name_owner(self, who):
        """Who the name starts with: the person, else the contact, else the door."""
        no_person = Domain('employee_id', '=', False)
        return Domain.OR([
            Domain('employee_id.name', '=', who),
            no_person & Domain('contact_id.name', '=', who),
            no_person & Domain('contact_id', '=', False) & Domain('door_id.name', '=', who),
        ])

    def _search_name_containing(self, operator, value):
        """The events whose name contains ``value``: any of its parts does."""
        matches = [
            Domain('employee_id.name', operator, value),
            Domain('contact_id.name', operator, value),
            Domain('door_id.name', operator, value),
        ]
        actions = self._search_name_actions(operator, value)
        if actions:
            matches.append(Domain('event_action', 'in', actions))
        return Domain.OR(matches)

    @api.model
    def _search_name_actions(self, operator, value):
        """The actions whose label contains ``value``.

        The action reads as its label in the language of the person
        searching, so that is what the text is compared with.
        """
        text = value if operator == 'like' else value.lower()
        return [
            key for key, label in self._fields['event_action']._description_selection(self.env)
            if text in (label if operator == 'like' else label.lower())
        ]

    @api.depends('event_action')
    def _compute_user_ev_action_str(self):
        for record in self:
            record.action_string = _('Access {}').format(self.action_selection[int(record.event_action) - 1][1])

    @api.model_create_multi
    def create(self, vals_list):
        """
        Create RFID events with duplicate prevention.
        
        This method includes duplicate detection to handle common scenarios:
        1. Multiple controllers sending the same event
        2. Network issues causing retransmissions
        3. Out-of-order event processing from distributed systems
        
        Duplicates are detected within a 5-second time window based on:
        - Same card
        - Same reader
        - Same action
        - Similar timestamp
        
        :param vals_list: List of dictionaries with event data
        :return: Created event records (excluding duplicates)
        """
        cleaned_vals_list = []
        
        for vals in vals_list:
            # Only check for duplicates if we have the minimum required fields
            # A pass of nobody in particular (a fiscal receipt) has no card to
            # tell two people by: one behind the other within the window are
            # two passes, and the barcode entry already drops a repeated scan.
            if (all(key in vals for key in ['card_id', 'reader_id', 'event_time', 'event_action'])
                    and not self.env.context.get('anonymous_pass')):
                # Parse event time if it's a string
                event_time = vals.get('event_time')
                if isinstance(event_time, str):
                    event_time = fields.Datetime.from_string(event_time)
                
                # Define a 5-second window for duplicate detection
                # This accounts for clock drift between controllers and network delays
                time_window_start = event_time - timedelta(seconds=5)
                time_window_end = event_time + timedelta(seconds=5)
                
                # Search for existing events with same characteristics
                existing_event = self.search([
                    ('card_id', '=', vals.get('card_id')),
                    ('reader_id', '=', vals.get('reader_id')),
                    ('event_action', '=', vals.get('event_action')),
                    ('event_time', '>=', time_window_start),
                    ('event_time', '<=', time_window_end),
                ], limit=1)
                
                if existing_event:
                    _logger.warning(
                        'Duplicate event detected for card_id=%s, reader_id=%s, action=%s at %s. '
                        'Existing event_id=%s at %s. Skipping creation.',
                        vals.get('card_id'), vals.get('reader_id'), vals.get('event_action'), 
                        event_time, existing_event.id, existing_event.event_time
                    )
                    continue
            
            cleaned_vals_list.append(vals)
        
        # Create only non-duplicate events
        if not cleaned_vals_list:
            # Return empty recordset if all events were duplicates
            _logger.info('All %d events were duplicates. No new events created.', len(vals_list))
            return self.browse()
            
        # Log if some events were filtered
        if len(cleaned_vals_list) < len(vals_list):
            _logger.info('Filtered %d duplicate events out of %d total events.',
                        len(vals_list) - len(cleaned_vals_list), len(vals_list))
            
        records = super(HrRfidUserEvent, self).create(cleaned_vals_list)

        # Post-processing for created events
        for rec in records:
            # Auto-populate employee/contact from card if not provided
            if not rec.employee_id and not rec.contact_id and rec.card_id:
                rec.employee_id = rec.card_id.employee_id
                rec.contact_id = rec.card_id.contact_id

            # Auto-populate door from reader if not provided
            if not rec.door_id and rec.reader_id:
                rec.door_id = rec.reader_id.door_id

            # A user event normally says WHO passed. The vending machine is
            # the exception: it reports a purchase paid in cash with no card
            # at all, and rejects unreadable card data the same way. Both are
            # ordinary operation, so neither is worth a line in the log.
            if (not rec.employee_id and not rec.contact_id
                    and rec.event_action not in ANONYMOUS_EVENT_ACTIONS
                    and not self.env.context.get('anonymous_pass')):
                _logger.warning(
                    'Event %s carries neither an employee nor a contact, and '
                    'its card matched nobody. Action %s from controller %s.',
                    rec.id, rec.event_action, rec.ctrl_addr)
            
            # Only a granted passage moves people in or out of a zone, but any
            # action may be the one a zone's notification watches for - a card
            # refused at its door above all.
            if rec.event_action != '1':  # '1' == Granted
                rec.door_id.zone_ids.process_event(rec)
                continue

            if not rec.employee_id and not rec.contact_id:
                continue

            # Update zone presence: the work code typed at the reader where it
            # asks for one, else the reader's type (_direction).
            zones = rec.door_id.zone_ids
            if zones:
                direction = rec._direction()
                if direction == 'in':
                    zones.with_context(from_event=True).person_entered(rec.employee_id or rec.contact_id, rec)
                elif direction == 'out':
                    zones.with_context(from_event=True).person_left(rec.employee_id or rec.contact_id, rec)
                else:
                    rec._no_direction()
                zones.process_event(rec)
                continue

            # Handle workcode-based events (start/stop/break)
            if rec.reader_id.mode != '03':
                zones.person_went_through(rec)
            else:
                wc = rec.workcode_id
                if len(wc) == 0:
                    continue
                    
                # Simple workcode actions
                if wc.user_action == 'start':
                    rec.door_id.zone_ids.person_entered(rec.employee_id, rec)
                elif wc.user_action == 'break':
                    rec.door_id.zone_ids.person_left(rec.employee_id, rec)
                elif wc.user_action == 'stop':
                    # Complex logic to determine zone state based on event history
                    stack = []
                    last_events = self.search([
                        ('event_time', '>=', fields.Datetime.now() - timedelta(hours=12)),
                        ('employee_id', '=', rec.employee_id.id),
                        ('id', '!=', rec.id),
                        ('workcode_id', '!=', None),
                    ], order='event_time')
                    
                    # Build action stack to determine current state
                    for event in last_events:
                        action = event.workcode_id.user_action
                        if action == 'stop':
                            if len(stack) > 0:
                                stack.pop()
                        else:
                            stack.append(action)

                    # Apply opposite of last action
                    if len(stack) > 0:
                        if stack[-1] == 'start':
                            rec.door_id.zone_ids.person_left(rec.employee_id, rec)
                        else:
                            rec.door_id.zone_ids.person_entered(rec.employee_id, rec)
        return records

    def _direction(self):
        """Whether this passage takes the person in ('in') or out ('out').

        At a reader that asks for a work code (mode '03') the code says it:
        "Coming to work" takes the person in, "Going to a break" out, and
        "End last action" ends what the person's last code of the previous
        12 hours began - a break ends by coming back in, work by going out.
        False when such a code has nothing to end. Anywhere else the reader's
        type says it. The live zones and the rebuild of attendance read the
        same answer.
        """
        self.ensure_one()
        if self.reader_id.mode == '03' and self.workcode_id:
            return self._workcode_direction()
        return 'in' if self.reader_id.reader_type == '0' else 'out'

    def _workcode_direction(self):
        action = self.workcode_id.user_action
        if action == 'start':
            return 'in'
        if action == 'break':
            return 'out'
        open_actions = []
        for earlier in self.search([
            ('employee_id', '=', self.employee_id.id),
            ('contact_id', '=', self.contact_id.id),
            ('workcode_id', '!=', False),
            ('event_time', '>=', self.event_time - timedelta(hours=WORKCODE_MEMORY_HOURS)),
            ('event_time', '<', self.event_time),
            ('id', '!=', self.id),
        ], order='event_time, id'):
            if earlier.workcode_id.user_action == 'stop':
                if open_actions:
                    open_actions.pop()
            else:
                open_actions.append(earlier.workcode_id.user_action)
        if not open_actions:
            return False
        return 'out' if open_actions[-1] == 'start' else 'in'

    def _no_direction(self):
        """Hook: a passage whose direction cannot be told (a work code that
        has nothing to end). Attendance modules record why it counted for
        nothing."""

    def zone_process_event(self):
        for rec in self:
            zones = rec.door_id.zone_ids
            if zones:
                zones.process_event(rec)

    def button_show_employee_events(self):
        self.ensure_one()
        return {
            'name': _('Events for {}').format(self.employee_id.name),
            'view_mode': 'list,form',
            'res_model': self._name,
            'domain': [('employee_id', '=', self.employee_id.id)],
            'type': 'ir.actions.act_window',
            # 'help': _('''<p class="o_view_nocontent">
            #         No events for this employee.
            #     </p>'''),
        }

    def button_show_contact_events(self):
        self.ensure_one()
        return {
            'name': _('Events for {}').format(self.contact_id.name),
            'view_mode': 'list,form',
            'res_model': self._name,
            'domain': [('contact_id', '=', self.contact_id.id)],
            'type': 'ir.actions.act_window',
            # 'help': _('''<p class="o_view_nocontent">
            #         No events for this employee.
            #     </p>'''),
        }

    def button_show_card_events(self):
        self.ensure_one()
        return {
            'name': _('Events for {}').format(self.card_id.name),
            'view_mode': 'list,form',
            'res_model': self._name,
            'domain': [('card_id', '=', self.card_id.id)],
            'type': 'ir.actions.act_window',
            # 'help': _('''<p class="o_view_nocontent">
            #         No events for this employee.
            #     </p>'''),
        }

    def button_show_door_events(self):
        self.ensure_one()
        return {
            'name': _('Events on {}').format(self.door_id.name),
            'view_mode': 'list,form',
            'res_model': self._name,
            'domain': [('door_id', '=', self.door_id.id)],
            'type': 'ir.actions.act_window',
            # 'help': _('''<p class="o_view_nocontent">
            #         No events for this employee.
            #     </p>'''),
        }

    def button_show_reader_events(self):
        self.ensure_one()
        return {
            'name': _('Events on {}').format(self.reader_id.name),
            'view_mode': 'list,form',
            'res_model': self._name,
            'domain': [('reader_id', '=', self.reader_id.id)],
            'type': 'ir.actions.act_window',
            # 'help': _('''<p class="o_view_nocontent">
            #         No events for this employee.
            #     </p>'''),
        }

    @api.model
    def last_event(self, door_ids=None, partner_id=None, employee_id=None, event_action=None, domain=None, limit=1):
        """ Get last event for user

            """
        if domain is None:
            domain = []
        if door_ids is not None:
            domain.append(
                ('door_id', 'in', door_ids.mapped('id'))
            )
        if partner_id is not None:
            domain.append(
                ('contact_id', '=', partner_id.id)
            )
        if employee_id is not None:
            domain.append(
                ('employee_id', '=', employee_id.id)
            )
        if event_action is not None:
            domain.append(
                ('event_action', '=', str(event_action))
            )
        return self.search(domain, limit=limit)
