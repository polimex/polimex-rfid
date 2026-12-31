import logging
from datetime import timedelta

from odoo import api, fields, models

_logger = logging.getLogger(__name__)


class ResCompany(models.Model):
    _name = 'res.company'
    _inherit = 'res.company'

    @api.model_create_multi
    def create(self, values_list):
        res = super(ResCompany, self).create(values_list)
        self.env['hr.rfid.time.schedule'].set_company_ts()
        return res

    def _events_cutoff(self):
        """The moment before which the events are deleted, or False when they
        are all kept. One number of days for all companies.
        """
        days = int(self.env['ir.config_parameter'].sudo().get_param('hr_rfid.event_lifetime') or 0)
        if days <= 0:
            return False
        try:
            return fields.Datetime.now() - timedelta(days=days)
        except OverflowError:
            # More days than the calendar has: nothing is that old.
            return False

    @api.model
    def _delete_old_events(self, model, time_field, repeats_field=None):
        """Delete the events older than the days they are kept: the oldest
        first, up to 20 000 in one night.

        :param repeats_field: the time of the last repeat of an event that repeats
        """
        cutoff = self._events_cutoff()
        if not cutoff:
            return
        old = [(time_field, '<', cutoff)]
        if repeats_field:
            old += ['|', (repeats_field, '=', False), (repeats_field, '<', cutoff)]
        for _batch in range(20):
            events = self.env[model].search(old, order=time_field + ', id', limit=1000)
            events.unlink()
            if len(events) < 1000:
                break
        else:
            _logger.warning('%s: more than 20 000 old events, the rest are left for the next night', model)
