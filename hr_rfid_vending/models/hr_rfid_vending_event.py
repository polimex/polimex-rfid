from odoo import fields, models, api
from odoo.fields import Domain
from odoo.tools import SQL
from odoo.addons.hr_rfid.models.event_cleanup import delete_old_events


class VendingEvents(models.Model):
    _name = 'hr.rfid.vending.event'
    _inherit = 'hr.rfid.event.user'
    _description = 'RFID Vending Event'
    _order = 'id desc'

    action_selection = [
        ('-1', 'Bad Data Error'),
        ('47', 'Purchase Complete'),
        ('48', 'Error'),  # TODO What type of error?
        ('49', 'Error'),  # TODO What type of error?
        ('50', 'Cash Put on a Card'),
        # ('64', 'Requesting User Balance'),
    ]

    # name = fields.Char(
    #     string='Document Name',
    #     readonly=True,
    #     default=lambda self: self.env['ir.sequence'].next_by_code('hr.rfid.vending.event.seq'),
    # )

    event_action = fields.Selection(
        selection_add=action_selection,
        ondelete={'-1': 'cascade',
                  '47': 'cascade',
                  '48': 'cascade',
                  '49': 'cascade',
                  '50': 'cascade'},
        string='Event Type',
        help="""Type of vending machine event that occurred.
        
• Purchase Complete (47): Successful product purchase transaction
• Cash Put on a Card (50): Money a person put in the machine to load their card
• Error (48/49): Various machine error conditions
• Bad Data Error (-1): Communication or data parsing error
        
Most common events are successful purchases (47).""",
    )

    # event_time = fields.Datetime(
    #     string='Timestamp',
    #     help='Time the event triggered',
    #     required=True,
    #     index=True,
    # )

    transaction_price = fields.Float(
        string='Transaction Amount',
        default=-1,
        help="""Amount charged for this vending transaction.
        
• Currency: Uses machine's configured currency/pricelist
• Source: Price determined by product configuration and machine pricelist
• Balance impact: This amount is deducted from employee's vending balance
• Value -1: Indicates no transaction amount (for non-purchase events)
        
Shows the actual cost of the purchased item."""
    )

    item_sold = fields.Integer(
        string='Item Slot Number',
        aggregator='count_distinct',
        help="""Physical slot/position number in the vending machine where the item was located.
        
• Hardware reference: Corresponds to machine's physical product slots
• Configuration: Used to map physical slots to products
• Maintenance: Helps identify which machine sections are most used
• Restocking: Useful for inventory management and restocking planning
        
This is the machine's internal slot identifier, not the product ID."""
    )

    # employee_id = fields.Many2one(
    #     'hr.employee',
    #     string='Employee',
    #     ondelete='set null',
    # )

    # card_id = fields.Many2one(
    #     'hr.rfid.card',
    #     string='Card',
    # )

    controller_id = fields.Many2one(
        'hr.rfid.ctrl',
        string='Vending Machine',
        help="""RFID controller/vending machine where this event occurred.
        
• Location tracking: Identifies which machine was used
• Machine management: Links events to specific hardware units
• Reporting: Enables machine-specific sales and usage analysis
• Maintenance: Helps track machine performance and issues
        
Useful for multi-machine installations and location-based reporting."""
    )

    command_id = fields.Many2one(
        'hr.rfid.command',
        string='System Response',
        readonly=True,
        ondelete='set null',
        index=True,
        help="""System command sent to the vending machine in response to this event.

• Communication: Links events to system responses and commands
• Debugging: Useful for troubleshooting communication issues
• Audit trail: Shows system's response to vending events
• Technical: Primarily used for system administration and debugging

Mostly relevant for technical users and system troubleshooting."""
    )

    item_sold_id = fields.Many2one(
        'product.template',
        string='Product Purchased',
        help="""Product that was purchased in this vending transaction.
        
• Product tracking: Links sales events to specific products
• Inventory: Helps track which products are selling well
• Reporting: Enables product-specific sales analysis
• Pricing: Connected to product price and pricelist settings
        
Empty for non-purchase events (errors, cash put on a card, etc.).""",
        ondelete='set null',
    )

    input_js = fields.Char(
        string='Raw Event Data',
        help="""Original JSON data received from the vending machine hardware.
        
• Debugging: Raw communication data for technical troubleshooting
• Audit: Complete record of machine communication
• Privacy: Only saved if 'Save Webstack Communications' is enabled
• Technical: Primarily for system administrators and developers
        
Contains technical details about the hardware communication."""
    )

    @api.autovacuum
    def _gc_delete_old_vending_events(self):
        """Delete the vending events older than their company keeps its events."""
        return delete_old_events(
            self,
            lambda company, cutoff: SQL(
                """
                SELECT e.id
                  FROM hr_rfid_vending_event e
             LEFT JOIN hr_rfid_reader r ON r.id = e.reader_id
                  JOIN hr_rfid_ctrl c ON c.id = COALESCE(e.controller_id, r.controller_id)
                  JOIN hr_rfid_webstack w ON w.id = c.webstack_id
                 WHERE e.event_time < %s
                   AND w.company_id IS NOT DISTINCT FROM %s
                """, cutoff, company.id or None))

    def _check_save_comms(self, vals):
        save_comms = self.env['ir.config_parameter'].sudo().get_param('hr_rfid.save_webstack_communications') in ['true', 'True']
        if not save_comms:
            if 'input_js' in vals:
                vals.pop('input_js')

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            self._check_save_comms(vals)
        return super(VendingEvents, self).create(vals_list)

    def write(self, vals):
        self._check_save_comms(vals)
        return super(VendingEvents, self).write(vals)

    # TODO: Replace this search() override with a proper ir.rule for group_customer.
    #  The current approach filters in Python (slow, breaks on auth='none' routes).
    #  Correct solution: add ir.rule on hr.rfid.vending.event that limits
    #  group_customer to records where employee_id is set, similar to
    #  hr_rfid_group_operator_vending_events_rule in security.xml.
    @api.model
    def search(self, *args, **kwargs):
        ret = super(VendingEvents, self).search(*args, **kwargs)

        if isinstance(ret, type(self)):
            user = self.env.user
            if user:
                has_customer = user.has_group('hr_rfid_vending.group_customer')
                has_operator = user.has_group('hr_rfid_vending.group_operator')

                if has_customer and not has_operator:
                    ret = ret.filtered(lambda a: a.employee_id)

        return ret

    @api.depends('item_sold_id.name')
    def _compute_user_ev_name(self):
        """A sale reads as the product, then the buyer; every other event as
        an access event does (hr_rfid). A sale with neither - a cash sale
        from a slot without a product - reads as its action, so every event
        has a name."""
        sales = self.filtered(lambda event: event.event_action == '47')
        super(VendingEvents, self - sales)._compute_user_ev_name()
        for sale in sales:
            parts = (sale.item_sold_id.name, sale.employee_id.name)
            sale.name = ' - '.join(part for part in parts if part) or sale.get_event_action_text()

    def _search_name_containing(self, operator, value):
        """A sale's name holds the product and the buyer; the others' are
        read as in hr_rfid."""
        sale = Domain('event_action', '=', '47')
        in_sale = [
            Domain('item_sold_id.name', operator, value),
            Domain('employee_id.name', operator, value),
        ]
        if '47' in self._search_name_actions(operator, value):
            in_sale.append(Domain('item_sold_id', '=', False) & Domain('employee_id', '=', False))
        return (~sale & super()._search_name_containing(operator, value)) | (sale & Domain.OR(in_sale))

    def _search_name_equal(self, name):
        """The events whose name is exactly ``name``; a sale's is "product -
        buyer", either part alone, or its action when it has neither."""
        sale = Domain('event_action', '=', '47')
        no_product = Domain('item_sold_id', '=', False)
        no_buyer = Domain('employee_id', '=', False)
        matches = [
            Domain('item_sold_id.name', '=', name) & no_buyer,
            no_product & Domain('employee_id.name', '=', name),
        ]
        # Either name may hold " - " itself, so every place it appears is a
        # possible boundary between the product and the buyer.
        cut = name.find(' - ')
        while cut != -1:
            matches.append(
                Domain('item_sold_id.name', '=', name[:cut])
                & Domain('employee_id.name', '=', name[cut + 3:])
            )
            cut = name.find(' - ', cut + 1)
        labels = dict(self._fields['event_action']._description_selection(self.env))
        if name == labels.get('47'):
            matches.append(no_product & no_buyer)
        return (~sale & super()._search_name_equal(name)) | (sale & Domain.OR(matches))
