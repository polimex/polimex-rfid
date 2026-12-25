from odoo import api, fields, models

# Vending firmwares that keep the price table Odoo writes and report the price
# of every sale: 16 and 20. The MDB firmware (21) keeps its prices in the
# machine and its sale events carry the credit left, not the price, so Odoo
# cannot book its sales yet and gives it no credit.
PRICE_TABLE_HW_VERSIONS = ('16', '20')

# The price table: rows of four numbers of 4 symbols, written '0H0L', the last
# slot of a row first. A slot without a price is 0F0F, which is also the highest
# price; the two rows after the prices keep one setting each, in the last number.
ITEMS_PER_ROW = 4
ROW_LENGTH = ITEMS_PER_ROW * 4
SHOW_PRICE_TIMEOUT_ROW = 0x13
SCALE_FACTOR_ROW = 0x14
EMPTY_SLOT = 0xFF

# How many of the last contents of a row are remembered. A machine reports the
# sales it made out of touch within days; prices change less often than that.
ROW_CONTENTS_KEPT = 10


class HrRfidControllerVending(models.Model):
    _name = 'hr.rfid.ctrl'
    _inherit = 'hr.rfid.ctrl'

    show_price_timeout = fields.Integer(
        string='Price Display Timeout',
        help="""Duration (in seconds) that product prices remain visible on the vending machine screen.
        
• Purpose: Control how long prices are displayed after selection
• Hardware: Automatically computed from controller's IO table configuration
• User experience: Longer timeouts give users more time to see prices
• Power saving: Shorter timeouts save screen power and reduce wear
        
This value is read from the vending machine's hardware settings.""",
        compute='_compute_show_price_timeout',
    )

    scale_factor = fields.Integer(
        string='Price Scale Factor',
        help="""Multiplier used to convert currency amounts to vending machine units.
        
• Purpose: Convert monetary values to hardware-compatible format
• Hardware: Automatically computed from controller's IO table configuration
• Calculation: Used internally for balance and price conversions
• Example: Scale factor of 5 means 1.50 currency = 30 machine units of 0.05
        
This value is read from the vending machine's hardware settings.""",
        compute='_compute_scale_factor',
    )

    cash_contained = fields.Float(
        string='Cash in Machine',
        help="""Current amount of physical cash stored in the vending machine.
        
• Purpose: Track cash accumulation from sales for collection purposes
• Updates: Automatically increased with each cash purchase and with cash loaded on a card at the machine
• Collection: Reduced when cash is physically collected from machine
• Management: Use cash collection wizard to record cash removal
        
Helps manage cash flow and collection schedules for vending operations.""",
        default=0
    )

    pricelist_id = fields.Many2one(
        'product.pricelist',
        string='Product Pricelist',
        help="""Pricelist used to determine product prices for this vending machine.
        
• Purpose: Set custom pricing for different vending machine locations
• Flexibility: Different machines can have different pricing strategies
• Integration: Works with Odoo's standard pricelist functionality
• Examples: Discounted prices for staff areas, premium pricing for visitor areas
        
Leave empty to use default product prices."""
    )

    is_vending = fields.Boolean(
        string='Is a Vending Machine',
        compute='_compute_vending_flags',
        help="Set when the controller runs a vending firmware: it works with card "
             "balances and vending counters instead of doors.",
    )

    has_vending_price_table = fields.Boolean(
        string='Prices Set in Odoo',
        compute='_compute_vending_flags',
        help="Set when the machine sells at the prices entered in Odoo. Machines "
             "that keep their own prices (MDB) do not show the Prices button.",
    )

    vending_rows_held = fields.Json(
        string="Prices in the Machine",
        readonly=True,
        copy=False,
        prefetch=False,
        help="The rows of the price table the machine has confirmed, and since when. "
        "A sale costs the price the machine had at that time, so prices that are "
        "still on their way to it are not charged.",
    )

    @api.depends("hw_version")
    def _compute_vending_flags(self):
        for ctrl in self:
            ctrl.is_vending = ctrl.is_vending_ctrl()
            ctrl.has_vending_price_table = ctrl._vending_has_price_table()

    def _vending_has_price_table(self):
        self.ensure_one()
        return self.hw_version in PRICE_TABLE_HW_VERSIONS

    def _vending_company(self):
        """The company whose money the machine takes."""
        return self.webstack_id.company_id or self.env.company

    def _vending_currency(self):
        self.ensure_one()
        return self._vending_company().currency_id

    # ------------------------------------------------------------------
    # Numbers, money and rows the way the machine keeps them
    # ------------------------------------------------------------------

    @api.model
    def _vending_symbols(self, number):
        """A number from 0 to 255 in the 4 symbols of the machine."""
        return "%02X%02X" % (number >> 4, number & 0x0F)

    @api.model
    def _vending_number(self, symbols):
        """The number in 4 symbols of the machine, None when they are not 4."""
        return int(symbols[1] + symbols[3], 16) if len(symbols) == 4 else None

    @api.model
    def _vending_money(self, units, scale):
        """So many steps of the machine in money; the step is in cents."""
        return units * scale / 100

    def _vending_row_sent(self, row):
        """A row (from 1) of the table last sent to the machine, or read from it."""
        self.ensure_one()
        return (self.io_table or "")[(row - 1) * ROW_LENGTH : row * ROW_LENGTH].upper()

    # ------------------------------------------------------------------
    # The prices the machine has confirmed
    # ------------------------------------------------------------------

    def _vending_note_rows(self, rows, written, since):
        """The machine has these rows now.

        :param rows: {row number: its 16 symbols}
        :param written: True when they were sent from Odoo, False when they
            were only read from the machine
        :param since: the moment of its answer
        """
        self.ensure_one()
        held = dict(self.vending_rows_held or {})
        since = fields.Datetime.to_string(since)
        for row, content in rows.items():
            contents = held.get(str(row), [])
            if (
                contents
                and contents[-1][1] == content
                and (contents[-1][2] or not written)
            ):
                continue
            held[str(row)] = [*contents, [since, content, written]][-ROW_CONTENTS_KEPT:]
        self.vending_rows_held = held

    def _vending_row_held(self, row, at=None):
        """What the machine had in a row at that moment.

        :return: (its 16 symbols, whether they were sent from Odoo, whether
            they have changed since), or None when it is not known
        """
        self.ensure_one()
        contents = (self.vending_rows_held or {}).get(str(row))
        if not contents:
            return None
        held = contents[-1]
        if at:
            at = fields.Datetime.to_string(at)
            # Before the first one known: the clock of the machine has stopped,
            # or it was never told. The present content is all there is.
            held = ([content for content in contents if content[0] <= at] or [held])[-1]
        return held[1], held[2], held is not contents[-1]

    def _vending_scale(self, at=None):
        """The Scale Factor the machine counted with at that moment.

        With 0 every amount would be nothing, and the coins a report tells of
        would be in nobody's balance. A machine that had none is counted with
        its present one, and with the one last sent when it has none yet.
        """
        for moment in (at, None):
            held = self._vending_row_held(SCALE_FACTOR_ROW, moment)
            number = held and self._vending_number(held[0][-4:])
            if number:
                return number
        return self.scale_factor

    def _vending_slot_units(self, row, place, content):
        """The price of a slot in a row, in steps; None when it has none."""
        units = self._vending_number(content[place * 4 : place * 4 + 4])
        return None if units == EMPTY_SLOT else units

    def _vending_charge(self, item_number, item, reported=0, sold_at=None, cash=False):
        """What a sale from this slot costs: the price the buyer saw.

        The firmware reads the price from its table when it REPORTS a sale, so a
        sale from before the prices changed is reported at the new one. The table
        of that time decides then, and the price reported while new prices are
        on their way or have not arrived.

        :param reported: the price the machine reported, in its steps
        :param sold_at: when the sale was made, now when not given
        :param cash: paid with coins, and so many went in as the machine asked
        :return: the price and, when the two sides differ, what the operator
            is to read about it
        """
        self.ensure_one()
        row, position = divmod(item_number - 1, ITEMS_PER_ROW)
        row, place = row + 1, ITEMS_PER_ROW - 1 - position
        currency = self._vending_currency()
        reported_price = self._vending_money(reported, self._vending_scale())

        sent_row, sent_scale_row = (
            self._vending_row_sent(row),
            self._vending_row_sent(SCALE_FACTOR_ROW),
        )
        sent = self._vending_slot_units(row, place, sent_row)
        sent_price = (
            None if sent is None else self._vending_money(sent, self.scale_factor)
        )

        held = self._vending_row_held(row, sold_at)
        held_scale = self._vending_row_held(SCALE_FACTOR_ROW, sold_at)
        content, written, changed = held or (sent_row, False, False)
        units = self._vending_slot_units(row, place, content)
        scale = self._vending_scale(sold_at)
        # 0000 is a free item for the machine. Only when it was sent from Odoo
        # did somebody mean it; otherwise the slot has no price.
        on_machine = None
        if scale and (units or (units == 0 and written)):
            on_machine = self._vending_money(units, scale)

        if on_machine is not None and (changed or (held_scale and held_scale[2])):
            if (
                reported in (0, units)
                or currency.compare_amounts(on_machine, reported_price) == 0
            ):
                return on_machine, ""
            return on_machine, self.env._(
                "%(item)s was charged at %(price).2f, its price when it was sold. The machine "
                "reported %(reported).2f, because its prices were changed after the sale.",
                item=item.name,
                price=on_machine,
                reported=reported_price,
            )

        confirmed = (
            held
            and held_scale
            and content == sent_row
            and held_scale[0] == sent_scale_row
        )
        no_price = units is None and sent is None
        if reported_price and not confirmed and not no_price:
            if (
                sent_price is None
                or currency.compare_amounts(sent_price, reported_price) == 0
            ):
                return reported_price, ""
            return reported_price, self.env._(
                "%(item)s was charged at %(price).2f, the price the machine reported: the "
                "%(sent).2f sent from Odoo has not reached it yet. If the command with the "
                "new prices failed, press Resend on it.",
                item=item.name,
                price=reported_price,
                sent=sent_price,
            )
        if reported == EMPTY_SLOT and no_price:
            # The highest price is written like a slot without one.
            return reported_price, ""

        price = self._vending_item_price(item) if on_machine is None else on_machine
        if price < 0:
            return reported_price, ""
        if currency.compare_amounts(price, reported_price) == 0:
            return price, ""
        if cash and reported_price:
            return reported_price, self.env._(
                "%(item)s was sold for cash at %(price).2f, the price the machine reported, but "
                "the price kept in Odoo for this machine is %(kept).2f.",
                item=item.name,
                price=reported_price,
                kept=price,
            )
        return price, self.env._(
            "%(item)s was charged at %(price).2f, the price kept in "
            "Odoo for this machine, but the machine reported a sale "
            "at %(reported).2f.",
            item=item.name,
            price=price,
            reported=reported_price,
        )

    def _vending_sale_price(self, item_number, item):
        """What a sale from this slot would be charged at now."""
        return self._vending_charge(item_number, item)[0]

    def _vending_item_price(self, item):
        """What this product costs on this machine by the prices in Odoo now:
        the price the Prices window sends.

        The machine's price list decides, and the sales price without one. In
        the currency of the machine's company, rounded as money is paid.
        """
        self.ensure_one()
        company = self._vending_company()
        currency = self._vending_currency()
        prices = self.pricelist_id.with_company(company)
        # Asked in the price list's own currency and converted here: core
        # returns a fixed price as it is written, whatever currency is asked.
        # An empty price list gives the sales price, in the company's currency.
        price = prices._get_product_price(item.with_company(company), 1)
        return (prices.currency_id or currency)._convert(price, currency, company)

    def _vending_problem_text(self, event_n, data):
        """What a vending machine's event 48 or 49 means, in words.

        The fields are read from the vending part of the event the way the
        protocol team read them from the three firmwares (protocol change D48,
        12.11.2026): the product byte is data[4:6], the code of event 48 is the
        "price high" byte data[6:8], and its meaning depends on the firmware.

        49 is not a fault: the credit went back to the card holder, either
        because nothing was chosen (product 0) or because the chosen item did
        not come out. 48 is the machine's own error code.
        """
        self.ensure_one()
        if len(data or "") < 8:
            # Too short to carry the vending part: say what came, not a guess.
            return self.env._(
                "The vending machine reported event %(event)d (data %(data)s).",
                event=event_n,
                data=data,
            )
        product = int(data[4:6], 16)
        if event_n == 49:
            if product == 0:
                return self.env._(
                    "The credit was returned to the card: nothing was chosen in time."
                )
            return self.env._(
                "Item %(item)d did not come out, and the credit was returned to the card.",
                item=product,
            )
        code = int(data[6:8], 16)
        if self.hw_version == "21":
            meanings = {
                0: self.env._("The MDB bus of the vending machine went silent."),
                1: self.env._("The MDB bus of the vending machine is talking again."),
                2: self.env._(
                    "The vending machine's link layer does not answer: a block was sent three "
                    "times without confirmation. Check the wiring and the transceiver."
                ),
                3: self.env._(
                    "The vending machine did not close a session the controller asked to close; "
                    "it was closed after 30 seconds. Check the vending machine's software."
                ),
                4: self.env._(
                    "The vending machine sent a command that is not implemented or comes out of order."
                ),
                6: self.env._(
                    "The vending controller lost its connection to the server."
                ),
                7: self.env._(
                    "The vending controller is connected to the server again."
                ),
            }
        else:
            meanings = {
                0: self.env._("The vending machine does not answer."),
                2: self.env._(
                    "The vending machine did not answer after a status request."
                ),
                # The firmware keeps the machine's own answer in the PIN
                # bytes and does not send it: the product byte is 0 here.
                4: self.env._(
                    "The vending machine sent a command the controller does not know."
                ),
                5: self.env._(
                    "Product error: the item number is out of range or the machine reported a "
                    "product error."
                ),
            }
            if self.hw_version == "16":
                meanings[1] = self.env._(
                    "The connection to the vending machine is back."
                )
        return meanings.get(code) or self.env._(
            "The vending machine reported error %(code)d (data %(data)s).",
            code=code,
            data=data,
        )

    @api.model
    def _convert_balance_to_ctrl(self, balance):
        self.ensure_one()
        # Balance in machine units: whole cents first, then whole units the
        # cents pay for. In floats 1.15 * 100 / 5 is 22.999..., and int()
        # would offer one unit less than the balance covers.
        cents = int(round(balance * 100))
        scale = self._vending_scale()
        balance = min(cents // scale, 0xFF) if scale > 0 else 0
        return self._vending_symbols(balance), balance

    @api.depends("io_table", "hw_version")
    def _compute_show_price_timeout(self):
        for ctrl in self:
            ctrl.show_price_timeout = ctrl._vending_table_setting(
                SHOW_PRICE_TIMEOUT_ROW
            )

    @api.depends("io_table", "hw_version")
    def _compute_scale_factor(self):
        for ctrl in self:
            ctrl.scale_factor = ctrl._vending_table_setting(SCALE_FACTOR_ROW)

    def _vending_table_setting(self, row):
        """0 for a controller that is no vending machine or has no such row."""
        if not self.is_vending_ctrl():
            return 0
        return self._vending_number(self._vending_row_sent(row)[-4:]) or 0

    def create_vending_rows(self):
        vend_rows_env = self.env['hr.rfid.ctrl.vending.row'].sudo()
        rows = self.env['hr.rfid.ctrl.vending.row']
        for ctrl in self:
            vend_rows_env.search([('controller_id', '=', ctrl.id)]).unlink()
            row_len = 8 * 2
            last_row = 18 * row_len

            for i in range(0, last_row, row_len):
                creation_dict = {
                    'row_num': str(int(i / row_len) + 1),
                    'controller_id': ctrl.id,
                }
                rows += vend_rows_env.create([creation_dict])
        return rows
    def write(self, vals):
        for ctrl in self:
            # Another device in its place, as the core sees it (F0): what the
            # old one said about its prices does not hold for it.
            another_device = any(
                name in vals and (vals[name] or "") != (ctrl[name] or "")
                for name in ("hw_version", "serial_number")
            )
            forgotten = {"vending_rows_held": False} if another_device else {}
            super(HrRfidControllerVending, ctrl).write({**vals, **forgotten})

            # The rows are the price table; a machine that keeps its own
            # prices has none to edit.
            if not ctrl._vending_has_price_table():
                continue

            if 'io_table' in vals:
                vend_rows_env = self.env['hr.rfid.ctrl.vending.row'].sudo()
                vend_rows = vend_rows_env.search([('controller_id', '=', ctrl.id)])
                if len(vend_rows) > 0:
                    continue
                ctrl.create_vending_rows()
