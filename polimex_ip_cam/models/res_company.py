# Copyright 2026 Polimex Holding Ltd.
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
from odoo import api, fields, models
from odoo.exceptions import ValidationError


class ResCompany(models.Model):
    _inherit = "res.company"

    event_snapshot_lifetime = fields.Integer(
        string="Camera picture life time",
        default=30,
        help="Number of days the pictures of camera events are kept. Then only "
        "the picture is deleted, the event stays. 0 or empty keeps each picture "
        "as long as its event.",
    )

    @api.constrains("event_snapshot_lifetime")
    def _check_event_snapshot_lifetime(self):
        if any(company.event_snapshot_lifetime < 0 for company in self):
            raise ValidationError(
                self.env._(
                    "The life time of camera pictures is a number of days. "
                    "Enter 0 to keep each picture as long as its event."
                )
            )
