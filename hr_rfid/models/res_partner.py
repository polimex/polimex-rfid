# -*- coding: utf-8 -*-
from odoo import api, fields, models, exceptions, http, _
import itertools
import re
from datetime import datetime



def widened_period(old_start, old_end, start=None, end=None):
    """The period that holds both ``old_start``-``old_end`` and a new one.

    The earlier start and the later end; an empty end is no end at all, so
    it stays empty, and a value not given leaves the old one as it is.
    """
    starts = [moment for moment in (old_start, start) if moment]
    new_start = min(starts) if starts else False
    if not old_end:
        new_end = False
    elif end:
        new_end = max(old_end, end)
    else:
        new_end = old_end
    return new_start, new_end


class ResPartner(models.Model):
    _name = 'res.partner'
    _inherit = ['res.partner']

    company_id = fields.Many2one('res.company', default=lambda self: self._default_rfid_company())

    hr_rfid_pin_code = fields.Char(
        string='RFID PIN Code',
        help='4-digit PIN code for secure door access. Use this along with an RFID card for '
             'high-security areas. Default "0000" means no PIN required - the card alone grants access. '
             'Change this to add an extra security layer.',
        size=4,
        default='0000',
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

    partner_event_count = fields.Char(
        string='Total Events',
        help='Total number of access events recorded for this contact.',
        compute='_compute_partner_event_count',
        groups="hr_rfid.hr_rfid_group_officer"
    )
    partner_doors_count = fields.Char(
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
            p.is_employee = p.employees_count != 0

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
            if len(pin) != 4:
                raise exceptions.ValidationError('Pin code must have exactly 4 characters')

            # If char is not a valid hex number, int(char, 16) will raise an error
            try:
                for char in str(pin):
                    int(char, 10)
            except ValueError:
                raise exceptions.ValidationError('Invalid pin code, digits must be from 0 to 9')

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

    def log_person_out(self, sids=None):
        for cont in self:
            if not cont.user_id:
                continue
            user = cont.user_id
            session_storage = http.root.session_store
            if sids is None:
                sids = session_storage.list()
            for sid in sids:
                session = session_storage.get(sid)
                if session['uid'] == user.id:
                    session_storage.delete(session)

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
        for p in self:
            if access_group_id in p.hr_rfid_access_group_ids.mapped('access_group_id.id'):
                existing = p.hr_rfid_access_group_ids.filtered(lambda ag: ag.access_group_id.id == access_group_id)
                start, end = widened_period(
                    existing.activate_on, existing.expiration, activate_on, expire_on)
                existing.write({
                    'activate_on': start,
                    'expiration': end,
                    'visits_counting': visits > 0,
                    # 0 permits any number of visits.
                    'permitted_visits': max(existing.permitted_visits + visits, 0),
                })

            else:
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
        """
            This function receives a string containing the Machine Readable Zone (MRZ) data of a personal document,
            decodes the MRZ data and returns it as a dictionary.
            The function also performs basic validation on the input MRZ string and the extracted data.
            :param mrz_string: string, the MRZ data of the personal document.
            :return: dictionary, the decoded MRZ data.
            :raises ValueError: if the input MRZ string is invalid.
        """
        def validate_check_digits(mrz_data):
            # Code to validate the check digits using the MRZ data goes here
            # You can use any algorithm or library to perform the validation
            return True

        pattern = "^[A-Z<]{2}[A-Z0-9<]{44}[0-9]{2}[A-Z<]{3}[0-9]{6}[0-9]{6}[0-9]{1}[A-Z<]{1}[0-9]{7}[A-Z0-9<]{14}[A-Z0-9< ]{30}$"
        if not re.match(pattern, mrz_string):
            raise ValueError("Invalid MRZ format string")
        mrz_lines = mrz_string.strip().split('\n')
        if len(mrz_lines) < 2:
            raise ValueError("Invalid MRZ string no 2 lines")
        if len(mrz_lines) > 3:
            raise ValueError("Invalid MRZ string more than 3 lines")
        if len(mrz_lines) == 2:
            mrz_lines.append(" " * 36)

        # Extract information from MRZ
        document_type = mrz_lines[0][0]
        country_code = mrz_lines[0][2:5]
        last_name = mrz_lines[0][5:44].replace('<', ' ')
        first_name = mrz_lines[1][0:30].replace('<', ' ')
        document_number = mrz_lines[1][30:44]
        dob = mrz_lines[1][44:52]
        expiry_date = mrz_lines[1][52:60]
        check_digit1 = mrz_lines[1][60]
        check_digit2 = mrz_lines[1][61]
        nationality= mrz_lines[1][62:65]
        gender = mrz_lines[1][65]
        personal_id_number = mrz_lines[1][66:73]
        check_digit3 = mrz_lines[1][73]
        issuing_authority = mrz_lines[1][74:90]
        place_of_birth = mrz_lines[2][0:30]
        optional_data = mrz_lines[2][30:36]

        # Create a dictionary with the extracted information
        # Validate the date format
        try:
            mrz_data = {
                "document_type": document_type,
                "country_code": country_code,
                "last_name": last_name,
                "first_name": first_name,
                "document_number": document_number,
                "dob": datetime.strptime(dob, '%y%m%d'),
                "expiry_date": datetime.strptime(expiry_date, '%y%m%d'),
                "check_digit1": check_digit1,
                "check_digit2": check_digit2,
                "nationality": nationality,
                "gender": gender,
                "personal_id_number": personal_id_number,
                "check_digit3": check_digit3,
                "issuing_authority": issuing_authority,
                "place_of_birth": place_of_birth,
                "optional_data": optional_data
            }
        except ValueError:
            raise ValueError("Invalid MRZ date format")

        # Check the date of birth and expiry date are not expired
        if datetime.now() > mrz_data["expiry_date"]:
            raise ValueError("Expiry date has passed")

        # Check the date of birth is not in the future
        if datetime.now() < mrz_data["dob"]:
            raise ValueError("Date of birth is in the future")

        # Check the country code is valid
        if not country_code.isalpha() or len(country_code) != 3:
            raise ValueError("Invalid country code")

        # Check the nationality is valid
        if not nationality.isalpha() or len(nationality) != 3:
            raise ValueError("Invalid nationality code")

        # Check the gender is valid
        if gender not in ["M", "F"]:
            raise ValueError("Invalid gender")

        # Check the document number is valid
        if not document_number.isalnum():
            raise ValueError("Invalid document number")

        # Check the check digits
        if not validate_check_digits(mrz_data):
            raise ValueError("Invalid check digits")

        return mrz_data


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