# -*- coding: utf-8 -*-
import itertools
from datetime import datetime

from odoo import _, api, exceptions, fields, models

from .cut_char import CutChar



def widened_period(old_start, old_end, start=None, end=None):
    """The period that holds both ``old_start``-``old_end`` and a new one.

    The earlier start and the later end; an empty end is no end at all, so
    it stays empty, and a value not given leaves the old one as it is. One that
    starts at the old end or later and is given no end has none: it is a new access.
    """
    # The API gives them as text.
    start, end = (fields.Datetime.to_datetime(moment) for moment in (start, end))
    starts = [moment for moment in (old_start, start) if moment]
    new_start = min(starts) if starts else False
    if not old_end:
        new_end = False
    elif end:
        new_end = max(old_end, end)
    elif start and start >= old_end:
        new_end = False
    else:
        new_end = old_end
    return new_start, new_end


def period_to_widen(existing, start=None, end=None):
    """Which of several periods of one access group a new grant widens.

    The one the grant falls in; else the nearest one before it, or the first
    after it. With no start: the one that gives access now; else the current one
    whose visits are used up; else the last one.
    """
    if len(existing) < 2:
        return existing
    now = fields.Datetime.now()
    start, end = (fields.Datetime.to_datetime(moment) for moment in (start, end))
    if start:
        within = existing.filtered(
            lambda ag: ag.activate_on <= (end or start) and (not ag.expiration or ag.expiration >= start))
        if not within:
            earlier = existing.filtered(lambda ag: ag.activate_on <= start)
            return earlier.sorted('activate_on')[-1:] or existing.sorted('activate_on')[:1]
        existing = within
    return existing._filter_active()[:1] or existing.filtered(
        lambda ag: ag.activate_on <= now and (not ag.expiration or ag.expiration >= now)
    )[:1] or existing.sorted('activate_on')[-1:]


class ResPartner(models.Model):
    _name = 'res.partner'
    _inherit = ['res.partner']

    company_id = fields.Many2one('res.company', default=lambda self: self._default_rfid_company())

    hr_rfid_pin_code = CutChar(
        string='RFID PIN Code',
        help='4-digit PIN code for secure door access. Use this along with an RFID card for '
             'high-security areas. Default "0000" means no PIN required - the card alone grants access. '
             'Change this to add an extra security layer.',
        size=4,
        default='0000',
        copy=False,
        tracking=True,
        groups="hr_rfid.hr_rfid_group_officer",
    )

    @api.model
    def _default_rfid_company(self):
        """A new contact belongs to the company it is created in. The address
        of a new company is the exception: core creates it without a company
        (res.company.create), and the new company's warehouse and other
        records refuse an address that belongs to another company."""
        if self.env.context.get('hr_rfid_new_company'):
            return False
        return self.env.company

    hr_rfid_access_group_ids = fields.One2many(
        'hr.rfid.access.group.contact.rel',
        'contact_id',
        string='Access Groups',
        help='Door access permissions for this contact. Each group defines which doors they can open '
             'and when (time schedules). Contacts can have multiple groups for different areas.',
        tracking=True,
        groups="hr_rfid.hr_rfid_group_officer"
    )

    hr_rfid_card_ids = fields.One2many(
        'hr.rfid.card',
        'contact_id',
        string='RFID Cards',
        context={'active_test': False},
        help='All RFID cards assigned to this contact. A person can have multiple cards '
             '(e.g., main card, backup card, temporary card). Inactive cards are also shown for history.',
        groups="hr_rfid.hr_rfid_group_officer"
    )

    hr_rfid_event_ids = fields.One2many(
        'hr.rfid.event.user',
        'contact_id',
        string='Access History',
        help='Complete history of door access attempts by this contact. '
             'Includes successful entries, denied access, and the reasons why.',
        groups="hr_rfid.hr_rfid_group_officer"
    )

    is_employee = fields.Boolean(
        compute='_compute_is_employee',
        help='Set when the contact is linked to at least one employee.')

    partner_event_count = fields.Integer(
        string='Total Events',
        help='Total number of access events recorded for this contact.',
        compute='_compute_partner_event_count',
        groups="hr_rfid.hr_rfid_group_officer"
    )
    partner_doors_count = fields.Integer(
        string='Accessible Doors',
        help='Number of doors this contact can currently access based on their access groups.',
        compute='_compute_partner_event_count',
        groups="hr_rfid.hr_rfid_group_officer"
    )

    def _compute_partner_event_count(self):
        for e in self:
            e.partner_event_count = self.env['hr.rfid.event.user'].search_count([('contact_id', '=', e.id)])
            e.partner_doors_count = len(e.get_doors())

    def _compute_is_employee(self):
        # empl_partners = self.env['resource.resource'].search([('user_id', '!=', False)]).mapped('user_id.partner_id.id')
        for p in self:
            # sudo: the count is a field of HR, and whoever opens a contact
            # needs only the answer. Core counts in the companies of the user.
            p.is_employee = p.sudo().employees_count != 0

    def button_partner_events(self):
        self.ensure_one()
        return {
            'name': _('Events for {}').format(self.name),
            'view_mode': 'list,form',
            'res_model': 'hr.rfid.event.user',
            'domain': [('contact_id', '=', self.id)],
            'type': 'ir.actions.act_window',
            'help': _('''<p class="o_view_nocontent">
                    No events for this partner.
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
                    No accessible doors for this partner.
                </p>'''),
        }

    def add_acc_gr(self, access_groups, expiration=None):
        """The twin of hr.employee.add_acc_gr: an expiration that is not given
        (None) keeps the end date already there, False removes it."""
        rel_env = self.env['hr.rfid.access.group.contact.rel']
        for cont in self:
            for acc_gr in access_groups:
                rel = rel_env.search([
                    ('contact_id', '=', cont.id),
                    ('access_group_id', '=', acc_gr.id),
                ])
                if rel:
                    if expiration is not None:
                        rel.expiration = expiration
                    continue
                cont.check_for_ts_inconsistencies_when_adding(acc_gr)
                creation_dict = {
                    'contact_id': cont.id,
                    'access_group_id': acc_gr.id,
                }
                if expiration is not None and expiration is not False:
                    creation_dict['expiration'] = str(expiration)
                rel_env.create(creation_dict)
                self.env['hr.rfid.access.group']._check_the_doors_of(cont)

    def remove_acc_gr(self, access_groups):
        rel_env = self.env['hr.rfid.access.group.contact.rel']
        rel_env.search([
            ('contact_id', 'in', self.ids),
            ('access_group_id', 'in', access_groups.ids)
        ]).unlink()

    def get_doors(self, excluding_acc_grs=None, including_acc_grs=None):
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
        # Every PAIR of the contact's access groups - the same shape as the
        # twin on hr.employee. Hand-written as two counters, the second group
        # was taken from the FIRST index, so every group was compared with
        # itself: the schedules always matched, the check never refused
        # anything, and a contact could hold one door on two different
        # schedules with nothing to say so.
        for acc_gr1, acc_gr2 in itertools.combinations(
                self.hr_rfid_access_group_ids.mapped('access_group_id'), 2):
            acc_gr_door_rel_env.check_for_ts_inconsistencies(
                acc_gr1.all_door_ids, acc_gr2.all_door_ids)

    @api.constrains('hr_rfid_access_group_ids')
    def check_access_group(self):
        for user in self:
            user.check_for_ts_inconsistencies()
            self.env['hr.rfid.access.group']._check_the_doors_of(user)
            doors = user.hr_rfid_access_group_ids.mapped('access_group_id').mapped('all_door_ids').mapped('door_id')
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
        for contact in self:
            pin = contact.hr_rfid_pin_code
            if not pin or len(pin) != 4:
                raise exceptions.ValidationError(self.env._('Pin code must have exactly 4 characters'))

            # If char is not a valid hex number, int(char, 16) will raise an error
            try:
                for char in str(pin):
                    int(char, 10)
            except ValueError:
                raise exceptions.ValidationError(self.env._('Invalid pin code, digits must be from 0 to 9')) from None

    def write(self, vals):
        # As with the employees: the cards follow whoever saves the contact.
        for contact in self:
            user = contact.sudo()
            old_pin_code = user.hr_rfid_pin_code[:]
            old_active = user.active
            super(ResPartner, contact).write(vals)

            if old_active != user.active:
                user.hr_rfid_card_ids._follow_the_owner(user.active)

            if old_pin_code != user.hr_rfid_pin_code:
                user.hr_rfid_card_ids.mapped('door_rel_ids').pin_code_changed()
        return True

    def unlink(self):
        # Before the cards: their commands may leave for the controllers at once
        self.check_access('unlink')
        for cont in self.sudo():
            cont.hr_rfid_card_ids.unlink()
            cont.hr_rfid_access_group_ids.unlink()
        return super(ResPartner, self).unlink()

    @api.private
    def log_person_out(self):
        """End the sessions of the contact in Odoo, as "Log out from all
        devices" of the user does. ``user_id`` is the salesperson; the
        contact's own user is among ``user_ids``."""
        # sudo: whoever opened the door may not see the devices of others.
        for user in self.sudo().user_ids:
            user._action_revoke_all_devices()

    def generate_random_barcode_card(self):
        self.ensure_one()
        new_card_hex, card_number = self.env['hr.rfid.card'].create_bc_card()
        self.write({
            'hr_rfid_card_ids': [(0, 0, {
                'number': card_number,
                'card_type': self.env.ref('hr_rfid.hr_rfid_card_type_barcode').id
            })]
        })

    @api.model
    def generate_partner(self, name, parent_id=None, card_number: str = None, unlink_card_if_exsist=True,
                         access_group_id=None):
        '''
        Require:
            name
        Optional:
            parent_id: int - res.partner.id
            card_number: str
            unlink_card_if_exsist:bool
            access_group_id: hr.rfid.access.group.id
        Context:
            activate_on: datetime
            deactivate_on: datetime
        '''
        partner_dict = {
            "name": name,
            "parent_id": parent_id or None,
        }
        if card_number is not None:
            card_number = ('0000000000' + card_number)[-10:]
            existing_card = self.env['hr.rfid.card'].with_context(active_test=False).search(
                [('number', '=', card_number)])
            existing_card._refuse_the_lost()
            if unlink_card_if_exsist:
                existing_card.unlink()
                existing_card = None
            if existing_card:
                partner_dict.update({
                    'hr_rfid_card_ids': [(4, existing_card.id, 0), (1, existing_card.id, {
                        # 'number': card_number,
                        'activate_on': self.env.context.get('activate_on') or fields.Datetime.now(),
                        'deactivate_on': self.env.context.get('deactivate_on') or fields.Datetime.now(),
                    })]})
            else:
                partner_dict.update({
                    'hr_rfid_card_ids': [(0, 0, {
                        'number': card_number,
                        'activate_on': self.env.context.get('activate_on') or fields.Datetime.now(),
                        'deactivate_on': self.env.context.get('deactivate_on') or fields.Datetime.now(),
                    })]})
        if access_group_id is not None:
            partner_dict.update({
                'hr_rfid_access_group_ids': [(0, 0, {
                    'access_group_id': access_group_id.id,
                    'activate_on': self.env.context.get('activate_on') or fields.Datetime.now(),
                    'expiration': self.env.context.get('deactivate_on') or fields.Datetime.now(),
                })]
            })
        partner_id = self.env['res.partner'].create(partner_dict)
        return partner_id

    def add_access_group(self, access_group_id, activate_on=None, expire_on=None, visits: int = 0):
        '''
        Adding access group
        '''
        no_visits = self.env._(
            'No visits would be left. To stop the access, end the access group of the person.')
        for p in self:
            if access_group_id in p.hr_rfid_access_group_ids.mapped('access_group_id.id'):
                existing = p.hr_rfid_access_group_ids.filtered(lambda ag: ag.access_group_id.id == access_group_id)
                existing = period_to_widen(existing, activate_on, expire_on)
                start, end = widened_period(
                    existing.activate_on, existing.expiration, activate_on, expire_on)
                vals = {'activate_on': start, 'expiration': end}
                # Who comes and goes with no limit keeps it so.
                if existing.visits_counting and existing.permitted_visits > 0:
                    permitted = existing.permitted_visits + visits
                    # 0 would permit any number of visits.
                    if permitted <= 0 or (visits < 0 and permitted <= existing.visits_counter):
                        raise exceptions.ValidationError(no_visits)
                    vals['permitted_visits'] = permitted
                existing.write(vals)

            else:
                if visits < 0:
                    raise exceptions.ValidationError(no_visits)
                p.write({'hr_rfid_access_group_ids': [(0, 0, {
                    'access_group_id': access_group_id,
                    'activate_on': activate_on or fields.Datetime.now(),
                    'expiration': expire_on or None,
                    'visits_counting': visits > 0,
                    'permitted_visits': visits
                })]})

    def add_card_number(self, card_number, activate_on=None, expire_on=None, card_input_type=None):
        for p in self:
            if card_number in p.hr_rfid_card_ids.mapped('number'):
                existing = p.hr_rfid_card_ids.filtered(lambda c: c.number == card_number)
                start, end = widened_period(
                    existing.activate_on, existing.deactivate_on, activate_on, expire_on)
                existing.write({
                    'activate_on': start,
                    'deactivate_on': end,
                    'card_input_type': card_input_type or self.env.company.card_input_type,
                })
            else:
                p.write({
                    'hr_rfid_card_ids': [(0, 0, {
                        'number': card_number,
                        'activate_on': activate_on or fields.Datetime.now(),
                        'deactivate_on': expire_on or None,
                        'card_input_type': card_input_type or self.env.company.card_input_type,
                    })]})

    def action_send_badge_email(self, template_xml_id=None):
        """ Open a window to compose an email, with the template - 'card_badge'
            message loaded by default
        """
        self.ensure_one()
        template = template_xml_id or self.env.ref('hr_rfid.card_barcode_mail_template_badge', raise_if_not_found=False)
        compose_form = self.env.ref('mail.email_compose_message_wizard_form')
        ctx = dict(
            default_model='res.partner',
            default_res_ids=self.ids,
            default_partner_ids=self.mapped('id'),
            default_use_template=bool(template),
            # default_template_id=template and template.id,
            default_composition_mode='comment',
            custom_layout="mail.mail_notification_light",
        )
        return {
            'name': _('Send Barcode card - Compose Email'),
            'type': 'ir.actions.act_window',
            'view_mode': 'form',
            'res_model': 'mail.compose.message',
            'views': [(compose_form.id, 'form')],
            'view_id': compose_form.id,
            'target': 'new',
            'context': ctx,
        }

    @api.model
    def decode_mrz(self, mrz_string):
        """What the machine readable zone of a personal document says.

        :param mrz_string: the lines of the zone, as a reader gives them: two
            of 44 characters (a passport) or three of 30 (an identity card)
        :return: dictionary with what is written in it
        :raises ValueError: when it is neither of the two, or a date is not one
        """
        lines = [line.strip() for line in mrz_string.strip().splitlines()]
        size = [len(line) for line in lines]
        if size == [44, 44]:
            names, number = lines[0][5:], lines[1][:10]
            birth, expiry = lines[1][13:20], lines[1][21:28]
            nationality, gender = lines[1][10:13], lines[1][20]
            personal, optional = lines[1][28:42], ''
        elif size == [30, 30, 30]:
            names, number = lines[2], lines[0][5:15]
            birth, expiry = lines[1][:7], lines[1][8:15]
            nationality, gender = lines[1][15:18], lines[1][7]
            personal, optional = lines[0][15:], lines[1][18:29]
        else:
            raise ValueError("Invalid MRZ format string")

        def read(text):
            return text.replace('<', ' ').strip()

        last_name, _separator, first_name = names.partition('<<')
        try:
            dob = datetime.strptime(birth[:6], '%y%m%d')
            expiry_date = datetime.strptime(expiry[:6], '%y%m%d')
        except ValueError:
            raise ValueError("Invalid MRZ date format")
        if expiry_date < datetime.now():
            raise ValueError("Expiry date has passed")
        if gender not in ('M', 'F', '<'):
            raise ValueError("Invalid gender")
        if not (read(lines[0][2:5]).isalpha() and read(nationality).isalpha()):
            raise ValueError("Invalid country code")
        if not read(number[:9]).isalnum():
            raise ValueError("Invalid document number")
        return {
            'document_type': lines[0][0],
            'country_code': read(lines[0][2:5]),
            'last_name': read(last_name),
            'first_name': read(first_name),
            'document_number': read(number[:9]),
            'dob': dob if dob <= datetime.now() else dob.replace(year=dob.year - 100),
            'expiry_date': expiry_date,
            'check_digit1': number[9],
            'check_digit2': birth[6],
            'check_digit3': expiry[6],
            'nationality': read(nationality),
            'gender': gender,
            'personal_id_number': read(personal),
            'optional_data': read(optional),
        }


class HrPartnerMassAccGrsWiz(models.TransientModel):
    _name = 'res.partner.mass.wiz'
    _description = 'Bulk Access Group Management for Contacts'

    def _get_partner_ids(self):
        return self.env['res.partner'].browse(self.env.context.get('active_ids'))

    partner_ids = fields.Many2many(
        comodel_name='res.partner',
        string='Selected Contacts',
        help='The contacts whose access permissions you want to modify.',
        required=True,
        default=_get_partner_ids,
    )
    remove_existing = fields.Boolean(
        string='Remove Existing Groups First',
        help='Check this to remove all current access groups before adding the new ones. '
             'Use with caution - this will revoke all existing access permissions.',
        default=False,
    )

    acc_gr_ids = fields.Many2many(
        'hr.rfid.access.group',
        string='Access Groups to Add',
        help='Select the access groups to grant to the selected contacts. '
             'Each group defines specific doors and time schedules.',
    )

    expiration = fields.Datetime(
        string='Access Expiration',
        help='Optional expiration date for these access rights. '
             'Perfect for temporary access, visitors, or contractors. '
             'Leave empty for permanent access.',
    )

    def add_acc_grs(self):
        self.ensure_one()
        if self.remove_existing:
            rel_env = self.env['hr.rfid.access.group.contact.rel']
            rel_env.search([
                ('contact_id', 'in', self.partner_ids.ids),
            ]).unlink()
        # Left empty it is False: permanent access, as the field says.
        self.partner_ids.add_acc_gr(self.acc_gr_ids, self.expiration)

    def remove_acc_grs(self):
        self.ensure_one()
        self.partner_ids.remove_acc_gr(self.acc_gr_ids)