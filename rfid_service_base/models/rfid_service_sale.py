from datetime import timedelta

from odoo import fields, models, api, _
from odoo.exceptions import UserError, ValidationError
from odoo.tools.misc import format_datetime

from .hr_rfid_access_group_contact_rel import CANCELLED_LASTS

import logging

_logger = logging.getLogger(__name__)

# A company is no customer of the till. Odoo 20 calls a company whoever has a VAT
# number, and a person who works for themselves has one: a company here is a
# contact with people of its own.
CUSTOMERS = [("type", "=", "contact"), ("child_ids", "not any", [("type", "=", "contact")])]


class BaseRFIDService(models.Model):
    _name = 'rfid.service.sale'
    _description = 'RFID Service Sales'
    # The AI connector may find service sales by their name.
    _mcp_search_by_name = True
    _order = 'create_date desc'
    _inherit = "mail.thread"

    # A cancelled period may be sold again. The name differs from the constraint
    # this replaces (_check_duplicates): Odoo keeps an index it finds under the
    # same name, with the old definition.
    _one_sale_for_a_period = models.UniqueIndex(
        "(service_id, start_date, end_date, partner_id) WHERE state IS DISTINCT FROM 'canceled'",
        "Only one service for same period for given Customer!",
    )

    name = fields.Char(
        string='Sale Reference',
        # The same numbering the sale wizard uses (data/data.xml).
        default=lambda self: self.env['ir.sequence'].next_by_code('base.rfid.service'),
        help="""Unique identifier for this service sale transaction.
        
• Purpose: Track and reference individual service sales
• Generation: Automatically generated using system sequence
• Usage: Used in customer communications, reports, and internal tracking
• Format: Follows company's configured numbering sequence
        
This reference number identifies the specific sale in the system."""
    )
    service_id = fields.Many2one(
        comodel_name='rfid.service',
        string="Service",
        required=True,
        help="""RFID service that was sold to the customer.
        
• Purpose: Links this sale to the specific service offering
• Configuration: Inherits all service settings (duration, access rights, etc.)
• Pricing: Service determines access permissions and time limits
• Required: Every sale must be linked to a service
        
The service defines what access and duration the customer receives."""
    )
    start_date = fields.Datetime(
        string="Access Start Date",
        required=True,
        help="""Date and time when customer access begins.
        
• Activation: Customer's card becomes active at this date/time
• Scheduling: Can be set for future activation (advance bookings)
• Timezone: Interpreted according to user's timezone settings
• Calculation: Combined with service duration to determine end date
        
Customer will be able to access designated areas starting from this date/time."""
    )
    end_date = fields.Datetime(
        string="Access End Date",
        required=True,
        help="""Date and time when customer access expires.
        
• Expiration: Customer's card becomes inactive at this date/time
• Calculation: Usually computed from start date + service duration
• Manual override: Can be manually adjusted for custom service periods
• Security: Access is automatically revoked after this date/time
        
Customer will lose access to designated areas after this date/time."""
    )

    state = fields.Selection(
        selection=[
            ('registered', 'Registered'),
            ('progress', 'Active'),
            ('finished', 'Finished'),
            ('canceled', 'Canceled')
        ], 
        string="Status",
        compute='_compute_state',
        store=True,
        tracking=True,
        help="""Current status of this service sale.
        
• Registered: Sale created but service period hasn't started yet
• Active: Service is currently active and customer has access
• Finished: Service period has ended or all visits have been used
• Canceled: Service was manually canceled before completion
        
Status is automatically calculated based on dates, visits, and access permissions."""
    )
    company_id = fields.Many2one(
        comodel_name='res.company',
        string='Company',
        related='service_id.company_id',
        help="Company that owns this sale - inherited from the underlying service. Used for multi-company record-rule scoping.",
    )
    partner_id = fields.Many2one(
        comodel_name='res.partner', 
        string='Customer', 
        check_company=True, 
        index=True,
        domain=CUSTOMERS,
        help="""Customer who purchased this service.
        
• Individual: Must be a person, not a company contact
• Creation: Can be created automatically during service sale process
• Communication: Used for sending emails and printing badges
• Tracking: Links all service sales to the same customer for history
        
This is the person who will receive access and communications about the service."""
    )
    card_id = fields.Many2one(
        comodel_name='hr.rfid.card', 
        string="RFID Card",
        check_company=True,
        help="""Physical or digital card assigned to the customer for access.
        
• Access method: Card that customer uses to gain physical access
• Card types: Can be RFID card or barcode card (the barcode can be shown on a phone screen)
• Creation: Automatically created during service sale process
• Security: Activated/deactivated according to service period
        
This is the physical/digital token the customer uses to access areas."""
    )
    card_number = fields.Char(
        related='card_id.number',
        string="Card Number",
        help="Unique identifier/number of the card assigned to this service sale."
    )
    access_group_contact_rel = fields.Many2one(
        comodel_name='hr.rfid.access.group.contact.rel', 
        string="Access Permission",
        check_company=True,
        help="""Technical link between customer and access group that grants permissions.
        
• Purpose: System record that actually grants access to doors/areas
• Timing: Controls when access starts and ends
• Visits: Tracks remaining visits for visit-based services
• Automatic: Created and managed automatically by the system
        
This is the technical record that enables physical access for the customer."""
    )
    card_end_before = fields.Datetime(
        string="Card End Before the Sale",
        readonly=True,
        copy=False,
        help="Until when the customer's own card is valid without the services they "
             "bought. When the sale is deleted, the card does not end before that. "
             "Empty when the card was given with a service, or does not expire.",
    )
    visits = fields.Integer(
        string='Remaining Visits',
        compute='_compute_visits',
        # The cashier reads the sale without the rights on the access behind
        # it, as the related field it replaces did.
        compute_sudo=True,
        help="How many more times the customer can come in on this service. Every "
             "entry through a door of the service takes one; at zero the service "
             "is over. A service sold for a period only, with no limit on visits, "
             "shows 0.",
    )

    @api.depends('access_group_contact_rel.visits_counting',
                 'access_group_contact_rel.permitted_visits',
                 'access_group_contact_rel.visits_counter')
    def _compute_visits(self):
        for sale in self:
            access = sale.access_group_contact_rel
            if access and access._has_a_visit_limit():
                sale.visits = max(access.permitted_visits - access.visits_counter, 0)
            else:
                sale.visits = 0

    # @api.depends('partner_id.hr_rfid_card_ids', 'partner_id.hr_rfid_access_group_ids')
    @api.depends('access_group_contact_rel', 'start_date', 'end_date')
    def _compute_state(self):
        for s in self:
            access = s.access_group_contact_rel
            if not s.start_date:
                start_date = access.activate_on
                end_date = access.expiration
            else:
                start_date = s.start_date
                end_date = s.end_date
            state = 'registered'
            if access and access._lasts_as_cancelled():
                # First: the dates of a cancelled sale may still be running.
                state = 'canceled'
            elif (start_date <= fields.Datetime.now() <= end_date) and access.active_for_visits():
                state = 'progress'
            elif (end_date <= fields.Datetime.now()) or not access.active_for_visits():
                state = 'finished'
            s.state = state

    def _begin_the_next_period(self):
        """The visits of these sales have run out: what the customer has paid
        for next begins now. Its end stays as sold."""
        now = fields.Datetime.now()
        for sale in self.filtered('partner_id'):
            following = self.search([
                ('service_id', '=', sale.service_id.id),
                ('partner_id', '=', sale.partner_id.id),
                ('access_group_contact_rel.activate_on', '>', now),
            ]).filtered(lambda s: s.access_group_contact_rel._goes_on())
            following = following.sorted(lambda s: s.access_group_contact_rel.activate_on)[:1]
            access = following.access_group_contact_rel
            same_doors = access.contact_id.hr_rfid_access_group_ids._goes_on().filtered_domain(
                [('access_group_id', '=', access.access_group_id.id)])
            if not following or same_doors.sorted('activate_on')[:1] != access:
                # Another access to the same doors - by hand, of another
                # service - runs or comes first: two of them cannot overlap.
                continue
            try:
                # By itself: the entry that used the last visit is recorded
                # also when the next period is refused.
                with self.env.cr.savepoint():
                    following._begin_now(now)
            except UserError as refusal:
                _logger.warning(
                    'The visits of %s have been used, and the next period %s was refused to begin: %s',
                    sale.name, following.name, refusal)
                following.message_post(body=self.env._(
                    'The visits of %(sale)s have been used, but this period could not start now: %(reason)s',
                    sale=sale.name, reason=str(refusal)))
                continue
            following.message_post(body=self.env._(
                'Started now: the visits of %(sale)s have been used.', sale=sale.name))

    def _begin_now(self, now):
        """A period paid for in advance begins at this moment, with its card."""
        self.ensure_one()
        self.access_group_contact_rel.activate_on = now
        self.start_date = now
        card = self.card_id
        if card.contact_id == self.partner_id and card.activate_on and card.activate_on > now:
            # Another card than the one just used: it waited for this
            # period. One stopped by hand stays stopped.
            card.write({
                'activate_on': now,
                'active': card.active or not card.stopped_by,
                'stopped_by': card.stopped_by,
            })

    def _access_it_lost(self):
        """The access of a sale nobody linked to it (old and imported sales).

        :raise UserError: when the customer has an open access to the doors of
                          the service, and it is not clear that this sale gave it
        """
        self.ensure_one()
        accesses = self.access_group_contact_rel.search([
            ('contact_id', '=', self.partner_id.id),
            ('access_group_id', '=', self.service_id.access_group_id.id),
            ('rfid_service_sale_id', '=', False),
        ])
        own = accesses.filtered(
            lambda rel: rel.activate_on == self.start_date and rel.expiration == self.end_date)
        if len(own) == 1:
            return own
        still_open = accesses._goes_on()
        if self.end_date <= fields.Datetime.now():
            # Over, and with it what it gave: the open ones are of something else.
            return own
        if still_open:
            raise UserError(self.env._(
                'It is not clear which access "%(sale)s" gave. %(customer)s has access to '
                '"%(group)s" for other days: %(periods)s. If it is from this sale, remove it '
                'from the contact. If it is not, change the "Access End Date" of the sale to '
                'yesterday. Then delete the sale again.',
                sale=self.name,
                customer=self.partner_id.name,
                group=self.service_id.access_group_id.name,
                periods=', '.join(
                    '%s - %s' % (
                        format_datetime(self.env, rel.activate_on),
                        rel.expiration and format_datetime(self.env, rel.expiration) or '...',
                    ) for rel in still_open),
            ))
        return own

    def unlink(self):
        """A deleted sale takes back its own access, and what it added to the card."""
        # Whoever may delete the sale needs no right on what stands behind it.
        sales = self.sudo()
        accesses = sales.access_group_contact_rel.filtered(lambda rel: not rel.rfid_service_sale_id - sales)
        for sale in sales:
            if not sale.access_group_contact_rel:
                accesses |= sale._access_it_lost()
        cards = [(sale.card_id, sale.partner_id, sale.end_date, sale.card_end_before) for sale in sales]
        res = super().unlink()
        accesses.unlink()
        for card, partner, end_date, own_end in cards:
            # The till made the card valid until the end of the sale. Any other
            # end date is not from it, and another holder has their own.
            if card.deactivate_on == end_date and card.contact_id == partner:
                self._shorten_the_card(card, own_end)
        return res

    @api.model
    def _shorten_the_card(self, card, own_end=False):
        """End the card with the last service of its holder that goes on.

        The customer's own card does not end before the day it had before it
        was sold a service (``own_end``). With nothing left the card ends now,
        so that the till can sell the bracelet to the next customer. A card
        that may be needed for an access given by hand keeps its period, when
        nobody knows what it was. A card stopped by hand stays stopped.
        """
        now = fields.Datetime.now()
        if not card.deactivate_on or card.deactivate_on <= now:
            return
        access = card.contact_id.hr_rfid_access_group_ids._goes_on()
        services = access.filtered('rfid_service_sale_id')
        if access - services and not own_end:
            return
        if services.filtered(lambda rel: not rel.expiration):
            return
        ends = services.mapped('expiration')
        if own_end and own_end > now:
            ends.append(own_end)
        if ends:
            vals = {'deactivate_on': min(card.deactivate_on, max(ends))}
        else:
            # Over, as the scheduler does it.
            vals = {
                'activate_on': min(card.activate_on or now, now),
                'deactivate_on': now,
                'active': False,
            }
        # New dates alone would mean that the card is to be used again.
        card.write({**vals, 'stopped_by': card.stopped_by})

    def extend_service(self):
        self.ensure_one()
        action = self.env["ir.actions.act_window"]._for_xml_id("rfid_service_base.sale_wiz_action")
        action["name"] = _("Extend RFID Service for %s" % self.partner_id.name)
        action['binding_model_id'] = self.service_id
        action['view_id'] = self.env.ref("rfid_service_base.sale_wiz_action").id
        # The cashier has no right on the cards; the number is on the sale they extend.
        card_number = self.card_number or self.partner_id.sudo().hr_rfid_card_ids[:1].number
        action["context"] = {
            'default_extend_sale_id': self.id,
            'default_service_id': self.service_id.id,
            'default_partner_id': self.partner_id and self.partner_id.id or self.card_id.contact_id.id,
            'default_card_number': card_number or False,
        }
        return action

    def partner_sales(self):
        self.ensure_one()
        action = self.env["ir.actions.act_window"]._for_xml_id("rfid_service_base.hr_rfid_service_sale_action")
        action["name"] = _('Service Calendar for %s', self.partner_id.display_name)
        action["domain"] = [('partner_id', '=', self.partner_id.id)]
        return action

    def email_card(self):
        self.ensure_one()
        if not self.partner_id.email:
            raise UserError(_('Please fill the Customer e-mail'))
        return self.partner_id.action_send_badge_email()

    def print_card(self):
        self.ensure_one()
        return self.env.ref('hr_rfid.action_report_res_partner_foldable_badge').report_action(self.partner_id)

    def cancel_sale(self):
        # The button is the cashier's. The access behind the sale is not theirs
        # to edit, so it is stopped for them - on the sales they may see.
        self.check_access('read')
        for s in self.sudo().filtered(lambda sale: sale.state not in ['finished', 'canceled']):
            now = fields.Datetime.now()
            access = s.access_group_contact_rel
            # A period that has not begun is closed where it stands: the one
            # that runs now may be another paid period of the same service.
            closed_on = access.activate_on if access and access.activate_on > now else now - timedelta(seconds=2)
            access.write({
                'activate_on': closed_on,
                'expiration': closed_on + CANCELLED_LASTS,
            })
            s.state = 'canceled'
            # In the database at once: only then may the same period be sold again.
            s.flush_recordset(['state'])
            s.message_post(body=_('Manually canceled service'), message_type='comment')

    def fix_partner(self):
        for sale in self:
            if not sale.card_id and sale.partner_id:
                sale.card_id = sale.partner_id.hr_rfid_card_ids and sale.partner_id.hr_rfid_card_ids[0]
                sale.card_number = sale.card_id.number
                if sale.card_number == sale.card_id.name:
                    sale.card_id.card_reference = sale.name
            if sale.partner_id != sale.card_id.contact_id and sale.partner_id and sale.card_id.contact_id:
                if not sale.partner_id.hr_rfid_card_ids:
                    old_contact = sale.partner_id
                    sale.card_id.contact_id.write({
                        'name': sale.partner_id.name,
                        'email': sale.partner_id.email,
                        'mobile': sale.partner_id.mobile,
                    })
                    sale.card_id.card_reference = sale.partner_id.name
                    sale.partner_id = sale.card_id.contact_id
                    self.env['rfid.service.sale'].search([('partner_id', '=', old_contact.id)]).write(
                        {'partner_id': sale.partner_id.id})
                    old_contact.unlink()
            elif not sale.partner_id:
                sale.partner_id = sale.card_id.contact_id
            if not sale.access_group_contact_rel and sale.partner_id:
                agcr_id = sale.partner_id.hr_rfid_access_group_ids.filtered(
                    lambda
                        agcr: agcr.activate_on.date() == sale.start_date.date() or agcr.expiration.date() == sale.end_date.date()
                    # lambda agcr: agcr.expiration.date() == sale.end_date.date()
                )
                sale.access_group_contact_rel = agcr_id
            sale._compute_state()

        return True
