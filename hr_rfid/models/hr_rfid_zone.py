# -*- coding: utf-8 -*-
from dateutil.relativedelta import relativedelta

from odoo import api, fields, models, _
import logging

from ..controllers.polimex import RUN_AGAIN_ERRORS
from odoo.addons.hr_rfid.models.hr_rfid_event_user import HrRfidUserEvent

_logger = logging.getLogger(__name__)

# A passage this old when it reaches us did not come as it happened: a module
# in touch delivers within seconds, and the controllers' clocks are set from
# here on a schedule. Only such a passage can have been overtaken by a newer
# one (_passage_is_overtaken); a live one always moves the zone.
LATE_PASSAGE_AFTER_MINUTES = 10


class HrRfidZone(models.Model):
    _name = 'hr.rfid.zone'
    _description = 'Zone'
    # The AI connector may find zones by their name.
    _mcp_search_by_name = True
    _inherit = ['mail.thread']

    name = fields.Char(
        string='Zone Name',
        tracking=True,
        required=True,
        help="A descriptive name for this zone (e.g., 'Main Building', 'Production Area', 'Warehouse'). "
             "This helps organize your facility into logical areas for access control and tracking."
    )
    company_id = fields.Many2one('res.company',
                                 string='Company',
                                 default=lambda self: self.env.company,
                                 help="The company this zone belongs to. Zones are company-specific for multi-company setups.")

    anti_pass_back = fields.Boolean(
        string='Anti-Pass Back',
        help="Security feature that prevents tailgating and ensures accurate tracking. When enabled:\n"
             "• People can only enter if they're currently outside the zone\n"
             "• People can only exit if they're currently inside the zone\n"
             "• Prevents using the same card twice to enter without exiting first\n"
             "This helps maintain accurate occupancy counts and prevents unauthorized access.",
        tracking=True,
    )

    doors_without_anti_passback = fields.Char(
        compute='_compute_doors_without_anti_passback',
        help="The doors of the zone whose controllers cannot refuse a second entry. Computed from the "
             "type of the controller of each door, not stored.",
    )

    log_out_on_exit = fields.Boolean(
        string='Logout on Exit',
        help="Automatically log out employees from the system when they exit this zone. "
             "Useful for high-security areas where you want to ensure users are logged out "
             "when they physically leave the zone.",
        tracking=True,
    )

    door_ids = fields.Many2many(
        'hr.rfid.door',
        'hr_rfid_zone_door_rel',
        'zone_id',
        'door_id',
        string='Doors',
        help="Select all doors that define the boundaries of this zone. These are the entry/exit points "
             "that will track when people enter or leave the zone. The zone will monitor access events "
             "from all selected doors to maintain accurate occupancy.",
        tracking=True,
    )

    permitted_department_ids = fields.Many2many(
        'hr.department',
        string='Departments',
        help="The zone follows only employees of these departments. Leave empty to follow all departments. "
             "The doors still open for everyone whose access groups allow it.",
        tracking=True,
    )
    permitted_employee_category_ids = fields.Many2many(
        'hr.employee.category',
        string='Tags',
        help="The zone follows only employees with at least one of these tags. Leave empty to follow all employees. "
             "The doors still open for everyone whose access groups allow it.",
        tracking=True,
    )

    employee_ids = fields.Many2many(
        'hr.employee',
        string='Employees',
        help="Real-time list of employees currently present in this zone. This field is automatically "
             "updated when employees enter or exit through the zone's doors. Use this to monitor "
             "current occupancy and locate employees.",
    )

    contact_ids = fields.Many2many(
        'res.partner',
        string='Contacts',
        help="Real-time list of external contacts (visitors, contractors, vendors) currently in this zone. "
             "Automatically updated as contacts enter/exit. Useful for visitor tracking and emergency "
             "evacuation lists.",
    )

    notification_ids = fields.One2many(
        comodel_name='hr.rfid.notification',
        inverse_name='zone_id',
        string='Notifications',
        tracking=True,
        help="Messages sent automatically when a chosen event happens at a door of this zone: "
             "an access event of a person (for example access granted or denied) or a system event "
             "(for example a door forced open or a controller offline). Each message goes by system chat "
             "or email to the followers of the zone and to the people you add."
    )

    employee_count = fields.Integer(
        compute='_compute_counts',
        help="Current number of employees in this zone. Automatically calculated based on entry/exit events."
    )
    contact_count = fields.Integer(
        compute='_compute_counts',
        help="Current number of external contacts (visitors) in this zone. Automatically calculated."
    )

    def _check_employee_permit(self, employee_id, department=None):
        """Whether these zones follow the employee.

        :param department: the one they were in at the time asked about;
            without it, the one they are in now
        """
        res = []
        for z in self:
            if z.permitted_department_ids:
                if department:
                    # Archived since, it was one of theirs all the same.
                    res.append(department in z.with_context(active_test=False).permitted_department_ids)
                else:
                    res.append(employee_id.id in z.permitted_department_ids.member_ids.ids)
            if z.permitted_employee_category_ids:
                # res.append(set(employee_id.category_ids.ids) & set(z.permitted_employee_category_ids.ids) is not {})
                res.append(bool(set(employee_id.category_ids.ids) & set(z.permitted_employee_category_ids.ids)))
        if len(res) > 0:
            return all(res)
        else:
            return True

    def _that_follow(self, employee, department, moment=None):
        """Those of the zones that followed the employee at a passage.

        :param department: the one kept with the passage. Whoever changed
            their department since was followed by the zones of the one they
            were in then: those of the new one neither count what was before
            the change nor end its stays. Without it, the one they are in now
        :param moment: given with all the zones they passed through on a day,
            the time of one of the passages. Followed by none of these zones,
            the person may have been put in the wrong department and corrected
            since: then the one their file has for that day
        """
        followed = self.filtered(lambda zone: zone._check_employee_permit(employee, department))
        if not followed and moment and department:
            corrected = employee._department_at(moment)
            if corrected != department:
                followed = self.filtered(lambda zone: zone._check_employee_permit(employee, corrected))
        return followed

    @api.depends('employee_ids', 'contact_ids')
    def _compute_counts(self):
        for z in self:
            z.employee_count = len(z.employee_ids)
            z.contact_count = len(z.contact_ids)

    @api.private
    def person_went_through(self, event):
        person = event.employee_id or event.contact_id

        if not person:
            return

        is_employee = isinstance(person, type(self.env['hr.employee']))

        for zone in self:
            person_left = (is_employee and person in zone.employee_ids) \
                          or (not is_employee and person in zone.contact_ids)
            if person_left:
                zone.person_left(person, event)
            else:
                zone.person_entered(person, event)

    def _passage_is_overtaken(self, person, event):
        """Has this person passed a door of this zone AFTER the passage in hand?

        A module that was out of touch delivers its passages late, sometimes
        days late, and controllers do not deliver in step with one another. A
        passage that arrives after a newer one of the same person is history:
        it is recorded, and attendance is worked out from its own time. But
        where the person is NOW - who is in the zone, which way anti-passback
        lets their card go next - was settled by the newer passage, and the
        older one must not turn it back. It did: an entry two days old, sent
        in while the person was already out again, put them back in the zone
        and told the other doors of the zone to let that card out only.

        Two things keep a wrong clock from freezing a zone. Only a passage
        that reached us late is weighed at all, so what happens now always
        counts. And a "newer" passage stamped later than this server's own
        time is not believed: one controller with its clock ahead would
        otherwise overtake everything the person does until time catches up.

        :param event: the passage (hr.rfid.event.user); empty when the caller
                      acts on its own clock, which is never overtaken
        """
        self.ensure_one()
        if not event or not event.event_time:
            return False
        now = fields.Datetime.now()
        if event.event_time > now - relativedelta(minutes=LATE_PASSAGE_AFTER_MINUTES):
            return False
        whose = 'employee_id' if person._name == 'hr.employee' else 'contact_id'
        newer = self.env['hr.rfid.event.user'].sudo().search([
            (whose, '=', person.id),
            ('door_id', 'in', self.door_ids.ids),
            ('event_action', '=', '1'),
            ('event_time', '>', event.event_time),
            ('event_time', '<=', now),
        ], order='event_time desc', limit=1)
        if newer:
            _logger.info(
                'Zone %s: passage %s of %s (%s) arrived after the newer passage '
                '%s (%s); recorded, the zone is left as the newer one set it.',
                self.id, event.id, person.display_name, event.event_time,
                newer.id, newer.event_time)
        return bool(newer)

    @api.private
    def person_entered(self, person, event):
        is_employee = isinstance(person, type(self.env['hr.employee']))

        for zone in self:
            if is_employee and not zone._check_employee_permit(person):
                continue
            if zone._passage_is_overtaken(person, event):
                continue
            if (is_employee and person in zone.employee_ids) \
                    or (not is_employee and person in zone.contact_ids):
                continue

            if zone.anti_pass_back:
                zone._change_apb_state(person, event, enable_exiting=True)

            if is_employee:
                zone.employee_ids = zone.employee_ids + person
            else:
                zone.contact_ids = zone.contact_ids + person

    @api.private
    def person_left(self, person, event=None):
        is_employee = isinstance(person, type(self.env['hr.employee']))

        for zone in self:
            # Not asked whether the person may be here: the department or the
            # tag may have changed while inside, and who is inside can leave.
            if zone._passage_is_overtaken(person, event):
                continue
            if (is_employee and person not in zone.employee_ids) \
                    or (not is_employee and person not in zone.contact_ids):
                continue

            if event and zone.anti_pass_back or len(zone.door_ids.filtered("apb_mode")) > 0:
                zone._change_apb_state(person, event, enable_exiting=False)

            # Only who went out through a door: a person taken off the list by
            # hand, or by a stay settled for them, may be working in Odoo.
            if event and zone.log_out_on_exit:
                zone._log_person_out(person)

            if is_employee:
                zone.employee_ids = zone.employee_ids - person
            else:
                zone.contact_ids = zone.contact_ids - person

    def clear_employees(self):
        for zone in self:
            for emp in zone.employee_ids:
                zone.person_left(emp, self.env['hr.rfid.event.user'])
            # zone.employee_ids = self.env['hr.employee']

    def clear_contacts(self):
        for zone in self:
            for cont in zone.contact_ids:
                zone.person_left(cont, self.env['hr.rfid.event.user'])
            # zone.contact_ids = self.env['res.partner']

    def _change_apb_state(self, person, event=None, enable_exiting=True):
        for zone in self:
            if not event:
                doors = zone.door_ids.filtered(lambda d: d.apb_mode)
            else:
                doors = zone.door_ids.filtered(lambda d: d.apb_mode) - event.door_id

            for card in person.hr_rfid_card_ids:
                doors.change_apb_flag(card, enable_exiting)

    def _log_person_out(self, person):
        """End the person's sessions in Odoo. The passage counts whatever
        happens to them."""
        # Somebody else's pending write must fail here, not inside the guard.
        self.env.cr.flush()
        try:
            with self.env.cr.savepoint():
                person.log_person_out()
        except RUN_AGAIN_ERRORS:
            raise
        except Exception:  # pylint: disable=broad-except
            _logger.exception(
                '%s left zone %s and could not be logged out of Odoo.', person, self.id)

    def employee_in_current_zone(self):
        self.ensure_one()
        return {
            'name': _('Employees in {}').format(self.name),
            'view_mode': 'kanban,form',
            'res_model': 'hr.employee',
            'domain': [('id', 'in', [i.id for i in self.employee_ids])],
            'type': 'ir.actions.act_window',
            # 'help': _('''<p class="o_view_nocontent">
            #         Buy Odoo Enterprise now to get more providers.
            #     </p>'''),
        }

    def contact_in_current_zone(self):
        self.ensure_one()
        return {
            'name': _('Contacts in {}').format(self.name),
            'view_mode': 'kanban,form',
            'res_model': 'res.partner',
            'domain': [('id', 'in', [i.id for i in self.contact_ids])],
            'type': 'ir.actions.act_window',
            # 'help': _('''<p class="o_view_nocontent">
            #         Buy Odoo Enterprise now to get more providers.
            #     </p>'''),
        }

    def _add_and_fix(self, z):
        # Whoever is inside is inside, also when the person at the screen does
        # not see them: a module may be shared with another company.
        self, z = self.sudo(), z.sudo()
        employees_in_zone = self.env['hr.employee']
        for e in self.env['hr.employee'].search([('hr_rfid_card_ids', '!=', False)]):
            # _logger.info('Processing employee %s' % e.name)
            empl_zone_door_ids = e.get_doors() & z.door_ids
            if empl_zone_door_ids:
                e_event = self.env['hr.rfid.event.user'].search([
                    ('employee_id', '=', e.id),
                    ('door_id', 'in', empl_zone_door_ids.ids)
                ], limit=1)
                in_zone = e_event and e_event.reader_id.reader_type == '0'
                z._change_apb_state(person=e, enable_exiting=in_zone)
                if in_zone:
                    employees_in_zone += e
        z.employee_ids = employees_in_zone
        # Contacts
        contacts_in_zone = self.env['res.partner']
        for e in self.env['res.partner'].search([('hr_rfid_card_ids', '!=', False)]):
            # _logger.info('Processing partner %s' % e.name)
            contacts_zone_door_ids = e.get_doors() & z.door_ids
            if contacts_zone_door_ids:
                e_event = self.env['hr.rfid.event.user'].search([
                    ('contact_id', '=', e.id),
                    ('door_id', 'in', contacts_zone_door_ids.ids)
                ], limit=1)
                in_zone = e_event and e_event.reader_id.reader_type == '0'
                z._change_apb_state(person=e, enable_exiting=in_zone)
                if in_zone:
                    contacts_in_zone += e

        z.contact_ids = contacts_in_zone

    @api.depends('door_ids.anti_passback_offered')
    def _compute_doors_without_anti_passback(self):
        for zone in self:
            zone.doors_without_anti_passback = ', '.join(
                zone.door_ids.filtered(lambda door: not door.anti_passback_offered).mapped('display_name'))

    @api.model_create_multi
    def create(self, vals_list):
        # Not self: Duplicate calls this on the zone it copies.
        res = self.browse()
        for vals in vals_list:
            z = super().create(vals)
            if vals.get('anti_pass_back', False):
                z.door_ids.filtered('anti_passback_offered').apb_mode = True
                self._add_and_fix(z)
            res += z
        return res

    def write(self, vals):
        apb_changed = 'anti_pass_back' in vals
        doors_changed = 'door_ids' in vals
        res = []
        for z in self:
            old_door_ids = z.door_ids
            follow = apb_changed or (z.anti_pass_back and doors_changed)
            res.append(super(HrRfidZone, z).write(vals))
            if not follow:
                continue
            # Who is inside is worked out again below, for this zone only. As
            # the superuser: core leaves in the list whoever the person at the
            # screen does not see, and they would stay inside for ever.
            super(HrRfidZone, z.sudo()).write({'employee_ids': [(5, 0, 0)], 'contact_ids': [(5, 0, 0)]})

            if z.anti_pass_back:
                z.door_ids.filtered('anti_passback_offered').apb_mode = True
                (old_door_ids - z.door_ids)._leave_anti_passback()
                self._add_and_fix(z)
            else:
                (old_door_ids | z.door_ids)._leave_anti_passback()

        return all(res)

    def unlink(self):
        doors = self.filtered('anti_pass_back').door_ids
        res = super().unlink()
        doors._leave_anti_passback()
        return res

    def process_event(self, event):
        is_employee_event = isinstance(event, HrRfidUserEvent) and event.employee_id
        for zone in self:
            if zone.notification_ids and (
                    not is_employee_event or zone._check_employee_permit(event.employee_id)):
                zone.notification_ids.process_event(event)


class HrRfidZoneDoorsWizard(models.TransientModel):
    _name = 'hr.rfid.zone.doors.wiz'
    _description = 'Add or remove doors to the zone'

    def _default_zone(self):
        return self.env['hr.rfid.zone'].browse(self.env.context.get('active_ids'))

    zone_id = fields.Many2one(
        'hr.rfid.zone',
        string='Zone',
        required=True,
        default=_default_zone,
        help="The zone you are modifying. This field is read-only as you're working with the currently selected zone."
    )

    door_ids = fields.Many2many(
        'hr.rfid.door',
        string='Doors',
        help="Select doors to add or remove from this zone. These doors will serve as entry/exit points "
             "that track when people move in and out of the zone. Choose all doors that provide access "
             "to this physical area.",
        required=True,
    )

    def add_doors(self):
        self.ensure_one()
        self.zone_id.door_ids = self.zone_id.door_ids + self.door_ids

    def remove_doors(self):
        self.ensure_one()
        self.zone_id.door_ids = self.zone_id.door_ids - self.door_ids
