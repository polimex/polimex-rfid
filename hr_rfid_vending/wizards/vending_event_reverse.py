from odoo import fields, models, _
from odoo.exceptions import UserError


class VendingEventReverse(models.TransientModel):
    _name = 'hr.rfid.vending.event.reverse'
    _description = 'Reverse Vending Purchase'

    event_id = fields.Many2one(
        'hr.rfid.vending.event',
        required=True,
        readonly=True,
        default=lambda self: self.env.context.get('active_id'),
        help="Vending event being reversed. Set automatically from the active record when the wizard is opened.",
    )
    reason = fields.Text(
        string='Reason',
        required=True,
        help="Audit note explaining why the purchase is reversed (machine jam, double-charge, customer dispute, etc.). Stored on the original event's chatter.",
    )

    def _history_of(self, event):
        # sudo: an operator limited to their own department may not see the
        # lines of a person who has moved, and would return the money twice.
        return self.env['hr.rfid.vending.balance.history'].sudo().search(
            [('vending_event_id', '=', event.id)], order='id',
        )

    def _is_already_reversed(self, event):
        """Check if this purchase already has a positive balance_history
        record (= already reversed)."""
        return any(bh.balance_change > 0 for bh in self._history_of(event))

    def action_reverse(self):
        """Give the money of a purchase back, each part where it came from.

        Two operators pressing at the same moment both change the balance of
        the same employee, so PostgreSQL refuses the second one; Odoo repeats
        the request and it then finds the purchase already reversed.
        """
        self.ensure_one()
        event = self.event_id

        if event.event_action != '47':
            raise UserError(_('Only purchase events can be reversed.'))
        if event.card_id and not event.employee_id:
            raise UserError(self.env._(
                "This sale was on card %(card)s and no employee is recorded for it. "
                "No balance was charged, so there is nothing to give back.",
                card=event.card_id.number,
            ))
        if not event.employee_id:
            raise UserError(_('Cannot reverse a cash purchase (no employee).'))
        if self._is_already_reversed(event):
            raise UserError(_('This event has already been reversed.'))

        # Of what the purchase took from the personal balance, only the money
        # the person had there, up to the price, was their own. The rest was a
        # debt to the company. Lines from before the parts were recorded hold 0
        # here: all of it goes to the company balance.
        paid = self._history_of(event).filtered(lambda bh: bh.balance_change < 0)[:1]
        taken = -paid.recharge_balance_change
        had = paid.recharge_balance_result + taken
        event.employee_id.hr_rfid_vending_add_to_balance(
            event.transaction_price, ev=event.id,
            personal=max(0, min(taken, had, event.transaction_price)),
            kind='reversal', reversed_line_id=paid.id,
        )

        # Post reason as chatter message on original event
        event.message_post(
            body=_('Reversed by %s. Reason: %s') % (
                self.env.user.name, self.reason),
        )

        # Show balance history for this event (purchase + reversal)
        return {
            'type': 'ir.actions.act_window',
            'name': _('Reversal: %s') % event.name,
            'res_model': 'hr.rfid.vending.balance.history',
            'view_mode': 'list,form',
            'domain': [('vending_event_id', '=', event.id)],
            'target': 'current',
        }
