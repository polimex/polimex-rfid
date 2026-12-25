from odoo import api, fields, models
from odoo.exceptions import UserError


class HrRFIDAccessGroup(models.Model):
    _inherit = 'hr.rfid.access.group'

    site_id = fields.Many2one(
        'hr.rfid.site', 
        string='Site', 
        ondelete='cascade',
        help="Site this access group is linked to. Only a group the site made itself follows the doors "
             "of the site and its child sites; any other keeps the doors you gave it. "
             "Deleted when the site is deleted."
    )
    made_by_site_id = fields.Many2one(
        'hr.rfid.site',
        string='Made by site',
        readonly=True,
        copy=False,
        ondelete='set null',
        help="The site this group belongs to, because its option Make access group is on: the group "
             "follows the doors of the site and is removed when the option is switched off. "
             "Empty for a group a person made."
    )

    def _doors_it_may_hold(self, doors):
        """The doors among ``doors`` the company of the group may open: its own
        and those of a module shared with it. The rest is refused when a door
        is saved in a group (hr.rfid.access.group.door.rel)."""
        self.ensure_one()
        company = self.company_id
        return doors.filtered(
            lambda door: not company
            or not door.company_id
            or door.company_id == company
            or company in door._module_of_the_door()._companies_served())

    def write(self, vals):
        if 'company_id' in vals and self.filtered(
            lambda group: group.made_by_site_id and group.company_id.id != vals['company_id']
        ):
            raise UserError(self.env._(
                "This group belongs to its site and stays with the company of the site. "
                "Empty its Site first if you want to use it for another company."))
        res = super().write(vals)
        if 'site_id' in vals:
            # Taken off its site, the group belongs to people from now on.
            self.filtered(
                lambda group: group.made_by_site_id != group.site_id
            ).made_by_site_id = False
        return res

    @api.ondelete(at_uninstall=False)
    def _unlink_except_linked_to_a_site(self):
        if self.site_id.filtered('make_access_group'):
            raise UserError(self.env._("You cannot delete an access group that is linked to a site."))
