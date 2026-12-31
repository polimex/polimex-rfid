from datetime import timedelta

from odoo import api, fields, models
from odoo.exceptions import ValidationError


class ResCompany(models.Model):
    _name = 'res.company'
    _inherit = 'res.company'

    event_lifetime = fields.Integer(
        string='Event life time',
        default=365,
        help='Number of days events are kept. Older ones are deleted every night. 0 or empty keeps all events.',
    )
    card_input_type = fields.Selection(
        selection=[
            ('w34','Wiegand 34 bit (5d+5d)'),
            ('w34s','Wiegand 34 bit (10d)'),
        ],
        default='w34',
        help="Format readers in this company report card numbers in - Wiegand 34 (5d+5d): facility code + card number separated; Wiegand 34 (10d): single 10-digit decimal. Set to match how cards are printed/sourced.",
    )


    @api.model_create_multi
    def create(self, values_list):
        # The address core creates for a new company belongs to no company,
        # as without this module (res.partner `_default_rfid_company`).
        res = super(ResCompany, self.with_context(hr_rfid_new_company=True)).create(values_list)
        self.env['hr.rfid.time.schedule'].set_company_ts()
        return res.with_env(self.env)

    @api.constrains('event_lifetime')
    def _check_event_lifetime(self):
        if any(company.event_lifetime < 0 for company in self):
            raise ValidationError(self.env._(
                'The life time of events is a number of days. Enter 0 to keep all events.'))

    @api.model
    def _all_that_keep_events(self):
        """Every company, an archived one too, and none: a module may belong
        to no company, and its events are deleted like all the others."""
        # pylint: disable-next=no-search-all
        return [*self.with_context(active_test=False).search([]), self.browse()]

    def _events_cutoff(self):
        """The moment before which the events of this company are deleted, or
        False when they are all kept.

        :param self: one company, or none for what belongs to no company: that
            is kept as long as a new company keeps its events
        """
        return self._lifetime_cutoff('event_lifetime')

    def _lifetime_cutoff(self, field_name):
        """The moment before which what is kept for a number of days is
        deleted, or False when it is all kept.

        :param self: one company, or none: the days of a new company count
        :param field_name: the field of the company with the days
        """
        days = self[field_name] if self else \
            self.default_get([field_name]).get(field_name, 0)
        if days <= 0:
            return False
        try:
            return fields.Datetime.now() - timedelta(days=days)
        except OverflowError:
            # More days than the calendar has: nothing is that old.
            return False
