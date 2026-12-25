from odoo import fields, models, api
from odoo.exceptions import ValidationError


class ResCompany(models.Model):
    _name = 'res.company'
    _inherit = 'res.company'

    def _get_default_next_call(self):
        return (fields.Datetime.now()).strftime('%Y-%m-%d 00:00:00')

    refill_interval_number = fields.Integer(
        default=1,
        help="Repeat every x.")
    refill_interval_type = fields.Selection(
        [('hours', 'Hours'),
         ('days', 'Days'),
         ('weeks', 'Weeks'),
         ('months', 'Months')],
        string='Interval Unit',
        default='months',
        help="Time unit for the auto-refill repeat interval. Combined with Repeat every (above): 'every 1 months' tops up balances on the same day each month.",
    )
    refill_nextcall = fields.Datetime(
        string='Next Execution Date',
        default=_get_default_next_call,
        help="Next planned execution date for this refill.")
    refill_failure_told = fields.Datetime(
        string='Refill Failure Reported For',
        readonly=True,
        help="The execution date whose failed refill the administrators were told about. They are told once for each date.",
    )

    @api.constrains('refill_interval_number', 'refill_interval_type')
    def _check_refill_interval(self):
        # The rule of a scheduled action of Odoo: the interval is at least one.
        for company in self:
            if company.refill_interval_number < 1 or not company.refill_interval_type:
                raise ValidationError(self.env._(
                    "The automatic refill needs an interval. In Execute Every enter 1 or more and choose the unit."
                ))
