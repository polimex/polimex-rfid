import logging
from datetime import timedelta

from odoo import api, fields, models

_logger = logging.getLogger(__name__)


class ResCompany(models.Model):
    _name = 'res.company'
    _inherit = 'res.company'

    event_lifetime = fields.Integer(
        string='Event life time',
        default=365,
        help='Number of days events are kept. Older ones are deleted every night. 0 keeps all events.',
        groups="hr_rfid.hr_rfid_group_officer"
    )
    card_input_type = fields.Selection(
        selection=[
            ('w34','Wiegand 34 bit (5d+5d)'),
            ('w34s','Wiegand 34 bit (10d)'),
        ],
        default='w34'
    )


    @api.model_create_multi
    def create(self, values_list):
        res = super(ResCompany, self).create(values_list)
        self.env['hr.rfid.time.schedule'].set_company_ts()
        return res

    def _events_cutoff(self):
        """The moment before which the events of this company are deleted, or
        False when they are all kept.

        :param self: one company, or none for what belongs to no company: that
            is kept as long as a new company keeps its events
        """
        days = self.event_lifetime if self else self.default_get(['event_lifetime']).get('event_lifetime', 0)
        if days <= 0:
            return False
        try:
            return fields.Datetime.now() - timedelta(days=days)
        except OverflowError:
            # More days than the calendar has: nothing is that old.
            return False

    @api.model
    def _each_with_its_events_cutoff(self):
        """Every company, and none for what belongs to no company, with the
        moment before which its events are deleted."""
        # pylint: disable-next=no-search-all
        for company in [*self.with_context(active_test=False).search([]), self.browse()]:
            cutoff = company._events_cutoff()
            if cutoff:
                yield company, cutoff

    @api.model
    def _delete_old_events(self, model, to_company, time_field, repeats_field=None):
        """Delete the events older than their company keeps them: the oldest
        first, up to 20 000 of a company in one night.

        :param to_company: the path from an event to its company
        :param repeats_field: the time of the last repeat of an event that repeats
        """
        for company, cutoff in self._each_with_its_events_cutoff():
            # None: a module that belongs to no company. What has no module
            # stays: nobody can say how long its company keeps it.
            old = [(to_company, '=', company.id), (time_field, '<', cutoff)]
            if repeats_field:
                old += ['|', (repeats_field, '=', False), (repeats_field, '<', cutoff)]
            for _batch in range(20):
                events = self.env[model].search(old, order=time_field + ', id', limit=1000)
                events.unlink()
                if len(events) < 1000:
                    break
            else:
                _logger.warning('%s: more than 20 000 old events of company %s, the rest are left for the next night',
                                model, company.id)
