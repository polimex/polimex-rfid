from odoo import fields, models, api


class HrRFIDWebStack(models.Model):
    _inherit = 'hr.rfid.webstack'

    site_id = fields.Many2one(
        'hr.rfid.site', 
        string='Site', 
        ondelete='set null',
        help="Physical site where this communication module (webstack) is installed. "
             "Used for organizing network infrastructure and site-based management."
    )

    def write(self, vals):
        res = super().write(vals)
        if 'company_id' in vals or 'shared_company_ids' in vals:
            self._doors_of_the_module()._follow_the_companies_of_the_module()
        return res

    def _doors_of_the_module(self):
        # sudo: the doors decide for people of other companies as well.
        return self.env['hr.rfid.door'].sudo().search([
            '|', ('webstack_id', 'in', self.ids),
            ('reader_ids.barcode_webstack_id', 'in', self.ids)])
