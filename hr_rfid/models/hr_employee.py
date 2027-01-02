# -*- coding: utf-8 -*-
import itertools

from pytz import timezone, utc

from odoo import api, fields, models, exceptions, _
from odoo.tools import SQL

from .each_by_itself import each_by_itself


class HrEmployee(models.Model):
    _inherit = 'hr.employee'

    hr_rfid_pin_code = fields.Char(
        string='User pin code',
        help="4-digit PIN code for secure door access. Used in combination with RFID cards for two-factor authentication. "
             "Default '0000' means no PIN required. The PIN must be entered on door readers when accessing restricted areas.",
        size=4,
        default='0000',
        copy=False,
        tracking=True,
        groups="hr_rfid.hr_rfid_group_officer"
    )

    hr_rfid_access_group_ids = fields.One2many(
        'hr.rfid.access.group.employee.rel',
        'employee_id',
        string='Access Groups',
        help="RFID access groups determine which doors and areas this employee can access. "
             "Access groups define time schedules, door permissions, and security policies. "
             "Groups can have expiration dates and are automatically synchronized with the employee's department.",
        tracking=True,
        groups="hr_rfid.hr_rfid_group_officer"
    )

    # No dependencies on purpose: computed once, for those who are there when the
    # module is updated. Then it changes only with the access: create() and
    # _follow_the_department(). An update moves nobody's access: a planned change
    # that came before it is taken as done and is checked by hand (README).
    hr_rfid_access_department_id = fields.Many2one(
        'hr.department',
        compute='_compute_hr_rfid_access_department_id',
        store=True,
        string='Access Follows Department',
        help="The department the access groups of this employee were last matched to. When a change of department "
             "planned ahead takes effect, this one is still the old department until the access groups are changed, "
             "normally within a minute.",
        groups="hr.group_hr_user"
    )

    hr_rfid_card_ids = fields.One2many(
        'hr.rfid.card',
        'employee_id',
        string='RFID Card',
        help="RFID cards assigned to this employee for access control. "
             "Multiple cards can be assigned (e.g., main card, backup card, temporary card). "
             "Cards can be activated/deactivated, have expiration dates, and support different card types (RFID, Barcode). "
             "Inactive cards are shown but won't grant access.",
        context={'active_test': False},
        groups="hr_rfid.hr_rfid_group_officer"
    )

    hr_rfid_event_ids = fields.One2many(
        'hr.rfid.event.user',
        'employee_id',
        string='RFID Events',
        help="Access events log for this employee including door entries/exits, access denials, and system events. "
             "Shows complete history of RFID card usage with timestamps, door information, and event status. "
             "Useful for security auditing and troubleshooting access issues.",
        groups="hr_rfid.hr_rfid_group_officer"
    )

    in_zone_ids = fields.Many2many(
        'hr.rfid.zone',
        compute='_compute_zones_for_employee',
        string='Current Zones',
        help="Security zones where this employee is currently present. "
             "Automatically updated based on entry/exit events through RFID controlled doors. "
             "Used for tracking employee location and zone-based access control.",
        groups="hr_rfid.hr_rfid_group_officer"
    )

    employee_event_count = fields.Integer(
        compute='_compute_employee_event_count',
        string='Event Count',
        help="Total number of RFID events recorded for this employee. "
             "Click to view detailed event history.",
        groups="hr_rfid.hr_rfid_group_officer"
    )
    employee_doors_count = fields.Integer(
        compute='_compute_employee_event_count',
        string='Accessible Doors Count',
        help="Number of doors this employee can access based on their assigned access groups. "
             "Click to view the complete list of accessible doors.",
        groups="hr_rfid.hr_rfid_group_officer"
    )

    def _compute_employee_event_count(self):
        for e in self:
            e.employee_event_count = self.env['hr.rfid.event.user'].search_count([('employee_id', '=', e.id)])
            e.employee_doors_count = len(e.get_doors())

    def button_employee_events(self):
        self.ensure_one()
        return {
            'name': _('Events for {}').format(self.name),
            'view_mode': 'list,form',
            'res_model': 'hr.rfid.event.user',
            'domain': [('employee_id', '=', self.id)],
            'type': 'ir.actions.act_window',
            'help': _('''<p class="o_view_nocontent">
                    No events for this employee.
                </p>'''),
        }

    def button_doors_list(self):
        self.ensure_one()
        return {
            'name': _('Doors accessible from {}').format(self.name),
            'view_mode': 'list,form',
            'res_model': 'hr.rfid.door',
            'domain': [('id', 'in', self.get_doors().mapped('id'))],
            'type': 'ir.actions.act_window',
            'help': _('''<p class="o_view_nocontent">
                    No accessible doors for this employee.
                </p>'''),
        }

    def _compute_zones_for_employee(self):
        for e in self:
            e.in_zone_ids = self.env['hr.rfid.zone'].search([]).filtered(lambda z: e in z.employee_ids)

    def _check_recalc_allowed(self, start_date, end_date):
        """The one place an add-on can object to rebuilding attendance.

        Allows everything by itself. It is declared here, in the module that
        every RFID add-on already builds on, so that an add-on holding
        records which must not be rebuilt - because they were brought over
        from another system and cannot be worked out again - has a single
        place to say so.

        Declaring it here is what makes the objection reliable. Odoo builds
        one class per model out of the classes of every add-on that extends
        it, the last one loaded ending up outermost
        (odoo/orm/model_classes.py:193). Two add-ons that do not build on
        each other are therefore in no fixed order: if each of them declared
        this method, whichever happened to load last would decide - and an
        add-on that only allows would silently cancel the one that refuses,
        with nothing raised and nothing logged. A method declared in the
        module they both build on sits underneath both of them and cannot be
        cancelled that way.

        An override MUST call ``super()`` before anything else, or the
        objections of every add-on underneath it are lost. Raise
        ``UserError`` to refuse the rebuild - with a message that tells the
        operator which records are protected and why. Return to allow it.

        :param start_date: first day of the period about to be rebuilt
        :param end_date: last day of the period about to be rebuilt
        """
        return

    def add_acc_gr(self, access_groups, expiration=None):
        """
        Add access groups to employees with optional expiration date.
        
        This method assigns RFID access groups to employees, allowing them to access
        specific doors according to the group's permissions and time schedules.
        If the employee already has the access group, only an expiration that is
        given changes the one that is there.

        :param access_groups: hr.rfid.access.group recordset to assign
        :param expiration: when the access ends; False - it never ends, an end
            date already there is removed; not given (None) - an end date
            already there is kept
        """
        rel_env = self.env['hr.rfid.access.group.employee.rel']
        for emp in self:
            for acc_gr in access_groups:
                rel = rel_env.search([
                    ('employee_id', '=', emp.id),
                    ('access_group_id', '=', acc_gr.id),
                ])
                if rel:
                    if expiration is not None:
                        rel.expiration = expiration
                    continue
                emp.check_for_ts_inconsistencies_when_adding(acc_gr)
                creation_dict = {
                    'employee_id': emp.id,
                    'access_group_id': acc_gr.id,
                }
                if expiration is not None and expiration is not False:
                    creation_dict['expiration'] = str(expiration)
                rel_env.create(creation_dict)

    def remove_acc_gr(self, access_groups):
        """
        Remove access groups from employees.
        
        This method removes RFID access group assignments from employees,
        revoking their access to doors controlled by those groups.
        
        :param access_groups: hr.rfid.access.group recordset to remove
        """
        rel_env = self.env['hr.rfid.access.group.employee.rel']
        rel_env.search([
            ('employee_id', 'in', self.ids),
            ('access_group_id', 'in', access_groups.ids)
        ]).unlink()

    def get_doors(self, excluding_acc_grs=None, including_acc_grs=None):
        """
        Get all doors accessible by the employee based on their access groups.
        
        This method returns all doors the employee can access through their
        assigned access groups, with options to exclude or include specific groups.
        
        :param excluding_acc_grs: Access groups to exclude from calculation
        :param including_acc_grs: Additional access groups to include in calculation
        :return: hr.rfid.door recordset of accessible doors
        """
        if excluding_acc_grs is None:
            excluding_acc_grs = self.env['hr.rfid.access.group']
        if including_acc_grs is None:
            including_acc_grs = self.env['hr.rfid.access.group']

        acc_grs = self.hr_rfid_access_group_ids.mapped('access_group_id')
        acc_grs = acc_grs - excluding_acc_grs
        acc_grs = acc_grs + including_acc_grs
        return acc_grs.mapped('all_door_ids').mapped('door_id')

    def check_for_ts_inconsistencies_when_adding(self, new_acc_grs):
        acc_gr_door_rel_env = self.env['hr.rfid.access.group.door.rel']
        acc_grs = self.hr_rfid_access_group_ids.mapped('access_group_id')
        for acc_gr1 in acc_grs:
            for acc_gr2 in new_acc_grs:
                door_rels1 = acc_gr1.all_door_ids
                door_rels2 = acc_gr2.all_door_ids
                acc_gr_door_rel_env.check_for_ts_inconsistencies(door_rels1, door_rels2)

    def check_for_ts_inconsistencies(self):
        acc_gr_door_rel_env = self.env['hr.rfid.access.group.door.rel']
        for acc_gr1, acc_gr2 in itertools.combinations(self.hr_rfid_access_group_ids.mapped('access_group_id'), 2):
            acc_gr_door_rel_env.check_for_ts_inconsistencies(acc_gr1.all_door_ids, acc_gr2.all_door_ids)
        # acc_gr_door_rel_env = self.env['hr.rfid.access.group.door.rel']
        # acc_grs = self.hr_rfid_access_group_ids.mapped('access_group_id')
        # for i in range(len(acc_grs)):
        #     for j in range(i + 1, len(acc_grs)):
        #         door_rels1 = acc_grs[i].all_door_ids
        #         door_rels2 = acc_grs[j].all_door_ids
        #         acc_gr_door_rel_env.check_for_ts_inconsistencies(door_rels1, door_rels2)

    @api.constrains('hr_rfid_access_group_ids')
    def check_access_group(self):
        for user in self:
            user.check_for_ts_inconsistencies()
            self.env['hr.rfid.access.group']._check_the_doors_of(user)
            for acc_gr_rel in user.hr_rfid_access_group_ids:
                acc_gr = acc_gr_rel.access_group_id
                if acc_gr not in user.department_id.hr_rfid_allowed_access_groups:
                    raise exceptions.ValidationError(self.env._(
                        'Access group must be one of the access groups assigned to the department!'))

            doors = user.hr_rfid_access_group_ids.mapped('access_group_id') \
                .mapped('all_door_ids').mapped('door_id')
            relay_doors = dict()
            for door in doors:
                ctrl = door.controller_id
                if ctrl.is_relay_ctrl():
                    if ctrl in relay_doors and relay_doors.get(ctrl, False) and door.card_type in relay_doors[
                        ctrl].mapped(
                            'card_type') and ctrl.mode == 3:
                        raise exceptions.ValidationError(
                            _('Doors "%s" and "%s" both belong to a controller that cannot give access to multiple doors with same card type in a group.')
                            % (','.join(relay_doors[ctrl].mapped('name')), door.name)
                        )
                    if not relay_doors.get(ctrl, False):
                        relay_doors[ctrl] = self.env['hr.rfid.door'].browse([door.id])
                    else:
                        relay_doors[ctrl] = self.env['hr.rfid.door'].browse(
                            relay_doors[ctrl].mapped('id') + [door.id])

    @api.constrains('hr_rfid_pin_code')
    def _check_pin_code(self):
        for user in self:
            pin = user.hr_rfid_pin_code
            if not pin or len(pin) != 4:
                raise exceptions.ValidationError(self.env._('Pin code must have exactly 4 characters'))

            # If char is not a valid decimal number, int(char, 10) will raise an error
            try:
                for char in str(pin):
                    int(char, 10)
            except ValueError:
                raise exceptions.ValidationError(self.env._('Invalid pin code, digits must be from 0 to 9')) from None

    def generate_random_barcode_card(self):
        """
        Generate a new random barcode card for the employee.
        
        This method creates a new barcode-type RFID card with a randomly generated
        number. Useful for creating printable badge cards for employees.
        The generated card is automatically assigned to the employee.
        """
        self.ensure_one()
        new_card_hex, card_number = self.env['hr.rfid.card'].create_bc_card()
        self.write({
            'hr_rfid_card_ids': [(0, 0, {
                'number': card_number,
                'card_type': self.env.ref('hr_rfid.hr_rfid_card_type_barcode').id
            })]
        })

    def _compute_hr_rfid_access_department_id(self):
        for employee in self:
            employee.hr_rfid_access_department_id = employee.with_context(version_id=None).department_id

    @api.model
    def _follow_planned_departments(self):
        """Every minute: the access of those whose department changed by date.

        A version of the employee planned ahead comes into force without anybody
        saving the employee, so the change is found by comparing.
        """
        self.flush_model(['current_version_id', 'hr_rfid_access_department_id'])
        self.env['hr.version'].flush_model(['department_id'])
        moved = self.env.execute_query(SQL(
            """SELECT employee.id
                 FROM hr_employee employee
                 JOIN hr_version version ON version.id = employee.current_version_id
                WHERE employee.hr_rfid_access_department_id IS DISTINCT FROM version.department_id
             ORDER BY employee.id"""))

        def told_on(employee):
            return employee, employee.department_id.name

        def wording(employee, department, refusal):
            if not department:
                return employee.env._(
                    'The access groups were not taken away with the department: %(reason)s\n'
                    'The old ones stay; it is tried again every minute.', reason=refusal)
            return employee.env._(
                'The access groups were not changed for the department "%(department)s": %(reason)s\n'
                'The old ones stay; it is tried again every minute.',
                department=department, reason=refusal)

        each_by_itself(
            self.browse(employee_id for employee_id, in moved),
            lambda employees: employees.filtered(
                lambda employee: employee.hr_rfid_access_department_id != employee.department_id),
            lambda employee: employee._follow_the_department(), told_on, wording,
            # The employee is saved at every entry and exit; the version is what waits.
            since=lambda employee: employee.current_version_id.write_date)

    def _follow_the_department(self):
        """The access of the department of today, instead of the one before it.
        What the new department allows stays as it was given."""
        for employee in self:
            user = employee.sudo().with_context(version_id=None)
            allowed = user.department_id.hr_rfid_allowed_access_groups
            for given in user.hr_rfid_access_group_ids:
                if given.access_group_id not in allowed:
                    given.unlink()
            employee._give_department_access()
            user._note_expired_department_access()
            user._compute_hr_rfid_access_department_id()

    def _give_department_access(self):
        """The default access group of the department, whoever saves: HR needs no
        rights in the access control. A group of a company the user does not work
        in is not theirs to give."""
        for employee in self:
            user = employee.sudo().with_context(version_id=None)
            group = user.department_id.hr_rfid_default_access_group
            if employee.env.su or not group.company_id or group.company_id in employee.env.companies:
                user.add_acc_gr(group)

    def _whose_access_has_expired(self, group):
        """Those who have the group only until a date that has passed. Giving it
        to them again keeps the date, so they are still let in nowhere."""
        now = fields.Datetime.now()

        def expired(employee):
            given = employee.hr_rfid_access_group_ids.filtered(lambda rel: rel.access_group_id == group)
            return given and all(rel.expiration and rel.expiration <= now for rel in given)

        return self.filtered(expired)

    def _note_expired_department_access(self):
        for employee in self:
            group = employee.department_id.hr_rfid_default_access_group
            if group and employee._whose_access_has_expired(group):
                employee._message_log(body=self.env._(
                    'The access to "%(group)s", the default access group of the new department, '
                    'has expired. To let the person in again, set a new expiration date in '
                    'their access groups, or clear it for permanent access.',
                    group=group.name))

    @api.model_create_multi
    def create(self, vals_list):
        records = super(HrEmployee, self).create(vals_list)

        # The new employee had no version yet when the field was computed.
        records.sudo()._compute_hr_rfid_access_department_id()

        if not self.env.context.get('no_hardware_commands'):
            for rec in records:
                rec._give_department_access()

        return records

    def write(self, vals):
        # The access follows the employee whoever saves them: HR needs no
        # rights in the access control. Only the save itself is theirs.
        for employee in self:
            # The department of today, whichever version is open on the screen.
            user = employee.sudo().with_context(version_id=None)
            old_pin_code = user.hr_rfid_pin_code[:]
            old_dep = user.department_id
            old_active = user.active

            super(HrEmployee, employee).write(vals)

            new_pin_code = user.hr_rfid_pin_code
            new_dep = user.department_id
            new_active = user.active

            if old_active != new_active:
                user.hr_rfid_card_ids._follow_the_owner(new_active)

            # A version that comes into force by date: many people in one run of
            # core, where one refusal would stop them all. The check of every
            # minute moves them one by one (_follow_planned_departments).
            if old_dep != new_dep and 'current_version_id' not in vals:
                employee._follow_the_department()

            if old_pin_code != new_pin_code:
                user.hr_rfid_card_ids.mapped('door_rel_ids').pin_code_changed()
        return True

    def unlink(self):
        # Before the cards: their commands may leave for the controllers at once
        self.check_access('unlink')
        for emp in self.sudo():
            emp.hr_rfid_card_ids.unlink()
            emp.hr_rfid_access_group_ids.unlink()
        return super(HrEmployee, self).unlink()

    def _local_tz(self):
        """The zone this person's days are read in: their own.

        Core 19 is of two minds here. It dates an attendance record in the
        zone of the working hours first (hr_attendance.py:90, _compute_date
        through _get_tz), but cuts the days of its overtime, and reads the
        hours a day is worth, in the person's own zone (hr_attendance.py:686,
        _get_localized_times, whose version.tz is the employee's;
        hr_employee.py:1792, _get_expected_attendances). Odoo 20 settles it
        on the person's own zone everywhere - working hours lose their zone
        (odoo20 hr/models/hr_employee.py:1991, _get_tz). Every daily figure
        of the set reads the day that way.
        """
        self.ensure_one()
        return self.tz or 'UTC'

    def _local_day(self, moment):
        """The day of this person's calendar a moment falls on.

        Every daily figure of the set - the day a stay belongs to, the day a
        rebuild clears, the day a holiday falls on - asks this one question,
        in this person's own zone (_local_tz). A stay that begins at 00:30 in
        Sofia is 21:30 UTC of the day before; read off the stored moment
        directly, it would be filed under a day the person never worked.

        :param moment: naive UTC datetime, as stored in the database
        :return: date
        """
        self.ensure_one()
        return utc.localize(moment).astimezone(timezone(self._local_tz())).date()

    def _department_at(self, moment):
        """The department the person was in at this moment, by the day it was
        where the person works.

        For what keeps the department of its own time - a passage, a change of
        the vending balance - also when it is reported after a move.

        :param self: one employee, or none: then no department
        :param moment: datetime in UTC; empty means now
        """
        if not self:
            return self.env['hr.department']
        self.ensure_one()
        return self._get_version(self._local_day(moment or fields.Datetime.now())).department_id

    @api.private
    def log_person_out(self):
        """End the sessions of the person in Odoo, as "Log out from all
        devices" of the user does."""
        # sudo: whoever opened the door may not see the devices of others.
        for user in self.sudo().user_id:
            user._action_revoke_all_devices()
