import pytz
from dateutil.relativedelta import relativedelta

from odoo import fields, models, api, _
from datetime import datetime, timedelta, date, time, timezone
from odoo.exceptions import UserError, ValidationError
from odoo.addons.base.models.ir_cron import _intervalTypes
from odoo.addons.resource.models.utils import float_to_time
from pytz import timezone, UTC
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
        return pytz.timezone(self.env.user.tz or self.env.company.partner_id.tz or 'UTC')

    def _calc_start(self):
        def _calc_start(start_date=fields.Date.today()):
            if self.fixed_time:
                dt = datetime.combine(start_date,
                                      float_to_time(service_id.time_interval_start))
            else:
                return fields.Datetime.now()
            return self._site_tz().localize(dt).astimezone(pytz.UTC).replace(tzinfo=None)

        service_id = self.service_id
        extend_sale_id = self.extend_sale_id
        if extend_sale_id:
            if fields.Datetime.now() < extend_sale_id.start_date:
                # "before"
                return _calc_start(extend_sale_id.end_date.date())
            elif extend_sale_id.start_date <= fields.Datetime.now() <= extend_sale_id.end_date:
                # "in"
                return _calc_start(extend_sale_id.end_date.date())
            else:
                # "after"
                return _calc_start()
        else:
            return _calc_start()

    def _calc_end(self, start_date=None):
        service_id = self.service_id
        time_interval_type = service_id.time_interval_type
        time_interval_number = service_id.time_interval_number
        time_interval_end = service_id.time_interval_end

        if self.fixed_time:
            new_date = (self.start_date or start_date) + _intervalTypes[time_interval_type](time_interval_number)
            new_time = float_to_time(time_interval_end)
            dt = datetime.combine(new_date.date(), new_time)
            dt = self._site_tz().localize(dt).astimezone(pytz.UTC).replace(tzinfo=None)
            return dt
        else:
            return (self.start_date or start_date) + _intervalTypes[time_interval_type](time_interval_number)

    extend_sale_id = fields.Many2one(
        comodel_name='rfid.service.sale',
        readonly=True
    )
    ext_start_date = fields.Datetime(
        string="Old start",
        related='extend_sale_id.start_date',
        readonly=True
    )
    ext_end_date = fields.Datetime(
        string="Old end",
        related='extend_sale_id.end_date',
        readonly=True
    )
    service_id = fields.Many2one(comodel_name='rfid.service')
    fixed_time = fields.Boolean(related='service_id.fixed_time', readonly=True)
    generate_barcode_card = fields.Boolean(
        related='service_id.generate_barcode_card',
        readonly=True
    )
    parent_id = fields.Many2one(
        comodel_name='res.partner',
        related='service_id.parent_id',
        readonly=True
    )
    partner_id = fields.Many2one(
        comodel_name='res.partner',
        domain=["&", ("is_company", "=", False), ("type", "=", "contact")],
        check_company=True,
        help='The value will be generated automatic if empty!',
    )
    email = fields.Char(
        compute='_compute_partner_contact',
        readonly=False,
        store=True
    )
    mobile = fields.Char(
        compute='_compute_partner_contact',
        readonly=False,
        store=True
    )
    start_date = fields.Datetime(
        string="Service start",
        compute='_onchange_service_id',
        readonly=False,
        store=True
    )
    end_date = fields.Datetime(
        string="Service end",
        compute='_onchange_start_date',
        readonly=False,
        store=True
        # inverse='_inverse_end_date',
    )
    # end_date_manual = fields.Datetime(
    #     string="Custom Service end",
    # )
    card_number = fields.Char(
        string='The card number', size=10,
        required=True,
    )
    visits = fields.Integer(related='service_id.visits')

    # def _inverse_end_date(self):
    #     self.end_date_manual = self.end_date

    @api.onchange('partner_id')
    def _compute_partner_contact(self):
        self.mobile = self.partner_id.mobile
        self.email = self.partner_id.email

    @api.onchange('service_id')
    @api.depends('service_id')
    def _onchange_service_id(self):
        calc_start = self._calc_start()
        calc_end = self._calc_end(start_date=calc_start)
        if (calc_end < fields.Datetime.now()) or (self.extend_sale_id and self.ext_end_date > calc_start):
            calc_end = calc_end + relativedelta(days=1)
            calc_start = calc_start + relativedelta(days=1)
        # self.write({
        #     'start_date': calc_start,
        #     'end_date': calc_end
        # })
        if calc_end < calc_start:
            calc_end = calc_start
        self.start_date = calc_start
        self.end_date = calc_end

    @api.onchange('start_date')
    @api.depends('start_date')
    def _onchange_start_date(self):
        calc_end = self._calc_end()
        if calc_end < self.start_date:
            calc_end = self.start_date
        self.end_date = calc_end

    def _still_serves_its_customer(self, card):
        """Whether the holder of this card would lose something with it."""

        def goes_on(access):
            return access.filtered(
                lambda rel: (not rel.expiration or rel.expiration > now) and rel.active_for_visits())

        now = fields.Datetime.now()
        sales = self.env['rfid.service.sale'].sudo().search([
            ('card_id', '=', card.id),
            ('partner_id', '=', card.contact_id.id),
        ])
        all_access = card.contact_id.sudo().hr_rfid_access_group_ids
        if not card.active:
            if card.stopped_by:
                return False
            # Off, and nobody stopped it: either its period is over, or it
            # waits for a service or an access that begins later.
            if card.activate_on and card.activate_on > now:
                return not sales or bool(goes_on(all_access))
            return bool(goes_on(sales.access_group_contact_rel))
        # A bracelet has an end date and was sold with a service. Any other
        # card that works is the holder's own.
        return not card.deactivate_on or not sales or bool(goes_on(all_access))

    def _gen_partner(self, partner_id=None, start_date=None, end_date=None):
        transaction_name = self._get_service_sale_seq()
        access_group_contact_rel = self.env['hr.rfid.access.group.contact.rel']
        if not partner_id:
            # The role of the services is enough to register a customer; the
            # right to edit all contacts is not needed at the till.
            partner_id = self.env['res.partner'].sudo().create({
                # 'name': '%s (%s)' % (transaction_name, self.service_id.name),
                'name': transaction_name,
                'company_id': self.service_id.company_id.id,
                'mobile': self.mobile,
                'email': self.email,
                'parent_id': self.parent_id.id,
            }).with_env(self.env)
        else:
            if partner_id.mobile != self.mobile or partner_id.email != self.email:
                # A contact with a login is changed only by who has the right:
                # the new password of that login goes to this e-mail. A company
                # is no customer of the till at all.
                own_rights = partner_id.is_company or partner_id.sudo().with_context(active_test=False).user_ids
                (partner_id if own_rights else partner_id.sudo()).write({
                    'mobile': self.mobile,
                    'email': self.email,
                })
            access_group_contact_rel = self.env['hr.rfid.access.group.contact.rel'].sudo().search([
                ('access_group_id', '=', self.service_id.access_group_id.id),
                ('contact_id', '=', partner_id.id),
            ])
        for rel in access_group_contact_rel:
            if not rel.expiration:
                raise UserError(_('The partner have valid service for unlimited period!'))
            if (self.start_date < rel.expiration < self.end_date) and rel.state:
                raise UserError(_('The partner have valid service for this period!'))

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
        # A card number is unique within a company (hr.rfid.card _card_uniq):
        # the card is the one of the service's company, or one that belongs
        # to no company. Another company's card with the same number is not
        # this customer's, and its holder is none of this cashier's business.
        company = self.service_id.company_id
        cards = self.env['hr.rfid.card'].sudo().with_context(active_test=False).search([
            ('number', '=', self.card_number),
            ('company_id', 'in', [company.id, False]),
        ], order='id')
        existing_card_id = cards.filtered(lambda c: c.company_id == company)[:1] or cards[:1]
        if existing_card_id.employee_id:
            raise UserError(
                _("The card %s is already used by employee %s") % (self.card_number, existing_card_id.employee_id.name)
            )
        handed_over = existing_card_id and existing_card_id.contact_id != partner_id
        if handed_over:
            if self._still_serves_its_customer(existing_card_id):
                raise UserError(
                    _("The card %s is already used by partner %s") % (self.card_number, existing_card_id.contact_id.name)
                )
            # Off before it changes hands: a card that works takes over the doors
            # of every access the next holder has, also of one that is over.
            existing_card_id.active = False
            existing_card_id.contact_id = partner_id.id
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
                # service. One with no end date does not expire, and stays
                # that way.
                activate_on = min(activate_on, existing_card_id.activate_on or activate_on)
                deactivate_on = existing_card_id.deactivate_on and max(
                    deactivate_on, existing_card_id.deactivate_on)
            vals = {
                'card_reference': '%s (%s)' % (partner_id.name, self.service_id.name),
                'company_id': self.service_id.company_id.id,
                'activate_on': activate_on,
                'deactivate_on': deactivate_on,
                'write_uid': self.env.user.id,
            }
            if not deactivate_on or activate_on <= fields.Datetime.now():
                # The customer is at the door now. The scheduler comes once a
                # minute, and never for a card with no end date.
                vals['active'] = True
            existing_card_id.sudo().write(vals)
            card_id = existing_card_id

        return partner_id, access_group_contact_rel, card_id, transaction_name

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
        if self.end_date < fields.Datetime.now():
            raise UserError(_('The period for this sale finish in the past. Please check details again!'))
        if not self.sudo().service_id.access_group_id.door_ids:
            raise UserError(_('The access group for this service have no any doors. Please fix it and try again!'))
        # if not self.partner_id:
        #     self.partner_id, access_group_contact_rel, card_id, transaction_name = self._gen_partner(
        #         start_date=self.start_date, end_date=self.end_date)
        # else:
        #     self.partner_id, access_group_contact_rel, card_id, transaction_name = self._gen_partner(self.partner_id,
        self.partner_id, access_group_contact_rel, card_id, transaction_name = self._gen_partner(self.partner_id,
                                                                                                 start_date=self.start_date,
                                                                                                 end_date=self.end_date)
        sale_id = self.env['rfid.service.sale'].sudo().create({
            'name': '%s (%s)' % (transaction_name, self.service_id.name),
            'service_id': self.service_id.id,
            'partner_id': self.partner_id.id,
            'start_date': self.start_date,
            'end_date': self.end_date,
            'card_id': card_id.id,
            'create_uid': self.env.user.id,
            'write_uid': self.env.user.id,
            'access_group_contact_rel': access_group_contact_rel.id
        })
        sale_id.sudo().message_subscribe(partner_ids=[self.partner_id.id])
        if self.extend_sale_id:
            # base_url = self.env['ir.config_parameter'].sudo().get_param('web.base.url')

            # link = f"{base_url}/web#id={sale_id.id}&model=rfid.service.sale&view_type=form"
            link = f"/web#id={sale_id.id}&model=rfid.service.sale&view_type=form"
            message = _("This Sale is extended by <a href='%s'>Sale %s</a>", link, sale_id.display_name)
            self.extend_sale_id.sudo().message_post(body=message, message_type='comment')

            # link = f"{base_url}/web#id={self.extend_sale_id.id}&model=rfid.service.sale&view_type=form"
            link = f"/web#id={self.extend_sale_id.id}&model=rfid.service.sale&view_type=form"
            message = _("This Sale extends <a href='%s'>Sale %s</a>", link, self.extend_sale_id.display_name)
            sale_id.sudo().message_post(body=message, message_type='comment')

        return sale_id, self.partner_id, access_group_contact_rel, card_id
