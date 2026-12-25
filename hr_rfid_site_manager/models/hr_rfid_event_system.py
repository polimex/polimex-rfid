from collections.abc import Collection

from odoo import api, fields, models
from odoo.fields import Domain


class HrRfidSystemEvent(models.Model):
    _inherit = "hr.rfid.event.system"

    site_id = fields.Many2one(
        "hr.rfid.site",
        compute="_compute_site_id",
        # Who may read the event may not read the module or the controller.
        compute_sudo=True,
        search="_search_site_id",
        help="Where it happened: the site of the door, else of the controller, else of the module.",
    )

    @api.depends("door_id.site_id", "controller_id.site_id", "webstack_id.site_id")
    def _compute_site_id(self):
        for event in self:
            event.site_id = (
                event.door_id.site_id
                or event.controller_id.site_id
                or event.webstack_id.site_id
            )

    def _search_site_id(self, operator, value):
        """The sites are those the user may see. The door, the controller and
        the module are looked at without their rules: who reads the event may
        not open them, and the rules of the events decide what is found."""
        if operator not in ("in", "child_of"):
            return NotImplemented
        value = value if isinstance(value, Collection) else [value]
        site_ids = [site for site in value if site]
        if site_ids:
            sites = self.env["hr.rfid.site"].with_context(active_test=False)
            site_ids = sites.search([("id", operator, site_ids)]).ids
        found = Domain.FALSE
        no_site_yet = Domain.TRUE
        for device in ("door_id", "controller_id", "webstack_id"):
            found |= no_site_yet & Domain(
                device, "any!", Domain("site_id", "in", site_ids)
            )
            no_site_yet &= Domain(device, "=", False) | Domain(
                device, "any!", Domain("site_id", "=", False)
            )
        return found | no_site_yet if False in value else found
