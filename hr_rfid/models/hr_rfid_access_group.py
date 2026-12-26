# -*- coding: utf-8 -*-
from collections import Counter

from dateutil.relativedelta import relativedelta

from odoo import api, fields, models, exceptions, _
from odoo.fields import Domain
from odoo.tools import SQL
from ..controllers import polimex
import logging
import queue

from odoo.exceptions import ValidationError

from .each_by_itself import each_by_itself

_logger = logging.getLogger(__name__)


class HrRfidAccessGroup(models.Model):
    _name = 'hr.rfid.access.group'
    _inherit = ['mail.thread']
    _description = 'Access Group'
    # The AI connector may find access groups by their name.
    _mcp_search_by_name = True

    def access_group_generate_name(self):
        env = self.env['hr.rfid.access.group'].search([])

        if len(env) == 0:
            return _('Access Group 1')
        else:
            return _('Access Group ') + str(env[-1].id + 1)

    name = fields.Char(
        string='Name',
        help='A descriptive name for this access group. This helps you identify and organize different access permissions across your organization. For example: "Office Hours Access", "24/7 Security Access", or "Warehouse Weekend Access".',
        default=access_group_generate_name,
        tracking=True,
    )
    company_id = fields.Many2one('res.company',
                                 string='Company',
                                 help='The company this access group belongs to. In multi-company environments, access groups are separated by company for security. Users from one company cannot use access groups from another company.',
                                 default=lambda self: self.env.company)

    delay_between_events = fields.Integer(
        help="Anti-passback feature: Sets the minimum time (in seconds) that must pass between card uses on any door in this group. This prevents rapid re-entry and card sharing. For example, setting 60 means users must wait at least 1 minute before using their card again. Set to 0 to disable this feature. Note: This only works with controllers that have External DB enabled.",
        default=0
    )

    employee_ids = fields.One2many(
        'hr.rfid.access.group.employee.rel',
        'access_group_id',
        string='Users',
        help='Employees who are directly assigned to this access group. Each employee can have multiple access groups with different activation dates and expiration times. Access rights are automatically synchronized with the employee\'s RFID cards.',
    )

    contact_ids = fields.One2many(
        'hr.rfid.access.group.contact.rel',
        'access_group_id',
        string='Contacts',
        help='External contacts (visitors, contractors, service providers) who are assigned to this access group. Like employees, contacts can have time-limited access with specific activation and expiration dates. Perfect for managing temporary access for non-employees.'
    )

    door_ids = fields.One2many(
        'hr.rfid.access.group.door.rel',
        'access_group_id',
        string='Doors',
        help='The physical doors that members of this access group can open. Each door can have its own time schedule (e.g., business hours only) and alarm rights. Use the "Add Doors" button to assign doors to this group.',
    )

    default_department_ids = fields.One2many(
        'hr.department',
        'hr_rfid_default_access_group',
        string='Department (Default)',
        help='Departments where this access group is automatically assigned to all employees. When a new employee joins these departments, they automatically receive this access group. This is useful for standard access rights like "All employees can access main entrance during office hours".',
    )

    department_ids = fields.Many2many(
        'hr.department',
        string='Departments',
        help='Departments that can optionally use this access group. While not automatically assigned, employees in these departments can be manually given this access group. Useful for special permissions like "IT department can optionally have server room access".',
    )

    inherited_ids = fields.Many2many(
        comodel_name='hr.rfid.access.group',
        relation='access_group_inheritance',
        column1='inheritor',
        column2='inherited',
        string='Inherited access groups',
        help='Other access groups whose permissions are included in this group. This creates a hierarchy where this group automatically includes all doors from inherited groups. For example, "Manager Access" might inherit from "Employee Access" to include all employee doors plus additional manager-only doors.',
    )

    inheritor_ids = fields.Many2many(
        comodel_name='hr.rfid.access.group',
        relation='access_group_inheritance',
        column1='inherited',
        column2='inheritor',
        string='Inheritors',
        help='Access groups that inherit permissions from this group. Changes to this group\'s doors will automatically affect all inheritor groups. This shows which higher-level groups depend on this one.',
    )

    all_door_ids = fields.Many2many(
        'hr.rfid.access.group.door.rel',
        string='All doors',
        help='Complete list of doors accessible with this group, including both directly assigned doors and doors inherited from other access groups. This gives you a full overview of what areas users in this group can access.',
        compute='_compute_all_doors',
    )

    all_employee_ids = fields.Many2many(
        'hr.rfid.access.group.employee.rel',
        string='All employees',
        help='Complete list of employees who have access to this group\'s doors, including both directly assigned employees and those who have this access through inheritor groups. This helps you see everyone who would be affected by changes to this group.',
        compute='_compute_all_employees',
    )

    all_contact_ids = fields.Many2many(
        'hr.rfid.access.group.contact.rel',
        string='All contacts',
        help='Complete list of external contacts who have access to this group\'s doors, including both directly assigned contacts and those who have this access through inheritor groups. Useful for auditing who has access to specific areas.',
        compute='_compute_all_contacts',
    )

    door_count = fields.Integer(
        string='Number of Doors',
        compute='_compute_card_counts',
        help='How many doors the group opens in all: its own and those of the '
             'groups it inherits, e.g. 3 own + 5 inherited = 8.',
    )
    employee_count = fields.Integer(
        string='Number of Employees',
        compute='_compute_card_counts',
        help='How many employees are given this group directly, e.g. 12.',
    )
    contact_count = fields.Integer(
        string='Number of Contacts',
        compute='_compute_card_counts',
        help='How many contacts (visitors, contractors) are given this group '
             'directly, e.g. 4.',
    )

    @api.depends('door_ids', 'inherited_ids', 'employee_ids', 'contact_ids')
    def _compute_card_counts(self):
        for acc_gr in self:
            acc_gr.door_count = len(acc_gr.all_door_ids.mapped('door_id'))
            acc_gr.employee_count = len(acc_gr.employee_ids.mapped('employee_id'))
            acc_gr.contact_count = len(acc_gr.contact_ids.mapped('contact_id'))

    def _calc_last_user_event_in_ag(self, partner_id=None, employee_id=None):
        last_event = self.env['hr.rfid.event.user']
        for ag in self:
            # 0 = feature disabled, as the field's help promises. Without this
            # guard a granted event in the same second still matched
            # (event_time >= now() - 0) and blocked rapid consecutive swipes.
            if not ag.delay_between_events:
                continue
            ag_last_event = self.env['hr.rfid.event.user'].last_event(ag.all_door_ids.mapped('door_id'), partner_id,
                                                                      employee_id, event_action=1)
            if ag_last_event and (ag_last_event.event_time >= (
                    fields.Datetime.now() + relativedelta(seconds=-1 * ag.delay_between_events))):
                last_event += ag_last_event
        return last_event

    @api.model
    def _check_the_doors_of(self, person):
        """Object to a door this one person holds through two access groups.

        Only the groups of ``person`` are looked at. Saving a person asks
        about that person: what somebody else in the same groups holds is not
        a reason to refuse them (it used to be - a colleague, even an archived
        one, who held a door twice kept every newcomer out of the group).

        :param person: one hr.employee or one res.partner
        :return: the objection as text, or '' when there is none
        :raise ValidationError: when the installation refuses a door held twice
        """
        groups = person.hr_rfid_access_group_ids.mapped('access_group_id')
        doors = []
        for ag in groups:
            doors += ag.all_door_ids.mapped('door_id')
        duplicates = [door for door, count in Counter(doors).items() if count > 1]
        if not duplicates:
            return ''
        # The groups are named: a door may reach a group through a group it
        # inherits, and then it is not in the group's own list of doors.
        through = groups.filtered(
            lambda ag: any(door in duplicates for door in ag.all_door_ids.mapped('door_id')))
        message = self.env._(
            '%(person)s would hold the door "%(doors)s" through more than one '
            'access group (%(groups)s), counting the groups they inherit. A '
            'door may reach a person through one access group only.',
            person=person.name,
            doors=', '.join(d.name for d in duplicates),
            groups=', '.join(through.mapped('name')),
        )
        if self.env['ir.config_parameter'].sudo().get_param('hr_rfid.raise_if_duplicate_doors') in ['true',
                                                                                                    'True',
                                                                                                    '1']:
            raise exceptions.ValidationError(message)
        _logger.error('%s', message)
        return message + '\n'

    def check_doors(self):
        """Look at everybody in these groups: who holds a door twice.

        This is the question of a GROUP - asked when its doors change and from
        its "check" action. A person being saved is checked alone, with
        ``_check_the_doors_of``.
        """
        errors = ''
        for g in self:
            for p in g.all_contact_ids.mapped('contact_id'):
                errors += self._check_the_doors_of(p)
            for p in g.all_employee_ids.mapped('employee_id'):
                errors += self._check_the_doors_of(p)
        return {
            "type": "ir.actions.client",
            "tag": "display_notification",
            "params": {
                "message": _(
                    errors or "No found any door duplicates in the access groups."
                ),
                "type": "warning" if errors else "success",
                "sticky": False if errors else True,
            },
        }

    def add_doors(self, door_ids, time_schedule=None, alarm_rights=False):
        self.ensure_one()
        if time_schedule is None:
            # The working time belongs to the group's company (or the door's,
            # for a company-less group). An unfiltered search returns whichever
            # tenant's schedule sorts first, so on a multi-company database the
            # rights of one company were written with another company's working
            # hours. Global schedules (no company) stay eligible - they apply
            # everywhere by design.
            company = self.company_id or door_ids[:1].company_id or self.env.company
            time_schedule = self.env['hr.rfid.time.schedule']._default_for_company(
                company)

        for door in door_ids:
            res = self.env['hr.rfid.access.group.door.rel'].search([
                ('access_group_id', '=', self.id),
                ('door_id', '=', door.id)
            ])
            if len(res) == 1:
                if res.time_schedule_id != time_schedule:
                    res.time_schedule_id = time_schedule
                if res.alarm_rights != alarm_rights:
                    res.alarm_rights = alarm_rights
            else:
                # if controller is of type iCON130 or iCON180
                if door.controller_id.hw_version in ['17', '10'] and time_schedule.number > 3:
                    raise exceptions.ValidationError(_('Door %s can only use the first 3 time schedules') %
                                                     door.name)
                self.env['hr.rfid.access.group.door.rel'].create([{
                    'access_group_id': self.id,
                    'door_id': door.id,
                    'time_schedule_id': time_schedule.id,
                    'alarm_rights': alarm_rights,
                }])
        self.check_for_ts_inconsistencies()
        self.check_doors()

    def del_doors(self, door_ids):
        rel_env = self.env['hr.rfid.access.group.door.rel']
        for door in door_ids:
            rel_env.search([
                ('access_group_id', '=', self.id),
                ('door_id', '=', door.id)
            ]).unlink()

    def get_all_doors(self):
        return self.mapped('all_door_ids').mapped('door_id')

    def get_all_employees(self):
        return self.mapped('all_employee_ids').mapped('employee_id')

    def get_all_contacts(self):
        return self.mapped('all_contact_ids').mapped('contact_id')

    @api.constrains('door_ids')
    def door_ids_constrains(self):
        for acc_gr in self:
            door_id_list = []
            for rel in acc_gr.door_ids:
                if rel.door_id.id in door_id_list:
                    raise exceptions.ValidationError('Cannot link access group to a door '
                                                     'it is already linked to.')

            relay_doors = dict()
            for rel in acc_gr.all_door_ids:
                ctrl = rel.door_id.controller_id
                if ctrl.is_relay_ctrl():
                    if ctrl in relay_doors and relay_doors.get(ctrl, False) and rel.door_id.card_type in relay_doors[
                        ctrl].mapped(
                        'card_type') and ctrl.mode == 3:
                        raise exceptions.ValidationError(
                            _('Doors "%s" and "%s" both belong to a controller that cannot give access to multiple doors with same card type in a group.')
                            % (','.join(relay_doors[ctrl].mapped('name')), rel.door_id.name)
                        )
                    if not relay_doors.get(ctrl, False):
                        relay_doors[ctrl] = self.env['hr.rfid.door'].browse([rel.door_id.id])
                    else:
                        relay_doors[ctrl] = self.env['hr.rfid.door'].browse(
                            relay_doors[ctrl].mapped('id') + [rel.door_id.id])

                door_id_list.append(rel.door_id.id)

    @api.depends('door_ids', 'inherited_ids')
    def _compute_all_doors(self):
        for acc_gr in self:
            door_ids = set()
            self.env['hr.rfid.access.group']._check_all_doors_rec(door_ids, [], acc_gr)
            acc_gr.all_door_ids = self.env['hr.rfid.access.group.door.rel'].browse(list(door_ids))

    @api.depends('employee_ids', 'inheritor_ids')
    def _compute_all_employees(self):
        for acc_gr in self:
            employee_ids = set()
            self.env['hr.rfid.access.group']._check_all_employees_rec(employee_ids, [], acc_gr)
            acc_gr.all_employee_ids = self.env['hr.rfid.access.group.employee.rel'].browse(list(employee_ids))

    @api.depends('contact_ids', 'inheritor_ids')
    def _compute_all_contacts(self):
        for acc_gr in self:
            contact_ids = set()
            self.env['hr.rfid.access.group']._check_all_contacts_rec(contact_ids, [], acc_gr)
            acc_gr.all_contact_ids = self.env['hr.rfid.access.group.contact.rel'].browse(list(contact_ids))

    @api.model
    def _check_all_doors_rec(self,door_ids: set, checked_ids: list, acc_gr):
        if acc_gr.id in checked_ids:
            return
        checked_ids.append(acc_gr.id)
        for door in acc_gr.door_ids:
            door_ids.add(door.id)
        for rec_gr in acc_gr.inherited_ids:
            self.env['hr.rfid.access.group']._check_all_doors_rec(door_ids, checked_ids, rec_gr)

    @api.model
    def _check_all_employees_rec(self, emp_ids: set, checked_ids: list, acc_gr):
        if acc_gr.id in checked_ids:
            return
        checked_ids.append(acc_gr.id)
        for employee in acc_gr.employee_ids:
            emp_ids.add(employee.id)
        for rec_gr in acc_gr.inheritor_ids:
            self.env['hr.rfid.access.group']._check_all_employees_rec(emp_ids, checked_ids, rec_gr)

    @api.model
    def _check_all_contacts_rec(self, contact_ids: set, checked_ids: list, acc_gr):
        if acc_gr.id in checked_ids:
            return
        checked_ids.append(acc_gr.id)
        for contact in acc_gr.contact_ids:
            contact_ids.add(contact.id)
        for rec_gr in acc_gr.inheritor_ids:
            self.env['hr.rfid.access.group']._check_all_contacts_rec(contact_ids, checked_ids, rec_gr)

    def check_for_ts_inconsistencies(self):
        def get_highest_acc_grs(_gr):
            if len(_gr.inheritor_ids) == 0:
                return _gr

            _hg = self.env['hr.rfid.access.group']
            for _acc_gr in _gr.inheritor_ids:
                if len(_acc_gr.inheritor_ids) == 0:
                    _hg += _acc_gr
                else:
                    _hg += get_highest_acc_grs(_acc_gr)
            return _hg

        def check_tses(_gr1, _gr2):
            _doors1 = _gr1.door_ids
            _doors2 = _gr2.door_ids
            _door_rel_env = self.env['hr.rfid.access.group.door.rel']
            _door_rel_env.check_for_ts_inconsistencies(_doors1, _doors2)

        def iterate_acc_grs(_gr, _checked_groups):
            for _gr2 in _gr.inherited_ids:
                if _gr2 in _checked_groups:
                    continue
                _checked_groups.append(_gr2)
                check_tses(_gr, _gr2)
                iterate_acc_grs(_gr2, _checked_groups)

        highest_groups = get_highest_acc_grs(self)
        for acc_gr in highest_groups:
            iterate_acc_grs(acc_gr, [])
        employees = self.all_employee_ids.mapped('employee_id')
        contacts = self.all_contact_ids.mapped('contact_id')
        employees.mapped(lambda r: r.check_for_ts_inconsistencies())
        contacts.mapped(lambda r: r.check_for_ts_inconsistencies())

    @api.constrains('inherited_ids')
    def _check_inherited_ids(self):
        env = self.env['hr.rfid.access.group']
        for acc_gr in self:
            group_order = []
            ret = self.env['hr.rfid.access.group']._check_inherited_ids_rec(acc_gr, [], group_order)
            if ret is True:
                err2 = ''
                for acc_gr_id in group_order:
                    acc_gr = env.browse(acc_gr_id)
                    err2 += '\n-> '
                    err2 += acc_gr.name
                err = _('Circular reference found in the inherited access groups: %s') % err2
                raise exceptions.ValidationError(err)

            acc_gr.check_for_ts_inconsistencies()

    @api.model
    def _check_inherited_ids_rec(self, acc_gr, visited_groups: list, group_order: list, orig_id=None):
        group_order.append(acc_gr.id)
        if acc_gr.id == orig_id:
            return True
        if orig_id is None:
            orig_id = acc_gr.id

        if acc_gr.id in visited_groups:
            return False

        visited_groups.append(acc_gr.id)

        for inh_gr in acc_gr.inherited_ids:
            res = self.env['hr.rfid.access.group']._check_inherited_ids_rec(inh_gr, visited_groups,
                                                             group_order, orig_id)
            if res is True:
                return True

        group_order.pop()
        return False

    def _create_add_door_commands(self, doors):
        card_rel_env = self.env['hr.rfid.card.door.rel']
        employees = self.all_employee_ids._filter_active().mapped('employee_id')
        contacts = self.all_contact_ids._filter_active().mapped('contact_id')
        cards = employees.mapped('hr_rfid_card_ids') + contacts.mapped('hr_rfid_card_ids')
        for door in doors:
            for card in cards:
                card_rel_env.check_relevance_fast(card, door)

    def _create_remove_door_commands(self, doors):
        card_rel_env = self.env['hr.rfid.card.door.rel']
        employees = self.all_employee_ids.mapped('employee_id')
        contacts = self.all_contact_ids.mapped('contact_id')
        cards = employees.mapped('hr_rfid_card_ids') + contacts.mapped('hr_rfid_card_ids')
        for door in doors:
            for card in cards:
                card_rel_env.check_relevance_slow(card, door)

    def write(self, vals):
        for acc_gr in self:
            old_doors = self.all_door_ids.mapped('door_id')

            super(HrRfidAccessGroup, acc_gr).write(vals)

            new_doors = self.all_door_ids.mapped('door_id')

            added_doors = new_doors - old_doors
            removed_doors = old_doors - new_doors

            env = self.env['hr.rfid.access.group']
            completed_groups = []
            acc_gr_to_complete = queue.Queue()
            acc_gr_to_complete.put(acc_gr.id)

            while not acc_gr_to_complete.empty():
                inh_id = acc_gr_to_complete.get()
                if inh_id in completed_groups:
                    continue
                completed_groups.append(inh_id)
                inh = env.browse(inh_id)
                inh._create_add_door_commands(added_doors)
                inh._create_remove_door_commands(removed_doors)

                for upper_inh in inh.inheritor_ids:
                    acc_gr_to_complete.put(upper_inh.id)

        return True

    # TODO Need to review and delete this
    def unlink(self):
        for acc_gr in self:
            acc_gr.door_ids.unlink()  # Unlinks the relations
            acc_gr.employee_ids.unlink()  # Unlinks the relations
            acc_gr.contact_ids.unlink()  # Unlinks the relations
        return super().unlink()


class HrRfidAccessGroupDoorRel(models.Model):
    _name = 'hr.rfid.access.group.door.rel'
    _description = 'Relation between access groups and doors'

    def _get_cur_access_group_id(self):
        return self.env['hr.rfid.access.group'].browse(self.env.context.get('active_id'))

    def _get_cur_door_id(self):
        return self.env.context.get('door_id', None)

    access_group_id = fields.Many2one(
        'hr.rfid.access.group',
        string='Access Group',
        help='The access group that defines which doors can be accessed. This links doors to users through a flexible permission system.',
        default=_get_cur_access_group_id,
        ondelete='cascade',
        required=True,
    )

    door_id = fields.Many2one(
        'hr.rfid.door',
        string='Door',
        help='The physical door or access point that members of this access group can open. Each door is connected to an RFID controller.',
        default=_get_cur_door_id,
        required=True,
        ondelete='cascade',
    )
    card_type = fields.Many2one(
        comodel_name='hr.rfid.card.type',
        help='The type of RFID card required for this door (automatically determined by the door configuration). Different doors may require different card technologies.',
        related='door_id.card_type'
    )

    time_schedule_id = fields.Many2one(
        'hr.rfid.time.schedule',
        string='Time schedule',
        help='Defines when this door can be accessed by this group. For example: "Monday-Friday 8AM-6PM" or "24/7 Access". Different doors in the same group can have different schedules.',
        default=lambda self: self.env['hr.rfid.time.schedule']._default_for_company().id,
        required=True,
        ondelete='cascade',
    )
    alarm_rights = fields.Boolean(
        help='Allow users in this group to arm/disarm the door\'s alarm system. This is typically given to security personnel or managers who need to activate/deactivate security systems.',
        default=False,
        required=True
    )

    @api.constrains('access_group_id', 'door_id', 'time_schedule_id')
    def _check_shared_module_grant(self):
        """A company the module is shared with may include its doors in its
        own access groups, but only with the unrestricted schedule: the
        controller's schedule slots belong to the owner company, and writing a
        foreign schedule into a slot would overwrite the owner's programming."""
        for rel in self:
            ag_company = rel.access_group_id.company_id
            door_company = rel.door_id.company_id
            if not ag_company or not door_company or ag_company == door_company:
                continue
            # sudo: the M2M read is filtered by the reader's company visibility.
            if ag_company not in rel.door_id._module_of_the_door().sudo().shared_company_ids:
                raise exceptions.ValidationError(self.env._(
                    'The door "%(door)s" belongs to another company and its module '
                    'is not shared with yours.', door=rel.door_id.name))
            if rel.time_schedule_id.number != 0:
                raise exceptions.ValidationError(self.env._(
                    'On a shared module your access group can only use the '
                    'unrestricted (24/7) schedule for now. Time-limited access on '
                    'shared modules is set up by the owner company.'))

    @api.constrains('door_id', 'time_schedule_id')
    def _check_schedule_fits_the_controller(self):
        """A schedule the controller cannot hold is refused here, not at the door.

        iCON130 and iCON180 keep schedules 0-3 for a card and refuse the whole
        card write above that, so every card of the group would silently stay
        off the controller. The person choosing the schedule is told which
        numbers the door takes.

        A firmware build known to take a schedule and then read it wrongly
        (hr.rfid.ctrl._misreads_card_schedule) is given only what it reads
        right: a low number, and the same one for the controller's two doors.
        """
        for rel in self:
            controller = rel.door_id.controller_id
            if not controller:
                continue
            # What a transfer brings is what the site already has: it is held
            # to what the controller can hold at all. A new choice is held to
            # what works there; a firmware with a lower limit says its own below.
            holds = (controller._card_schedule_max()
                     if self._brought_across() or controller._misreads_card_schedule()
                     else controller._working_card_schedule_max())
            number = rel.time_schedule_id.number
            if holds is not None and number > holds:
                raise exceptions.ValidationError(self.env._(
                    'The door "%(door)s" is on a %(model)s controller, which takes '
                    'time schedules numbered 0 to %(highest)d for a card. '
                    '"%(schedule)s" is number %(number)d: choose a schedule with a '
                    'lower number for this door.',
                    door=rel.door_id.name,
                    model=controller._model_name(),
                    highest=holds,
                    schedule=rel.time_schedule_id.name,
                    number=number))
            if self._brought_across():
                # The rules about a firmware build are for a new choice too.
                continue
            if (controller._misreads_card_schedule()
                    and number > polimex.CARD_SCHEDULE_MISREAD_MAX):
                # The controller takes the card and then lets it in out of
                # hours, so the reason given is the firmware, not the model.
                raise exceptions.ValidationError(self.env._(
                    'The door "%(door)s" is on a %(model)s controller with '
                    'firmware %(version)s, which reads a card\'s time '
                    'schedule right only for numbers 0 to %(highest)d. '
                    '"%(schedule)s" is number %(number)d: choose a schedule '
                    'with a lower number for this door.',
                    door=rel.door_id.name,
                    model=controller._model_name(),
                    version=controller._firmware_version_name(),
                    highest=polimex.CARD_SCHEDULE_MISREAD_MAX,
                    schedule=rel.time_schedule_id.name,
                    number=number))
            if controller._misreads_card_schedule():
                for other in rel._on_the_same_cards():
                    self._refuse_two_schedules_on_one_reader(rel, other)

    def _brought_across(self):
        """Data being transferred from another system or read from the hardware.

        The same mark that keeps commands from going out during a transfer
        (hr.rfid.door.write). Such data describe a site as it is: refusing
        them would stop the transfer on a setting nobody is choosing now.
        """
        return bool(self.env.context.get('no_hardware_commands'))

    def _on_the_same_cards(self):
        """The other door permissions that end up on the same cards as this one.

        Those of its own access group, and those of every group held by a
        person who holds this group: a card carries one schedule per reader,
        whichever group it came from.
        """
        self.ensure_one()
        group = self.access_group_id
        held_with = (
            group.all_employee_ids.employee_id.hr_rfid_access_group_ids.access_group_id
            | group.all_contact_ids.contact_id.hr_rfid_access_group_ids.access_group_id
        )
        return ((group | held_with).all_door_ids | group.door_ids) - self

    @api.model
    def _refuse_two_schedules_on_one_reader(self, rel, other):
        """Two doors of a controller that checks both against one schedule.

        A firmware build that checks the card at reader 2 against the schedule
        of reader 1 (hr.rfid.ctrl._misreads_card_schedule) lets the card
        through the second door by the hours of the first. The two doors are
        given the same schedule, or the choice is refused with the reason.

        Asked in one place only: where somebody sets up the door of an
        access group (_check_schedule_fits_the_controller). Never where a
        group is given to a person - a card issued at a reception, a service
        sold, an employee hired must not be stopped by what a firmware build
        does - and never where a membership is merely written (a visit is
        counted at every passage). A setting that is already there is left
        as it is.
        """
        controller = rel.door_id.controller_id
        if (
            not controller
            or not controller._misreads_card_schedule()
            or rel.door_id == other.door_id
            or other.door_id.controller_id != controller
            or rel.time_schedule_id == other.time_schedule_id
            or self._brought_across()
        ):
            return
        values = {
            'door': rel.door_id.name,
            'other_door': other.door_id.name,
            'model': controller._model_name(),
            'version': controller._firmware_version_name(),
            'group': rel.access_group_id.name,
        }
        if rel.access_group_id == other.access_group_id:
            raise exceptions.ValidationError(self.env._(
                'The doors "%(door)s" and "%(other_door)s" are on one %(model)s '
                'controller with firmware %(version)s, which checks a card at '
                'both doors against the time schedule of the first one. Give '
                'the two doors the same time schedule in the access group '
                '"%(group)s".', **values))
        raise exceptions.ValidationError(self.env._(
            'The doors "%(door)s" and "%(other_door)s" are on one %(model)s '
            'controller with firmware %(version)s, which checks a card at both '
            'doors against the time schedule of the first one. Give the two '
            'doors the same time schedule in the access groups "%(group)s" and '
            '"%(other_group)s".',
            other_group=other.access_group_id.name, **values))

    @api.model
    def check_for_ts_inconsistencies(self, rels1, rels2):
        for door_rel in rels1:
            for door_rel2 in rels2[:]:
                if door_rel.door_id == door_rel2.door_id:
                    if door_rel.time_schedule_id != door_rel2.time_schedule_id:
                        raise exceptions.ValidationError(
                            _('Time schedule does not match for door "%s" in access groups "%s" and "%s"')
                            % (door_rel.door_id.name, door_rel.access_group_id.name,
                               door_rel2.access_group_id.name))
                    rels2 -= door_rel2

    @api.model_create_multi
    def create(self, vals):
        card_door_rel_env = self.env['hr.rfid.card.door.rel']
        records = super().create(vals)
        records.mapped('access_group_id').door_ids_constrains()
        for rel in records:
            card_door_rel_env.update_door_rels(rel.door_id, rel.access_group_id)
            rel.door_id.controller_id.write_ts_id(rel.time_schedule_id)
        return records

    def write(self, vals):
        raise exceptions.ValidationError('Not permitted to write here (hr.rfid.access.group.door.rel)')

    def unlink(self):
        for rel in self:
            door_id = rel.door_id
            ts_id = rel.time_schedule_id
            cards = door_id.get_cards(access_groups=rel.access_group_id)
            super(HrRfidAccessGroupDoorRel, rel).unlink()
            door_id.controller_id.delete_ts_id(ts_id)
            for card, ts, alarm_right in cards:
                # NB: the third positional parameter of check_relevance_slow is
                # ts_id (an optimisation only) - passing alarm_right there made
                # the "This should never happen" guard fire whenever a card
                # kept access to the door through ANOTHER group.
                self.env['hr.rfid.card.door.rel'].check_relevance_slow(card, door_id)


def _check_overlap(ranges):
    # Sort the ranges based on start time
    # Replace False with datetime.now()
    modified_ranges = [(start, end if end is not False else fields.Datetime.now()) for (start, end) in ranges]
    sorted_ranges = sorted(modified_ranges, key=lambda x: x[0])

    # Iterate over the ranges and check for overlap
    for i in range(len(sorted_ranges) - 1):
        # If the end time of the current range is greater than the start time of the next range
        if sorted_ranges[i][1] > sorted_ranges[i + 1][0]:
            return True  # Overlap found

    return False  # No overlaps


class HrRfidAccessGroupRelations(models.AbstractModel):
    _name = 'hr.rfid.access.group.rel'
    _description = 'Relation between access groups and employees'

    state = fields.Boolean(
        string='Active',
        help='Indicates if this access group assignment is currently active. Automatically calculated based on activation date, expiration date, and visit limits.',
        default=False,
        compute='_compute_state',
        store=True,
    )
    internal_state = fields.Boolean(
        help='Internal field used to track state changes and trigger card updates. This is managed automatically by the system.',
        default=False
    )

    access_group_id = fields.Many2one(
        'hr.rfid.access.group',
        string='Access Group',
        help='The access group that provides door permissions to the employee or contact. Multiple groups can be assigned with different time periods.',
        ondelete='cascade',
        required=True,
        index=True,
    )
    activate_on = fields.Datetime(
        string='Activation Date',
        help='The date and time when this access group becomes active for the user. Access will not be granted before this date. Useful for scheduling future access or managing new employee start dates.',
        default=lambda self: fields.Datetime.now(),
        index=True,
    )

    expiration = fields.Datetime(
        string='Expiration Date',
        help='The date and time when this access group expires and access is revoked. Leave empty for permanent access. Perfect for temporary employees, contractors, or time-limited projects.',
        index=True,
    )

    visits_counting = fields.Boolean(
        string='Enable Visit Counting',
        help='Enable visit counting to limit the number of times this access can be used. Useful for single-use passes, limited service visits, or pay-per-entry scenarios.',
        default=False
    )
    permitted_visits = fields.Integer(
        string='Permitted Visits',
        help='Maximum number of visits allowed with this access group. After reaching this limit, access is automatically revoked. Set to 0 to allow unlimited visits. Example: Set to 10 for a 10-visit gym pass.',
        default=0
    )
    visits_counter = fields.Integer(
        string='Visit Counter',
        help='Current number of visits used. When this reaches the permitted visits limit, access is automatically disabled. This counter increases each time the user enters through any door in this group.',
        default=0
    )

    def _has_a_visit_limit(self):
        """Whether the visits of this relation can run out: they are counted,
        and the number permitted is not 0 (unlimited)."""
        self.ensure_one()
        return self.visits_counting and self.permitted_visits > 0

    def active_for_visits(self):
        """Whether every relation in ``self`` still grants access from the
        visits standpoint: no limit of visits, or visits remaining
        (``visits_counter < permitted_visits``).

        The visit clause of :meth:`_compute_state`. An empty recordset
        reports False - a sale without an access relation grants no access.
        """
        if not self:
            return False
        return all(
            not agr._has_a_visit_limit() or agr.visits_counter < agr.permitted_visits
            for agr in self
        )

    def _goes_on(self):
        """Those the person can still use: now, or from a later start."""
        now = fields.Datetime.now()
        return self.filtered(
            lambda agr: (not agr.expiration or agr.expiration > now) and agr.active_for_visits())

    def _deactivate(self):
        raise exceptions.ValidationError('Not implemented yet!')

    def _activate(self):
        raise exceptions.ValidationError('Not implemented yet!')

    def inc_visits(self):
        for s in self:
            s.visits_counter += 1

    def _active_state_change(self, new_state):
        for agr in self:
            if new_state:  # activating rights
                self._activate()
            else:  # de-activating rights
                self._deactivate()
            agr.internal_state = new_state

    @api.depends('activate_on', 'expiration', 'visits_counting', 'permitted_visits', 'visits_counter')
    def _compute_state(self):
        for agr in self:
            res = [agr.activate_on <= fields.Datetime.now()]
            if agr.expiration:
                res.append(agr.expiration >= fields.Datetime.now())
            res.append(agr.active_for_visits())
            if agr.internal_state != all(res):
                agr._active_state_change(all(res))
            agr.state = all(res)

    def _holder(self):
        """The person this access is given to."""
        raise NotImplementedError()

    @api.model
    def _gives_access(self, vals):
        """Whether these values may let the person in, so that all their groups
        are checked. The end of an access and a counted visit let nobody in:
        refused, they would keep the doors open."""
        return bool(vals.get('internal_state')
                    or vals.keys() - {'internal_state', 'state', 'visits_counter'})

    @api.model
    def _check_expirations(self):
        """Every minute: the accesses that end, then those that begin."""
        now = fields.Datetime.now()
        ends = Domain([('state', '=', True), ('expiration', '<', now)])
        begins = Domain([
            ('state', '=', False),
            ('activate_on', '<=', now),
            '|', ('expiration', '=', False), ('expiration', '>=', now),
        ]) & self._visits_left_domain()

        def told_on(rel):
            return rel._holder(), rel.access_group_id.name

        each_by_itself(
            self.search(ends), lambda rels: rels.filtered_domain(ends),
            lambda rel: rel._compute_state(), told_on)
        each_by_itself(
            self.search(begins), lambda rels: rels.filtered_domain(begins),
            lambda rel: rel._compute_state(), told_on)

    @api.model
    def _visits_left_domain(self):
        """Those whose visits are not used up (active_for_visits), asked of the
        database: a gym keeps years of used passes with no end date, and all of
        them were read every minute only to be left as they are."""
        def to_sql(model, alias, query):
            def value(field_name, default):
                return SQL('COALESCE(%s, %s)', model._field_to_sql(alias, field_name, query), default)

            permitted = value('permitted_visits', 0)
            return SQL(
                '(NOT %s OR %s <= 0 OR %s < %s)',
                value('visits_counting', False), permitted, value('visits_counter', 0), permitted)

        # A module may have one more reason to refuse (rfid_service_base).
        return Domain.custom(to_sql=to_sql, predicate=lambda rel: rel.active_for_visits())

    def filter_by_door(self, door_id, active_only=True):
        """The memberships that give ``door_id``, inherited doors included:
        a pass through a door that comes from an inherited group is still a
        visit of the membership that gave it."""
        return self.filtered(
            lambda agr: door_id in agr.access_group_id.all_door_ids.door_id and (not active_only or agr.state))

    def _filter_active(self, dt=None):
        """The memberships that give access at a moment: started, not expired
        and with visits left."""
        for_date = dt or fields.Datetime.now()
        return self.filtered(
            lambda agcr: agcr.activate_on <= for_date
            and (not agcr.expiration or agcr.expiration > for_date) and agcr.active_for_visits())

    def _filter_inactive(self):
        return self - self._filter_active()

    def ag_ready(self):
        res = []
        for ag in self:
            res.append(ag.activate_on and ag.activate_on <= fields.Datetime.now() or True)
            res.append(ag.expiration and ag.expiration > fields.Datetime.now() or True)
        return len(res) > 0 and all(res) or False

    def write(self, vals):
        super().write(vals)
        if set(vals.keys()).intersection(
                set(['activate_on', 'expiration', 'visits_counting', 'permitted_visits', 'visits_counter'])):
            self.mapped('state')


class HrRfidAccessGroupEmployeeRel(models.Model):
    _name = 'hr.rfid.access.group.employee.rel'
    _description = 'Relation between access groups and employees'
    _inherit = ['hr.rfid.access.group.rel']

    employee_id = fields.Many2one(
        'hr.employee',
        string='Employee',
        help='The employee who is assigned to this access group. Access rights are synchronized with all active RFID cards belonging to this employee.',
        required=True,
        index=True,
    )

    @api.constrains('access_group_id', 'employee_id', 'activate_on', 'expiration')
    def _check_constrains_contacts(self):
        employee_ids = self.mapped('employee_id')
        for p in employee_ids:
            p_rel_ids = self.search([('employee_id', '=', p.id)])
            for ag_id in p_rel_ids.mapped('access_group_id'):
                rel_ranges = [(rel.activate_on, rel.expiration) for rel in
                              p_rel_ids.filtered(lambda ag: ag.access_group_id == ag_id)]
                if _check_overlap(rel_ranges):
                    raise ValidationError(
                        _('Overlap found between access group(%s) active period ranges for (%s)', ag_id.name, p.name))

    def _holder(self):
        return self.employee_id

    def _deactivate(self):
        for rel in self:
            cards = rel.employee_id.hr_rfid_card_ids.filtered(lambda c: c.card_ready())
            # Skip doors still covered by other active access groups for this employee.
            other_active_doors = (
                rel.employee_id.hr_rfid_access_group_ids
                ._filter_active()
                .filtered(lambda r: r.id != rel.id)
                .mapped('access_group_id.all_door_ids.door_id')
            )
            doors = rel.access_group_id.all_door_ids.mapped('door_id') - other_active_doors
            if doors:
                self.env['hr.rfid.card.door.rel']._remove_cards(cards, doors)

    def _activate(self):
        for rel in self:
            cards = rel.employee_id.hr_rfid_card_ids.filtered(lambda c: c.card_ready())
            for card in cards:
                self.env['hr.rfid.card.door.rel'].update_card_rels(card, rel.access_group_id)

    @api.model_create_multi
    def create(self, vals_list):
        # card_door_rel_env = self.env['hr.rfid.card.door.rel']

        records = super().create(vals_list)
        records.mapped('employee_id').check_access_group()
        records.mapped('state')  # recalc new states

        return records

    def write(self, vals):
        if 'employee_id' in vals:
            raise exceptions.ValidationError('Cannot change the employee of the relation!')
        card_door_rel_env = self.env['hr.rfid.card.door.rel']
        for rel in self:
            old_acc_gr = rel.access_group_id
            super(HrRfidAccessGroupEmployeeRel, rel).write(vals)
            new_acc_gr = rel.access_group_id

            if rel._gives_access(vals):
                rel.employee_id.check_access_group()

            if new_acc_gr != old_acc_gr:
                # Potentially remove old rels
                cards = rel.employee_id.hr_rfid_card_ids
                doors = old_acc_gr.all_door_ids.mapped('door_id')
                for card in cards:
                    for door in doors:
                        card_door_rel_env.check_relevance_slow(card, door)

                # Potentially create new rels
                cards = rel.employee_id.hr_rfid_card_ids
                for card in cards:
                    card_door_rel_env.update_card_rels(card, new_acc_gr)

    def unlink(self):
        self._deactivate()
        super().unlink()


class HrRfidAccessGroupContactRel(models.Model):
    _name = 'hr.rfid.access.group.contact.rel'
    _description = 'Relation between access groups and contacts'
    _inherit = ['hr.rfid.access.group.rel']

    contact_id = fields.Many2one(
        'res.partner',
        string='Contact',
        help='The external contact (visitor, contractor, service provider) who is assigned to this access group. Access rights are synchronized with all active RFID cards belonging to this contact.',
        required=True,
        index=True,
    )

    @api.constrains('access_group_id', 'contact_id', 'activate_on', 'expiration')
    def _check_constrains_contacts(self):
        partner_ids = self.mapped('contact_id')
        for p in partner_ids:
            p_rel_ids = self.search([('contact_id', '=', p.id)])
            for ag_id in p_rel_ids.mapped('access_group_id'):
                rel_ranges = [(rel.activate_on, rel.expiration) for rel in
                              p_rel_ids.filtered(lambda ag: ag.access_group_id == ag_id) if rel.active_for_visits()]
                if _check_overlap(rel_ranges):
                    raise ValidationError(
                        _('Overlap found between access group(%s) active period ranges for (%s)', ag_id.name, p.name))

    def _holder(self):
        return self.contact_id

    def _deactivate(self):
        for rel in self:
            cards = rel.contact_id.hr_rfid_card_ids.filtered(lambda c: c.card_ready())
            # Skip doors still covered by other active access groups for this contact
            # to avoid losing card permission when an overlapping rel is in effect
            # (e.g. old monthly service expires exactly when next one activates).
            other_active_doors = (
                rel.contact_id.hr_rfid_access_group_ids
                ._filter_active()
                .filtered(lambda r: r.id != rel.id)
                .mapped('access_group_id.all_door_ids.door_id')
            )
            doors = rel.access_group_id.all_door_ids.mapped('door_id') - other_active_doors
            if doors:
                self.env['hr.rfid.card.door.rel']._remove_cards(cards, doors)

    def _activate(self):
        for rel in self:
            cards = rel.contact_id.hr_rfid_card_ids.filtered(lambda c: c.card_ready())
            for card in cards:
                self.env['hr.rfid.card.door.rel'].update_card_rels(card, rel.access_group_id)

    @api.model_create_multi
    def create(self, vals_list):
        records = super().create(vals_list)
        records.mapped('contact_id').check_access_group()
        records._compute_state()
        # records.mapped('state') # recalc new states
        # records._filter_active()._activate()

        return records

    def write(self, vals):
        if 'contact_id' in vals:
            raise exceptions.ValidationError('Cannot change the employee of the relation!')
        card_door_rel_env = self.env['hr.rfid.card.door.rel']
        for rel in self:
            old_acc_gr = rel.access_group_id
            super(HrRfidAccessGroupContactRel, rel).write(vals)
            new_acc_gr = rel.access_group_id

            if rel._gives_access(vals):
                rel.contact_id.check_access_group()

            if (new_acc_gr != old_acc_gr):
                # Potentially remove old rels
                cards = rel.contact_id.hr_rfid_card_ids
                doors = old_acc_gr.all_door_ids.mapped('door_id')
                for card in cards:
                    for door in doors:
                        card_door_rel_env.check_relevance_slow(card, door)

                # Potentially create new rels
                cards = rel.contact_id.hr_rfid_card_ids
                for card in cards:
                    card_door_rel_env.update_card_rels(card, new_acc_gr)

    def unlink(self):
        self._deactivate()
        super().unlink()


class HrRfidAccessGroupWizard(models.TransientModel):
    _name = 'hr.rfid.access.group.wizard'
    _description = 'Add or remove doors to the access group'

    def _default_acc_gr(self):
        return self.env['hr.rfid.access.group'].browse(self.env.context.get('active_ids'))

    def _default_acc_gr_doors(self):
        acc_gr = self._default_acc_gr()
        return acc_gr.door_ids.mapped('door_id')

    acc_gr_id = fields.Many2one(
        'hr.rfid.access.group',
        string='Access Group',
        help='The access group you are currently configuring. This field is automatically set based on the group you are editing.',
        required=True,
        default=_default_acc_gr,
    )

    door_ids = fields.Many2many(
        'hr.rfid.door',
        'my_door_ids',
        'wiz',
        'door',
        string='Doors',
        help='Select the doors you want to add to this access group. You can select multiple doors at once. Each door will be assigned with the time schedule and alarm rights specified below.',
        required=True,
    )

    acc_gr_doors = fields.Many2many(
        'hr.rfid.door',
        'custom_door_ids',
        'wiz',
        'door',
        string='All access group doors',
        help='This field stores the current doors in the access group, used internally to filter available doors.',
        default=_default_acc_gr_doors,
    )

    time_schedule_id = fields.Many2one(
        'hr.rfid.time.schedule',
        string='Time Schedule',
        help='Select when these doors can be accessed. This schedule will apply to all selected doors. Common schedules include "Business Hours", "24/7 Access", or custom schedules for specific needs.',
        required=True,
        default=lambda self: self.env['hr.rfid.time.schedule']._default_for_company().id,
    )

    alarm_rights = fields.Boolean(
        string='Grant Alarm Rights',
        help='Enable this to allow users to arm/disarm the alarm system on these doors. Typically given to security staff, managers, or the last person leaving the building.',
        default=False,
        required=True
    )

    def add_doors(self):
        self.acc_gr_id.add_doors(self.door_ids, self.time_schedule_id, self.alarm_rights)

    def del_doors(self):
        self.acc_gr_id.del_doors(self.door_ids)
