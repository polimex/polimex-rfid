# Copyright 2026 Polimex Holding Ltd.
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
from odoo import models


class IrHttp(models.AbstractModel):
    _inherit = "ir.http"

    @classmethod
    def _get_translation_frontend_modules_name(cls):
        """The public voting screen reads its texts translated."""
        modules = super()._get_translation_frontend_modules_name()
        return [*modules, "hr_rfid_vertical_elections"]
