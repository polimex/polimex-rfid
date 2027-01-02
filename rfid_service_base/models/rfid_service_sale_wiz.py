from odoo import fields, models, api, _
from datetime import datetime, timedelta, date, time, timezone
from zoneinfo import ZoneInfo
from odoo.exceptions import LockError, UserError
from odoo.addons.base.models.ir_cron import _intervalTypes
from odoo.tools import SQL
from odoo.tools.date_utils import float_to_time
from odoo.tools.misc import format_datetime

from odoo.addons.hr_rfid.models.cut_char import CutChar

from .rfid_service_sale import CUSTOMERS

import requests

import logging

_logger = logging.getLogger(__name__)


class RfidServiceBaseSaleWiz(models.TransientModel):
    _name = 'rfid.service.sale.wiz'
    _description = 'Base RFID Service Sale Wizard'
    _inherit = ['balloon.mixin']

    def _get_service_sale_seq(self):
        return self.env['ir.sequence'].next_by_code('base.rfid.service')

    def _site_tz(self):
        """The clock the site runs on - the one the customer reads."""
        return ZoneInfo(self.env.user.tz or self.env.company.partner_id.tz
                        or 'UTC')

    def _to_utc(self, naive_local):
        return naive_local.replace(tzinfo=self._site_tz()).astimezone(
            timezone.utc).replace(tzinfo=None)

    def _local_date(self, moment=None):
        """The date it is AT THE SITE right now (or at the given moment)."""
        moment = moment or fields.Datetime.now()
        return moment.replace(tzinfo=timezone.utc).astimezone(self._site_tz()).date()

    def _opens_on(self, local_day):
        """When the service opens on that day of the site's calendar."""
        return self._to_utc(datetime.combine(
            local_day, float_to_time(self.service_id.time_interval_start)))

    def _paid_accesses(self):
        """The periods of this service the customer has paid for and can use.

        Read from the accesses, not from the dates of the sales: a cancelled
        service and one with no visits left are over whatever their dates say.
        """
        sales = self.env['rfid.service.sale'].sudo()
        if self.partner_id:
            sales = sales.search([
                ('service_id', '=', self.service_id.id),
                ('partner_id', '=', self.partner_id.id),
            ])
        sales |= self.extend_sale_id.sudo().filtered(lambda sale: sale.service_id == self.service_id)
        return sales.access_group_contact_rel._goes_on().filtered('expiration')

    def _calc_start(self):
        """When the period being sold begins: now, or after what is paid for.

        The next period of the same service starts when the running one ends,
        so that the customer loses no day and pays for none twice.
        """
        paid = self._paid_accesses().sorted('expiration')
        extended = self.extend_sale_id.sudo().access_group_contact_rel & paid
        start = self._first_start(extended.expiration)
        for access in paid:
            if access.activate_on < self._calc_end(start) and access.expiration > start:
                start = self._first_start(access.expiration)
        now = fields.Datetime.now()
        if start < now and self._an_access_ended_since(start):
            # Cancelled or used up after today's opening: the new period
            # cannot begin before the old one stopped.
            return now
        return start

    def _an_access_ended_since(self, moment):
        """Whether the customer had access to these doors after ``moment``, that
        is over or used up by now."""
        self.ensure_one()
        if not self.partner_id:
            return False
        had = self.env['hr.rfid.access.group.contact.rel'].sudo().search([
            ('contact_id', '=', self.partner_id.id),
            ('access_group_id', '=', self.service_id.access_group_id.id),
            ('activate_on', '<=', fields.Datetime.now()),
            ('expiration', '>', moment),
        ])
        return bool(had - had._goes_on())

    def _first_start(self, moment=None):
        """The first start of the service from ``moment`` on, or from now.

        Without a moment a service with opening hours starts at the opening of
        today, or of tomorrow when today's period is over. The day is read at
        every call, never as a default argument, and on the calendar of the
        site: the opening hours are the site's, not UTC.
        """
        now = fields.Datetime.now()
        if not self.fixed_time:
            return moment or now
        day = self._local_date(moment)
        start = self._opens_on(day)
        if (moment and start < moment) or self._calc_end(start) < now:
            start = self._opens_on(day + timedelta(days=1))
        return start

    def _calc_end(self, start_date=None):
        """When a period that begins at ``start_date`` ends.

        The only place that counts it: for the screen, and for the sale.
        """
        service_id = self.service_id
        time_interval_type = service_id.time_interval_type
        time_interval_number = service_id.time_interval_number
        time_interval_end = service_id.time_interval_end

        start = start_date or self.start_date
        if self.fixed_time:
            # The last day of the pass, and the hour the site closes on it -
            # both read on the SITE's calendar. Taken from the UTC date, a pass
            # sold in the evening ended on the wrong day.
            last_local_day = (self._local_date(start)
                              + _intervalTypes[time_interval_type](time_interval_number))
            return max(start, self._to_utc(datetime.combine(
                last_local_day, float_to_time(time_interval_end))))
        return start + _intervalTypes[time_interval_type](time_interval_number)

    extend_sale_id = fields.Many2one(
        comodel_name='rfid.service.sale',
        readonly=True,
        help="When set, the wizard runs in Extend mode - it adds time to the linked sale instead of creating a new one. Populated automatically from the Extend action on the existing sale.",
    )
    ext_start_date = fields.Datetime(
        string="Old start",
        related='extend_sale_id.start_date',
        readonly=True,
        help="Original start date of the sale being extended (shown for reference).",
    )
    ext_end_date = fields.Datetime(
        string="Old end",
        related='extend_sale_id.end_date',
        readonly=True,
        help="Original end date of the sale being extended (shown for reference). The new end below replaces it on confirmation.",
    )
    service_id = fields.Many2one(
        comodel_name='rfid.service',
        help="Catalog entry from which the card inherits its access group, time window and card type. Set automatically when the wizard is opened from a service.",
    )
    fixed_time = fields.Boolean(
        related='service_id.fixed_time',
        readonly=True,
        help="Mirrors the service's Fixed Time flag - when true, the end date snaps to a fixed daily cut-off instead of a rolling interval.",
    )
    generate_barcode_card = fields.Boolean(
        related='service_id.generate_barcode_card',
        readonly=True,
        help="Mirrors the service flag - when true, the wizard auto-generates a printable barcode instead of expecting a scanned RFID number.",
    )
    parent_id = fields.Many2one(
        comodel_name='res.partner',
        related='service_id.parent_id',
        readonly=True,
        help="Parent partner the new visitor contact will be filed under (inherited from the service template).",
    )
    partner_id = fields.Many2one(
        comodel_name='res.partner',
        domain=CUSTOMERS,
        check_company=True,
        help='The value will be generated automatic if empty!',
    )
    email = fields.Char(
        compute='_compute_partner_contact',
        readonly=False,
        store=True,
        help="Visitor email address. Pre-filled from the selected partner; editing here also updates the partner record on confirmation.",
    )
    mobile = fields.Char(
        compute='_compute_partner_contact',
        readonly=False,
        store=True,
        help="Visitor mobile/phone number. Pre-filled from the selected partner; editing here also updates the partner's phone field on confirmation (in Odoo 19 mobile was merged into phone).",
    )
    start_date = fields.Datetime(
        string="Service start",
        compute='_onchange_service_id',
        readonly=False,
        store=True,
        help="Moment the card becomes active. When the customer already has this service, it is the moment the paid period ends; otherwise it is now, or the opening time of the service. You can type another one.",
    )
    offered_start_date = fields.Datetime(
        help="The start the wizard offered last. A start that differs from it was typed by hand and is kept.",
    )
    end_date = fields.Datetime(
        string="Service end",
        compute='_onchange_start_date',
        readonly=False,
        store=True,
        help="Moment the card stops working. Calculated from start + the service's time interval; for Fixed Time services it snaps to the daily cut-off.",
    )
    offered_end_date = fields.Datetime(
        help="The end the wizard offered last. While the start and the service stay the same, an end typed by hand is kept.",
    )
    card_number = CutChar(
        string='The card number', size=10,
        required=True,
        help="The RFID number or generated barcode the visitor will carry. For RFID services, type or scan the printed number; for barcode services, the value is generated automatically.",
    )
    visits = fields.Integer(
        compute='_compute_visits',
        help="How many times the customer can come in on this service. A service sold for a period only has no limit and shows 0. Set on the service, not here.",
    )

    @api.depends('service_id.service_type', 'service_id.visits')
    def _compute_visits(self):
        for wiz in self:
            wiz.visits = 0 if wiz.service_id.service_type == 'time' else wiz.service_id.visits

    # def _inverse_end_date(self):
    #     self.end_date_manual = self.end_date

    @api.onchange('partner_id')
    def _compute_partner_contact(self):
        # `mobile` was merged into `phone` in Odoo 19; res.partner no longer
        # exposes a separate mobile field. The wizard keeps its own
        # `self.mobile` field for the UI label but mirrors the partner's
        # `phone` value here.
        self.mobile = self.partner_id.phone
        self.email = self.partner_id.email

    @api.depends('service_id', 'extend_sale_id', 'partner_id')
    def _onchange_service_id(self):
        now = fields.Datetime.now()
        for wiz in self:
            offered, start = wiz.offered_start_date, wiz._calc_start()
            if (offered and max(offered, start) <= now and not wiz.fixed_time and not wiz.extend_sale_id
                    and not wiz._an_access_ended_since(wiz.start_date or offered)):
                # Still "now", some seconds later: an end typed by the cashier
                # is not counted anew when they choose a customer.
                wiz.start_date = wiz.start_date or offered
                continue
            wiz.offered_start_date = start
            if wiz.start_date and wiz.start_date != offered:
                # Typed by the cashier, before the customer was chosen.
                continue
            wiz.start_date = start

    @api.depends('start_date', 'service_id')
    def _onchange_start_date(self):
        for wiz in self:
            end = wiz.start_date and wiz._calc_end()
            if wiz.end_date and end == wiz.offered_end_date:
                # The same period: an end typed by the cashier is kept.
                continue
            wiz.offered_end_date = end
            wiz.end_date = end

    def _sales_on(self, card):
        """The services sold to the holder of this card with this card."""
        return self.env['rfid.service.sale'].sudo().search([
            ('card_id', '=', card.id),
            ('partner_id', '=', card.contact_id.id),
        ])

    def _own_end_of(self, card):
        """Until when the customer's own card is valid without what they bought.

        The till made it last until the end of the previous sale: the day
        before that is written on that sale.
        """
        made_longer = self._sales_on(card).filtered(lambda sale: sale.end_date == card.deactivate_on)
        return made_longer[:1].card_end_before if made_longer else card.deactivate_on

    def _one_till_at_a_time(self):
        """Two tills that sell to one customer in the same moment would not see
        each other's sale, and sell the same days twice."""
        # Whoever sells need not have the right to change the customer.
        customer = self.partner_id.sudo()
        try:
            customer.lock_for_update(allow_referencing=True)
        except LockError as error:
            raise UserError(self.env._(
                '%(customer)s is being served at another till. Wait a moment and try again.',
                customer=customer.name,
            )) from error
        # The lock alone lets in a till that looked at the customer's periods
        # before the other sale was ready, and pressed after it. When the row is
        # also written, PostgreSQL stops that one, and Odoo serves its click
        # again from the beginning.
        self.env.cr.execute(SQL("UPDATE res_partner SET write_date = write_date WHERE id = %s", customer.id))

    def _gen_partner(self, partner_id=None, start_date=None, end_date=None):
        transaction_name = self._get_service_sale_seq()
        access_group_contact_rel = self.env['hr.rfid.access.group.contact.rel']
        if not partner_id:
            # The role of the services is enough to register a customer; the
            # right to edit all contacts is not needed at the till.
            partner_id = self.env['res.partner'].sudo().create({
                'name': transaction_name,
                'company_id': self.service_id.company_id.id,
                'phone': self.mobile,
                'email': self.email,
                'parent_id': self.parent_id.id,
            }).with_env(self.env)
        else:
            if partner_id.phone != self.mobile or partner_id.email != self.email:
                # A contact with a login is changed only by who has the right:
                # the new password of that login goes to this e-mail. A company
                # is no customer of the till at all (CUSTOMERS).
                known = partner_id.sudo().with_context(active_test=False)
                people = known.child_ids.filtered(lambda person: person.type == 'contact')
                own_rights = people or known.user_ids
                (partner_id if own_rights else partner_id.sudo()).write({
                    'phone': self.mobile,
                    'email': self.email,
                })
            access_group_contact_rel = self.env['hr.rfid.access.group.contact.rel'].sudo().search([
                ('access_group_id', '=', self.service_id.access_group_id.id),
                ('contact_id', '=', partner_id.id),
            ])
        for rel in access_group_contact_rel:
            if not rel.expiration:
                raise UserError(_('The partner have valid service for unlimited period!'))
        for rel in access_group_contact_rel._goes_on():
            if rel.activate_on < self.end_date and rel.expiration > self.start_date:
                raise UserError(self.env._(
                    '%(customer)s already has access for these days, until %(end)s. Choose a '
                    'start after that, or close this window and open the sale again.',
                    customer=partner_id.name, end=format_datetime(self.env, rel.expiration)))

        access_group_contact_rel = self.env['hr.rfid.access.group.contact.rel'].sudo().create({
            'access_group_id': self.service_id.access_group_id.id,
            'contact_id': partner_id.id,
            'activate_on': self.start_date,
            'expiration': self.end_date,
            'permitted_visits': self.visits,
            'visits_counting': self.visits > 0,
            'create_uid': self.env.user.id,
            'write_uid': self.env.user.id,
        })
        existing_card_id = self.env['hr.rfid.card']._with_number(self.card_number, self.service_id.company_id)
        if existing_card_id.employee_id:
            raise UserError(
                _("The card %s is already used by employee %s") % (self.card_number, existing_card_id.employee_id.name)
            )
        handed_over = existing_card_id and existing_card_id.contact_id != partner_id
        if handed_over:
            sales = self._sales_on(existing_card_id)
            if existing_card_id._is_needed_by_its_contact(bool(sales), sales.access_group_contact_rel):
                raise UserError(
                    _("The card %s is already used by partner %s") % (self.card_number, existing_card_id.contact_id.name)
                )
            existing_card_id._hand_over_to(partner_id)
        card_end_before = False
        if not existing_card_id:
            card_id = self.env['hr.rfid.card'].sudo().create({
                'contact_id': partner_id.id,
                'number': self.card_number,
                'card_type': self.service_id.card_type.id,
                'card_reference': '%s (%s)' % (partner_id.name, self.service_id.name),
                'company_id': self.service_id.company_id.id,
                'activate_on': self.start_date,
                'deactivate_on': self.end_date,
                'create_uid': self.env.user.id,
                'write_uid': self.env.user.id,
            })
        else:
            # A card given to the customer now is valid for the service, as a
            # new one is.
            activate_on, deactivate_on = self.start_date, self.end_date
            if not handed_over:
                # The customer's own card is valid at least as long as the
                # service. One with no end date does not expire, one with no
                # start is valid already, and both stay that way.
                activate_on = existing_card_id.activate_on and min(
                    activate_on, existing_card_id.activate_on)
                if existing_card_id.deactivate_on:
                    # Also when this sale does not make the card last longer: it
                    # may be the last one left, when the longer one is deleted.
                    card_end_before = self._own_end_of(existing_card_id)
                deactivate_on = existing_card_id.deactivate_on and max(
                    deactivate_on, existing_card_id.deactivate_on)
            vals = {
                'card_reference': '%s (%s)' % (partner_id.name, self.service_id.name),
                'company_id': self.service_id.company_id.id,
                'activate_on': activate_on,
                'deactivate_on': deactivate_on,
                'write_uid': self.env.user.id,
            }
            if not deactivate_on or not activate_on or activate_on <= fields.Datetime.now():
                # The customer is at the door now. The scheduler comes once a
                # minute.
                vals['active'] = True
            else:
                # Sold, it is to be used: it waits for its start, whoever
                # stopped it before.
                vals['stopped_by'] = False
            existing_card_id.sudo().write(vals)
            card_id = existing_card_id

        return partner_id, access_group_contact_rel, card_id, transaction_name, card_end_before

    def email_card(self):
        if not self.email and not self.partner_id:
            raise UserError(_('Please fill the e-mail in the form'))
        sale_id, partner_id, access_group_contact_rel, card_id = self._write_card()
        
        # Get the email compose action
        template = self.service_id.mail_template_id
        compose_form = self.env.ref('mail.email_compose_message_wizard_form')
        ctx = dict(
            default_model='res.partner',
            default_res_ids=self.partner_id.ids,
            default_partner_ids=[self.partner_id.id],
            default_use_template=bool(template),
            default_template_id=template and template.id,
            default_composition_mode='comment',
            custom_layout="mail.mail_notification_light",
        )
        
        email_action = {
            'name': _('Send Badge - Compose Email'),
            'type': 'ir.actions.act_window',
            'view_mode': 'form',
            'res_model': 'mail.compose.message',
            'views': [(compose_form.id, 'form')],
            'view_id': compose_form.id,
            'target': 'new',
            'context': ctx,
        }
        
        # Add close on report download behavior
        email_action.update({'close_on_report_download': True})
        
        return email_action

    def print_card(self):
        sale_id, partner_id, access_group_contact_rel, card_id = self._write_card()
        # Use the print template from the service if configured, otherwise use default
        if self.service_id.print_template_id:
            report_action = self.service_id.print_template_id.report_action(self.partner_id)
        else:
            report_action = self.env.ref('hr_rfid.action_report_res_partner_foldable_badge').report_action(self.partner_id)
        
        # Update the action to close the wizard after download
        report_action.update({'close_on_report_download': True})
        
        return report_action

    def write_card(self):
        sale_id, partner_id, access_group_contact_rel, card_id = self._write_card()
        if self.extend_sale_id:
            return self.env["ir.actions.act_window"]._for_xml_id("rfid_service_base.hr_rfid_service_sale_action")
        return {
            'type': 'ir.actions.client',
            'tag': 'reload',
        }
        # return self.balloon_success(
        #     title=_('Successful activation of %s' % self.service_id.name),
        #     message='%s service is registered for %s with card %s' % (sale_id.name, partner_id.name, card_id.number)
        # )

    def _write_card(self):
        if not self.card_number:
            raise UserError(_('Please scan a card'))
        if not self.start_date or not self.end_date:
            raise UserError(self.env._('Fill in "Service start" and "Service end", then register the sale again.'))
        if self.end_date < fields.Datetime.now():
            raise UserError(_(
                'The period for this sale ends in the past: it runs until '
                '%(end)s, and it is now %(now)s (%(tz)s). Check the dates '
                'and try again.',
                end=fields.Datetime.context_timestamp(self, self.end_date),
                now=fields.Datetime.context_timestamp(
                    self, fields.Datetime.now()),
                tz=self.env.user.tz or 'UTC',
            ))
        if not self.sudo().service_id.access_group_id.door_ids:
            raise UserError(_('The access group for this service have no any doors. Please fix it and try again!'))
        if self.partner_id:
            # A customer who is new is known to this till only.
            self._one_till_at_a_time()
        self.partner_id, access_group_contact_rel, card_id, transaction_name, card_end_before = self._gen_partner(
            self.partner_id, start_date=self.start_date, end_date=self.end_date)
        sale_id = self.env['rfid.service.sale'].sudo().create({
            'name': '%s (%s)' % (transaction_name, self.service_id.name),
            'service_id': self.service_id.id,
            'partner_id': self.partner_id.id,
            # The period sold is the one of the access. The dates on the wizard
            # are for the next sale by now: its customer has just got this one.
            'start_date': access_group_contact_rel.activate_on,
            'end_date': access_group_contact_rel.expiration,
            'card_id': card_id.id,
            'card_end_before': card_end_before,
            # create_uid / write_uid are auto-managed by Odoo - don't set them
            # manually, especially not with a recordset value (Odoo 19 rejects
            # `res.users` recordsets where an Integer FK is expected).
            'access_group_contact_rel': access_group_contact_rel.id
        })
        sale_id.sudo().message_subscribe(partner_ids=[self.partner_id.id])
        if self.extend_sale_id:
            # base_url = self.env['ir.config_parameter'].sudo().get_str('web.base.url')

            # link = f"{base_url}/web#id={sale_id.id}&model=rfid.service.sale&view_type=form"
            link = f"/web#id={sale_id.id}&model=rfid.service.sale&view_type=form"
            message = _("This Sale is extended by <a href='%s'>Sale %s</a>", link, sale_id.display_name)
            self.extend_sale_id.sudo().message_post(body=message, message_type='comment')

            # link = f"{base_url}/web#id={self.extend_sale_id.id}&model=rfid.service.sale&view_type=form"
            link = f"/web#id={self.extend_sale_id.id}&model=rfid.service.sale&view_type=form"
            message = _("This Sale extends <a href='%s'>Sale %s</a>", link, self.extend_sale_id.display_name)
            sale_id.sudo().message_post(body=message, message_type='comment')

        return sale_id, self.partner_id, access_group_contact_rel, card_id
