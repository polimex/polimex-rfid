from odoo import exceptions, fields, models
from odoo.tools import format_amount

from .hr_rfid_ctrl import EMPTY_SLOT, ROW_LENGTH


class HrRfidVendingSettingsWiz(models.TransientModel):
    _name = 'hr.rfid.ctrl.vending.settings'
    _description = 'Vending Machine Settings'

    def _default_ctrl(self):
        return self.env['hr.rfid.ctrl'].browse(self.env.context.get('active_ids'))

    def _default_io_rows(self):
        ctrl = self._default_ctrl()
        ret = self.env['hr.rfid.ctrl.vending.row'].search([('controller_id', '=', ctrl.id)])
        if len(ret) == 0:
            ctrl.create_vending_rows()
        ret = self.env['hr.rfid.ctrl.vending.row'].search([('controller_id', '=', ctrl.id)])
        return ret

    def _default_show_price_timeout(self):
        ctrl = self._default_ctrl()
        return ctrl.show_price_timeout or 10

    def _default_scale_factor(self):
        ctrl = self._default_ctrl()
        return ctrl.scale_factor or 5

    controller_id = fields.Many2one(
        'hr.rfid.ctrl',
        default=_default_ctrl,
        required=True,
        ondelete='cascade',
        help="Vending controller being configured. Set automatically from the active record when the wizard is opened.",
    )

    vending_row_ids = fields.Many2many(
        'hr.rfid.ctrl.vending.row',
        string='Item/Price',
        default=_default_io_rows,
        required=True,
        help="The 4-slot rows of the vending machine grid. Editing the products here writes a new I/O table to the controller on Save.",
    )

    show_price_timeout = fields.Integer(
        string='Show Price Timeout',
        help="Seconds the vending controller keeps the product price on its screen after the user picks the item. Range 0-255.",
        default=_default_show_price_timeout,
        required=True,
    )

    scale_factor = fields.Integer(
        string='Scale Factor',
        default=_default_scale_factor,
        required=True,
        help="The step of the prices on the machine, in cents, from 1 to 255. Every price must be a whole number of steps and at most 255 of them: with 5 the prices go in steps of 0.05, up to 12.75.",
    )

    pricelist_id = fields.Many2one(
        related='controller_id.pricelist_id',
        readonly=False,
        string='Pricelist',
        help="The prices of this machine. Without a pricelist the items are sold at their Sales Price.",
    )

    company_id = fields.Many2one(related='controller_id.webstack_id.company_id')

    def web_save(self, vals, specification, next_id=None):
        """The screen keeps the edited rows first and presses Save after that, in
        two requests. Refused here, the first one keeps nothing: the items stay
        as they are in the machine. Only the screen calls this, so whoever
        creates the window in code may still have a price that does not fit.
        """
        result = super().web_save(vals, specification, next_id=next_id)
        (self or self.browse(result[0]['id']))._price_table()
        return result

    def save_settings(self):
        self._write_price_table()

    def _write_price_table(self, changed=None):
        """Send the prices to the machine; the rest is as in _price_table."""
        self.controller_id.change_io_table(self._price_table(changed))

    def _price_table(self, changed=None):
        """The prices as the machine keeps them, or a refusal that names all it
        cannot show.

        :param changed: the products whose price is being changed, when nobody
            looks at the window: only they can be refused. Another one that
            cannot be shown stays in the machine as it was sent.
        """
        table, refused = self._fill_price_table(keep_empty=changed is not None)
        if changed is not None:
            refused = {item: price for item, price in refused.items() if item in changed}
        if refused:
            raise exceptions.ValidationError(self._cannot_show(refused))
        return table

    def _send_what_fits(self):
        """Send the prices the machine can show, when one of them is not in it.

        The slots whose price the machine cannot show, or without a product,
        stay as they are.
        The operator reads which prices were not sent.
        """
        self.ensure_one()
        machine = self.controller_id
        table, refused = self._fill_price_table(keep_empty=True)
        prices = slice(0, len(self.vending_row_ids) * ROW_LENGTH)
        if table[prices] != machine.io_table[prices].upper():
            machine.change_io_table(table)
        if refused:
            machine._vending_tell_once(self.env._(
                "%(problem)s\n\nUntil then no new price is sent for these items.",
                problem=self._cannot_show(refused),
            ))

    def _fill_price_table(self, keep_empty=False):
        """
        :param keep_empty: a slot without a product stays as it is in the machine
        :return: the table, and {product: price} of those the machine cannot
            show; their slots are as they are in the machine
        """
        self.ensure_one()

        def raise_invalid_number(field_name, lowest):
            raise exceptions.ValidationError(self.env._(
                'The value of %(field)s is invalid. Must be between %(lowest)s and 255',
                field=self._fields[field_name]._description_string(self.env),
                lowest=lowest,
            ))

        if self.scale_factor < 1 or self.scale_factor > 255:
            raise_invalid_number('scale_factor', 1)
        if self.show_price_timeout < 0 or self.show_price_timeout > 255:
            raise_invalid_number('show_price_timeout', 0)

        vend_rows = self.vending_row_ids.sorted(lambda r: r.row_num)

        if len(vend_rows) == 0:
            raise exceptions.ValidationError(self.env._(
                "The window has no items to save. Close it and open it again."
            ))

        machine = self.controller_id
        item_prices = machine._vending_item_prices(
            vend_rows.item1 | vend_rows.item2 | vend_rows.item3 | vend_rows.item4)
        new_io_table = ''
        refused = {}

        for number, row in enumerate(vend_rows, start=1):
            items = [ row.item4, row.item3, row.item2, row.item1 ]
            for place, item in enumerate(items):
                if len(item) == 0:
                    new_io_table += (machine._vending_slot_kept(number, place) if keep_empty
                                     else machine._vending_symbols(EMPTY_SLOT))
                    continue

                # Whole cents first: in floats 1.15 * 100 / 5 is 22.999...
                price = item_prices[item]
                units, rest = divmod(round(price * 100), self.scale_factor)
                if units < 0 or units > 255 or rest:
                    refused[item] = price
                    new_io_table += machine._vending_slot_kept(number, place)
                else:
                    new_io_table += machine._vending_symbols(units)

        for setting in (self.show_price_timeout, self.scale_factor):
            new_io_table += '000000000000' + machine._vending_symbols(setting)
        return new_io_table, refused

    def _cannot_show(self, refused):
        """What the operator reads about prices the machine cannot show.

        :param refused: {product: price}
        """
        currency = self.controller_id._vending_currency()

        def amount(cents):
            return format_amount(self.env, self.controller_id._vending_money(1, cents), currency)

        return self.env._(
            "%(machine)s cannot show these prices:\n%(prices)s\n\n"
            "With Scale Factor %(scale)s it shows prices in steps of %(step)s, up to %(highest)s. "
            "Change the price of the item, or the Scale Factor.",
            machine=self.controller_id.name,
            prices="\n".join(
                "- %s: %s" % (item.display_name, format_amount(self.env, price, currency))
                for item, price in refused.items()
            ),
            scale=self.scale_factor,
            step=amount(self.scale_factor),
            highest=amount(255 * self.scale_factor),
        )
