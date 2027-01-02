from odoo import models

from .hr_rfid_ctrl import PRICES_FOLLOWED

# What a save of the product may change the price of a slot with. The product
# form keeps the fixed rules of the price lists beside the price.
PRICES = {'list_price', 'pricelist_rule_ids', 'fixed_pricelist_rule_ids'}


class ProductTemplate(models.Model):
    _name = 'product.template'
    _inherit = 'product.template'

    def _vending_machines(self):
        """The machines that have these products in a slot."""
        # sudo: whoever keeps the products need not have rights in the
        # machines, and the machine must show the new price all the same.
        return self.env['hr.rfid.ctrl.vending.row'].sudo().search([
            '|', '|', '|',
                ('item1', 'in', self.ids),
                ('item2', 'in', self.ids),
                ('item3', 'in', self.ids),
                ('item4', 'in', self.ids),
        ]).controller_id

    def write(self, vals):
        if PRICES.isdisjoint(vals):
            return super().write(vals)

        together = self.with_context(**{PRICES_FOLLOWED: True})
        with self._vending_machines()._vending_following_prices():
            return super(ProductTemplate, together).write(vals)
