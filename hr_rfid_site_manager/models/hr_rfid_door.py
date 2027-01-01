from odoo import api, fields, models


class HrRFIDDoor(models.Model):
    _inherit = 'hr.rfid.door'

    site_id = fields.Many2one(
        'hr.rfid.site', 
        string='Site', 
        ondelete='set null',
        help="Physical site where this door is located. Doors are automatically included "
             "in site access groups and used for hierarchical access control."
    )

    @api.model_create_multi
    def create(self, vals_list):
        # Create new doors and update access groups on related sites
        doors = super().create(vals_list)
        sites = doors.mapped('site_id')
        if sites:
            sites._update_access_groups()
        return doors

    def write(self, vals):
        if 'site_id' not in vals:
            return super().write(vals)
        old_sites = self.site_id
        res = super().write(vals)
        (old_sites | self.site_id)._update_access_groups()
        return res

    def _follow_the_companies_of_the_module(self):
        """Which companies may open these doors has changed: the groups the
        sites made take them in or let them go."""
        # sudo: who sets up the module need not manage the groups of the other
        # company.
        self.sudo().site_id._update_access_groups(refuse_duplicates=False)

    def unlink(self):
        # Taken off the site first: the groups let the door go while there is
        # still a door, and its controller is told which cards to forget.
        self.filtered('site_id').site_id = False
        return super().unlink()
