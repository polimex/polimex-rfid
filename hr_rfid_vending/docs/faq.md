## The words for a machine's problem

- **`_vending_problem_text(self, event_n, data)`** - decorators: -
  - The words for a machine's event 48 or 49, written as the system event by the event controller. From the vending part of the FA event (protocol D48): product `data[4:6]`, code of 48 `data[6:8]`. 49 = credit returned (product 0 = nothing chosen); 48 = the firmware's code (16: 0, 1, 2, 4, 5; 20: 0, 2, 4, 5; 21: 0, 1, 2, 3, 4, 6, 7). Unknown codes and data too short to read are shown as they came.

## How a sale is named and found (`hr.rfid.vending.event`)

- **`_compute_user_ev_name(self)`** - decorators: `@api.depends('item_sold_id.name')`
  (added to the dependencies of `hr.rfid.event.user`). A sale (`47`) reads
  "product - buyer" (either part alone when the other is missing, the
  action's label when both are); every other event is computed by
  `hr_rfid` as an access event. The sales are taken out of the set before
  `super()`, so a name never depends on the other events computed with it.
  - calls `super() `_compute_user_ev_name``
- **`_search_name_containing(self, operator, value)`** - a sale is matched
  by `item_sold_id.name` and `employee_id.name` (and, with neither, by the
  sale's action label through `_search_name_actions`); every other event by
  `hr_rfid`'s rule. Makes the first option of the vending events' search
  box find a product's sales.
  - calls `super() `_search_name_containing``
- **`_search_name_equal(self, name)`** - the exact name of a sale read back
  into product and buyer, trying every " - " as the boundary (either name may
  hold it).
  - calls `super() `_search_name_equal``

## The money of a person and the price of an item

- **`hr.employee.hr_rfid_vending_add_to_balance(self, value, ev=0, personal=0.0, **line)`** -
  the only method that changes the company balance and writes the history. What
  the company balance cannot carry goes to the personal one (credit only with
  *Allow Negative Balance*, `_vending_credit_limit`), and company money first
  covers a personal debt. The line keeps the personal part in
  `recharge_balance_change`; `balance_parts_known` is off on lines written
  before that and on imported ones. `personal` is the part of `value` that is
  the person's own money - a reversal returns it there, and never more than the
  person had (`recharge_balance_result` less the change). `line` holds more
  values of the history line, `kind` above all.
- **`hr.rfid.vending.balance.history.kind`** - purchase, reversal, refill or
  manual, kept when the line is written, so it outlives the event. A line without
  it (from before, or imported by SQL) is told by its event: `_is_purchase`,
  `_is_reversal`. `reversed_line_id` leads from a reversal to its purchase.
- **`hr.rfid.vending.balance.history._purchases(self)`** - the one rule of what a
  purchase is: a line that took money for a sale and was not reversed. *Spent
  Today* and the figures of the digest use it.
- **`hr.employee.hr_rfid_vending_spent_today`** - the purchases since midnight in
  the employee's time zone or in the last 24 hours. The machine is answered with
  the same number.
- **`hr.rfid.ctrl._vending_item_price(self, item)`** - the price of a product on
  this machine by the prices in Odoo now: its price list or the sales price, in
  the currency of the machine's company. The Prices window sends it.
- **`hr.rfid.ctrl.vending_rows_held`** - the rows of the price table the machine
  has confirmed, the last ten contents of each with the moment of the answer and
  whether Odoo wrote them. Filled when a `D9` or `F9` command succeeds
  (`hr.rfid.command._vending_note_table`), forgotten when another serial number
  or hardware version answers. `io_table` is what was SENT, not what is there.
- **`hr.rfid.ctrl._vending_charge(self, item_number, item, reported, sold_at, cash)`** -
  what a sale costs, and what the operator reads when the two sides differ. In
  this order: the old price for a sale from before a change (the firmware reads
  the price when it reports the sale, not when it sells); the reported price
  while the table confirmed is not the one sent; the price in the table; the price
  in Odoo when the slot has none. `0000` is a free item for the firmware: it is
  free only when Odoo wrote it. Cash is counted at the reported price.
  `_vending_sale_price` is the same for a sale made now.
- **`_vending_symbols`, `_vending_number`, `_vending_money`** - the only places
  that write and read a number of the machine and turn its steps into money.
- **`hr.rfid.ctrl.vending.settings.web_save`** - refuses the prices the machine
  cannot show before the rows edited on the screen are kept. `create()` and
  `write()` of the window from code are not checked; `save_settings()` is.

## Where the add-on answers a vending controller

- **`hr.rfid.webstack._hw_parse_event(self, post_data)`** - `models/hr_rfid_webstack.py`.
  The add-on answers the reports of a vending controller where every report of
  a module is read, before the core does, so the answer is the same over the
  classic route (`/hr/rfid/event`), the real-time connection and the demo.
  There is no route of the add-on's own any more: the module's key, the
  savepoint around the work and the record of a failed report are the core
  route's.
  - `_hw_vending_event(controller, post_data)` - the reply, or `None` for a
    report that is not vending's (the core reads it)
  - `_hw_vending_credit_request` (event 64: `DB2` with the balance,
    `single_attempt`), `_hw_vending_sale` (47), `_hw_vending_cash_on_card`
    (50); events 48 and 49 become system events
