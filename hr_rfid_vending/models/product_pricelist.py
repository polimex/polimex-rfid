# Copyright 2026 Polimex Holding Ltd.
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
"""A machine shows the prices of its price list, so a change there is sent to it.

What changes a price without anybody saving a price list - a rule that starts
or ends by its date, a currency rate, a cost - is sent by the scheduled action
(hr.rfid.ctrl._vending_send_due_prices).
"""

from odoo import api, models

from .hr_rfid_ctrl import PRICES_FOLLOWED


class ProductPricelist(models.Model):
    _inherit = "product.pricelist"

    def _vending_machines(self):
        """The machines that sell at these price lists, or at one based on them."""
        # sudo: whoever keeps the prices need not see the machines, nor the
        # price lists of another company based on a shared one.
        rules = self.env["product.pricelist.item"].sudo()
        price_lists = found = self.sudo()
        while found:
            based_on_them = rules.search(
                [("base", "=", "pricelist"), ("base_pricelist_id", "in", found.ids)]
            )
            found = based_on_them.pricelist_id - price_lists
            price_lists |= found
        return (
            self.env["hr.rfid.ctrl"]
            .sudo()
            .search([("pricelist_id", "in", price_lists.ids)])
        )

    def write(self, vals):
        # The form saves the rules with the price list: they are sent together.
        together = self.with_context(**{PRICES_FOLLOWED: True})
        with self._vending_machines()._vending_following_prices():
            return super(ProductPricelist, together).write(vals)

    def unlink(self):
        with self._vending_machines()._vending_following_prices():
            return super().unlink()


class ProductPricelistItem(models.Model):
    _inherit = "product.pricelist.item"

    @api.model_create_multi
    def create(self, vals_list):
        price_lists = self.env["product.pricelist"].browse(
            {vals["pricelist_id"] for vals in vals_list if vals.get("pricelist_id")}
        )
        if any("pricelist_id" not in vals for vals in vals_list):
            price_lists |= price_lists.browse(
                self.default_get(["pricelist_id"]).get("pricelist_id")
            )
        with price_lists._vending_machines()._vending_following_prices():
            return super().create(vals_list)

    def write(self, vals):
        price_lists = self.pricelist_id
        if vals.get("pricelist_id"):
            price_lists |= price_lists.browse(vals["pricelist_id"])
        with price_lists._vending_machines()._vending_following_prices():
            return super().write(vals)

    def unlink(self):
        with self.pricelist_id._vending_machines()._vending_following_prices():
            return super().unlink()
