# -*- coding: utf-8 -*-
from odoo import api, exceptions, fields, models
from odoo.tools import format_amount


class CashCollectLog(models.Model):
    _name = 'hr.rfid.ctrl.cash.log'
    _description = 'Cash Collect log from Vending Machines'

    controller_id = fields.Many2one(
        'hr.rfid.ctrl',
        required=True,
        readonly=True,
        string="Vending Machine",
        help="Vending machine from which cash was collected. Set automatically based on the collection event."
    )
    currency_id = fields.Many2one(
        "res.currency",
        string="Currency",
        compute="_compute_currency_id",
        store=True,
        help="Currency of the company the machine belonged to when the cash was collected.",
    )
    value = fields.Monetary(
        string='Amount Collected',
        help="""Amount of physical cash collected from the vending machine.
        
• Physical cash: Real money removed from machine's cash storage
• Tracking: Logged for audit trail and cash management
• Machine update: Reduces the machine's cash_contained amount
• Currency: Uses the currency of the machine's company
        
Record the actual amount of cash physically removed from the machine.""",
        readonly=True,
        required=True,
    )

    # Not on the company: money already collected stays in the currency it was
    # collected in when the company changes its own.
    @api.depends('controller_id')
    def _compute_currency_id(self):
        for log in self:
            log.currency_id = log.controller_id._vending_currency()

class CashCollectWiz(models.TransientModel):
    _name = 'hr.rfid.ctrl.cash.wiz'
    _description = 'Wizard for Collect cash from Vending Machine'

    def _default_ctrl(self):
        return self.env['hr.rfid.ctrl'].browse(self.env.context.get('active_ids'))

    def _default_value(self):
        ctrl_id = self._default_ctrl()
        return ctrl_id.cash_contained

    controller_ids = fields.Many2many(
        'hr.rfid.ctrl',
        required=True,
        readonly=True,
        default=_default_ctrl,
        string="Vending Machines",
        help="""Vending machines from which cash will be collected.
        
• Multiple machines: Can collect from several machines at once
• Batch operation: Efficient for route-based cash collection
• Pre-selected: Based on current context or selection
• Validation: System ensures machines have sufficient cash
        
Select all machines from which you are physically collecting cash."""
    )
    currency_id = fields.Many2one(
        "res.currency",
        string="Currency",
        readonly=True,
        default=lambda self: self._default_ctrl()[:1]._vending_company().currency_id,
        help="Currency of the company the machine belongs to.",
    )
    value = fields.Monetary(
        string='Collection Amount',
        help="""Amount of cash to collect from each selected vending machine.
        
• Per machine: This amount applies to each selected machine
• Validation: Cannot exceed the cash currently in each machine
• Default: Pre-filled with current cash amount if single machine selected
• Tracking: Creates collection log entries for audit purposes
        
Enter the amount you are physically removing from the machines.""",
        required=True,
        default=_default_value,
    )

    def collect(self):
        for e in self.controller_ids:
            currency = e._vending_currency()
            # Compared in whole cents: the sum of the sales is 0.7999... where
            # 0.80 are in the machine.
            if currency.compare_amounts(e.cash_contained, self.value) < 0:
                raise exceptions.ValidationError(self.env._(
                    "The collected cash is more than the amount in the machine, %(amount)s. "
                    "Enter that amount or less.",
                    amount=format_amount(self.env, e.cash_contained, currency),
                ))

            e.message_post(
                body=self.env._(
                    "Cash collected by hand: %(amount)s",
                    amount=format_amount(self.env, self.value, currency),
                )
            )
            self.env['hr.rfid.ctrl.cash.log'].create({
              'controller_id': e.id,
              'value': self.value
            })
            e.cash_contained = currency.round(e.cash_contained - self.value)
