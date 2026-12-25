from odoo import models


class ProductTemplate(models.Model):
    _name = 'product.template'
    _inherit = 'product.template'

    def write(self, vals):
        if 'list_price' not in vals:
            return super(ProductTemplate, self).write(vals)


        # rec stands for record
        for rec in self:
            # sudo: whoever keeps the products need not have rights in the
            # machines, and the machine must show the new price all the same.
            item = rec.sudo()
            # The rows stay when another firmware makes a machine keep its own
            # prices: it is sent none, so no price can be refused for it.
            machines = self.env['hr.rfid.ctrl.vending.row'].sudo().search([
                '|', '|', '|',
                    ('item1', '=', rec.id),
                    ('item2', '=', rec.id),
                    ('item3', '=', rec.id),
                    ('item4', '=', rec.id),
            ]).controller_id.filtered(lambda ctrl: ctrl._vending_has_price_table())
            old_prices = {ctrl: ctrl._vending_item_price(item) for ctrl in machines}
            super(ProductTemplate, rec).write(vals)

            for ctrl, old_price in old_prices.items():
                # With a price list the machine may not use the Sales Price at
                # all. Then nothing about it has changed.
                if ctrl._vending_item_price(item) != old_price:
                    wiz = self.env['hr.rfid.ctrl.vending.settings'].sudo().with_context(active_ids=[ctrl.id]).create({})
                    wiz._write_price_table(changed=rec)
        return True
