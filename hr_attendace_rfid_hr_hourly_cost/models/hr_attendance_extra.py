from odoo import api, fields, models
from odoo.tools.sql import column_exists, create_column

# Legal-rate codes resolved per worked day from hr.legal.rate (dated).
RATE_OVERTIME_WORKDAY = 'overtime_workday'   # multiplier, e.g. 1.5
RATE_OVERTIME_WEEKEND = 'overtime_weekend'   # multiplier, e.g. 1.75
RATE_OVERTIME_HOLIDAY = 'overtime_holiday'   # multiplier, e.g. 2.0
RATE_NIGHT_SUPPLEMENT = 'night_supplement'   # additive amount per night hour

# Where the transaction keeps {(employee id, day): rate} of the rows it deleted.
RATES_OF_DELETED_DAYS = 'hr_attendance_extra_rates_of_deleted_days'

# Context: the new days cost what the employee's hour costs today, whatever it
# cost then. For whoever asks for it on purpose (hr.attendance.extra.wizard).
AT_THE_PRESENT_COST = 'hourly_cost_of_today'
# Context: hr.employee._hourly_cost_changes(), read once for a run over many days.
KNOWN_CHANGES = 'hourly_cost_changes'


class HrAttendanceExtraCost(models.Model):
    _name = 'hr.attendance.extra'
    _inherit = ['hr.attendance.extra']

    currency_id = fields.Many2one(
        'res.currency',
        related='employee_id.currency_id',
        readonly=True,
        string='Currency',
        help="""Currency for cost calculations (derived from employee).
        
        • Source: Automatically inherited from employee's currency
        • Purpose: Ensures consistent currency for all cost calculations
        • Read-only: Cannot be changed directly
        
        Note: All monetary fields use this currency for proper formatting and calculations.""")
    hourly_cost = fields.Monetary(
        'Hourly Cost',
        compute='_compute_hourly_cost',
        store=True,
        currency_field='currency_id',
        aggregator='avg',
        groups="hr.group_hr_user",
        help="""The employee's hourly cost on this day.

        • Source: The employee's hourly cost and the history of its changes
        • Access: Visible to HR users only
        • Usage: Base rate for calculating actual work time costs

        Note: A new hourly cost of the employee applies from the day it is entered, but a day already calculated keeps its own. Days before there was any get the first one entered.""")

    actual_work_time_cost = fields.Monetary(
        'Actual Work Time Cost',
        currency_field='currency_id',
        compute='_compute_actual_work_time_cost',
        groups="hr.group_hr_manager",
        store=True,
        help="Total labour cost for the day: regular hours plus overtime and "
             "rest-day/holiday premiums, plus the night-shift supplement. Uses "
             "the legal rates effective on this date, so past days keep their "
             "historical coefficients.")
    cost_regular = fields.Monetary(
        'Regular Cost', currency_field='currency_id',
        compute='_compute_actual_work_time_cost', groups="hr.group_hr_manager",
        store=True,
        help="Cost of hours worked inside the schedule at the base rate "
             "(hourly cost × actual work time).")
    cost_overtime = fields.Monetary(
        'Overtime Cost', currency_field='currency_id',
        compute='_compute_actual_work_time_cost', groups="hr.group_hr_manager",
        store=True,
        help="Cost of overtime worked on a working day, at the КТ чл. 262 "
             "working-day multiplier.")
    cost_extra = fields.Monetary(
        'Rest-day / Holiday Cost', currency_field='currency_id',
        compute='_compute_actual_work_time_cost', groups="hr.group_hr_manager",
        store=True,
        help="Cost of work performed on a rest day or official holiday, at the "
             "КТ чл. 262 rest-day or holiday multiplier (holiday detected from "
             "Public Holidays).")
    cost_night_supplement = fields.Monetary(
        'Night Supplement', currency_field='currency_id',
        compute='_compute_actual_work_time_cost', groups="hr.group_hr_manager",
        store=True,
        help="Additive night-shift supplement (НСОРЗ чл. 8) applied to every "
             "night hour worked — regular, overtime or holiday — on top of the "
             "rates above.")

    def _auto_init(self):
        """Give the days already calculated the rate their cost stands on.

        Until now every day followed the employee's rate, so that is the rate
        of all of them. Filled here in one go, before the ORM adds the column:
        it would compute the days one by one, each looking for its rate among
        the others (_rate_kept_for).
        """
        if not column_exists(self.env.cr, self._table, 'hourly_cost'):
            create_column(self.env.cr, self._table, 'hourly_cost', 'numeric')
            self.env.cr.execute("""
                UPDATE hr_attendance_extra day
                   SET hourly_cost = employee.hourly_cost
                  FROM hr_employee employee
                 WHERE employee.id = day.employee_id
            """)
        return super()._auto_init()

    @api.model_create_multi
    def create(self, vals_list):
        days = super().create(vals_list)
        # Taken now: put off to the end of the request, it would be the rate
        # and the days that are there by then.
        days.sudo().mapped('hourly_cost')
        return days

    def unlink(self):
        """A day measured anew in one go is often deleted and made again: a day
        off has no row while its stay is being replaced. Its rate waits here."""
        kept = self.env.cr.cache.setdefault(RATES_OF_DELETED_DAYS, {})
        for day in self.sudo():
            kept[day.employee_id.id, day.for_date] = day.hourly_cost
        return super().unlink()

    @api.depends('employee_id')
    def _compute_hourly_cost(self):
        """Core keeps one hourly cost per employee, with no dates to it but
        those in the chatter (hr_hourly_cost, hr.employee.hourly_cost, tracked):
        the day keeps its own."""
        changes = self.env.context.get(KNOWN_CHANGES)
        if changes is None:
            changes = self.employee_id._hourly_cost_changes()
        for day in self:
            day.hourly_cost = (
                self._rate_kept_for(day, changes.get(day.employee_id.id))
                or day.employee_id.hourly_cost)

    def _rate_kept_for(self, day, changes=None):
        """The rate a day had, when it is not a new one.

        That of the row deleted a moment ago; else the one in force at the end
        of that day, by the history of the employee's cost. Where the history
        does not reach, for a day put in among those already there, that of the
        nearest one before it with a rate.

        :param day: one of these records, which do not speak for one another
        :param changes: those of its employee (hr.employee._hourly_cost_changes)
        :return: the rate, or nothing - the employee's present one
        """
        kept = self.env.cr.cache.get(RATES_OF_DELETED_DAYS, {})
        rate = kept.get((day.employee_id.id, day.for_date))
        if rate or not day.for_date or self.env.context.get(AT_THE_PRESENT_COST):
            return rate
        if changes:
            employee = day.employee_id
            day_ends = employee._local_days_window(day.for_date, day.for_date)[1]
            last = changes[-1][2]
            rates = [old for moment, old, _new in changes if moment >= day_ends]
            if rates:
                # A day with no rate gets the first one entered after it.
                return next((rate for rate in [*rates, last] if rate > 0), 0.0)
            if not employee.currency_id.compare_amounts(last, employee.hourly_cost):
                return last
            # Changed since with no trace: imports write no history.
        others = [('employee_id', '=', day.employee_id.id), ('id', 'not in', self.ids)]
        if not self.search_count([*others, ('for_date', '>', day.for_date)], limit=1):
            return 0.0
        return self.search(
            [*others, ('for_date', '<', day.for_date), ('hourly_cost', '>', 0)],
            order='for_date desc', limit=1).hourly_cost

    def _is_public_holiday(self):
        """True if this day is an official public holiday for the employee.

        Reads global (resource-less) Public Holidays the same way core
        resolves them (resource_calendar.py:509-511 and
        hr_employee._get_public_holidays): a record bound to the employee's
        working calendar OR bound to no calendar at all - the form the core
        Time Off -> Public Holidays menu creates. The strict calendar match
        used before made menu-entered holidays invisible here, so work on
        them was paid at the rest-day rate instead of the holiday rate.
        Scoped to the employee's company: another company's holiday is not
        this employee's day off (same guard as resource_calendar.py:531).
        Used to split rest-day pay (lower) from official-holiday pay
        (higher)."""
        self.ensure_one()
        if not self.for_date:
            return False
        calendar = (self.employee_id.resource_calendar_id
                    or self.employee_id.company_id.resource_calendar_id)
        if not calendar:
            return False
        # The person's own day (hr.employee._local_days_window). A holiday is
        # stored from its local midnight, which is the evening before in UTC:
        # a UTC day overlapped it, and the eve of every holiday was paid at
        # the holiday rate. Both ends are open - a holiday that ends where
        # the day begins is the day before's.
        dt_from, dt_to = self.employee_id._local_days_window(
            self.for_date, self.for_date)
        return bool(self.env['resource.calendar.leaves'].search_count([
            ('calendar_id', 'in', [False, calendar.id]),
            ('company_id', 'in', [False, self.employee_id.company_id.id]),
            ('resource_id', '=', False),
            ('time_type', '=', 'leave'),
            ('date_from', '<', dt_to),
            ('date_to', '>', dt_from),
        ], limit=1))

    @api.depends('actual_work_time', 'actual_work_time_night', 'overtime',
                 'overtime_night', 'extra_time', 'extra_night', 'hourly_cost',
                 'for_date')
    def _compute_actual_work_time_cost(self):
        Rate = self.env['hr.legal.rate']
        for ae in self:
            rate = ae.hourly_cost
            company_id = ae.employee_id.company_id.id
            work_date = ae.for_date

            def _r(code, default=1.0):
                # Missing multiplier → no premium (1.0); for additive supplement
                # callers pass default 0.0.
                val = Rate._get_rate(code, work_date, company_id) if work_date else 0.0
                return val if val else default

            r_workday = _r(RATE_OVERTIME_WORKDAY)
            r_extra = (_r(RATE_OVERTIME_HOLIDAY) if ae._is_public_holiday()
                       else _r(RATE_OVERTIME_WEEKEND))
            night_supp = _r(RATE_NIGHT_SUPPLEMENT, default=0.0)

            # Night hours get the additive supplement regardless of whether they
            # are regular, overtime or holiday hours (НСОРЗ чл. 8 is independent).
            night_hours = (ae.actual_work_time_night + ae.overtime_night
                           + ae.extra_night)

            ae.cost_regular = rate * ae.actual_work_time
            ae.cost_overtime = rate * ae.overtime * r_workday
            ae.cost_extra = rate * ae.extra_time * r_extra
            ae.cost_night_supplement = night_hours * night_supp
            ae.actual_work_time_cost = (
                ae.cost_regular + ae.cost_overtime
                + ae.cost_extra + ae.cost_night_supplement
            )
