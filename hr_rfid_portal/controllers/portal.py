import json
from collections import OrderedDict
from operator import itemgetter
from markupsafe import Markup
from werkzeug.exceptions import NotFound

from odoo import http, _
from odoo.exceptions import AccessError, MissingError
from odoo.http import request, content_disposition
from odoo.addons.portal.controllers.portal import CustomerPortal, pager as portal_pager


class RFIDCustomerPortal(CustomerPortal):

    def _rfid_own_domain(self):
        """The cards and the events of the visitor: kept with the employee when
        they are one, otherwise with their contact. The tiles count by it and
        the pages list by it."""
        partner = request.env.user.partner_id
        if partner.is_employee:
            return [('employee_id', '=', partner.employee_ids[0].id)]
        return [('contact_id', '=', partner.id)]

    def _prepare_home_portal_values(self, counters):
        values = super()._prepare_home_portal_values(counters)
        if 'barcode_count' in counters:
            values['barcode_count'] = request.env['hr.rfid.card'].sudo().search_count([
                ('card_type', '=', request.env.ref('hr_rfid.hr_rfid_card_type_barcode').id),
                *self._rfid_own_domain(),
            ])
        if 'card_count' in counters:
            values['card_count'] = request.env['hr.rfid.card'].sudo().search_count([
                ('card_type', '!=', request.env.ref('hr_rfid.hr_rfid_card_type_barcode').id),
                *self._rfid_own_domain(),
            ])
        if 'event_count' in counters:
            values['event_count'] = request.env['hr.rfid.event.user'].sudo().search_count(
                self._rfid_own_domain())
        return values

    def _card_get_page_view_values(self, card, access_token, **kwargs):
        try:
            card_accessible = bool(card and self._document_check_access('hr.rfid.card', card.id))
        except (AccessError, MissingError):
            card_accessible = False
        values = {
            'page_name': _('Web card for %s' % card.get_owner().name),
            'card': card,
            'owner': card.get_owner(),
            'user': request.env.user,
            'card_accessible': card_accessible,
            # Whoever issued the card, not whose site it is opened from.
            'company': card.company_id or request.env.company,
        }
        return values

    @http.route(['/my/webcards'], type='http', auth="user", website=True)
    def portal_my_webcards(self, **kw):
        user_id = request.env.user
        if not user_id:
            return request.redirect('/my')
        domain = [
            ('card_type', '=', request.env.ref('hr_rfid.hr_rfid_card_type_barcode').id),
            *self._rfid_own_domain(),
        ]
        user_barcode_cards = request.env['hr.rfid.card'].sudo().search(domain)
        values = {
            'page_name': 'webcards',
            'cards': user_barcode_cards,
        }
        return request.render("hr_rfid_portal.portal_barcode_table", values)

    @http.route(['/my/webcard/<int:card_id>'], type='http', auth="public", website=True, sitemap=False)
    def portal_my_webcard(self, card_id, access_token=None, **kw):
        try:
            card_sudo = self._document_check_access('hr.rfid.card', card_id, access_token)
        except (AccessError, MissingError):
            raise NotFound
        if not card_sudo:
            raise NotFound
        user = request.env.user
        if user._is_public() or not user.tz:
            # A guest has no clock of their own here: the badge is read by the
            # one of its holder, then of the working hours of the company, then
            # of the company's own contact.
            owner = card_sudo.get_owner()
            company = card_sudo.company_id
            tz = (
                (owner and owner.tz)
                or company.resource_calendar_id.tz
                or company.partner_id.tz
            )
            if tz:
                request.update_context(tz=tz)
                card_sudo = card_sudo.with_context(tz=tz)
        if kw.get('report_type',False) == 'pdf':
            report_name = 'Foldable Badge - %s' % (card_sudo.get_owner().display_name or 'Access Badge').replace('/','')
            pdf = \
                request.env['ir.actions.report'].sudo()._render_qweb_pdf(
                    'hr_rfid.action_report_hr_rfid_card_foldable_badge', [card_id])[0]
            pdfhttpheaders = [
                ('Content-Type', 'application/pdf'),
                ('Content-Length', len(pdf)),
                ('Content-Disposition', content_disposition(f'{report_name}.pdf')),
            ]
            return request.make_response(pdf, headers=pdfhttpheaders)
        else:
            values = self._card_get_page_view_values(card_sudo, access_token, **kw)
            return request.render("hr_rfid_portal.portal_my_barcode", values)

    @http.route(['/my/events', '/my/events/page/<int:page>'], type='http', auth="user", website=True)
    def portal_my_events(self, page=1, **kw):
        user_id = request.env.user
        if not user_id:
            return request.redirect('/my')
        domain = self._rfid_own_domain()
        event_count = request.env['hr.rfid.event.user'].sudo().search_count(domain)
        pager_values = portal_pager(
            url='/my/events',
            total=event_count,
            page=page,
            step=self._items_per_page,
        )
        user_events = request.env['hr.rfid.event.user'].sudo().search(
            domain, order='event_time desc', limit=self._items_per_page, offset=pager_values['offset'])
        values = {
            'page_name': 'events',
            'events': user_events,
            'pager': pager_values,
        }
        return request.render("hr_rfid_portal.portal_user_event_table", values)
