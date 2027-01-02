from odoo import http, _
from odoo.exceptions import AccessError, MissingError
from odoo.http import request
from odoo.addons.portal.controllers.portal import CustomerPortal, pager as portal_pager


class ProjectCustomerPortal(CustomerPortal):

    def _prepare_portal_counter_values(self, counter):
        if counter == 'service_count':
            # A customer has no right on the sales; the domain leaves only theirs.
            return 'rfid.service.sale', [('partner_id', '=', request.env.user.partner_id.id)], 'sudo'
        return super()._prepare_portal_counter_values(counter)

    @http.route(['/my/rfid_services'], type='http', auth="user", website=True, sitemap=False)
    def portal_my_services(self, access_token=None, p=1, **kw):
        partner = request.env.user.partner_id
        user_services = request.env['rfid.service.sale'].sudo().search(
            [('partner_id', '=', partner.id)])
        values = {
            'page_name': 'rfidservices',
            'services': user_services,
        }
        return request.render("rfid_service_portal.portal_rfid_service_sale_table", values)

    @http.route(['/my/rfid_service<int:card_id>'], type='http', auth="public", website=True, sitemap=False)
    def portal_my_service(self, card_id, access_token=None, **kw):
        try:
            card_sudo = self._document_check_access('hr.rfid.card', card_id, access_token)
        except (AccessError, MissingError):
            return request.redirect('/my')

        values = self._card_get_page_view_values(card_sudo, access_token, **kw)
        return request.render("hr_rfid_portal.portal_my_barcode", values)


