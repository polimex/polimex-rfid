# Copyright 2026 Polimex Holding Ltd.
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
from odoo import fields, models


class ResConfigSettings(models.TransientModel):
    _inherit = "res.config.settings"

    event_snapshot_lifetime = fields.Integer(
        related="company_id.event_snapshot_lifetime",
        readonly=False,
    )
