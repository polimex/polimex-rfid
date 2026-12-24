import logging
import urllib.parse

import psycopg2

from odoo import http
from odoo.http import request

_logger = logging.getLogger(__name__)


class RfidLabelPreviewController(http.Controller):
    def _sample_label(self, service):
        """ZPL text of a sample label, and the address of its picture: a 1" x 11" wristband at 8dpmm.

        The picture is drawn by an outside service, and what it draws is in
        the address: only a sample goes there, never the customer's name, card
        number or dates. A template of the client's own that cannot be filled
        with a sample gives no picture, and never the real label in its place.
        """
        try:
            zpl_content = service._sample_label_zpl()
        except psycopg2.Error:
            raise
        except Exception:
            _logger.exception("The label template of service %s cannot show a sample", service.id)
            return '', False
        encoded_zpl = urllib.parse.quote(zpl_content)
        return zpl_content, f"https://api.labelary.com/v1/printers/8dpmm/labels/1x11/0/{encoded_zpl}"
    
    @http.route('/rfid/label/preview/<int:sale_id>', type='http', auth='user', website=False)
    def preview_label(self, sale_id, **kw):
        """Render the label preview page with Labelary integration."""
        sale = request.env['rfid.service.sale'].browse(sale_id)
        
        if not sale.exists():
            return request.not_found()
        
        # Check access rights
        try:
            sale.check_access('read')
        except Exception:
            return request.not_found()
        
        # Generate ZPL content using the sale's centralized method
        # This ensures consistency across all methods
        zpl_content, _ = sale._generate_zpl_content()
        
        # Ensure content is string
        if isinstance(zpl_content, bytes):
            zpl_content = zpl_content.decode('utf-8')
        
        _sample, labelary_url = self._sample_label(sale.service_id)
        
        # Render the preview template
        values = {
            'sale': sale,
            'zpl_content': zpl_content,
            'labelary_url': labelary_url,
        }
        
        return request.render('rfid_service_zpl_labels.label_preview_template', values)
    
    @http.route('/rfid/label/preview/service/<int:service_id>', type='http', auth='user', website=False)
    def preview_service_label(self, service_id, **kw):
        """Render the label preview page for a service without sale data."""
        service = request.env['rfid.service'].browse(service_id)
        
        if not service.exists():
            return request.not_found()
        
        # Check access rights
        try:
            service.check_access('read')
        except Exception:
            return request.not_found()
        
        zpl_content, labelary_url = self._sample_label(service)
        
        # Render the preview template with service info
        values = {
            'service': service,
            'sale': None,  # No sale data for service preview
            'zpl_content': zpl_content,
            'labelary_url': labelary_url,
        }
        
        return request.render('rfid_service_zpl_labels.label_preview_template', values)
