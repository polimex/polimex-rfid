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
