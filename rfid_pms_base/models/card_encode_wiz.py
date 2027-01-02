from datetime import datetime, timedelta, time

from odoo import _, api, fields, models
from odoo.exceptions import UserError
from odoo.tools.misc import format_datetime

from odoo.addons.hr_rfid.models.cut_char import CutChar


class RfidPmsBaseCardEncodeWiz(models.TransientModel):
    _name = 'rfid_pms_base.card_encode_wiz'
    _description = 'Base PMS Card encoding Wizard'

    def _compute_mode(self):
        if self.env.context.get('current', False):
            return 'current'
        if self.env.context.get('new', False):
            return 'new'
        # Wizard is reachable only from the kanban "New" / "Add" buttons,
        # both of which set one of those context flags. A direct open with
        # no context is a misconfiguration.
        raise UserError(_(
            "This wizard must be opened from a room's "
            "kanban card (use the New or Add button)."
        ))

    def _get_room_id(self):
        return self.env['rfid_pms_base.room'].browse(
            self.env.context.get("active_id", [])
        )

    def _get_reservation_seq(self):
        if self.env.context.get('new', False):
            return self.env['ir.sequence'].next_by_code('base.pms.reservation')

    def _default_checkin(self):
        mode = self._compute_mode()
        if mode == 'new':
            return fields.Datetime.now()
        room = self._get_room_id()
        return self._days_of(room, room.reservation)[0]

    def _default_checkout(self):
        mode = self._compute_mode()
        if mode == 'current':
            room = self._get_room_id()
            return self._days_of(room, room.reservation)[1]
        return self._tomorrow_morning()

    @api.model
    def _tomorrow_morning(self):
        return datetime.combine(fields.Date.today() + timedelta(days=1), time(hour=9))

    @api.model
    def _days_of(self, room, reservation):
        """Check-in and check-out for one more card of a reservation.

        Until the last of its guests leaves. When all of them should have left
        by now they stay on: from now, as for a new reservation.
        """
        now = fields.Datetime.now()
        stays = room._stays_not_over().filtered(lambda rel: rel.contact_id.parent_id == reservation)
        if not stays:
            return now, self._tomorrow_morning()
        card = stays[:1].contact_id.hr_rfid_card_ids[:1]
        # The end of the stay: the card may be valid longer, for something else
        # the guest has.
        return card.activate_on or stays[:1].activate_on or now, max(stays.mapped('expiration'))

    def _default_booked_reservation(self):
        if self._compute_mode() == 'current':
            return self._get_room_id().reservation

    room_id = fields.Many2one(
        comodel_name='rfid_pms_base.room',
        required=True,
        default=_get_room_id,
        help="The hotel room this card opens. Set automatically from the kanban card you clicked New / Add on.",
    )
    reservation = fields.Char(
        string="New Reservation Number",
        default=_get_reservation_seq,
        help="Reservation reference used as the parent partner name (e.g. R002615). Only meaningful in New mode; in Current mode the wizard reuses the existing reservation.",
    )
    booked_reservation_id = fields.Many2one(
        comodel_name='res.partner',
        string="Reservation",
        default=lambda self: self._default_booked_reservation(),
        domain="[('id', 'in', offered_reservation_ids)]",
        help="Whose card this is: of the guests in the room now, or of a reservation for later days. The check-in and the check-out follow it.",
    )
    offered_reservation_ids = fields.Many2many(
        comodel_name='res.partner',
        compute='_compute_offered_reservations',
        help="The reservations of this room that are not over. Worked out for the choice of a reservation, not stored.",
    )
    checkin_date = fields.Datetime(
        string="Check In",
        default=_default_checkin,
        help="Moment the card starts working. In New mode defaults to now; in Current mode inherits from the room's first guest card.",
    )
    checkout_date = fields.Datetime(
        string="Check Out",
        default=_default_checkout,
        help="Moment the card stops working. In New mode defaults to tomorrow at 09:00; in Current mode inherits from the room's first guest card. Maximum 30 days from check-in.",
    )
    mode = fields.Selection(
        selection=[
            ('new', 'New Reservation'),
            ('current', 'Current Reservation'),
        ],
        default=_compute_mode,
        help="New = open a fresh reservation and revoke any leftover cards; Current = add another card to the room's existing reservation.",
    )

    card_number = CutChar(
        string='The card number',
        size=10,
        required=True,
        help="Number printed on the RFID card or barcode. The wizard zero-pads to 10 digits before checking the card pool. The card of a guest who has left goes to the new guest and keeps its history; a card somebody still uses is refused with their name.",
    )

    @api.depends('room_id')
    def _compute_offered_reservations(self):
        for wiz in self:
            wiz.offered_reservation_ids = wiz.room_id._stays_not_over().contact_id.parent_id

    @api.onchange('booked_reservation_id')
    def _onchange_booked_reservation(self):
        if self.booked_reservation_id:
            self.checkin_date, self.checkout_date = self._days_of(self.room_id, self.booked_reservation_id)

    def write_card(self):
        if (self.checkout_date - self.checkin_date) < timedelta(seconds=1):
            raise UserError(_('Wrong validity interval'))
        if self.checkout_date <= fields.Datetime.now():
            raise UserError(self.env._(
                'The check-out has already passed, so the card would not open the door. Choose a later check-out.'))
        if not self.room_id:
            raise UserError(_('Please select a room'))
        if not self.card_number:
            raise UserError(_('Please scan a card'))
        if (self.checkout_date - self.checkin_date) > timedelta(days=30):
            raise UserError(_('The period for this card is more than 30 days'))

        if not self.reservation and not self.booked_reservation_id:
            raise UserError(self.env._('Choose the reservation this card is for.'))

        card_number = self.card_number.zfill(10)
        whose_stay_changed = False
        if self.reservation:
            # First, so that a card of the guests before can be used again.
            whose_stay_changed = self._end_the_stay_before()
        card = self._used_card(card_number)

        if self.reservation:
            parent = self.env['res.partner'].create({"name": self.reservation})
            count = 0
        else:
            parent = self.booked_reservation_id
            count = len(self.room_id._stays().filtered(lambda rel: rel.contact_id.parent_id == parent))

        guest = self.env['res.partner'].create({
            "name": _("Guest {n} for ").format(n=count + 1) + parent.name,
            "parent_id": parent.id,
            'hr_rfid_access_group_ids': [(0, 0, {
                'access_group_id': self.room_id.access_group_id.id,
                'activate_on': self.checkin_date,
                'expiration': self.checkout_date,
            })],
        })
        door = self.room_id.door_id.sudo()
        validity = {
            # The lock takes only cards of its type, and one that keeps its own
            # list of cards takes only cards made for such a list.
            'card_type': door.card_type.id,
            'cloud_card': not door.controller_id.external_db,
            'company_id': self._card_company().id,
            'activate_on': self.checkin_date,
            'deactivate_on': self.checkout_date,
            # A card for a later check-in waits switched off: the scheduler
            # gives the doors to a card only when it switches it on.
            'active': self.checkin_date <= fields.Datetime.now(),
            'stopped_by': False,
        }
        if card:
            # The same card, with its history.
            card._hand_over_to(guest)
            card.write(validity)
        else:
            self.env['hr.rfid.card'].create({
                **validity,
                'number': card_number,
                'contact_id': guest.id,
            })
        if whose_stay_changed:
            return {
                'type': 'ir.actions.client',
                'tag': 'display_notification',
                'params': {
                    'type': 'warning',
                    'message': whose_stay_changed,
                    'sticky': True,
                    'next': {'type': 'ir.actions.act_window_close'},
                },
            }

    def _card_company(self):
        return self.room_id.company_id or self.env.company

    def _end_the_stay_before(self):
        """A new reservation: the stays before it end when its guests come.

        With a check-in now they end now. What the guests have besides the room
        stays, and with it their card. A booking that starts when the new guests
        have left, or later, is not touched.

        :return: whose stay became shorter than agreed, for the receptionist;
                 empty when nobody's
        """
        now = fields.Datetime.now()
        until = max(self.checkin_date, now)
        stays = self.room_id._stays().filtered(
            lambda rel: not rel.activate_on or rel.activate_on < self.checkout_date)
        guests = stays.contact_id
        # Those with days left after the next guests come: some are in the
        # room until then, the others would have come later.
        longer = stays.filtered(lambda rel: rel.expiration > until)
        shortened = longer.filtered(
            lambda rel: not rel.activate_on or rel.activate_on <= now or rel.activate_on < until)
        cancelled = longer - shortened
        shortened_names = ', '.join(shortened.contact_id.mapped('name'))
        cancelled_names = ', '.join(cancelled.contact_id.mapped('name'))
        shortened.expiration = until
        ended = cancelled | stays.filtered(lambda rel: rel.expiration <= now)
        remaining = stays - ended
        ended.unlink()

        for guest in guests:
            access = guest.hr_rfid_access_group_ids._goes_on()
            if access - remaining:
                continue
            for card in guest.with_context(active_test=False).hr_rfid_card_ids:
                if not access:
                    # Stopped and not deleted: the passages stay with the card.
                    card.write({'active': False, 'stopped_by': 'hand'})
                elif not card.deactivate_on or card.deactivate_on > until:
                    # New dates alone would switch on a card stopped by hand.
                    card.write({'deactivate_on': until, 'stopped_by': card.stopped_by})

        lines = []
        if shortened_names:
            lines.append(self.env._(
                'The stay of %(guests)s in %(room)s now ends on %(end)s, earlier than agreed.',
                guests=shortened_names, room=self.room_id.name, end=format_datetime(self.env, until)))
        if cancelled_names:
            lines.append(self.env._(
                'The later stay of %(guests)s in %(room)s is cancelled.',
                guests=cancelled_names, room=self.room_id.name))
        return ' '.join(lines)

    def _used_card(self, number):
        """The card with this number, when it is free for the next guest.

        :raise UserError: when an employee, a contact or a guest still needs it
        """
        card = self.env['hr.rfid.card']._with_number(number, self._card_company())
        if card.employee_id:
            raise UserError(self.env._(
                'The card %(number)s belongs to the employee %(holder)s. Scan another card.',
                number=number, holder=card.employee_id.name,
            ))
        if card.contact_id and self._still_needed(card):
            raise UserError(self.env._(
                'The card %(number)s is in use by %(holder)s. Scan another card, '
                'or, if they no longer need this one, turn off "Active" on it and '
                'encode it again.',
                number=number, holder=card.contact_id.name,
            ))
        return card

    def _still_needed(self, card):
        """Whether the guest or the contact with this card still needs it.

        A guest's card was given for a stay: an access to the group of a room.
        """
        access = card.contact_id.hr_rfid_access_group_ids
        rooms = self.env['rfid_pms_base.room'].sudo().search([
            ('access_group_id', 'in', access.access_group_id.ids),
        ])
        stays = access.filtered(lambda rel: rel.access_group_id in rooms.access_group_id)
        return card._is_needed_by_its_contact(bool(stays), stays)
