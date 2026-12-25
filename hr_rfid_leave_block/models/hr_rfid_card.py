# Part of Polimex Modules. See LICENSE file for full copyright and licensing details.
from odoo import fields, models


class HrRfidCard(models.Model):
    _inherit = "hr.rfid.card"

    def _that_may_begin(self):
        """A card whose start comes while its holder is on leave begins when
        the leave is over."""
        cards = super()._that_may_begin()
        now = fields.Datetime.now()
        # sudo: the check of every minute decides for the cards of everybody.
        away = (
            self.env["hr.leave"]
            .sudo()
            .search(
                [
                    ("employee_id", "in", cards.employee_id.ids),
                    ("state", "=", "validate"),
                    ("date_from", "<=", now),
                    ("date_to", ">", now),
                ]
            )
            .employee_id
        )
        return cards.filtered(lambda card: card.employee_id not in away)
