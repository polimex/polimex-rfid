# -*- coding: utf-8 -*-
from datetime import datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

from odoo import SUPERUSER_ID, api, fields, models
from odoo.exceptions import AccessError

from odoo.addons.hr_rfid.models.copy_without import copy_data_without, not_seen

# The money of an employee at the machines: what they have, how much they may
# owe and spend, and what is added every month.
VENDING_MONEY_FIELDS = (
    'hr_rfid_vending_balance',
    'hr_rfid_vending_recharge_balance',
    'hr_rfid_vending_negative_balance',
    'hr_rfid_vending_limit',
    'hr_rfid_vending_daily_limit',
    'daily_limit_type',
    'hr_rfid_vending_auto_refill',
    'hr_rfid_vending_refill_amount',
    'hr_rfid_vending_refill_type',
    'hr_rfid_vending_refill_max',
)


class HrEmployee(models.Model):
    _name = 'hr.employee'
    _inherit = 'hr.employee'

    hr_rfid_vending_balance = fields.Float(
        string='Vending Balance',
        help="""Company-provided balance for vending machine purchases.
        
• Purpose: Budget allocated by employer for employee refreshments
• Usage: Automatically deducted when purchasing items from vending machines
• Refills: Can be topped up manually or automatically via monthly refill settings
• Limits: Combined with personal balance and daily limits for spending control
        
This balance represents company funds available to the employee for vending purchases.""",
        default=0.0,
        copy=True,
        groups="hr_rfid_vending.group_customer",
    )

    hr_rfid_vending_recharge_balance = fields.Float(
        string='Self Recharge Balance',
        help="""Personal balance loaded by the employee using their own money.
        
• Source: Employee's personal funds added to their vending account
• Independence: Separate from company-provided vending balance
• Usage: Combined with company balance for total available spending power
• Control: Employee manages this balance independently
        
This represents the employee's personal money available for vending purchases.""",
        default=0.0,
        copy=True,
        groups="hr_rfid_vending.group_customer",
    )

    hr_rfid_vending_negative_balance = fields.Boolean(
        string='Allow Negative Balance',
        help="""Allow employee to spend more than their current balance (credit system).
        
• When enabled: Employee can make purchases even with insufficient balance
• Credit limit: Set maximum debt amount in the 'Limit' field below
• Use cases: Trust-based system, salary deduction arrangements
• When disabled: Purchases blocked when balance reaches zero
        
Useful for employees with payment arrangements or trusted staff members.""",
        tracking=True,
        copy=True,
        groups="hr_rfid_vending.group_customer",
    )

    # Only displayed if negative_balance is true
    hr_rfid_vending_limit = fields.Float(
        string='Credit Limit',
        help="""Maximum debt amount when negative balance is allowed.
        
• Purpose: Set maximum amount employee can owe when using credit system
• Example: If set to 50, employee can spend up to 50 units below zero balance
• Control: Prevents unlimited debt accumulation
• Only active: When 'Allow Negative Balance' is enabled above
        
0 means no credit: the company balance does not go below zero.""",
        default=0.0,
        tracking=True,
        copy=True,
        groups="hr_rfid_vending.group_customer",
    )

    hr_rfid_vending_in_attendance = fields.Boolean(
        string='Require Active Attendance',
        help="""Restrict vending purchases to work hours only.
        
• When enabled: Employee can only buy items while checked in for attendance
• When disabled: Purchases allowed regardless of attendance status
• Use cases: Ensure refreshments are work-related, control after-hours access
• Integration: Works with RFID attendance tracking system
        
Useful for companies that want to limit vending access to working hours.""",
        tracking=True,
        copy=True,
        groups="hr_rfid_vending.group_customer",
    )

    hr_rfid_vending_daily_limit = fields.Float(
        string='Daily Spending Limit',
        help="""Maximum amount employee can spend per day on vending purchases.
        
• Purpose: Control daily expenditure and prevent excessive spending
• Calculation: 'Limit Counts Purchases' says which purchases count: since midnight, or in the last 24 hours
• Enforcement: Purchases blocked when daily limit is reached
• Reset: Automatically resets according to the selected time period
• No limit: Set to 0 to disable daily spending restrictions
        
Helps manage employee spending habits and company vending costs.""",
        default=0.0,
        copy=True,
        groups="hr_rfid_vending.group_customer",
    )

    daily_limit_type = fields.Selection(
        selection=[
            ('last_24', 'Last 24 hours'),
            ('day', 'Since midnight'),
        ],
        string='Limit Counts Purchases',
        help="Which purchases count towards the Daily Spending Limit.\n"
             "• Since midnight: today's purchases, in the employee's time zone. The whole limit is back at midnight\n"
             "• Last 24 hours: every purchase counts for 24 hours after it is made",
        default='day',
        copy=True,
        groups="hr_rfid_vending.group_customer",
    )
    hr_rfid_vending_spent_today = fields.Monetary(
        string='Spent Today',
        compute='_compute_spend_today',
        help="Purchases since midnight in the employee's time zone, or in the last 24 hours, "
             "as the daily limit is set. A reversed purchase and a balance changed by hand do not count.",
        groups="hr_rfid_vending.group_customer",
    )
    hr_rfid_vending_current_balance = fields.Monetary(
        string='Available Balance',
        compute='_compute_current_balance',
        help="Total amount currently available for vending purchases. Combines company balance, "
             "personal balance, credit limits, and daily spending restrictions.",
        groups="hr_rfid_vending.group_customer",
    )
    currency_id = fields.Many2one(string='Company Currency', readonly=True,
                                  related='company_id.currency_id')

    hr_rfid_vending_auto_refill = fields.Boolean(
        string='Enable Auto Refill',
        help="""Automatically add money to employee's vending balance on a monthly schedule.
        
• Frequency: Runs according to company's auto-refill schedule settings
• Amount: Controlled by 'Refill Amount' and 'Refill Type' settings below
• Automation: No manual intervention required once configured
• Tracking: All auto-refills are logged in balance history
        
Useful for providing regular employee refreshment allowances.""",
        default=False,
        tracking=True,
        copy=True,
        groups="hr_rfid_vending.group_customer",
    )

    hr_rfid_vending_refill_amount = fields.Monetary(
        string='Refill Amount',
        help="""Amount used during each auto-refill cycle.

• Fixed type: The balance becomes exactly this amount, whatever was left from before
• Up To type: This amount is added, but the balance never exceeds refill max
• Personal debt: When the Self Recharge Balance is below zero, the refill covers that debt first and less is left on the balance
• Currency: Uses company's default currency
• Frequency: Applied according to company auto-refill schedule
        
Set the monthly allowance amount for this employee.""",
        default=0.0,
        tracking=True,
        copy=True,
        groups="hr_rfid_vending.group_customer",
    )

    hr_rfid_vending_refill_type = fields.Selection(
        selection=[('fixed', 'Fixed'), ('up_to', 'Up To')],
        string='Refill Type',
        help="""How the auto-refill amount is applied to the employee's balance.
        
• Fixed: Sets the balance to the refill amount, up or down
  - Example: If refill amount is 50, the balance is 50 after each refill, whether 10 or 70 were left
• Up To: Adds the refill amount, never exceeding refill max
  - Example: If refill amount is 50 and refill max is 100, a balance of 30 becomes 80 and a balance of 70 becomes 100
• Both: A personal debt is covered first. If refill amount is 10 and the employee owes 25 of their own money, the balance stays 0 and 15 are still owed
        
Choose based on whether you want fixed allowances or balance limits.""",
        default='fixed',
        tracking=True,
        copy=True,
        groups="hr_rfid_vending.group_customer",
    )

    hr_rfid_vending_refill_max = fields.Monetary(
        string='Refill Maximum',
        help="""Maximum balance that auto-refill will maintain (only for 'Up To' refill type).
        
• Purpose: Set ceiling for automatic balance refills
• Function: Auto-refill stops when balance reaches this amount
• Example: If max is 100 and balance is 90, only 10 will be added (not full refill amount)
• Only used: When refill type is set to 'Up To'
        
Prevents over-funding employee vending accounts.""",
        default=0.0,
        copy=True,
        groups="hr_rfid_vending.group_customer",
    )

    hr_rfid_vending_balance_history = fields.One2many(
        'hr.rfid.vending.balance.history',
        'employee_id',
        string='Balance History',
        help="Complete history of all balance changes including purchases, refills, "
             "manual adjustments, and auto-refills for this employee.",
        groups="hr_rfid_vending.group_customer",
    )

    @api.model_create_multi
    def create(self, vals_list):
        employees = super().create(vals_list)
        if not self._may_change_vending_money():
            # The defaults everybody gets, without those of the person and of
            # the screen they came from.
            defaults = (
                self.env(user=SUPERUSER_ID, context={})['hr.employee']
                .with_company(self.env.company)
                .default_get(list(VENDING_MONEY_FIELDS))
            )
            employees._check_vending_money_is(
                {name: defaults.get(name, False) for name in VENDING_MONEY_FIELDS}
            )
        return employees

    def copy_data(self, default=None):
        """The copy is a new person: only an operator gives them money, so for
        anybody else it starts with what every new employee gets."""
        left_out = set(not_seen(self, ('hr_rfid_vending_in_attendance',)))
        if not self._may_change_vending_money():
            left_out.update(VENDING_MONEY_FIELDS)
        return copy_data_without(super().copy_data, default, left_out)

    def write(self, vals):
        if not self._may_change_vending_money():
            self._check_vending_money_is(
                {name: vals[name] for name in VENDING_MONEY_FIELDS if name in vals}
            )
        return super().write(vals)

    @api.model
    def fields_get(self, allfields=None, attributes=None):
        described = super().fields_get(allfields, attributes)
        if not self._may_change_vending_money():
            for name in VENDING_MONEY_FIELDS:
                if 'readonly' in described.get(name, ()):
                    described[name]['readonly'] = True
        return described

    @api.model
    def _may_change_vending_money(self):
        """The machines, the monthly refill and the other programs of the
        system work as the superuser; a person has to be an operator."""
        return self.env.su or self.env.user.has_group('hr_rfid_vending.group_operator')

    def _check_vending_money_is(self, money):
        """Refuse when a value in `money` differs from the one on an employee.

        A form that sends back what it was given is no change.
        """
        for employee in self.sudo():
            for name, value in money.items():
                field = employee._fields[name]
                if field.convert_to_cache(value, employee) != field.convert_to_cache(
                    employee[name], employee
                ):
                    raise AccessError(self.env._(
                        "Only an operator of the vending machines changes the balance, "
                        "the limits and the refill of an employee. Ask an operator "
                        "to change \"%(field)s\" of %(employee)s.",
                        field=field._description_string(self.env),
                        employee=employee.name,
                    ))

    def employee_vending_balance_history_action(self):
        self.ensure_one()
        bh_action = self.env.ref('hr_rfid_vending.hr_rfid_vending_balance_history_action').sudo().read()[0]
        bh_action['domain'] = [('employee_id', '=', self.id)]
        return bh_action

    @api.depends('hr_rfid_vending_balance',
                 'hr_rfid_vending_negative_balance',
                 'hr_rfid_vending_daily_limit',
                 'hr_rfid_vending_spent_today',
                 'hr_rfid_vending_recharge_balance',
                 'hr_rfid_vending_limit')
    def _compute_current_balance(self):
        for e in self:
            e.hr_rfid_vending_current_balance = e.get_employee_balance()

    @api.depends('daily_limit_type',
                 'tz',
                 'hr_rfid_vending_balance_history.balance_change',
                 'hr_rfid_vending_balance_history.vending_event_id',
                 'hr_rfid_vending_balance_history.kind')
    def _compute_spend_today(self):
        # sudo: the machine is answered with this number, so a person who sees
        # only their own department's history must be shown the same one.
        histories = self.env['hr.rfid.vending.balance.history'].sudo()
        for e in self:
            lines = histories.search([
                ('employee_id', '=', e._origin.id),
                ('create_date', '>=', e._vending_limit_period_start()),
            ])
            e.hr_rfid_vending_spent_today = -sum(lines._purchases().mapped('balance_change'))

    def _vending_limit_period_start(self):
        """Since when purchases count towards the daily limit, in UTC.

        The calendar day is the person's own: it starts at midnight in their
        time zone.
        """
        self.ensure_one()
        now = fields.Datetime.now()
        if self.daily_limit_type == 'last_24':
            return now - timedelta(hours=24)
        midnight = datetime.combine(self._local_day(now), time.min, tzinfo=ZoneInfo(self._local_tz()))
        return midnight.astimezone(timezone.utc).replace(tzinfo=None)

    def _vending_credit_limit(self):
        """How far below zero the company balance may go."""
        self.ensure_one()
        return abs(self.hr_rfid_vending_limit) if self.hr_rfid_vending_negative_balance else 0

    def get_employee_balance(self, controller=None):
        self.ensure_one()
        # Get Main balance
        balance = self.hr_rfid_vending_balance + self._vending_credit_limit()
        if self.hr_rfid_vending_in_attendance is True and self.attendance_state == 'checked_out':
            if controller is None:
                return 0
            return '0000', 0
        if self.hr_rfid_vending_daily_limit != 0:
            limit = self.hr_rfid_vending_daily_limit
            limit -= self.hr_rfid_vending_spent_today
            if limit < balance:
                balance = limit
        # if balance <= 0:
        #     if controller is None:
        #         return 0
        #     return '0000', 0
        # add self balance
        # balance += Decimal(str(self.hr_rfid_vending_recharge_balance))
        balance += self.hr_rfid_vending_recharge_balance
        if balance <= 0:
            if controller is None:
                return 0
            return '0000', 0

        if controller is None:
            return balance

        return controller._convert_balance_to_ctrl(balance)

    def hr_rfid_vending_add_to_balance(self, value: float, ev: int = 0, personal: float = 0.0, **line):
        """
        Add to the balance of an employee

        What the company balance cannot carry (below zero, or below the credit
        limit when one is allowed) goes to the personal balance, and company
        money first covers what is owed on the personal one. The history line
        keeps how much of the change ended up there.

        :param value: How much to add/subtract to/from the balance. Can be a positive or negative number.
        :param ev: Event id, ignored if 0
        :param personal: How much of the value is the person's own money
        :param line: More values of the history line. Without a kind it is a purchase or a
            reversal when there is an event, by the sign of the value, and by hand otherwise
        :return: The balance history lines, one per employee
        """
        if 'kind' not in line:
            line['kind'] = ('purchase' if value <= 0 else 'reversal') if ev > 0 else 'manual'
        bh_ids = self.env['hr.rfid.vending.balance.history']
        for e in self:
            old_recharge_balance = e.hr_rfid_vending_recharge_balance
            new_vend_balance = e.hr_rfid_vending_balance + value - personal
            new_recharge_balance = old_recharge_balance
            credit_limit = e._vending_credit_limit()
            if new_vend_balance < -credit_limit:
                new_recharge_balance += new_vend_balance + credit_limit
                new_vend_balance = -credit_limit
            # Get from vending balance to self balance if self balance is negative. Not usual case!
            if new_vend_balance > 0 and new_recharge_balance < 0:
                covered = min(new_vend_balance, -new_recharge_balance)
                new_vend_balance -= covered
                new_recharge_balance += covered
            # After the company money: their own must not pay a debt it covers.
            new_recharge_balance += personal

            e.write({
                'hr_rfid_vending_balance': new_vend_balance,
                'hr_rfid_vending_recharge_balance': new_recharge_balance,
            })

            bh_dict = {
                'balance_change': value,
                'employee_id': e.id,
                'balance_result': e.hr_rfid_vending_balance,
                'recharge_balance_change': new_recharge_balance - old_recharge_balance,
                'recharge_balance_result': new_recharge_balance,
                'balance_parts_known': True,
                **line,
            }
            if ev > 0:
                bh_dict['vending_event_id'] = ev
            bh_ids += self.env['hr.rfid.vending.balance.history'].create(bh_dict)
        return bh_ids

    def hr_rfid_vending_set_balance(self, value: float, max_add: float = 0, min_add: float = 0, ev: int = 0,
                                    **line):
        """
        Set an employee's balance to a specific number, with the option of max_add
        :param value:
        :param max_add:
        :param min_add:
        :param ev: Event id, ignored if 0
        :param line: More values of the history line
        :return: Balance history on success
        """
        bh_ids = self.env['hr.rfid.vending.balance.history']
        for c in self:
            val = value - c.hr_rfid_vending_balance
            if max_add != 0 and val > max_add:
                val = max_add
            if min_add != 0 and val < min_add:
                val = min_add
            bh_ids += c.hr_rfid_vending_add_to_balance(val, ev, **line)
        return bh_ids

    def hr_rfid_vending_purchase(self, cost: float, ev: int = 0):
        """
        Purchase a product. Subtracts the parameter "cost" from the employee's balance
        :param cost: How much to subtract
        :param ev: Event id, ignored if 0
        :return: Balance history on success
        """
        return self.hr_rfid_vending_add_to_balance(-cost, ev, kind='purchase')
