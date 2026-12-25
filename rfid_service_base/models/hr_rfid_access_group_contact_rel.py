from datetime import timedelta

from odoo import fields, models

# What a cancelled sale leaves of its access (see rfid.service.sale.cancel_sale).
CANCELLED_LASTS = timedelta(seconds=1)
VISIT_FIELDS = {'visits_counting', 'permitted_visits', 'visits_counter'}


class HrRfidAccessGroupContactRel(models.Model):
    _name = 'hr.rfid.access.group.contact.rel'
    _inherit = ['hr.rfid.access.group.contact.rel']

    rfid_service_sale_id = fields.One2many(
        comodel_name='rfid.service.sale',
        inverse_name='access_group_contact_rel',
        help="Visitor service sales backed by this contact-to-access-group binding. Used to cascade state changes to all related sales when the underlying relation activates or expires.",
    )

    def _compute_state(self):
        super()._compute_state()
        self.filtered(lambda x: x.rfid_service_sale_id).rfid_service_sale_id._compute_state()

    def _lasts_as_cancelled(self):
        """Whether the period is the one a cancelled sale leaves behind."""
        self.ensure_one()
        return bool(
            self.activate_on and self.expiration
            and self.expiration - self.activate_on == CANCELLED_LASTS
        )

    def active_for_visits(self):
        """A cancelled access lets nobody in, also when its day comes, and does
        not stand in the way of a new one for the same days."""
        return super().active_for_visits() and not any(
            rel._lasts_as_cancelled() and rel.sudo().rfid_service_sale_id for rel in self)

    def write(self, vals):
        counted = self.browse()
        if VISIT_FIELDS & vals.keys():
            counted = self.filtered(lambda rel: rel.active_for_visits())
        res = super().write(vals)
        used_up = counted.filtered(lambda rel: not rel.active_for_visits())
        used_up.sudo().rfid_service_sale_id._begin_the_next_period()
        return res
