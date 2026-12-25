# -*- coding: utf-8 -*-
from odoo import api, fields, models, exceptions, _
from odoo.fields import Domain
from contextlib import nullcontext
from datetime import timedelta, datetime
from enum import Enum
import secrets
import re
import logging

from .each_by_itself import each_by_itself

_logger = logging.getLogger(__name__)


class OwnerType(Enum):
    Employee = 1
    Contact = 2


class HrRfidCard(models.Model):
    _name = 'hr.rfid.card'
    _description = 'Card'
    _rec_names_search = ['number', 'card_reference', 'employee_id', 'contact_id']
    # The AI connector may find cards by their number, reference or owner.
    _mcp_search_by_name = True
    _inherit = ['mail.thread']

    name = fields.Char(
        compute='_compute_card_name',
        help='Display name of the card - shows either the card reference or card number',
    )

    internal_number = fields.Char(
        index=True,
        store=True,
        compute='_compute_internal_number',
        help='Internal representation of the card number used by the system. This is automatically calculated based on the card input type.'
    )
    number = fields.Char(
        string='Card Number',
        required=True,
        size=10,
        index=True,
        tracking=True,
        help='The unique 10-digit number printed on or associated with the RFID card. This is what the card readers recognize. Example: 0012345678',
    )

    card_input_type = fields.Selection(
        selection=[
            ('w34','Wiegand 34 bit (5d+5d)'),
            ('w34s','Wiegand 34 bit (10d)'),
        ],
        default=lambda self: self.env.company.card_input_type or 'w34',
        help='Technical format of how the card number is encoded. Wiegand 34 bit (5d+5d) splits the number into two 5-digit parts, while Wiegand 34 bit (10d) uses a single 10-digit format. This must match your card reader configuration.'
    )

    card_reference = fields.Char(
        string='Card reference',
        help='A friendly name or ID for this card, such as a badge number printed on the physical card (e.g., "Badge #37" or "Visitor Pass 5"). This makes it easier to identify cards without using the technical card number.',
        index=True,

    )

    company_id = fields.Many2one('res.company',
                                 string='Company',
                                 default=lambda self: self.env.company,
                                 help='The company this card belongs to. Cards are isolated between companies for security.')

    card_type = fields.Many2one(
        'hr.rfid.card.type',
        string='Card type',
        help='Defines what kind of card this is (e.g., Employee Card, Visitor Card, Service Card). Doors must be configured to accept this card type for the card to work. Different card types can have different access privileges.',
        default=lambda self: self.env.ref('hr_rfid.hr_rfid_card_type_def').id,
        tracking=True,
    )

    employee_id = fields.Many2one(
        'hr.employee',
        string='Card Owner (Employee)',
        default=lambda self: self.env.context.get('default_employee_id', None),
        tracking=True,
        help='The employee who owns this card. Each card must have either an employee or a contact as owner, but not both. The card will inherit access rights from the employee\'s access groups.',
    )

    contact_id = fields.Many2one(
        'res.partner',
        string='Card Owner (Partner)',
        default=lambda self: self.env.context.get('default_contact_id', None),
        tracking=True,
        domain=[('is_company', '=', False)],
        help='The external contact (visitor, contractor, supplier) who owns this card. Each card must have either an employee or a contact as owner, but not both. The card will inherit access rights from the contact\'s access groups.',
    )

    activate_on = fields.Datetime(
        string='Activate on',
        help='The date and time when this card becomes active and can be used. Perfect for temporary access or scheduled start dates. For example, set this to Monday 8:00 AM for a new employee starting that day.',
        tracking=True,
        default=lambda self: fields.Datetime.now(),
        index=True,
    )

    deactivate_on = fields.Datetime(
        string='Deactivate on',
        help='The date and time when this card will automatically expire and stop working. Useful for temporary visitors, contractors with end dates, or trial periods. Leave empty for cards that should not expire.',
        tracking=True,
        index=True,
    )

    active = fields.Boolean(
        string='Active',
        help='Controls whether this card is currently enabled. Inactive cards will not open any doors, even if they have access rights. Use this to temporarily disable a card without deleting it (e.g., during employee leave).',
        tracking=True,
        default=True,
    )

    stopped_by = fields.Selection(
        [('hand', 'By hand'), ('owner', 'With its owner')],
        help='Why a card that was working no longer works. By hand: somebody stopped it, '
             'and it works again only when switched on or given new dates. With its owner: the person was archived, '
             'and it works again when the person is restored. Empty when the card works, waits for its dates, or is off only because it is lost.',
        copy=False,
        readonly=True,
    )

    lost = fields.Boolean(
        help='The card was reported lost. It stays off whatever happens to its dates, its owner or a leave, '
             'until somebody presses "Card Found"; then it does what it would do had it not been lost.',
        copy=False,
        readonly=True,
        tracking=True,
    )

    waits_for_start = fields.Boolean(
        store=False,
        help='Set on the form while the card has to wait: its start is ahead, or its holder may not use it yet. '
             'It tells such a card from one that somebody stopped, also when the start comes before the form is saved.',
    )

    cloud_card = fields.Boolean(
        string='Cloud Card',
        help='Cloud cards are managed centrally by the system and work with online controllers. Non-cloud cards are for offline/standalone controllers with their own database. Most cards should be cloud cards unless you have specific offline requirements.',
        tracking=True,
        default=True,
        required=True,
    )

    door_rel_ids = fields.One2many(
        'hr.rfid.card.door.rel',
        'card_id',
        string='Door list',
        help='Technical field linking this card to doors. The actual door access is determined by the card owner\'s access groups, not by direct card-to-door relationships.',
    )

    door_ids = fields.Many2many(
        'hr.rfid.door',
        string='Doors',
        compute='_compute_door_ids',
        help='List of all doors this card currently has access to, based on the owner\'s access groups and the card\'s active status. This is automatically calculated.',
    )

    door_count = fields.Integer(compute='_compute_door_ids', help='Total number of doors this card can open. Shown as a statistic on the card form.')

    pin_code = fields.Char(compute='_compute_pin_code', groups='hr_rfid.hr_rfid_group_officer', help='The PIN code associated with this card\'s owner. Used for doors that require both card and PIN for extra security.')

    barcode_number = fields.Char(compute='_compute_barcode_number', help='Hexadecimal representation of the card number, used for barcode printing and scanning.')
    is_barcode = fields.Boolean(compute='_compute_barcode_number', help='Indicates if this card is configured as a barcode card type.')

    _card_uniq = models.Constraint(
        'UNIQUE (number, company_id)',
        "Card number already exists!"
    )
    _card_int_uniq = models.Constraint(
        'UNIQUE (internal_number, company_id)',
        "Card internal number already exists!"
    )
    _check_card_owner = models.Constraint(
        'CHECK((contact_id IS NULL AND employee_id IS NOT NULL) OR (contact_id IS NOT NULL AND employee_id IS NULL))',
        'Card user and contact cannot both be set in the same time, and cannot both be empty.'
    )

    @api.depends('number','card_input_type')
    def _compute_internal_number(self):
        for c in self:
            if c.number and c.card_input_type:
                c._check_len_number()
                if c.card_input_type == 'w34s' and c.card_type != self.env.ref('hr_rfid.hr_rfid_card_type_8'):
                    h4 = '{:08X}'.format(int(c.number))
                    # Split the 8-character hex string into two parts
                    part1, part2 = h4[:4], h4[4:]
                    # Convert each part to decimal
                    dec1 = '{:05}'.format(int(part1, 16))
                    dec2 = '{:05}'.format(int(part2, 16))
                    c.internal_number = dec1+dec2
                else:
                    c.internal_number = c.number
            else:
                c.internal_number=''

    @api.model
    def get_import_templates(self):
        return [{
            'label': _('Import Template for Cards'),
            'template': '/hr_rfid/static/xls/Polimex RFID card import template.xls'
        }]

    def get_owner(self, event_dict: dict = None):
        self.ensure_one()
        if not event_dict:
            return self.employee_id or self.contact_id or None
        else:
            if self.contact_id:
                event_dict['contact_id'] = self.contact_id.id
            elif self.employee_id:
                event_dict['employee_id'] = self.employee_id.id
            else:
                _logger.warning('The requested card ({}) have no owner'.format(self.number))

    def get_potential_access_doors(self, access_groups=None):
        """
        Returns a list of tuples (door, time_schedule, alarm_rights) the card potentially has access to
        """
        if access_groups is None:
            owner = self.get_owner()
            access_groups = owner.hr_rfid_access_group_ids._filter_active().mapped('access_group_id')
        else:
            owner = self.get_owner()
            valid_access_groups = owner.hr_rfid_access_group_ids._filter_active().mapped('access_group_id')
            if access_groups not in valid_access_groups:
                return []
        door_rel_ids = access_groups.sudo().mapped('all_door_ids')
        return [(rel.door_id, rel.time_schedule_id, rel.alarm_rights) for rel in door_rel_ids]

    def _take_the_doors_of_the_holder(self, old_pin):
        """The card changed hands: it opens what the new holder may open now.

        A door both may open is written again when the schedule or the alarm
        rights differ - they are the holder's, not the card's. So is the PIN,
        which the controller keeps with the card.

        :param old_pin: the PIN of the holder before
        """
        self.ensure_one()
        given = {}
        for door, schedule, alarm_right in self.get_potential_access_doors():
            given.setdefault(door, (schedule, alarm_right))
        self.door_rel_ids.filtered(
            lambda rel: given.get(rel.door_id) != (rel.time_schedule_id, rel.alarm_right)).unlink()
        if (old_pin or '') != (self.sudo().pin_code or ''):
            self.door_rel_ids.pin_code_changed()
        self.env['hr.rfid.card.door.rel'].update_card_rels(self)

    def _doors_it_opens_now(self, doors, local_dt):
        """The doors among ``doors`` this card opens now.

        A controller that keeps no cards (external database) asks Odoo about
        every card shown to it (event 64). The answer follows the same
        rights Odoo writes to the controllers that keep their cards, so a
        card does not pass on one controller where it would be stopped on
        another: the card itself is valid now and of the door's card type,
        the owner's place in the
        access group has started, has not expired and has visits left, the
        doors of inherited groups count, and the door's time schedule in
        that group covers ``local_dt``, the controller's local time. A group
        with a minimum time between passes that is not over yet opens
        nothing.
        """
        self.ensure_one()
        no_doors = self.env['hr.rfid.door']
        if not self.card_ready():
            return no_doors
        owner = self.get_owner()
        memberships = owner.hr_rfid_access_group_ids._filter_active()
        opened = no_doors
        granting = self.env['hr.rfid.access.group']
        for group in memberships.mapped('access_group_id').sudo():
            for door_rel in group.all_door_ids:
                door = door_rel.door_id
                # The card type alone, not door_compatible(): that one also
                # refuses a cloud card on an external database controller,
                # which is every card asked about here.
                if (door in doors and self.card_type == door.card_type
                        and door_rel.time_schedule_id._lets_in_at(local_dt)):
                    opened |= door
                    # The minimum time between passes is the member's group's
                    # and that of the group the door comes from, when the
                    # door is inherited.
                    granting |= group | door_rel.access_group_id
        if granting._calc_last_user_event_in_ag(
                employee_id=self.employee_id or None, partner_id=self.contact_id or None):
            return no_doors
        return opened

    def door_compatible(self, door_id):
        # door_id = self.env['hr.rfid.door'].sudo().browse(door_id.id)
        return self.card_type == door_id.card_type \
            and not (self.cloud_card and door_id.controller_id and door_id.controller_id.external_db)

    def _in_its_time(self):
        """The cards whose start has come and whose end has not, on or off."""
        now = fields.Datetime.now()
        return self.filtered(
            lambda card: (not card.activate_on or card.activate_on <= now)
            and (not card.deactivate_on or card.deactivate_on > now))

    def card_ready(self):
        return bool(self) and self._in_its_time().filtered('active') == self

    @api.model
    def _with_number(self, number, company):
        """The card with this number that a company may give to its customers.

        A number is unique within a company: the card is the company's, or one
        that belongs to no company. Another company's card with the same number
        is not it. Found with full rights - a card hidden from the user is not
        a free one - so tell the user nothing but the name of its holder.

        :raise UserError: when the card was reported lost
        """
        cards = self.sudo().with_context(active_test=False).search([
            ('number', '=', number),
            ('company_id', 'in', [company.id, False]),
        ], order='id')
        card = cards.filtered(lambda card: card.company_id == company)[:1] or cards[:1]
        card._refuse_the_lost()
        return card

    def _refuse_the_lost(self):
        """Before a card found by its number is given to somebody."""
        lost = self.filtered('lost')
        if lost:
            raise exceptions.UserError(self.env._(
                'The card %(number)s was reported lost. Use another card. If this one is back, '
                'somebody who manages the cards has to press "Card Found" on it first.',
                number=lost[0].number))

    def _hand_over_to(self, contact):
        """Off before it changes hands: a card that works takes over the doors
        of every access the next holder has, also of one that is over."""
        self.ensure_one()
        self.active = False
        self.contact_id = contact

    def _is_needed_by_its_contact(self, lent, lent_for):
        """Whether the contact with this card would lose something with it.

        The one rule of the places that hand a card over to the next person:
        the till of the services and the reception of a hotel.

        :param bool lent: the card was given with something sold (a service, a
                          stay) and comes back; otherwise it is the contact's own
        :param lent_for: the accesses of the contact that were sold with it
        """
        self.ensure_one()
        access = self.contact_id.hr_rfid_access_group_ids
        if self.active:
            return not self.deactivate_on or not lent or bool(access._goes_on())
        if self.stopped_by:
            return False
        # Off, and nobody stopped it: its period is over, or it waits for its
        # start.
        if self.deactivate_on and self.deactivate_on <= fields.Datetime.now():
            return bool(lent_for._goes_on())
        return not lent or bool(access._goes_on())

    @api.onchange('activate_on')
    def _check_activate_on(self):
        now = fields.Datetime.now()
        for c in self:
            if (c._origin.active or not c._origin) and not (c.active or c.waits_for_start):
                # Switched off by hand in this form, not by a start ahead. No
                # start switches it on here; saved with one that is ahead, it
                # waits for it.
                continue
            if c._origin and c.activate_on == c._origin.activate_on:
                # Put back as it was: so is the card, stopped or not.
                c.active = c._origin.active
                c.waits_for_start = False
                continue
            if not c.activate_on:
                # No start: the card works at once. One that somebody stopped,
                # or whose period is over, does not begin again by that - also
                # when the end is taken away in the same form.
                end = c.deactivate_on or c._origin.deactivate_on
                over = end and end <= now
                works = c._origin.active or not (c._origin.stopped_by or over)
                c.active = works and c._begins_now()
                c.waits_for_start = works and not c.active
                continue
            c.active = c.activate_on <= now and c._begins_now()
            c.waits_for_start = not c.active

    def _begins_now(self):
        """Switched on in its form, a card that must wait stays off, as does
        the card of an archived person and one that is given to another: the
        check of every minute starts it when it may, and knows whose it is."""
        self.ensure_one()
        card = self._origin
        if not card or card.active:
            return True
        return (not card.lost and not self._goes_to_another()
                and card.sudo().get_owner().active and bool(card._that_may_begin()))

    def _goes_to_another(self):
        """Another person is chosen in the form, or none yet."""
        return self.employee_id._origin != self._origin.employee_id or self.contact_id._origin != self._origin.contact_id

    @api.onchange('employee_id', 'contact_id')
    def _check_the_next_holder(self):
        for c in self:
            if c._origin and not c._origin.active and c.active and c._goes_to_another():
                # The new start was chosen before the person.
                c.active = False
                c.waits_for_start = True

    def _told_stopped_at_the_update(self):
        """Say in the history of each card why it reads "By hand"."""
        for company, cards in self.grouped('company_id').items():
            # Read by the people of the company; an update has no language.
            cards = cards.with_context(lang=(company or self.env.company).partner_id.lang)
            cards._message_log_batch(bodies=dict.fromkeys(cards.ids, cards.env._(
                'The card was off without a start date and without a note of who stopped it. '
                'It is noted as stopped by hand and stays off. If the person uses it, switch it on.')))

    @api.depends('employee_id.hr_rfid_pin_code', 'contact_id.hr_rfid_pin_code')
    def _compute_pin_code(self):
        for card in self:
            card.pin_code = card.sudo().get_owner().hr_rfid_pin_code
    @api.depends('internal_number', 'card_type')
    def _compute_barcode_number(self):
        # Encode from internal_number, not from number: internal_number is the
        # canonical 5+5 decimal form regardless of card_input_type, so
        # w34_to_hex always returns the hex actually programmed onto the card.
        # Using number directly would mis-encode w34s (10d) cards because
        # w34_to_hex splits its input as two 5-digit decimals.
        for c in self:
            c.barcode_number = c.internal_number and self.w34_to_hex(c.internal_number).upper() or False
            c.is_barcode = c.card_type == self.env.ref('hr_rfid.hr_rfid_card_type_barcode')

    @api.constrains('employee_id', 'contact_id')
    def _check_user(self):
        for card in self:
            if card.employee_id is not None and card.contact_id is not None:
                if card.employee_id == card.contact_id or \
                        (len(card.employee_id) > 0 and len(card.contact_id) > 0):
                    raise exceptions.ValidationError(self.env._('Card user and contact cannot both be set in the same time, and cannot both be empty.'))

    @api.onchange('number')
    def _check_len_number(self):
        for card in self:
            if card.number:
                card.number = card.card_type.check_and_fix_card_numer(card.number)

    @api.model
    def _number_as_kept(self, number, card_type):
        """The number in the form the card keeps it, or a refusal - BEFORE the ORM takes it.

        The number field holds 10 characters, and whatever is longer the ORM
        cuts to fit without a word (Char.convert_to_cache), before any check
        of this model sees it. A number cut short is another card's number:
        the card was saved under it and every check passed. So the length is
        looked at here, on what was actually entered, after the card type's
        own rule: a short number gets its leading zeros, a number plate loses
        its separators and takes the form the camera reads.

        :param number: what was entered or imported
        :param card_type: hr.rfid.card.type of the card
        :return: the number to store
        """
        kept = card_type.check_and_fix_card_numer(str(number))
        limit = self._fields['number'].size
        if len(kept) > limit:
            raise exceptions.ValidationError(self.env._(
                'The number "%(entered)s" is longer than the %(limit)d characters '
                'a card number holds. Nothing was saved.',
                entered=number, limit=limit))
        return kept

    @api.constrains('number')
    def _check_number(self):
        for card in self:
            dupes = self.search([('number', '=', card.number), ('card_type', '=', card.card_type.id),
                                 ('company_id', '=', card.company_id.id)])
            # dupes = self.end['hr.rfid.card'].with_company(card.company_id).search([('number', '=', card.number), ('card_type', '=', card.card_type.id)])
            if len(dupes) > 1:
                raise exceptions.ValidationError(_('Card number must be unique for every card type!'))

            if len(card.number) > 10:
                raise exceptions.ValidationError(_('Card number must be exactly 10 digits'))

            if not card.number.isdigit() and card.card_type != self.env.ref('hr_rfid.hr_rfid_card_type_8'):
                raise exceptions.ValidationError(self.env._('Card number digits must be from 0 to 9'))

    @api.constrains('number', 'card_input_type', 'company_id')
    def _check_shared_module_collisions(self):
        # A number change on a card already granted on a shared module may
        # collide with another sharing company's card - same rule as at grant
        # time (see hr.rfid.card.door.rel).
        for card in self:
            if card.door_rel_ids:
                card.door_rel_ids._check_shared_module_card_collision()


    @api.depends('card_reference', 'number')
    def _compute_card_name(self):
        for record in self:
            record.name = record.card_reference or record.number

    @api.depends('door_rel_ids')
    def _compute_door_ids(self):
        for card in self:
            card.door_ids = card.door_rel_ids.mapped('door_id')
            card.door_count = len(card.door_ids)

    @api.model_create_multi
    def create(self, vals):
        card_door_rel_env = self.env['hr.rfid.card.door.rel']
        invalid_user_and_contact_msg = _('Card user and contact cannot both be set' \
                                         ' in the same time, and cannot both be empty.')

        records = self.env['hr.rfid.card']
        for val in map(self._on_when_saved, vals):
            if 'card_type' in val and val['card_type'] == self.env.ref('hr_rfid.hr_rfid_card_type_barcode').id:
                val['card_input_type'] = 'w34'
            if val.get('number'):
                card_type = (self.env['hr.rfid.card.type'].browse(val.get('card_type'))
                             or self.env.ref('hr_rfid.hr_rfid_card_type_def'))
                val['number'] = self._number_as_kept(val['number'], card_type)
            card = super(HrRfidCard, self).create([val])
            card._check_len_number()
            card._note_made_stopped()
            records = records + card

            if card.employee_id and card.contact_id:
                raise exceptions.ValidationError(invalid_user_and_contact_msg)

            if not card.employee_id and not card.contact_id:
                raise exceptions.ValidationError(invalid_user_and_contact_msg)

            card_door_rel_env.update_card_rels(card)

        return records

    def _follow_the_owner(self, active):
        """The owner is archived or restored: the working cards stop with them,
        and only those come back."""
        if active:
            stopped = self.filtered(lambda card: card.stopped_by == 'owner')
            begin = stopped._that_may_begin()
            begin.write({'active': True})
            # The others wait, and the check of every minute starts them.
            (stopped - begin).write({'stopped_by': False})
        else:
            self.filtered('active').write({'active': False, 'stopped_by': 'owner'})

    def _on_when_saved(self, vals):
        """The form switched the card off because it has to wait: for a start
        ahead, or for the check of every minute. When the start has come by the
        time the form is saved, a new card is on, and one that was here is left
        to that check, which knows whether it may begin."""
        if 'waits_for_start' not in vals:
            return vals
        vals = dict(vals)
        start = fields.Datetime.to_datetime(vals.get('activate_on'))
        if vals.pop('waits_for_start'):
            if start and start > fields.Datetime.now():
                vals['active'] = False
            elif self:
                vals.pop('active', None)
            elif start:
                vals['active'] = True
        return vals

    def _note_made_stopped(self):
        """A card created switched off, with no start to wait for, is a stopped
        one: an import brings the stopped cards of the other system this way."""
        now = fields.Datetime.now()
        for card in self:
            if not card.active and not card.stopped_by and (card.activate_on or now) <= now:
                card.write({'stopped_by': 'hand'})

    def action_report_lost(self):
        """The card stops at once and stays off until it is found. What stopped
        it before, if anything did, is kept: found, it is stopped as it was."""
        cards = self.filtered(lambda card: not card.lost)
        working = cards.filtered('active')
        working.write({'active': False, 'stopped_by': False, 'lost': True})
        (cards - working).write({'lost': True})
        return True

    def action_found(self):
        """The card is here again and does what it would do had it not been
        lost: it works, or it waits, or it stays stopped."""
        cards = self.filtered('lost')
        cards.write({'lost': False})
        cards.filtered(
            lambda card: not card.stopped_by and not card.sudo().get_owner().active
        ).write({'stopped_by': 'owner'})
        free = cards.filtered(lambda card: not card.stopped_by)
        free._in_its_time()._that_may_begin().write({'active': True})
        for card in cards.filtered(lambda card: not card.active):
            card._message_log(body=card._why_it_is_still_off())
        return True

    def _why_it_is_still_off(self):
        """For the history of a card that was found and does not work yet."""
        self.ensure_one()
        now = fields.Datetime.now()
        if self.stopped_by == 'owner':
            return self.env._('Found, and still off: its owner is archived. It works again with the owner.')
        if self.deactivate_on and self.deactivate_on <= now:
            return self.env._('Found, and still off: its period is over. Give it a new end date if it is to be used.')
        if self.stopped_by:
            return self.env._('Found, and still off: it had been stopped before that. Switch it on if it is to be used.')
        if self.activate_on and self.activate_on > now:
            return self.env._('Found, and still off: it starts by itself on its start date.')
        return self.env._('Found, and still off: its owner may not use it now. It starts by itself when that is over.')

    def action_unarchive(self):
        lost = self.filtered('lost')
        if lost:
            raise exceptions.UserError(self.env._(
                'Reported lost: %(cards)s. If a card is back, open it and press "Card Found".',
                cards=', '.join(lost.mapped('name'))))
        return super().action_unarchive()

    def action_archive(self):
        """Core archives the cards that are on. One that waits for its start is
        off already, and without this it would begin to open at its start."""
        res = super().action_archive()
        self.filtered(lambda card: not card.active and not card.stopped_by).write({'active': False})
        return res

    def _note_why_it_stops(self, vals):
        """Before a card is written: who stops it, or that it is to be used again."""

        def note(cards, why):
            super(HrRfidCard, cards).write({'stopped_by': why})  # noqa: UP008

        if vals.get('active'):
            return dict(vals, stopped_by=False)
        if 'stopped_by' in vals:
            return vals
        now = fields.Datetime.now()
        start = fields.Datetime.to_datetime(vals.get('activate_on'))
        end = fields.Datetime.to_datetime(vals.get('deactivate_on'))
        # The same date written again (an import of the whole list), or a date
        # taken away, says nothing about using the card.
        new_start = self.filtered(lambda card: start and card.activate_on != start)
        new_end = self.filtered(lambda card: end and card.deactivate_on != end)
        # Given to another person, it does not follow the one before; it stays
        # stopped until somebody switches it on or gives it new dates.
        of_the_one_before = self.filtered(
            lambda card: card.stopped_by == 'owner'
            and any(name in vals and card[name].id != (vals[name] or False)
                    for name in ('employee_id', 'contact_id')))
        if 'active' in vals:
            # Saved to begin later it is not stopped, it waits for its date;
            # also when it waited for that date already.
            waits = self.filtered(
                lambda card: start and start > now
                and (card in new_start or not (card.active or card.stopped_by)))
            # Its time was over and it gets a new end: it is to be used again.
            # Not so a card stopped by hand: written as off, it stays stopped.
            waits |= new_end.filtered(
                lambda card: end > now and not card.active and not card.stopped_by)
            note(waits.filtered(lambda card: card.stopped_by == 'hand' or card in of_the_one_before), False)
            note((self - waits).filtered(
                lambda card: card.active or not card.stopped_by or card in of_the_one_before), 'hand')
            return vals
        # New dates for a card stopped by hand: it is to be used again.
        note((new_start | new_end).filtered(lambda card: card.stopped_by == 'hand'), False)
        if 'deactivate_on' in vals and not end:
            # Its time was over. Without an end the clock would start it again.
            note((self - new_start).filtered(
                lambda card: not card.active and not card.stopped_by
                and card.deactivate_on and card.deactivate_on <= now
                and (card.activate_on or now) <= now), 'hand')
        note(of_the_one_before & (new_start | new_end), False)
        note(of_the_one_before - (new_start | new_end), 'hand')
        return vals

    def write(self, vals):
        rel_env = self.env['hr.rfid.card.door.rel']
        invalid_user_and_contact_msg = self.env._(
            'Card user and contact cannot both be set in the same time, and cannot both be empty.')

        lost = self.filtered('lost') if vals.get('active') else self.browse()
        if lost:
            # Whatever switches cards on - the end of a leave, a sale, an import -
            # does not switch on a card that is not here. It is noted that
            # nothing else stops it any more, for when it is found.
            lost.write({**{name: value for name, value in vals.items() if name != 'active'}, 'stopped_by': False})
            if self - lost:
                (self - lost).write(vals)
            return

        vals = self._on_when_saved(vals)
        if vals.get('number'):
            new_type = self.env['hr.rfid.card.type'].browse(vals.get('card_type'))
            kept = {self._number_as_kept(vals['number'], new_type or card.card_type) for card in self}
            if len(kept) == 1:
                vals = dict(vals, number=kept.pop())

        vals = self._note_why_it_stops(vals)

        before = [(
            card, str(card.internal_number), card.get_owner(), card.sudo().pin_code,
            card.active, card.card_type, card.cloud_card,
        ) for card in self]
        super().write(vals)
        for card, old_number, old_owner, old_pin, old_active, old_card_type_id, old_cloud in before:
            if len(card.employee_id) > 0 and len(card.contact_id) > 0:
                raise exceptions.ValidationError(invalid_user_and_contact_msg)

            if len(card.employee_id) == 0 and len(card.contact_id) == 0:
                raise exceptions.ValidationError(invalid_user_and_contact_msg)

            if old_number != card.internal_number:
                # card._compute_internal_number()
                card.door_rel_ids.card_number_changed(old_number)

            if old_owner != card.get_owner() and old_owner:
                card._take_the_doors_of_the_holder(old_pin)

            if old_active != card.active:
                if card.active is False:
                    door_ids = card.get_owner().get_doors()
                    rel_env._remove_cards(card, door_ids)
                    # card.door_rel_ids.unlink()
                else:
                    rel_env.update_card_rels(card)

            if old_card_type_id != card.card_type:
                rel_env.update_card_rels(card)

            if old_cloud != card.cloud_card:
                rel_env.update_card_rels(card)

            if vals.keys() & ['activate_on', 'deactivate_on', 'active']:
                if card.card_ready():
                    rel_env.update_card_rels(card)
                else:
                    card.door_rel_ids.unlink()


    def unlink(self):
        for card in self:
            card.door_rel_ids.unlink()
        return super(HrRfidCard, self).unlink()

    @api.model
    def hex_to_w34(self, bc):
        return f"{int(bc[:4], 16):05}"f"{int(bc[4:], 16):05}"

    @api.model
    def w34_to_hex(self, w34):
        return f"{int(w34[:5]):04x}"f"{int(w34[5:]):04x}"

    @api.model
    def create_bc_card(self):
        i = 0
        while True:
            new_card_hex = secrets.token_hex(4)
            card_number = self.hex_to_w34(new_card_hex)
            card_ids = self.env['hr.rfid.card'].search([
                ('number', '=', card_number)
            ])
            if len(card_ids) == 0:
                return new_card_hex, card_number
            if i > 10:
                raise exceptions.UserError(_('Could not generate a unique barcode card number after %d attempts.', i))
            i += 1

    def _that_may_begin(self):
        """Of the cards whose start has come, those that begin to work now. For
        modules that know why a card should wait longer."""
        return self

    @api.model
    def _update_cards(self):
        """Every minute: the cards whose start or end has come."""
        now = fields.Datetime.now()
        # The same moment as in card_ready().
        in_their_time = Domain([
            '|', ('activate_on', '=', False), ('activate_on', '<=', now),
            '|', ('deactivate_on', '=', False), ('deactivate_on', '>', now),
            # The cards of an archived person wait for the person.
            '|', ('employee_id', '=', False), ('employee_id.active', '=', True),
            '|', ('contact_id', '=', False), ('contact_id.active', '=', True),
        ])
        to_start = in_their_time & Domain([
            ('active', '=', False),
            ('lost', '=', False),
            # A card stopped by hand stays stopped.
            '|', ('stopped_by', '=', False), ('stopped_by', '!=', 'hand'),
        ])
        # Made before its start and already on (a guest who arrives later):
        # such a card has no doors yet either.
        without_doors = in_their_time & Domain([
            ('active', '=', True),
            ('door_rel_ids', '=', False),
            '|', ('employee_id.hr_rfid_access_group_ids.state', '=', True),
            ('contact_id.hr_rfid_access_group_ids.state', '=', True),
        ])
        to_stop = Domain([
            ('active', '=', True),
            ('deactivate_on', '<=', now - timedelta(seconds=31)),
        ])

        def told_on(card):
            return card, card.name

        def begin_or_wait(card):
            if card._that_may_begin():
                card.env['hr.rfid.card.door.rel'].update_card_rels(card)
            else:
                # Off, as every card that waits: while on, an access that
                # begins meanwhile would give it the doors.
                card.write({'active': False, 'stopped_by': False})

        each_by_itself(
            self.search(to_start),
            lambda cards: cards.filtered_domain(to_start)._that_may_begin(),
            lambda card: card.write({'active': True}), told_on)
        each_by_itself(
            self.search(without_doors),
            lambda cards: cards.filtered_domain(without_doors).filtered(
                lambda card: any(
                    card.door_compatible(door)
                    for door, _schedule, _alarm_right in card.get_potential_access_doors())),
            begin_or_wait, told_on)
        each_by_itself(
            self.search(to_stop), lambda cards: cards.filtered_domain(to_stop),
            lambda card: card.write({'active': False, 'stopped_by': False}), told_on)

    @api.private
    @api.model
    def do_cron_jobs(self):
        """What is due by time, every minute. A step that breaks does not stop
        the others: an ended access is taken away whatever happens to a card."""
        from_cron = bool(self.env.context.get('cron_id'))
        for step in (
            self._update_cards,
            self.env['hr.rfid.access.group.contact.rel']._check_expirations,
            self.env['hr.rfid.access.group.employee.rel']._check_expirations,
            self.env['hr.employee']._follow_planned_departments,
            self.env['hr.rfid.webstack']._notify_inactive,
        ):
            try:
                # The scheduled run saves as it goes, which ends a savepoint.
                with nullcontext() if from_cron else self.env.cr.savepoint():
                    step()
                    if from_cron:
                        self.env['ir.cron']._commit_progress()
            except Exception:
                if from_cron:
                    self.env.cr.rollback()
                _logger.exception('The check of every minute could not finish its step %s of %s; '
                                  'the other steps go on.', step.__name__, step.__self__._name)

    def return_action_doors(self):
        self.ensure_one()
        domain = [('id', 'in', [d.id for d in self.door_ids])]
        res = self.env['ir.actions.act_window']._for_xml_id('hr_rfid.hr_rfid_door_action')
        res.update(
            context=dict(self.env.context, group_by=False),
            domain=domain
        )
        return res

    def _message_auto_subscribe_followers(self, updated_values, subtype_ids):
        res = super(HrRfidCard, self)._message_auto_subscribe_followers(updated_values, subtype_ids)
        if updated_values.get('employee_id'):
            employee = self.env['hr.employee'].browse(updated_values['employee_id'])
            if employee.user_id:
                res.append((employee.user_id.partner_id.id, subtype_ids, False))
        if updated_values.get('contact_id'):
            res.append((updated_values.get('contact_id'), subtype_ids, False))
        return res


class HrRfidCardType(models.Model):
    _name = 'hr.rfid.card.type'
    _inherit = ['mail.thread']
    _description = 'Card Type'
    # The AI connector may find card types by their name.
    _mcp_search_by_name = True

    name = fields.Char(
        string='Type Name',
        help='Name for this card type (e.g., "Employee Card", "Visitor Pass", "Contractor Badge"). This helps categorize cards and control which doors they can access.',
        required=True,
        tracking=True,
    )
    card_ids = fields.One2many(
        'hr.rfid.card',
        'card_type',
        string='Cards',
        help='All RFID cards that belong to this card type. You can see which cards are using this type and manage them from here.',
        context={'active_test': False},
    )

    door_ids = fields.One2many(
        'hr.rfid.door',
        'card_type',
        string='Doors',
        help='Doors that are configured to accept this card type. Only cards of this type will be able to open these doors (assuming the card owner has proper access rights).',
    )

    def check_and_fix_card_numer(self, number):
        def normalize_plate(plate: str) -> str:
            """What can be converted is converted silently; what cannot is
            REFUSED out loud, naming the character (owner's rule, 2026-08-16).

            The camera's recognition always comes back as Latin capitals and
            digits, and the stored number must equal it or the event never
            finds the card. Cyrillic lookalikes, lowercase and separators all
            convert to that form, so they are fixed without a word. Anything
            else used to be DROPPED silently - the operator typed junk, the
            record kept a number that is not the plate, and nobody was told.
            """
            mapping = {
                'А': 'A', 'В': 'B', 'Е': 'E', 'К': 'K', 'М': 'M',
                'Н': 'H', 'О': 'O', 'Р': 'P', 'С': 'C', 'Т': 'T', 'Х': 'X',
                'У': 'Y',
                'а': 'A', 'в': 'B', 'е': 'E', 'к': 'K', 'м': 'M',
                'н': 'H', 'о': 'O', 'р': 'P', 'с': 'C', 'т': 'T', 'х': 'X',
                'у': 'Y',
            }
            separators = set(' \t-.')
            result = []
            refused = []
            for ch in plate:
                if ch.isdigit():
                    result.append(ch)
                elif ch in mapping:
                    result.append(mapping[ch])
                elif 'A' <= ch <= 'Z' or 'a' <= ch <= 'z':
                    result.append(ch.upper())
                elif ch in separators:
                    continue
                else:
                    refused.append(ch)
            if refused:
                raise exceptions.UserError(self.env._(
                    'The plate number "%(entered)s" contains %(chars)s - not '
                    'something a number plate can carry, and there is nothing '
                    'it converts to. Enter the number exactly as it reads on '
                    'the plate, e.g. CB5803CM.',
                    entered=plate,
                    chars=', '.join('"%s"' % c for c in dict.fromkeys(refused)),
                ))
            return ''.join(result)

        self.ensure_one()
        if self.id == self.env.ref('hr_rfid.hr_rfid_card_type_8').id:
            return normalize_plate(number)
        else:
            if len(number) < 10:
                zeroes = 10 - len(number)
                return (zeroes * '0') + number
            elif len(number) > 10:
                raise exceptions.UserError(_('Card number must be exactly 10 digits'))
            return number

    @api.ondelete(at_uninstall=False)
    def _unlink_except_default_or_in_use(self):
        default_card_type_id = self.env.ref('hr_rfid.hr_rfid_card_type_def').id

        for card_type in self:
            if card_type.id == default_card_type_id \
                    or len(card_type.card_ids) > 0 \
                    or len(card_type.door_ids) > 0:
                raise exceptions.ValidationError(self.env._('Cannot delete the default card type or a card type that is already used by doors or cards. Please change the doors/cards types first.'))

    def list_cards_from_this_type(self):
        self.ensure_one()
        return {
            'name': _('%s list' % self.name),
            'domain': [('card_type', '=', self.id)],
            # 'view_type': 'form',
            'view_mode': 'list',
            'res_model': 'hr.rfid.card',
            'views': [[False, "list"], [False, "form"]],
            'type': 'ir.actions.act_window',
            'context': {'active_test': False},
            # 'target': 'new',
        }
