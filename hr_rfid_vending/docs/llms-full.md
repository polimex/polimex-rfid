---
id: hr_rfid_vending
title: RFID Vending Control
module: hr_rfid_vending
module_version: 20.0.1.8.18
odoo_version: '20.0'
odoo_edition: custom
doc_type: technical_reference
audience:
- administrator
- developer
companion_doc: llms.txt
summary: Manage EXECUTIVE based vending machines
last_updated: '2027-01-01'
source_digest: sha256:1e90fa911d47a9cc218ae8b20ee7b99e467ecdd40ad4d13c0aab5eb0964f8caa
depends:
- hr_rfid
- product
- hr_attendance
entities:
  primary: hr.rfid.vending.balance.history
  related:
  - hr.rfid.vending.auto.refill
  - hr.rfid.ctrl.cash.log
  - hr.rfid.ctrl.cash.wiz
  - digest.digest
  - hr.employee
  - hr.employee.vending.balance.wiz
  - hr.rfid.command
  - hr.rfid.ctrl
  - hr.rfid.ctrl.vending.settings
  - hr.rfid.ctrl.vending.row
  - hr.rfid.vending.event
  - hr.rfid.webstack
  - product.pricelist
  - product.pricelist.item
keywords:
- auto
- balance
- based
- cash
- ctrl
- digest
- executive
- history
- log
- machines
- manage
- refill
- rfid
- vending
- wiz
license: AGPL-3
author: Polimex Dev Team
category: Vending
installable: true
application: false
auto_install: false
counts:
  models: 18
  views: 24
  access_rules: 15
  record_rules: 6
  crons: 2
  images: 2
images:
- path: static/description/icon.png
  sha256: sha256:c19c1904ae46647282e9a967ba7daa5f85912b9b7315afd990f7f011e19c947e
  alt: Icon
  caption_generated_by: noop
  caption_prompt_version: v1
- path: static/description/icon.svg
  sha256: sha256:48299da6425c7aa3750b5ffdb94586356f1d759033ceafd895c32e7aabaf23b1
  alt: Icon
  caption_generated_by: noop
  caption_prompt_version: v1
chunking:
  target_tokens: 500
  overlap_tokens: 75
  contextual_prefix_template: This chunk belongs to section '{section_title}' in Odoo module '{module}'
    v{module_version} (Odoo {odoo_version}), documenting {entities_primary}.
---


# RFID Vending Control - `hr_rfid_vending` v20.0.1.8.18

Manage EXECUTIVE based vending machines

> **Audience: system administrators and developers.** End users who only configure and use the module should read [`llms.txt`](llms.txt) instead.


## Overview <a id='overview'></a>

Technical overview - module identity, license, dependencies and entry points. The matching end-user guide lives in `llms.txt`; anything below this section is sysadmin / developer territory.

- **Technical name**: `hr_rfid_vending`
- **Version**: `20.0.1.8.18`
- **Category**: Vending
- **License**: AGPL-3
- **Author**: Polimex Dev Team
- **Application**: no
- **Auto-install**: no
- **Installable**: yes
- **Depends on**: `hr_rfid`, `product`, `hr_attendance`

### README (verbatim)

================================
RFID Vending Machine Integration
================================

Employees buy from a vending machine with their access card. Odoo keeps the
prices of the machine, the balance of every employee and the cash in the
machine.

Configuration
=============

1. Give the rights, in *Settings / Users*: *Vending Operator* to whoever sets the
   prices and the balances, *Vending Customer* to whoever only looks at them.
2. Connect the machine like every other controller of the RFID System. Open it in
   *Hardware Manager / Controllers*, press *Prices* and put a product in every slot.
3. On the *Vending* page of each employee who buys: the balance, the limits and,
   if the company adds money regularly, *Enable Auto Refill* with the amount.
4. For the automatic refill: *Settings / Companies*, the company, page *Vending*,
   *Execute Every*.

The employee pays with an active access card, the same that opens the doors.

Usage
=====

Prices
------

Open the controller of the machine and press *Prices*. Put a product in every
slot and press *Save*: the prices are sent to the machine.

* The price is the *Sales Price* of the product. To sell at other prices on this
  machine, choose its price list under *Pricelist* in the same window.
* A sale is charged at the price the machine had when the item was sold. New
  prices count from the moment the machine confirms them. While they are on their
  way, or when they did not arrive, the price the machine reports is charged and a
  system event on the controller names both prices.
* A slot the machine has no price for is charged at the price in Odoo.
* The machine counts in steps. *Scale Factor* is the step in cents, from 1 to
  255: with 5 the prices go in steps of 0.05, up to 12.75. A price that is not
  a whole number of steps, or is too high, is not saved. The message names every
  such item, so change its price or the Scale Factor. Until then the machine and
  its items stay as they were.
* A new *Sales Price* or a change in a price list is sent to the machines that use
  it as soon as it is saved. Whoever changes it needs no rights for the machines.
* A price that starts or ends on a date, or follows a currency rate or the cost of
  the product, is sent within the hour. A price the machine cannot show is not
  sent: the item keeps its old price, and a system event on the controller says so
  once a day until it is corrected.
* The price list of a machine is shown on its *Vending info* page.

A machine with MDB firmware keeps its own prices and has no *Prices* button.
Card payments on it are refused for now, because it does not report the price
of a sale.

Balances
--------

Every employee has two balances, on the *Vending* page of the employee:

* **Vending Balance** is money given by the company. It is changed with
  *Add/Subtract*, with *Set balance* or by the automatic refill.
* **Self Recharge Balance** is the employee's own money, put on the card with
  cash at the machine or entered with *Set private*.

A purchase is paid with company money first and with the employee's own money
after that. With *Allow Negative Balance* the company balance may go below zero,
down to the *Credit Limit*. Without it the limit is not used.

When the personal balance is below zero, money added to the employee first covers
that debt. The automatic refill does the same, *Fixed* too.

*Daily Spending Limit* restricts the company money. *Limit Counts Purchases* says
which purchases count: *Since midnight* in the employee's time zone, or in the
*Last 24 hours*. *Spent Today* is their sum. A reversed purchase and a balance
changed by hand are not counted.

Automatic refill
----------------

The schedule is in the settings of the company. *Fixed* sets the balance to the
amount, up or down. *Up To* adds the amount until the maximum is reached. If the
refill did not run for several periods, it is paid once. If it fails for one
company, the other companies are refilled and the failed one is tried again. The
administrators read the error in their channel in *Discuss*, once for every date.
A company without an interval in *Execute Every* is not refilled, and they read
that there too.

Reversing a purchase
--------------------

Open the sale in *Vending Events* and press *Reverse*. The money goes back where
it came from: the company part to the company balance, the personal part to the
personal one, up to what the employee had there. A purchase is reversed once.

*Balance History* shows the personal part of every change. It is empty for
changes made before it was recorded, and reversing such a purchase returns the
whole amount to the company balance.

*Kind* says what every change was: a purchase, a reversal, an automatic refill or
a change by hand. It stays when the old events of the machine are deleted. For
older changes it is filled where it can still be known.

A sale on a card that belongs to no employee charges no balance, so it cannot be
reversed. A system event on the controller names the item, the amount and the
card.

Cash
----

*Cash in Machine* grows with every sale paid in cash, by the price the machine
reported, and with the cash put on a card at the machine. Press *Collect cash* when
you take it out.

The cash put on cards before this was counted is not in the amount. The first time
you empty the machine, compare the amount with the money you count.

Cash put on a card that belongs to no employee is in the machine and in nobody's
balance. A system event on the controller names the card and the amount.

When a card is refused
----------------------

An unknown or archived card, a card without an employee and an employee who has
to be checked in first leave a system event on the controller, with the card and
the reason. The errors of the machine itself are written there too.

Access
------

*Vending Customer* sees the balances, the balance history and the vending events
and changes nothing in them. *Vending Operator* changes the balance, the limits
and the refill of an employee, sets the prices, reverses purchases and collects
the cash.

Credits
=======

Authors
-------

* Polimex Dev Team

Maintainer
----------

This module is maintained by Polimex, https://polimex.co.


## Installation & Configuration <a id='install'></a>

Installation requirements and configuration entry points. Use this section to answer 'why won't the module install' questions.

```bash
./venv/bin/python odoo/odoo-bin -d DATABASE -i hr_rfid_vending --stop-after-init
```


## Models <a id='models'></a>
Each model below is an atomic concept: one H3 per model. Inherited models (extending core) are marked explicitly.

### `hr.rfid.vending.auto.refill` <a id='model-hr-rfid-vending-auto-refill'></a>
Python class `VendingAutoRefillEvents` in `models/auto_refill.py:18`.  Model.  Description: *Auto Refill Events*.  Default order: `id desc`.

#### Fields

| Name | Type | Label | Required | Store | Help |
|---|---|---|---|---|---|
| `name` | Char | Name |  | ✓ | Auto-generated reference for each cron run (e.g. AR/2026/000123). Used as the human label in lists and history reports. |
| `company_id` | Many2one → \`res.company\` | Company |  | ✓ | Company in whose scope this refill run executed. Auto-refill is scheduled per company. |
| `create_date` | Datetime | Auto Refill Time |  | ✓ | Timestamp the cron run created the record. Use this to correlate refill totals with the cron's nextcall schedule. |
| `auto_refill_total` | Float | Total Cash Refilled | ✓ | ✓ | Sum of all balance top-ups credited during this run. A useful sanity check against the company's vending budget. |
| `balance_history_ids` | One2many → \`hr.rfid.vending.balance.history\` | Balance History Changes |  | ✓ | Individual employee balance-history entries created by this run. Use them to see exactly which employees were topped up and by how much. |

#### Notable methods

- **`auto_refill_job(self)`** - decorators: `@api.model`
  - effects: `log_exception`, `log_info`, `log_warn`, `with_company`, `with_context`
  - touches: `res.company`
- **`_tell_the_administrators(self, failed)`** - decorators: `@api.model`
  - Once for every date a company missed, though it is tried at every run.
  - effects: `log_exception`, `log_info`, `with_context`
- **`_auto_refill(self)`** - decorators: `@api.model`
  - effects: `create`, `log_info`, `sudo`
  - touches: `hr.employee`, `hr.rfid.vending.balance.history`

### `hr.rfid.vending.balance.history` <a id='model-hr-rfid-vending-balance-history'></a>
Python class `BalanceHistory` in `models/balance_history.py:4`.  Model.  Description: *Balance history for employees*.  Default order: `id desc`.

#### Fields

| Name | Type | Label | Required | Store | Help |
|---|---|---|---|---|---|
| `name` | Char | Person Responsible/Item |  | - | Human-readable label — the operator who made the change for manual adjustments, the product name for vending sales, or 'Reversal: …' for reversed sales. |
| `person_responsible` | Many2one → \`res.users\` | Person responsible for the change |  | ✓ | User who triggered the balance change. For vending sales this is the system user; for manual top-ups it is the operator who used the wizard. |
| `balance_change` | Float | Balance change | ✓ | ✓ | How much was deposited/withdrawn from the employee's balance |
| `balance_result` | Float | Balance result | ✓ | ✓ | How much the balance was after the change |
| `recharge_balance_change` | Float | Personal Balance Change |  | ✓ | How much of the change was taken from, or returned to, the employee's personal balance. The rest was company money. Empty for changes made before this was recorded. |
| `recharge_balance_result` | Float | Personal Balance Result |  | ✓ | How much the employee's personal balance was after the change. Empty for changes made before this was recorded. |
| `balance_parts_known` | Boolean | Personal Part Recorded |  | ✓ | Set when the entry records how much of the change was the employee's own money. Without it a reversal returns the whole amount to the company balance. |
| `employee_id` | Many2one → \`hr.employee\` | Employee | ✓ | ✓ | Employee whose vending balance changed. Cascades on delete — when the employee record is removed, their balance history is removed with them. |
| `department_id` | Many2one → \`hr.department\` | Department |  | ✓ | Department of the employee at the time of the change. Stored so reports filter correctly even after the employee moves. |
| `vending_event_id` | Many2one → \`hr.rfid.vending.event\` | Event |  | ✓ | Vending controller event that triggered the balance change (a sale or a sale reversal). Empty for manual operator adjustments. |
| `auto_refill_id` | Many2one → \`hr.rfid.vending.auto.refill\` | Auto Refill Event |  | ✓ | Auto-refill cron run that produced this credit. Empty for manual top-ups and for sales/reversals. |
| `item_id` | Many2one → \`product.template\` | Item Sold |  | ✓ | Product matching the item sold by the vending controller for this entry — copied from the linked vending event so it survives event archiving. |
| `kind` | Selection | Kind |  | ✓ | What changed the balance: an item bought, a purchase given back, the automatic refill, or a person. Empty for changes made before this was recorded that can no longer be told apart. |
| `reversed_line_id` | Many2one → \`hr.rfid.vending.balance.history\` | Reversed Purchase |  | ✓ | The purchase this change gave back. |

#### Notable methods

- **`_compute_department_id(self)`** - decorators: `@api.depends`
  - Not by the department itself: when the person moves, the money spent so far stays with the department it was spent in. A purchase is of the moment it was made, as its event is, however late the…
- **`_compute_name(self)`** - decorators: `@api.depends`
- **`_compute_item_sold(self)`** - decorators: `@api.depends`

### `hr.rfid.ctrl.cash.log` <a id='model-hr-rfid-ctrl-cash-log'></a>
Python class `CashCollectLog` in `models/ctrl_cash_collect_wizard.py:6`.  Model.  Description: *Cash Collect log from Vending Machines*.

#### Fields

| Name | Type | Label | Required | Store | Help |
|---|---|---|---|---|---|
| `controller_id` | Many2one → \`hr.rfid.ctrl\` | Vending Machine | ✓ | ✓ | Vending machine from which cash was collected. Set automatically based on the collection event. |
| `currency_id` | Many2one → \`res.currency\` | Currency |  | ✓ | Currency of the company the machine belonged to when the cash was collected. |
| `value` | Monetary | Amount Collected | ✓ | ✓ | Amount of physical cash collected from the vending machine. • Physical cash: Real money removed from machine's cash storage • Tracking: Logged for audit trail and cash management • Machine update: Reduces the machine's cash_contained amount • Currency: Uses the currency of the machine's company Record the actual amount of cash physically removed from the machine. |

#### Notable methods

- **`_compute_currency_id(self)`** - decorators: `@api.depends`

### `hr.rfid.ctrl.cash.wiz` <a id='model-hr-rfid-ctrl-cash-wiz'></a>
Python class `CashCollectWiz` in `models/ctrl_cash_collect_wizard.py:45`.  TransientModel (wizard).  Description: *Wizard for Collect cash from Vending Machine*.

#### Fields

| Name | Type | Label | Required | Store | Help |
|---|---|---|---|---|---|
| `controller_ids` | Many2many → \`hr.rfid.ctrl\` | Vending Machines | ✓ | ✓ | Vending machines from which cash will be collected. • Multiple machines: Can collect from several machines at once • Batch operation: Efficient for route-based cash collection • Pre-selected: Based on current context or selection • Validation: System ensures machines have sufficient cash Select all machines from which you are physically collecting cash. |
| `currency_id` | Many2one → \`res.currency\` | Currency |  | ✓ | Currency of the company the machine belongs to. |
| `value` | Monetary | Collection Amount | ✓ | ✓ | Amount of cash to collect from each selected vending machine. • Per machine: This amount applies to each selected machine • Validation: Cannot exceed the cash currently in each machine • Default: Pre-filled with current cash amount if single machine selected • Tracking: Creates collection log entries for audit purposes Enter the amount you are physically removing from the machines. |

#### Notable methods

- **`collect(self)`** - decorators: -
  - effects: `message_post`, `raise:ValidationError`
  - touches: `hr.rfid.ctrl.cash.log`

### `digest.digest` <a id='model-digest-digest'></a>
Python class `Digest` in `models/digest.py:9`.  Model.  Inherits: `digest.digest`.

#### Fields

| Name | Type | Label | Required | Store | Help |
|---|---|---|---|---|---|
| `kpi_hr_rfid_vending_refill` | Boolean | Auto refill amount |  | ✓ | Include the total amount auto-refilled to employee balances in the digest email. |
| `kpi_hr_rfid_vending_sale` | Boolean | Sales amount |  | ✓ | Include the total amount of vending purchases (positive sum of debits) in the digest email. |
| `kpi_hr_rfid_vending_sale_count` | Boolean | Sales count |  | ✓ | Include the count of individual purchases made through the vending controllers in the digest email. |
| `kpi_hr_rfid_vending_refill_value` | Monetary | Kpi Hr Rfid Vending Refill Value |  | - | Live total of auto-refill credits added to employee balances during the digest window. |
| `kpi_hr_rfid_vending_sale_value` | Monetary | Kpi Hr Rfid Vending Sale Value |  | - | Live total spent by employees through the vending controllers during the digest window. |
| `kpi_hr_rfid_vending_sale_count_value` | Integer | Kpi Hr Rfid Vending Sale Count Value |  | - | Live count of individual vending purchases during the digest window. |

### `hr.employee` <a id='model-hr-employee'></a>
Python class `HrEmployee` in `models/hr_employee.py:24`.  Model.  Inherits: `hr.employee`.

#### Fields

| Name | Type | Label | Required | Store | Help |
|---|---|---|---|---|---|
| `hr_rfid_vending_balance` | Float | Vending Balance |  | ✓ | Company-provided balance for vending machine purchases. • Purpose: Budget allocated by employer for employee refreshments • Usage: Automatically deducted when purchasing items from vending machines • Refills: Can be topped up manually or automatically via monthly refill settings • Limits: Combined with personal balance and daily limits for spending control This balance represents company funds available to the employee for vending purchases. |
| `hr_rfid_vending_recharge_balance` | Float | Self Recharge Balance |  | ✓ | Personal balance loaded by the employee using their own money. • Source: Employee's personal funds added to their vending account • Independence: Separate from company-provided vending balance • Usage: Combined with company balance for total available spending power • Control: Employee manages this balance independently This represents the employee's personal money available for vending purchases. |
| `hr_rfid_vending_negative_balance` | Boolean | Allow Negative Balance |  | ✓ | Allow employee to spend more than their current balance (credit system). • When enabled: Employee can make purchases even with insufficient balance • Credit limit: Set maximum debt amount in the 'Limit' field below • Use cases: Trust-based system, salary deduction arrangements • When disabled: Purchases blocked when balance reaches zero Useful for employees with payment arrangements or trusted staff members. |
| `hr_rfid_vending_limit` | Float | Credit Limit |  | ✓ | Maximum debt amount when negative balance is allowed. • Purpose: Set maximum amount employee can owe when using credit system • Example: If set to 50, employee can spend up to 50 units below zero balance • Control: Prevents unlimited debt accumulation • Only active: When 'Allow Negative Balance' is enabled above 0 means no credit: the company balance does not go below zero. |
| `hr_rfid_vending_in_attendance` | Boolean | Require Active Attendance |  | ✓ | Restrict vending purchases to work hours only. • When enabled: Employee can only buy items while checked in for attendance • When disabled: Purchases allowed regardless of attendance status • Use cases: Ensure refreshments are work-related, control after-hours access • Integration: Works with RFID attendance tracking system Useful for companies that want to limit vending access to working hours. |
| `hr_rfid_vending_daily_limit` | Float | Daily Spending Limit |  | ✓ | Maximum amount employee can spend per day on vending purchases. • Purpose: Control daily expenditure and prevent excessive spending • Calculation: 'Limit Counts Purchases' says which purchases count: since midnight, or in the last 24 hours • Enforcement: Purchases blocked when daily limit is reached • Reset: Automatically resets according to the selected time period • No limit: Set to 0 to disable daily spending restrictions Helps manage employee spending habits and company vending costs. |
| `daily_limit_type` | Selection | Limit Counts Purchases |  | ✓ | Which purchases count towards the Daily Spending Limit. • Since midnight: today's purchases, in the employee's time zone. The whole limit is back at midnight • Last 24 hours: every purchase counts for 24 hours after it is made |
| `hr_rfid_vending_spent_today` | Monetary | Spent Today |  | - | Purchases since midnight in the employee's time zone, or in the last 24 hours, as the daily limit is set. A reversed purchase and a balance changed by hand do not count. |
| `hr_rfid_vending_current_balance` | Monetary | Available Balance |  | - | Total amount currently available for vending purchases. Combines company balance, personal balance, credit limits, and daily spending restrictions. |
| `currency_id` | Many2one | Company Currency |  | - |  |
| `hr_rfid_vending_auto_refill` | Boolean | Enable Auto Refill |  | ✓ | Automatically add money to employee's vending balance on a monthly schedule. • Frequency: Runs according to company's auto-refill schedule settings • Amount: Controlled by 'Refill Amount' and 'Refill Type' settings below • Automation: No manual intervention required once configured • Tracking: All auto-refills are logged in balance history Useful for providing regular employee refreshment allowances. |
| `hr_rfid_vending_refill_amount` | Monetary | Refill Amount |  | ✓ | Amount used during each auto-refill cycle. • Fixed type: The balance becomes exactly this amount, whatever was left from before • Up To type: This amount is added, but the balance never exceeds refill max • Personal debt: When the Self Recharge Balance is below zero, the refill covers that debt first and less is left on the balance • Currency: Uses company's default currency • Frequency: Applied according to company auto-refill schedule Set the monthly allowance amount for this employee. |
| `hr_rfid_vending_refill_type` | Selection | Refill Type |  | ✓ | How the auto-refill amount is applied to the employee's balance. • Fixed: Sets the balance to the refill amount, up or down - Example: If refill amount is 50, the balance is 50 after each refill, whether 10 or 70 were left • Up To: Adds the refill amount, never exceeding refill max - Example: If refill amount is 50 and refill max is 100, a balance of 30 becomes 80 and a balance of 70 becomes 100 • Both: A personal debt is covered first. If refill amount is 10 and the employee owes 25 of their own money, the balance stays 0 and 15 are still owed Choose based on whether you want fixed allowances or balance limits. |
| `hr_rfid_vending_refill_max` | Monetary | Refill Maximum |  | ✓ | Maximum balance that auto-refill will maintain (only for 'Up To' refill type). • Purpose: Set ceiling for automatic balance refills • Function: Auto-refill stops when balance reaches this amount • Example: If max is 100 and balance is 90, only 10 will be added (not full refill amount) • Only used: When refill type is set to 'Up To' Prevents over-funding employee vending accounts. |
| `hr_rfid_vending_balance_history` | One2many → \`hr.rfid.vending.balance.history\` | Balance History |  | ✓ | Complete history of all balance changes including purchases, refills, manual adjustments, and auto-refills for this employee. |

#### Notable methods

- **`create(self, vals_list)`** - decorators: `@api.model_create_multi`
  - super-split (super `create`): pre=- · post=`with_company`
  - effects: `with_company`
- **`copy_data(self, default=None)`** - decorators: -
  - The copy is a new person: only an operator gives them money, so for anybody else it starts with what every new employee gets.
  - calls `super() `copy_data``
- **`write(self, vals)`** - decorators: -
  - calls `super() `write``
- **`fields_get(self, allfields=None, attributes=None)`** - decorators: `@api.model`
  - calls `super() `fields_get``
- **`_may_change_vending_money(self)`** - decorators: `@api.model`
  - The machines, the monthly refill and the other programs of the system work as the superuser; a person has to be an operator.
- **`employee_vending_balance_history_action(self)`** - decorators: -
  - effects: `sudo`
- **`_compute_current_balance(self)`** - decorators: `@api.depends`
- **`_compute_spend_today(self)`** - decorators: `@api.depends`
  - touches: `hr.rfid.vending.balance.history`
- **`get_employee_balance(self, controller=None)`** - decorators: -
- **`hr_rfid_vending_add_to_balance(self, value, ev=0, personal=0.0, **line)`** - decorators: -
  - Add to the balance of an employee
  - touches: `hr.rfid.vending.balance.history`
- **`hr_rfid_vending_set_balance(self, value, max_add=0, min_add=0, ev=0, **line)`** - decorators: -
  - Set an employee's balance to a specific number, with the option of max_add :param value: :param max_add: :param min_add: :param ev: Event id, ignored if 0 :param line: More values of the history line…
  - touches: `hr.rfid.vending.balance.history`
- **`hr_rfid_vending_purchase(self, cost, ev=0)`** - decorators: -
  - Purchase a product. Subtracts the parameter "cost" from the employee's balance :param cost: How much to subtract :param ev: Event id, ignored if 0 :return: Balance history on success

### `hr.employee.vending.balance.wiz` <a id='model-hr-employee-vending-balance-wiz'></a>
Python class `VendingBalanceWiz` in `models/hr_employee_wizards.py:6`.  TransientModel (wizard).  Description: *Employee balance setter*.

#### Fields

| Name | Type | Label | Required | Store | Help |
|---|---|---|---|---|---|
| `employee_ids` | Many2many → \`hr.employee\` | Employees | ✓ | ✓ | Select employees whose vending balances will be modified. • Multiple selection: Can adjust balances for multiple employees at once • Bulk operations: Efficient for company-wide balance adjustments • Default selection: Pre-filled based on current context • Required: At least one employee must be selected Use for mass balance updates, corrections, or special allowances. |
| `value` | Float | Amount | ✓ | ✓ | Amount to add, subtract, or set for the selected employees' vending balances. • Add: Positive amount increases balance (e.g., bonus allowance) • Subtract: Amount to deduct from balance (e.g., corrections) • Set: Target balance amount (e.g., standardize all balances) • Currency: Uses company's default currency Action depends on which button you click: Add, Subtract, or Set Value. |

#### Notable methods

- **`add_value(self)`** - decorators: -
- **`subtract_value(self)`** - decorators: -
- **`set_value(self)`** - decorators: -
  - effects: `message_post`

### `hr.rfid.command` <a id='model-hr-rfid-command'></a>
Python class `HrRfidCommand` in `models/hr_rfid_command.py:15`.  Model.  Inherits: `hr.rfid.command`.

#### Notable methods

- **`write(self, vals)`** - decorators: -
  - calls `super() `write``

### `hr.rfid.ctrl` <a id='model-hr-rfid-ctrl'></a>
Python class `HrRfidControllerVending` in `models/hr_rfid_ctrl.py:41`.  Model.  Inherits: `hr.rfid.ctrl`.

#### Fields

| Name | Type | Label | Required | Store | Help |
|---|---|---|---|---|---|
| `show_price_timeout` | Integer | Price Display Timeout |  | - | Duration (in seconds) that product prices remain visible on the vending machine screen. • Purpose: Control how long prices are displayed after selection • Hardware: Automatically computed from controller's IO table configuration • User experience: Longer timeouts give users more time to see prices • Power saving: Shorter timeouts save screen power and reduce wear This value is read from the vending machine's hardware settings. |
| `scale_factor` | Integer | Price Scale Factor |  | - | Multiplier used to convert currency amounts to vending machine units. • Purpose: Convert monetary values to hardware-compatible format • Hardware: Automatically computed from controller's IO table configuration • Calculation: Used internally for balance and price conversions • Example: Scale factor of 5 means 1.50 currency = 30 machine units of 0.05 This value is read from the vending machine's hardware settings. |
| `cash_contained` | Float | Cash in Machine |  | ✓ | Current amount of physical cash stored in the vending machine. • Purpose: Track cash accumulation from sales for collection purposes • Updates: Automatically increased with each cash purchase and with cash loaded on a card at the machine • Collection: Reduced when cash is physically collected from machine • Management: Use cash collection wizard to record cash removal Helps manage cash flow and collection schedules for vending operations. |
| `pricelist_id` | Many2one → \`product.pricelist\` | Product Pricelist |  | ✓ | Pricelist used to determine product prices for this vending machine. • Purpose: Set custom pricing for different vending machine locations • Flexibility: Different machines can have different pricing strategies • Integration: Works with Odoo's standard pricelist functionality • Examples: Discounted prices for staff areas, premium pricing for visitor areas Leave empty to use default product prices. |
| `is_vending` | Boolean | Is a Vending Machine |  | - | Set when the controller runs a vending firmware: it works with card balances and vending counters instead of doors. |
| `has_vending_price_table` | Boolean | Prices Set in Odoo |  | - | Set when the machine sells at the prices entered in Odoo. Machines that keep their own prices (MDB) do not show the Prices button. |
| `vending_rows_held` | Json | Prices in the Machine |  | ✓ | The rows of the price table the machine has confirmed, and since when. A sale costs the price the machine had at that time, so prices that are still on their way to it are not charged. |

#### Notable methods

- **`_compute_vending_flags(self)`** - decorators: `@api.depends`
- **`_vending_symbols(self, number)`** - decorators: `@api.model`
  - A number from 0 to 255 in the 4 symbols of the machine.
- **`_vending_number(self, symbols)`** - decorators: `@api.model`
  - The number in 4 symbols of the machine, None when they are not 4.
- **`_vending_money(self, units, scale)`** - decorators: `@api.model`
  - So many steps of the machine in money; the step is in cents.
- **`_vending_send_changed_prices(self, old_prices)`** - decorators: `@api.model`
  - Send its prices to every machine that sells something at another price now, all of them in one command.
  - touches: `product.template`
- **`_vending_send_due_prices(self)`** - decorators: `@api.model`
  - Send the prices that changed without anybody saving a price list: a rule started or ended, a currency has a new rate, a cost is another.
  - effects: `log_warn`, `sudo`, `with_context`
- **`_convert_balance_to_ctrl(self, balance)`** - decorators: `@api.model`
- **`_compute_show_price_timeout(self)`** - decorators: `@api.depends`
- **`_compute_scale_factor(self)`** - decorators: `@api.depends`
- **`create_vending_rows(self)`** - decorators: -
  - Give the machines the rows they do not have yet, and return all.
  - effects: `sql`
  - touches: `hr.rfid.ctrl.vending.row`
- **`write(self, vals)`** - decorators: -
  - calls `super() `write``
  - touches: `hr.rfid.ctrl.vending.row`

### `hr.rfid.ctrl.vending.settings` <a id='model-hr-rfid-ctrl-vending-settings'></a>
Python class `HrRfidVendingSettingsWiz` in `models/hr_rfid_ctrl_settings.py:7`.  TransientModel (wizard).  Description: *Vending Machine Settings*.

#### Fields

| Name | Type | Label | Required | Store | Help |
|---|---|---|---|---|---|
| `controller_id` | Many2one → \`hr.rfid.ctrl\` | Controller | ✓ | ✓ | Vending controller being configured. Set automatically from the active record when the wizard is opened. |
| `vending_row_ids` | Many2many → \`hr.rfid.ctrl.vending.row\` | Item/Price | ✓ | ✓ | The 4-slot rows of the vending machine grid. Editing the products here writes a new I/O table to the controller on Save. |
| `show_price_timeout` | Integer | Show Price Timeout | ✓ | ✓ | Seconds the vending controller keeps the product price on its screen after the user picks the item. Range 0-255. |
| `scale_factor` | Integer | Scale Factor | ✓ | ✓ | The step of the prices on the machine, in cents, from 1 to 255. Every price must be a whole number of steps and at most 255 of them: with 5 the prices go in steps of 0.05, up to 12.75. |
| `pricelist_id` | Many2one | Pricelist |  | - | The prices of this machine. Without a pricelist the items are sold at their Sales Price. |
| `company_id` | Many2one | *from controller_id.webstack_id.company_id* |  | - |  |

#### Notable methods

- **`web_save(self, vals, specification, next_id=None)`** - decorators: -
  - The screen keeps the edited rows first and presses Save after that, in two requests. Refused here, the first one keeps nothing: the items stay as they are in the machine. Only the screen calls this…
  - calls `super() `web_save``
- **`save_settings(self)`** - decorators: -

### `hr.rfid.ctrl.vending.row` <a id='model-hr-rfid-ctrl-vending-row'></a>
Python class `HrRfidVendingRow` in `models/hr_rfid_ctrl_vending_row.py:5`.  Model.  Description: *Vending Machine Row*.  Default order: `row_num`.

#### Fields

| Name | Type | Label | Required | Store | Help |
|---|---|---|---|---|---|
| `row_num` | Integer | Row Num | ✓ | ✓ | Row index inside the vending machine grid (1-based). Each row holds 4 item slots; the global item number is (row_num - 1) * 4 + slot. |
| `controller_id` | Many2one → \`hr.rfid.ctrl\` | Controller | ✓ | ✓ | Vending controller this row belongs to. Cascade on delete — rows do not survive their controller. |
| `item_number1` | Char | Slot 1 Number |  | - | Number the buyer presses on the machine keypad for the first slot of this row, computed from row_num (e.g. 'Item #1:' on row 1, 'Item #5:' on row 2). |
| `item_number2` | Char | Slot 2 Number |  | - | Number the buyer presses on the machine keypad for the second slot of this row. |
| `item_number3` | Char | Slot 3 Number |  | - | Number the buyer presses on the machine keypad for the third slot of this row. |
| `item_number4` | Char | Slot 4 Number |  | - | Number the buyer presses on the machine keypad for the fourth slot of this row. |
| `item1` | Many2one → \`product.template\` | Item#1 |  | ✓ | Product mapped to the first slot of this row. Determines the name shown on the controller's price screen. |
| `item2` | Many2one → \`product.template\` | Item#2 |  | ✓ | Product mapped to the second slot of this row. |
| `item3` | Many2one → \`product.template\` | Item#3 |  | ✓ | Product mapped to the third slot of this row. |
| `item4` | Many2one → \`product.template\` | Item#4 |  | ✓ | Product mapped to the fourth slot of this row. |

### `hr.rfid.vending.event` <a id='model-hr-rfid-vending-event'></a>
Python class `VendingEvents` in `models/hr_rfid_vending_event.py:7`.  Model.  Inherits: `hr.rfid.event.user`.  Description: *RFID Vending Event*.  Default order: `id desc`.

#### Fields

| Name | Type | Label | Required | Store | Help |
|---|---|---|---|---|---|
| `event_action` | Selection | Event Type |  | ✓ | Type of vending machine event that occurred. • Purchase Complete (47): Successful product purchase transaction • Cash Put on a Card (50): Money a person put in the machine to load their card • Error (48/49): Various machine error conditions • Bad Data Error (-1): Communication or data parsing error Most common events are successful purchases (47). |
| `transaction_price` | Float | Transaction Amount |  | ✓ | Amount charged for this vending transaction. • Currency: Uses machine's configured currency/pricelist • Source: Price determined by product configuration and machine pricelist • Balance impact: This amount is deducted from employee's vending balance • Value -1: Indicates no transaction amount (for non-purchase events) Shows the actual cost of the purchased item. |
| `item_sold` | Integer | Item Slot Number |  | ✓ | Physical slot/position number in the vending machine where the item was located. • Hardware reference: Corresponds to machine's physical product slots • Configuration: Used to map physical slots to products • Maintenance: Helps identify which machine sections are most used • Restocking: Useful for inventory management and restocking planning This is the machine's internal slot identifier, not the product ID. |
| `controller_id` | Many2one → \`hr.rfid.ctrl\` | Vending Machine |  | ✓ | RFID controller/vending machine where this event occurred. • Location tracking: Identifies which machine was used • Machine management: Links events to specific hardware units • Reporting: Enables machine-specific sales and usage analysis • Maintenance: Helps track machine performance and issues Useful for multi-machine installations and location-based reporting. |
| `command_id` | Many2one → \`hr.rfid.command\` | System Response |  | ✓ | System command sent to the vending machine in response to this event. • Communication: Links events to system responses and commands • Debugging: Useful for troubleshooting communication issues • Audit trail: Shows system's response to vending events • Technical: Primarily used for system administration and debugging Mostly relevant for technical users and system troubleshooting. |
| `item_sold_id` | Many2one → \`product.template\` | Product Purchased |  | ✓ | Product that was purchased in this vending transaction. • Product tracking: Links sales events to specific products • Inventory: Helps track which products are selling well • Reporting: Enables product-specific sales analysis • Pricing: Connected to product price and pricelist settings Empty for non-purchase events (errors, cash put on a card, etc.). |
| `input_js` | Char | Raw Event Data |  | ✓ | Original JSON data received from the vending machine hardware. • Debugging: Raw communication data for technical troubleshooting • Audit: Complete record of machine communication • Privacy: Only saved if 'Save Webstack Communications' is enabled • Technical: Primarily for system administrators and developers Contains technical details about the hardware communication. |

#### Notable methods

- **`create(self, vals_list)`** - decorators: `@api.model_create_multi`
  - calls `super() `create``
- **`write(self, vals)`** - decorators: -
  - calls `super() `write``
- **`search(self, *args, **kwargs)`** - decorators: `@api.model`
  - calls `super() `search``
- **`_compute_user_ev_name(self)`** - decorators: `@api.depends`
  - A sale reads as the product, then the buyer; every other event as an access event does (hr_rfid). A sale with neither - a cash sale from a slot without a product - reads as its action, so every event…
  - calls `super() `_compute_user_ev_name``

### `hr.rfid.webstack` <a id='model-hr-rfid-webstack'></a>
Python class `HrRfidWebstack` in `models/hr_rfid_webstack.py:40`.  Model.  Inherits: `hr.rfid.webstack`.

### `product.pricelist` <a id='model-product-pricelist'></a>
Python class `ProductPricelist` in `models/product_pricelist.py:15`.  Model.  Inherits: `product.pricelist`.

#### Notable methods

- **`write(self, vals)`** - decorators: -
  - super-split (super `write`): pre=`with_context` · post=-
  - effects: `with_context`
- **`unlink(self)`** - decorators: -
  - calls `super() `unlink``

### `product.pricelist.item` <a id='model-product-pricelist-item'></a>
Python class `ProductPricelistItem` in `models/product_pricelist.py:47`.  Model.  Inherits: `product.pricelist.item`.

#### Notable methods

- **`create(self, vals_list)`** - decorators: `@api.model_create_multi`
  - calls `super() `create``
  - touches: `product.pricelist`
- **`write(self, vals)`** - decorators: -
  - calls `super() `write``
- **`unlink(self)`** - decorators: -
  - calls `super() `unlink``

### `product.template` <a id='model-product-template'></a>
Python class `ProductTemplate` in `models/product_template.py:10`.  Model.  Inherits: `product.template`.

#### Notable methods

- **`write(self, vals)`** - decorators: -
  - super-split (super `write`): pre=- · post=`with_context`
  - effects: `with_context`

### `res.company` <a id='model-res-company'></a>
Python class `ResCompany` in `models/res_company.py:5`.  Model.  Inherits: `res.company`.

#### Fields

| Name | Type | Label | Required | Store | Help |
|---|---|---|---|---|---|
| `refill_interval_number` | Integer | Refill Interval Number |  | ✓ | Repeat every x. |
| `refill_interval_type` | Selection | Interval Unit |  | ✓ | Time unit for the auto-refill repeat interval. Combined with Repeat every (above): 'every 1 months' tops up balances on the same day each month. |
| `refill_nextcall` | Datetime | Next Execution Date |  | ✓ | Next planned execution date for this refill. |
| `refill_failure_told` | Datetime | Refill Failure Reported For |  | ✓ | The execution date whose failed refill the administrators were told about. They are told once for each date. |

#### Notable methods

- **`_check_refill_interval(self)`** - decorators: `@api.constrains`
  - effects: `raise:ValidationError`

### `hr.rfid.vending.event.reverse` <a id='model-hr-rfid-vending-event-reverse'></a>
Python class `VendingEventReverse` in `wizards/vending_event_reverse.py:5`.  TransientModel (wizard).  Description: *Reverse Vending Purchase*.

#### Fields

| Name | Type | Label | Required | Store | Help |
|---|---|---|---|---|---|
| `event_id` | Many2one → \`hr.rfid.vending.event\` | Event | ✓ | ✓ | Vending event being reversed. Set automatically from the active record when the wizard is opened. |
| `reason` | Text | Reason | ✓ | ✓ | Audit note explaining why the purchase is reversed (machine jam, double-charge, customer dispute, etc.). Stored on the original event's chatter. |

#### Notable methods

- **`action_reverse(self)`** - decorators: -
  - Give the money of a purchase back, each part where it came from.
  - effects: `message_post`, `raise:UserError`


## Module Constants <a id='constants'></a>

UPPER_CASE module-level assignments - rates, mappings, priority tables, status maps. Answer 'what values does the module hard-code?' here.


### `models/hr_employee.py`

- **`VENDING_MONEY_FIELDS`** *(collection)* = `('hr_rfid_vending_balance', 'hr_rfid_vending_recharge_balance', 'hr_rfid_vending_negative_balance', 'hr_rfid_vending_limit', 'hr_rfid_vending_daily_limit', 'daily_limit_type', 'hr_rfid_vending_auto_refill', 'hr_rfid_vending_refill_amount',   # ...truncated`  - line 10

### `models/hr_rfid_command.py`

- **`WRITE_TABLE`** *(scalar)* = `'D9'`  - line 11
- **`READ_TABLE`** *(scalar)* = `'F9'`  - line 12

### `models/hr_rfid_ctrl.py`

- **`PRICE_TABLE_HW_VERSIONS`** *(collection)* = `('16', '20')`  - line 15
- **`ITEMS_PER_ROW`** *(scalar)* = `4`  - line 20
- **`PRICE_TABLE_ROWS`** *(scalar)* = `18`  - line 22
- **`ROW_LENGTH`** *(expression)* = `ITEMS_PER_ROW * 4`  - line 23
- **`SHOW_PRICE_TIMEOUT_ROW`** *(scalar)* = `19`  - line 24
- **`SCALE_FACTOR_ROW`** *(scalar)* = `20`  - line 25
- **`EMPTY_SLOT`** *(scalar)* = `255`  - line 26
- **`ROW_CONTENTS_KEPT`** *(scalar)* = `10`  - line 30
- **`PRICES_FOLLOWED`** *(scalar)* = `'vending_prices_followed'`  - line 34
- **`TOLD_AGAIN_AFTER`** *(expression)* = `timedelta(days=1)`  - line 38

### `models/hr_rfid_webstack.py`

- **`CREDIT_REQUEST`** *(scalar)* = `64`  - line 28
- **`SALE`** *(scalar)* = `47`  - line 29
- **`MACHINE_PROBLEMS`** *(collection)* = `(48, 49)`  - line 30
- **`CASH_ON_CARD`** *(scalar)* = `50`  - line 31
- **`CASH_ON_CARD_ITEM`** *(scalar)* = `99`  - line 33
- **`CREDIT_REQUEST_ANSWERED_WITHIN`** *(expression)* = `datetime.timedelta(minutes=5)`  - line 37

### `models/product_template.py`

- **`PRICES`** *(collection)* = `{'list_price', 'pricelist_rule_ids', 'fixed_pricelist_rule_ids'}`  - line 7


## Module Helpers & Hooks <a id='helpers'></a>

No module-level helper functions or install hooks are declared.


## Views & Inheritance <a id='views'></a>

List of `ir.ui.view` records created or extended by this module.

| XML id | Model | Type | Inherit | File |
|---|---|---|---|---|
| `ctrl_cash_collect_log_view_form` | `hr.rfid.ctrl.cash.log` | - |  | `views/ctrl_cash_collect_log.xml` |
| `ctrl_cash_collect_log_view_tree` | `hr.rfid.ctrl.cash.log` | - |  | `views/ctrl_cash_collect_log.xml` |
| `ctrl_cash_collect_wizard_view_form` | `hr.rfid.ctrl.cash.wiz` | - |  | `views/ctrl_cash_collect_wizard.xml` |
| `digest_digest_view_form` | `digest.digest` | - | digest.digest_digest_view_form | `views/digest_views.xml` |
| `hr_employee_vending_balance_change_form` | `hr.employee.vending.balance.wiz` | - |  | `views/hr_employee_views.xml` |
| `hr_employee_vending_balance_set_form` | `hr.employee.vending.balance.wiz` | - |  | `views/hr_employee_views.xml` |
| `hr_rfid_employee_form_inherit_hr_rfid_vending` | `hr.employee` | - | hr.view_employee_form | `views/hr_employee_views.xml` |
| `hr_rfid_employee_view_tree_inherit_hr_rfid_vending` | `hr.employee` | - | hr.view_employee_tree | `views/hr_employee_views.xml` |
| `hr_rfid_ctrl_vending_prices_wiz` | `hr.rfid.ctrl.vending.settings` | - |  | `views/hr_rfid_ctrl.xml` |
| `hr_rfid_ctrl_view_form_inherit_hr_rfid_vending` | `hr.rfid.ctrl` | - | hr_rfid.hr_rfid_controller_view_form | `views/hr_rfid_ctrl.xml` |
| `hr_rfid_vending_auto_refill_form` | `hr.rfid.vending.auto.refill` | - |  | `views/hr_rfid_vending_auto_refill.xml` |
| `hr_rfid_vending_auto_refill_tree` | `hr.rfid.vending.auto.refill` | - |  | `views/hr_rfid_vending_auto_refill.xml` |
| `hr_rfid_vending_auto_refill_search` | `hr.rfid.vending.auto.refill` | - |  | `views/hr_rfid_vending_auto_refill.xml` |
| `hr_rfid_vending_balance_history_form` | `hr.rfid.vending.balance.history` | - |  | `views/hr_rfid_vending_balance_history.xml` |
| `hr_rfid_vending_balance_history_tree` | `hr.rfid.vending.balance.history` | - |  | `views/hr_rfid_vending_balance_history.xml` |
| `hr_rfid_vending_balance_history_search` | `hr.rfid.vending.balance.history` | - |  | `views/hr_rfid_vending_balance_history.xml` |
| `hr_rfid_vending_balance_history_graph` | `hr.rfid.vending.balance.history` | - |  | `views/hr_rfid_vending_balance_history.xml` |
| `hr_rfid_vending_balance_history_pivot` | `hr.rfid.vending.balance.history` | - |  | `views/hr_rfid_vending_balance_history.xml` |
| `view_company_form_inherit_vending` | `res.company` | - | base.view_company_form | `views/res_company.xml` |
| `hr_rfid_vending_event_form` | `hr.rfid.vending.event` | - |  | `views/vending_event.xml` |
| `hr_rfid_vending_event_tree` | `hr.rfid.vending.event` | - |  | `views/vending_event.xml` |
| `hr_rfid_vending_event_search` | `hr.rfid.vending.event` | - |  | `views/vending_event.xml` |
| `hr_rfid_vending_event_pivot` | `hr.rfid.vending.event` | - |  | `views/vending_event.xml` |
| `hr_rfid_vending_event_graph` | `hr.rfid.vending.event` | - |  | `views/vending_event.xml` |

#### Sample XPath operations

- In `digest_digest_view_form`:
  - `//group[@name='kpi_general'] [after]`

- In `hr_rfid_employee_form_inherit_hr_rfid_vending`:
  - `//div[@name='button_box'] [inside]`

- In `hr_rfid_ctrl_view_form_inherit_hr_rfid_vending`:
  - `//header [inside]`
  - `//button[@id='hr_rfid_view_modify_io_table_btn'] [attributes]`
  - `//button[@id='hr_rfid_view_modify_io_table_btn'] [after]`
  - `//page[@name='debug'] [before]`

- In `view_company_form_inherit_vending`:
  - `//notebook [inside]`



## Security <a id='security'></a>

Who can do what. Answer access-related questions from this section.


**Groups defined**: `group_customer`, `group_operator`


### Access (ir.access)

A grant allows the operations to a group, on the records its condition matches; several grants add up. A restriction applies to everyone on top of the grants and gives no right by itself: the operations stay possible only on the records its condition matches.

#### `hr.rfid.vending.balance.history`

- **Grant** to `hr_rfid.hr_rfid_view_own_department`: read, condition `[('employee_id.department_id', 'in', user.employee_ids.department_id.ids or [0])]` (`hr_rfid_vending_department_vending_balance_history_rule`)
- **Restriction** for everyone: read, delete, condition `[('employee_id.department_id', 'in', user.employee_ids.department_id.ids or [0])] if user.has_group('hr_rfid.hr_rfid_view_own_department') else []` (`restriction_vending_balance_history_own_department`)
- **Grant** to `hr_rfid_vending.group_customer`: read, all records (`access_vending_balance_history_group_customer`)
- **Grant** to `hr_rfid_vending.group_operator`: create, read, update, delete, all records (`access_vending_balance_history_group_operator`)
- **Restriction** for everyone: read, condition `['|', '|', ('employee_id.company_id', 'in', company_ids), ('employee_id.company_id', '=', False), ('item_id.company_id', 'in', company_ids)]` (`ir_rule_hr_rfid_vending_balance_history_multi_company`)
- **Restriction** for everyone: create, update, delete, condition `['|', ('employee_id.company_id', 'in', company_ids), ('employee_id.company_id', '=', False)]` (`ir_rule_hr_rfid_vending_balance_history_multi_company_write`)

#### `hr.rfid.vending.event`

- **Grant** to `hr_rfid.hr_rfid_view_own_department`: read, condition `[('employee_id.department_id', 'in', user.employee_ids.department_id.ids or [0])]` (`hr_rfid_vending_operator_department_vending_events_rule`)
- **Restriction** for everyone: read, condition `[('employee_id.department_id', 'in', user.employee_ids.department_id.ids or [0])] if user.has_group('hr_rfid.hr_rfid_view_own_department') and not user.has_group('hr_rfid_vending.group_operator') else []` (`restriction_vending_event_own_department`)
- **Grant** to `hr_rfid_vending.group_customer`: read, all records (`access_vending_event_group_customer`)
- **Grant** to `hr_rfid_vending.group_operator`: create, update, all records (`access_vending_event_group_operator`)
- **Grant** to `hr_rfid_vending.group_operator`: read, delete, all records (`hr_rfid_group_operator_vending_events_rule`)
- **Restriction** for everyone: create, read, update, delete, condition `['|', '|', ('controller_id', '=', False), ('controller_id.webstack_id.company_id', '=', False), ('controller_id.webstack_id.company_id', 'in', company_ids)]` (`ir_rule_hr_rfid_vending_event_user_multi_company`)

#### `hr.rfid.ctrl.vending.row`

- **Grant** to `hr_rfid_vending.group_operator`: create, read, update, delete, all records (`access_hr_rfid_vending_row`)

#### `hr.rfid.vending.auto.refill`

- **Grant** to `hr_rfid_vending.group_operator`: create, read, update, delete, all records (`access_hr_rfid_vending_auto_refill`)
- **Restriction** for everyone: create, read, update, delete, condition `[('company_id', 'in', company_ids)]` (`ir_rule_hr_rfid_vending_auto_refill_multi_company`)

#### `hr.employee.vending.balance.wiz`

- **Grant** to `hr_rfid_vending.group_operator`: create, read, update, delete, all records (`access_hr_employee_vending_balance_wiz`)

#### `hr.rfid.ctrl.vending.settings`

- **Grant** to `hr_rfid_vending.group_operator`: create, read, update, delete, all records (`access_hr_rfid_ctrl_vending_settings`)

#### `hr.rfid.ctrl.cash.wiz`

- **Grant** to `hr_rfid_vending.group_operator`: create, read, update, delete, all records (`access_hr_rfid_ctrl_cash_wiz`)

#### `hr.rfid.ctrl.cash.log`

- **Grant** to `hr_rfid_vending.group_operator`: create, read, update, all records (`access_hr_rfid_ctrl_cash_log`)

#### `hr.rfid.vending.event.reverse`

- **Grant** to `hr_rfid_vending.group_operator`: create, read, update, delete, all records (`access_vending_event_reverse_wiz`)

#### `product.template`

- **Grant** to `hr_rfid_vending.group_operator`: create, read, update, delete, all records (`access_product_template_vending_operator`)



## Data & Automation <a id='data'></a>

XML records seeded at install and scheduled actions.


### Cron jobs

- **`hr_rfid_vending_employees_auto_refill`** (HR RFID Vending: Employees Auto Refill) on `model_hr_rfid_vending_auto_refill`, runs every 10 minutes, active=True
- **`hr_rfid_vending_send_due_prices`** (HR RFID Vending: Send New Prices to the Machines) on `hr_rfid.model_hr_rfid_ctrl`, runs every 1 hours, active=True

### Data records summary

- `ir.actions.act_window`: 10 record(s)
- `hr.rfid.vending.event`: 5 record(s)
- `product.template`: 4 record(s)
- `hr.rfid.vending.balance.history`: 4 record(s)
- `hr.employee`: 3 record(s)
- `ir.cron`: 2 record(s)
- `ir.sequence`: 2 record(s)
- `product.pricelist`: 1 record(s)
- `hr.rfid.ctrl`: 1 record(s)
- `hr.rfid.reader`: 1 record(s)
- `hr.rfid.ctrl.vending.row`: 1 record(s)
- `res.company`: 1 record(s)
- `hr.rfid.card`: 1 record(s)
- `hr.rfid.event.system`: 1 record(s)
- `hr.rfid.vending.auto.refill`: 1 record(s)
- `hr.rfid.ctrl.cash.log`: 1 record(s)


## UI & Frontend <a id='assets'></a>

Frontend files shipped by this module, by kind.


**Asset bundles extended in the manifest**: `web.assets_tests` (tests only)


**Other static JS/SCSS loaded by these bundles** (4): `static/tests/tours/vending_balance_tours.js`, `static/tests/tours/vending_event_search_tour.js`, `static/tests/tours/vending_firmware_form_tour.js`, `static/tests/tours/vending_money_tour.js`



## Diagrams & Screenshots <a id='images'></a>
Visual assets shipped with the module.

<figure id='fig-static-description-icon-png'>

![Icon](static/description/icon.png)

<figcaption>Icon</figcaption>
</figure>

> Tags: `icon`

<figure id='fig-static-description-icon-svg'>

![Icon](static/description/icon.svg)

<figcaption>Icon</figcaption>
</figure>

> Tags: `icon`


## FAQ & Troubleshooting <a id='faq'></a>

### Curated (docs/faq.md)

##### The words for a machine's problem

- **`_vending_problem_text(self, event_n, data)`** - decorators: -
  - The words for a machine's event 48 or 49, written as the system event by the event controller. From the vending part of the FA event (protocol D48): product `data[4:6]`, code of 48 `data[6:8]`. 49 = credit returned (product 0 = nothing chosen); 48 = the firmware's code (16: 0, 1, 2, 4, 5; 20: 0, 2, 4, 5; 21: 0, 1, 2, 3, 4, 6, 7). Unknown codes and data too short to read are shown as they came.

##### How a sale is named and found (`hr.rfid.vending.event`)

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

##### The money of a person and the price of an item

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

##### Where the add-on answers a vending controller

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
Candidate entries collected automatically from the module's own code comments and bug-fix commit history. Nobody has reviewed them: treat each as a lead to check, not as a confirmed problem of the module.

### From `code_comments` (5)

#### TODO: What type of error?

**TODO** in `models/hr_rfid_vending_event.py:16`

> What type of error?

#### TODO: What type of error?

**TODO** in `models/hr_rfid_vending_event.py:17`

> What type of error?

#### TODO: Replace this search() override with a proper ir.access row for ...

**TODO** in `models/hr_rfid_vending_event.py:177`

> Replace this search() override with a proper ir.access row for group_customer.

#### TODO: Reduce item quantity

**TODO** in `models/hr_rfid_webstack.py:493`

> Reduce item quantity

#### TODO: Add this event if happend

**TODO** in `tests/test_vending_functionality.py:12`

> Add this event if happend

### From `git_log` (67)

#### Fix: [FIX] hr_rfid_vending: diagnostic logging + sudo() guard for ...

Commit `cb95baba9e` (2026-05-01): [FIX] hr_rfid_vending: diagnostic logging + sudo() guard for auto_refill cron

#### Fix: [FIX] hr_rfid_vending: persist cron interval changes across upgrades

Commit `2c77712f8c` (2026-05-01): [FIX] hr_rfid_vending: persist cron interval changes across upgrades

#### Fix: [TEST] hr_rfid_vending: Add ev64 flow tests and fix init sequence

Commit `27d717a56e` (2026-04-03): [TEST] hr_rfid_vending: Add ev64 flow tests and fix init sequence

#### Fix: [IMP] hr_rfid_vending: Fix lazy log formatting and type comparison

Commit `ffabeb6b6e` (2026-04-03): [IMP] hr_rfid_vending: Fix lazy log formatting and type comparison

#### Fix: [FIX] hr_rfid_vending: Fix singleton error on search with auth=none

Commit `aae51e92e6` (2026-04-03): [FIX] hr_rfid_vending: Fix singleton error on search with auth=none

#### Fix: [FIX] hr_rfid_vending: Restore TODO comment removed by mistake

Commit `8ff6c6f7a2` (2026-04-03): [FIX] hr_rfid_vending: Restore TODO comment removed by mistake

#### Fix: [IMP] hr_rfid_vending: Upgrade logging from debug to info level

Commit `84db2e0a9a` (2026-04-03): [IMP] hr_rfid_vending: Upgrade logging from debug to info level

#### Fix: [FIX] hr_rfid_vending: Replace deprecated read_group with _read_group

Commit `544cae5015` (2026-03-31): [FIX] hr_rfid_vending: Replace deprecated read_group with _read_group

#### Fix: [MIG] all: Migrate hardware routes to Odoo 19 Json2Dispatcher

Commit `57aba8363e` (2026-03-19): [MIG] all: Migrate hardware routes to Odoo 19 Json2Dispatcher

#### Fix: [FIX] all: Replace deprecated self._cr with self.env.cr

Commit `f0f152c3e0` (2026-03-18): [FIX] all: Replace deprecated self._cr with self.env.cr

#### Fix: [FIX] all: Replace deprecated self._context with self.env.context

Commit `c2b001ba20` (2026-02-16): [FIX] all: Replace deprecated self._context with self.env.context

#### Fix: fix license

Commit `6e49a3ef0c` (2024-09-09): fix license

#### Fix: FIX: Stop balance for archived employees and fix balance with ...

Commit `ece161eb61` (2023-12-05): FIX: Stop balance for archived employees and fix balance with self-charge

#### Fix: Fix for shifted sales data

Commit `7e85e39f18` (2023-10-16): Fix for shifted sales data

#### Fix: fix product rights for vending operators

Commit `9971e59c33` (2023-09-19): fix product rights for vending operators

#### Fix: fix vending event 48,49

Commit `b4e2645783` (2023-09-13): fix vending event 48,49

#### Fix: fix vending event 48,49

Commit `eb59550e45` (2023-09-13): fix vending event 48,49

#### Fix: vending fix spend today

Commit `cf2e3f2cb9` (2023-08-08): vending fix spend today

#### Fix: vending fix cron

Commit `065fada151` (2023-08-07): vending fix cron

#### Fix: vending fix daly balance

Commit `5c9f902bc0` (2023-08-07): vending fix daly balance

#### Fix: v2.1 Added portal functionality, barcode generation and RFID ...

Commit `3c84986ac4` (2023-07-24): v2.1 Added portal functionality, barcode generation and RFID services. Many bugfixes

#### Fix: fix kpi field type sales count

Commit `eb7897abe3` (2023-05-26): fix kpi field type sales count

#### Fix: auto refill next call fix

Commit `349ff481e8` (2023-01-24): auto refill next call fix

#### Fix: Add Refill balance additional action to fix problem

Commit `6e3b378483` (2022-11-24): Add Refill balance additional action to fix problem

#### Fix: Fixes for Toni

Commit `f96d2b4fc1` (2022-11-15): Fixes for Toni


## Source provenance <a id='provenance'></a>

- Module: `hr_rfid_vending`
- Source digest: `sha256:1e90fa911d47a9cc218ae8b20ee7b99e467ecdd40ad4d13c0aab5eb0964f8caa`
- Generated at: `2027-01-01T23:06:59+00:00`
- Generator: `polimex_module_knowledge`
