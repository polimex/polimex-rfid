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

    def _why_it_is_still_off(self):
        """A card the leave stopped comes back with the end of the leave
        (hr.rfid.leave.block._restore): nobody has to switch it on."""
        self.ensure_one()
        # sudo: who manages the cards need not see the leaves.
        stopped_by_a_leave = (
            self.env["hr.rfid.leave.block"]
            .sudo()
            .search_count(
                [("state", "=", "active"), ("blocked_card_ids", "in", self.ids)],
                limit=1,
            )
        )
        if stopped_by_a_leave and self.stopped_by != "owner" and self._in_its_time():
            if not self.sudo().get_owner().active:
                return self.env._(
                    "Found, and still off: its owner is on leave and archived. It starts by itself when both are over."
                )
            return self.env._(
                "Found, and still off: its owner is on leave. It starts by itself when the leave is over."
            )
        return super()._why_it_is_still_off()
