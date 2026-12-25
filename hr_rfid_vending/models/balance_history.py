from odoo import _, fields, models, api


class BalanceHistory(models.Model):
    _name = 'hr.rfid.vending.balance.history'
    _description = 'Balance history for employees'
    _order = 'id desc'

    name = fields.Char(
        string='Person Responsible/Item',
        compute='_compute_name',
        help="Human-readable label — the operator who made the change for manual adjustments, the product name for vending sales, or 'Reversal: …' for reversed sales.",
    )

    person_responsible = fields.Many2one(
        'res.users',
        string='Person responsible for the change',
        default=lambda self: self.env.uid,
        readonly=True,
        help="User who triggered the balance change. For vending sales this is the system user; for manual top-ups it is the operator who used the wizard.",
    )

    balance_change = fields.Float(
        string='Balance change',
        help="How much was deposited/withdrawn from the employee's balance",
        required=True,
        readonly=True,
    )

    balance_result = fields.Float(
        string='Balance result',
        help='How much the balance was after the change',
        required=True,
        readonly=True,
    )

    recharge_balance_change = fields.Float(
        string='Personal Balance Change',
        readonly=True,
        help="How much of the change was taken from, or returned to, the employee's personal balance. "
             "The rest was company money. Empty for changes made before this was recorded.",
    )

    recharge_balance_result = fields.Float(
        string='Personal Balance Result',
        readonly=True,
        help="How much the employee's personal balance was after the change. "
             "Empty for changes made before this was recorded.",
    )

    balance_parts_known = fields.Boolean(
        string='Personal Part Recorded',
        readonly=True,
        help="Set when the entry records how much of the change was the employee's own money. "
             "Without it a reversal returns the whole amount to the company balance.",
    )

    employee_id = fields.Many2one(
        'hr.employee',
        string='Employee',
        required=True,
        ondelete='cascade',
        readonly=True,
        help="Employee whose vending balance changed. Cascades on delete — when the employee record is removed, their balance history is removed with them.",
    )
    department_id = fields.Many2one(
        'hr.department', 'Department',
        domain="['|', ('company_id', '=', False), ('company_id', '=', company_id)]",
        compute='_compute_department_id',
        store=True,
        help="Department of the employee at the time of the change. Stored so reports filter correctly even after the employee moves.",
    )

    vending_event_id = fields.Many2one(
        'hr.rfid.vending.event',
        string='Event',
        ondelete='set null',
        index='btree_not_null',
        readonly=True,
        help="Vending controller event that triggered the balance change (a sale or a sale reversal). Empty for manual operator adjustments.",
    )

    auto_refill_id = fields.Many2one(
        'hr.rfid.vending.auto.refill',
        string='Auto Refill Event',
        ondelete='set null',
        readonly=True,
        help="Auto-refill cron run that produced this credit. Empty for manual top-ups and for sales/reversals.",
    )

    item_id = fields.Many2one(
        'product.template',
        string='Item Sold',
        compute='_compute_item_sold',
        store=True,
        ondelete='set null',
        help="Product matching the item sold by the vending controller for this entry — copied from the linked vending event so it survives event archiving.",
    )

    kind = fields.Selection(
        [
            ('purchase', 'Purchase'),
            ('reversal', 'Reversal'),
            ('refill', 'Auto Refill'),
            ('manual', 'By Hand'),
        ],
        readonly=True,
        help="What changed the balance: an item bought, a purchase given back, the automatic refill, "
             "or a person. Empty for changes made before this was recorded that can no longer be told apart.",
    )

    reversed_line_id = fields.Many2one(
        'hr.rfid.vending.balance.history',
        string='Reversed Purchase',
        ondelete='set null',
        index='btree_not_null',
        readonly=True,
        help="The purchase this change gave back.",
    )

    @api.depends('employee_id')
    def _compute_department_id(self):
        """Not by the department itself: when the person moves, the money
        spent so far stays with the department it was spent in. A purchase is
        of the moment it was made, as its event is, however late the machine
        reported it."""
        for line in self:
            sold_at = line.kind == 'purchase' and line.vending_event_id.event_time
            line.department_id = line.employee_id._department_at(sold_at or line.create_date)

    def _is_purchase(self):
        """Kept in the line itself. A line without a kind (written before it was
        kept, or by an import) is told by its event, while there is one."""
        self.ensure_one()
        return self.kind == 'purchase' or bool(
            not self.kind and self.vending_event_id and self.balance_change < 0)

    def _is_reversal(self):
        """The same for the money of a purchase that came back."""
        self.ensure_one()
        return self.kind == 'reversal' or bool(
            not self.kind and self.vending_event_id and self.balance_change > 0)

    def _purchases(self):
        """Those of the lines that are purchases: money taken by a sale that was
        not given back, whenever it was given back."""
        sales = self.filtered(lambda bh: bh.balance_change < 0 and bh._is_purchase())
        # sudo: the reversal counts for whoever may see the purchase.
        reversals = self.sudo().search([
            ('balance_change', '>', 0),
            '|', ('reversed_line_id', 'in', sales.ids),
                 ('vending_event_id', 'in', sales.vending_event_id.ids),
        ])
        return sales.filtered(
            lambda bh: bh not in reversals.reversed_line_id
            and bh.vending_event_id not in reversals.vending_event_id
        )

    @api.depends('kind', 'balance_change', 'item_id', 'vending_event_id', 'person_responsible')
    def _compute_name(self):
        for it in self:
            if it._is_reversal():
                # Reversal record - show "Reversal: Product" or "Reversal"
                product = it.item_id.name or ''
                it.name = _('Reversal: %s') % product if product else _('Reversal')
            else:
                it.name = it.item_id.name or it.person_responsible.name

    @api.depends('vending_event_id.item_sold_id')
    def _compute_item_sold(self):
        for it in self:
            # A sale deleted later leaves the product it was about.
            it.item_id = it.vending_event_id.item_sold_id or it.item_id
