from odoo import Command, api, fields, models
from odoo.exceptions import AccessError, UserError, ValidationError

# What decides which doors the access group of a site opens, besides the doors.
STRUCTURE_FIELDS = {'make_access_group', 'parent_id', 'active'}
COUNTED_WITH_THOSE_BELOW = {
    'webstack_count': 'webstack_ids',
    'controller_count': 'controller_ids',
    'door_count': 'door_ids',
    'access_group_count': 'access_group_ids',
    'alarm_line_group_count': 'alarm_line_group_ids',
}


class HrRFIDSite(models.Model):
    _name = 'hr.rfid.site'
    _description = 'Building manager site classification'
    # The AI connector may find sites by their name.
    _mcp_search_by_name = True
    _inherit = ['mail.thread', 'avatar.mixin']
    # A site is found by its name, by the name of any site above it and by its
    # whole path ("North Building / Floor 2"): the stored full path is searched,
    # as core does for product categories and stock locations. The name stays
    # too, so an exact lookup by the site's own name (an import) still finds it.
    _rec_names_search = ['complete_name', 'name']
    _parent_store = True

    name = fields.Char(
        required=True,
        help="Name of the site (building, floor, room, etc.). Must be unique within the parent site."
    )
    complete_name = fields.Char(
        compute='_compute_complete_name',
        recursive=True,
        store=True,
        index='trigram',
        help="The site with every site above it, for example North Building / Floor 2 / Room 5. "
             "A search for a site finds it by any part of this path.",
    )
    active = fields.Boolean(
        "Active", 
        default=True,
        help="Uncheck to archive this site. Archived sites are hidden from most views but preserve historical data."
    )
    color = fields.Integer(
        'Color Index', 
        default=0,
        help="Color coding for visual identification in hierarchy view. Choose different colors to distinguish site types or importance levels."
    )
    company_id = fields.Many2one(
        'res.company', 
        'Company', 
        default=lambda self: self.env.company,
        help="Company that owns this site. Used for multi-company access control and data separation."
    )
    make_access_group = fields.Boolean(
        'Make access group', 
        default=False,
        help="""Automatically create and maintain an access group for this site.
        
• When enabled: Creates an access group containing all doors in this site and child sites
• Access control: Assign people to this group to grant access to all site doors
• Automatic updates: Door changes and sites added, moved, archived or deleted below update the access group
• A door of another company: Joins the group while its module is shared with the company of the group
• When switched off: Removes the group the site made
• Groups you made yourself and linked to the site: Never changed and never removed by this option

Useful for: Building access, department access, or hierarchical permissions."""
    )
    parent_path = fields.Char(index=True)
    parent_id = fields.Many2one(
        comodel_name='hr.rfid.site', 
        string='Parent site', 
        ondelete='restrict',
        help="Parent site in the hierarchy. For example: Building > Floor > Room. "
             "Leave empty for top-level sites. Prevents deletion if child sites exist."
    )
    child_ids = fields.One2many(
        comodel_name='hr.rfid.site', 
        inverse_name='parent_id', 
        string='Child sites',
        help="Sites that are hierarchically below this site. For example: floors within a building, "
             "or rooms within a floor. Child sites inherit access permissions when using access groups."
    )
    webstack_ids = fields.One2many(
        comodel_name='hr.rfid.webstack', 
        inverse_name='site_id', 
        string='Modules',
        help="RFID communication modules (webstacks) installed at this site. "
             "Each module can manage multiple controllers and provides network connectivity."
    )
    controller_ids = fields.One2many(
        comodel_name='hr.rfid.ctrl', 
        inverse_name='site_id', 
        string='Controllers',
        help="RFID controllers located at this site. Controllers manage individual doors "
             "and readers, handling access control decisions and event logging."
    )
    door_ids = fields.One2many(
        comodel_name='hr.rfid.door', 
        inverse_name='site_id', 
        string='Doors',
        help="Physical doors and access points at this site. Each door can have "
             "entry and exit readers for tracking person movement and access control."
    )
    child_door_ids = fields.One2many(
        comodel_name='hr.rfid.door', 
        compute='_compute_child_door_ids', 
        recursive=True,
        string='Child doors',
        help="The doors of all active sites below this one, without its own doors. Computed from the "
             "Site of each door; the access group the site makes opens them too."
    )
    access_group_ids = fields.One2many(
        comodel_name='hr.rfid.access.group', 
        inverse_name='site_id', 
        string='Access groups',
        help="Access groups linked to this site: the one the site made, when Make access group is on, "
             "and those a person linked. Only the first follows the doors of the site and its child sites."
    )
    # time_schedule = None, alarm_rights = False
    alarm_line_group_ids = fields.One2many(
        comodel_name='hr.rfid.ctrl.alarm.group', 
        inverse_name='site_id', 
        string='Alarm Groups',
        help="Security alarm groups configured for this site. Used for arming/disarming "
             "security systems and managing intrusion detection across the site."
    )
    state = fields.Selection(
        related='alarm_line_group_ids.state', 
        string='Alarm Group State',
        help="Current security state of alarm groups at this site. Shows whether security "
             "systems are armed or disarmed. Changes automatically when alarm state changes."
    )

    child_count = fields.Integer(
        compute='_compute_count', 
        string="Child Count",
        help="Number of child sites under this site in the hierarchy."
    )
    webstack_count = fields.Integer(
        compute='_compute_count',
        recursive=True,
        string="Module Count",
        help="Number of RFID communication modules (webstacks) at this site and the sites below it."
    )
    controller_count = fields.Integer(
        compute='_compute_count',
        recursive=True,
        string="Controller Count",
        help="Number of RFID controllers at this site and the sites below it."
    )
    door_count = fields.Integer(
        compute='_compute_count',
        recursive=True,
        string="Door Count",
        help="Number of doors and access points at this site and the sites below it."
    )
    access_group_count = fields.Integer(
        compute='_compute_count',
        recursive=True,
        string="Access Group Count",
        help="Number of access groups linked to this site and the sites below it."
    )
    alarm_line_group_count = fields.Integer(
        compute='_compute_count',
        recursive=True,
        string="Alarm Line Group Count",
        help="Number of security alarm groups configured for this site and the sites below it."
    )

    _no_loop = models.Constraint(
        'check(id != parent_id)',
        'You cannot create a loop in the site hierarchy.',
    )
    _unique_name = models.Constraint(
        'unique(name, parent_id, company_id)',
        'The site name must be unique.',
    )

    def _at_this_site_domain(self):
        """What is at the site or at any site below it: the lists that its
        buttons open show it, and the numbers on them count it."""
        self.ensure_one()
        return [('site_id', 'child_of', self.id)]

    @api.depends(
        'child_ids',
        'webstack_ids', 'child_ids.webstack_count',
        'controller_ids', 'child_ids.controller_count',
        'door_ids', 'child_ids.door_count',
        'access_group_ids', 'child_ids.access_group_count',
        'alarm_line_group_ids', 'child_ids.alarm_line_group_count',
    )
    def _compute_count(self):
        for site in self:
            site.child_count = len(site.child_ids)
            saved = site._origin
            for count, equipment in COUNTED_WITH_THOSE_BELOW.items():
                site[count] = site[equipment].search_count(saved._at_this_site_domain()) if saved else 0

    @api.depends('name', 'parent_id.complete_name')
    def _compute_complete_name(self):
        for site in self:
            if site.parent_id:
                site.complete_name = f"{site.parent_id.complete_name} / {site.name}"
            else:
                site.complete_name = site.name

    @api.depends('complete_name')
    def _compute_display_name(self):
        for record in self:
            record.display_name = record.complete_name

    @api.depends('door_ids', 'child_ids.active', 'child_ids.door_ids', 'child_ids.child_door_ids')
    def _compute_child_door_ids(self):
        for site in self:
            site.child_door_ids = site._doors_with_those_below() - site.door_ids

    def create_child(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': 'Create Site',
            'res_model': 'hr.rfid.site',
            'view_mode': 'form',
            'context': {'default_parent_id': self.id},
        }


    def get_child_access_groups(self):
        result =  self.env['hr.rfid.access.group']
        for site in self:
            for child in site.child_ids:
                result |= child.access_group_ids + child.get_child_access_groups()
                result |= child.get_child_access_groups()
        return result

    def _own_access_groups(self):
        """The groups that belong to these sites: they follow the doors and go
        when the option is switched off. A group a person linked is not one."""
        # sudo: a site has its group also when the user does not see it.
        return self.env['hr.rfid.access.group'].sudo().search([
            ('made_by_site_id', 'in', self.ids)])

    def _make_access_group(self):
        """Give the site a group of its own, unless it has one."""
        self.ensure_one()
        if self._own_access_groups():
            return
        # sudo: also the site above may be one the user does not see.
        site = self.sudo()
        # Two people at once must not give it a group each. The row is written,
        # not only locked: the later request then fails to serialize, is run
        # again by Odoo and finds the group.
        self.env.cr.execute(
            'UPDATE hr_rfid_site SET make_access_group = make_access_group WHERE id = %s', [site.id])
        company = site.company_id or self.env.company
        Group = self.env['hr.rfid.access.group']
        if not self.env.su and not (Group.has_access('create') and company in self.env.companies):
            self._refuse_change_of_access_group(company)
        Group.create({
            'name': self.env._('%s group', site.display_name),
            'site_id': site.id,
            'made_by_site_id': site.id,
            'company_id': company.id,
        })

    def _refuse_change_of_access_group(self, companies):
        """:param companies: whose access groups the user may not change now"""
        sites = ', '.join(self.sudo().mapped('complete_name'))
        not_ticked = (companies & self.env.user.company_ids) - self.env.companies
        if not_ticked:
            raise AccessError(self.env._(
                "This changes which doors the access group of %(sites)s opens, and you may not "
                "change that group while its company is not selected. Tick %(companies)s in the "
                "company menu at the top of the screen and try again.",
                sites=sites, companies=', '.join(not_ticked.mapped('name'))))
        raise AccessError(self.env._(
            "This changes which doors the access group of %(sites)s opens, and you may not "
            "change that group. Ask someone who manages the access groups of its company to do it.",
            sites=sites))

    def _check_access_groups_may_change(self, groups, operation):
        """Refuse in words, before anything is changed, what the user may not do
        to the groups: nobody opens a door for people through the sites who may
        not do it through the access groups."""
        DoorRel = self.env['hr.rfid.access.group.door.rel']
        allowed = groups.browse()
        if DoorRel.has_access('create') and DoorRel.has_access('unlink'):
            allowed = groups.with_env(self.env)._filtered_access(operation)
        refused = groups - allowed
        if refused:
            self.browse(refused.site_id.ids)._refuse_change_of_access_group(refused.company_id)

    def _doors_with_those_below(self):
        """The doors of the site and of every active site below it, as far as
        the user sees doors. The tree is read whole: a floor of a company the
        user does not see must not look like a floor that is gone."""
        self.ensure_one()
        sites = self.sudo().with_context(active_test=True).get_children_site_ids()
        return self.env['hr.rfid.door'].search([('site_id', 'in', self.ids + sites.ids)])

    def _access_group_differences(self):
        """Where the groups of these sites differ from the structure.

        :return: list of (group, doors it lacks, doors it has in excess)
        """
        differences = []
        # sudo: a door the user does not see is not a door that is gone.
        for site in self.sudo():
            wanted = site._doors_with_those_below()
            for group in site._own_access_groups():
                has = self.env['hr.rfid.access.group.door.rel'].sudo().search([
                    ('access_group_id', '=', group.id)]).door_id
                allowed = group._doors_it_may_hold(wanted)
                missing = allowed - has
                extra = has - allowed
                if missing or extra:
                    differences.append((group, missing, extra))
        return differences

    def _update_access_groups(self, refuse_duplicates=True):
        """Bring the groups of these sites and of every site above them in line
        with the structure: a site with the option on has a group with its own
        doors and all the doors below it.

        :param refuse_duplicates: False for a change of a module, made by
            whoever owns it: a person of another company who holds a door twice
            is no reason to refuse it. The history of their group tells.
        """
        # sudo: which sites are above does not depend on who asks.
        chain = self.browse(self.sudo().with_context(active_test=False).search([
            ('id', 'parent_of', self.ids), ('make_access_group', '=', True)]).ids)
        for site in chain:
            site._make_access_group()
        differences = chain._access_group_differences()
        # Checked for the user, then written with sudo (the groups come with
        # it): the card of a holder the user does not see must follow as well.
        self._check_access_groups_may_change(
            self.env['hr.rfid.access.group'].sudo().union(*(change[0] for change in differences)), 'write')
        # First every group lets go: a person may hold both the group a door
        # leaves and the group it joins, and may not have the door twice.
        for group, _missing, extra in differences:
            group.del_doors(extra)
        for group, missing, _extra in differences:
            # add_doors also looks for doors its people hold twice: that is no
            # reason to refuse a change that only takes doors away.
            if missing:
                try:
                    with self.env.cr.savepoint():
                        group.add_doors(missing)
                except ValidationError as error:
                    if refuse_duplicates:
                        raise
                    group.message_post(body=self.env._(
                        "These doors of the site were not added to the group: %(doors)s. %(reason)s "
                        "Correct that, then take the doors off their site and put them back.",
                        doors=', '.join(missing.mapped('name')), reason=error.args[0]))

    def _unlink_access_groups(self, groups):
        """Delete the groups through the ORM, which takes the doors off the
        cards and tells the controllers; a cascade of the database does not."""
        self._check_access_groups_may_change(groups, 'unlink')
        groups.unlink()

    def _linked_access_groups(self):
        # sudo: a group the user does not see must be refused to them or named,
        # not passed over.
        return self.env['hr.rfid.access.group'].sudo().search([('site_id', 'in', self.ids)])

    def _note_groups_that_stay(self):
        """The option is off and there are groups that go on opening doors."""
        for site in self:
            groups = site._linked_access_groups()
            # The history is read by everybody who sees the site: a group of
            # another company is counted there, not named.
            named = groups.filtered_domain([('company_id', '=', site.company_id.id)])
            if named:
                site.message_post(body=self.env._(
                    "Make access group is switched off, but these access groups linked by a person stay "
                    "and go on opening their doors: %(groups)s. Delete those nobody needs.",
                    groups=', '.join(named.mapped('name'))))
            if groups - named:
                site.message_post(body=self.env._(
                    "Make access group is switched off, but access groups of other companies linked to "
                    "this site stay and go on opening their doors: %(count)s. The people who manage the "
                    "access groups of those companies see them in the access groups of the site.",
                    count=len(groups - named)))

    def _check_company_of_own_groups(self, company_id):
        """The own group holds doors and people of the company it was made for:
        it does not follow the site to another one."""
        groups = self._own_access_groups().filtered(
            lambda group: company_id and group.company_id.id != company_id)
        if groups:
            raise UserError(self.env._(
                "The company of %(sites)s cannot be changed while the site has its own access group, "
                "because the group stays with the people and the doors of its company. Switch off Make "
                "access group and save, change the company, then switch the option on again.",
                sites=', '.join(groups.made_by_site_id.mapped('complete_name'))))

    def _keep_groups_taken_off(self, value, option_stays):
        """The new value of the access groups of these sites, so that a group
        that falls out leaves the site and stays with its people. The ORM would
        delete it, as it is deleted together with its site.

        :param value: anything the ORM takes for the field
        :param option_stays: False when Make access group is switched off in
            the same save: the own group is then deleted with the option
        :return: list of commands
        """
        if not isinstance(value, list) or (value and not isinstance(value[0], (list, tuple))):
            value = [Command.set(list(getattr(value, 'ids', value) or []))]
        groups = self.with_context(active_test=False).access_group_ids
        staying = set(groups.ids)
        commands = []
        for command in value:
            operation = command[0]
            if operation in (Command.CLEAR, Command.SET):
                staying = set(command[2]) if operation == Command.SET else set()
                commands += [Command.link(group_id) for group_id in staying]
            elif operation == Command.UNLINK:
                staying.discard(command[1])
            else:
                if operation == Command.LINK:
                    staying.add(command[1])
                commands.append(command)
        taken_off = groups.filtered(lambda group: group.id not in staying)
        own = taken_off.filtered(lambda group: group.made_by_site_id in self)
        if own and option_stays:
            raise UserError(self.env._(
                "%(groups)s belongs to the site and follows its doors. Switch off Make access group to "
                "delete it, or open the group and empty its Site to keep it as a group of your own.",
                groups=', '.join(own.mapped('name'))))
        return [Command.update(group.id, {'site_id': False}) for group in taken_off - own] + [
            command for command in commands
            if command[0] != Command.LINK or command[1] in staying
        ]

    @api.model_create_multi
    def create(self, vals_list):
        sites = super().create(vals_list)
        sites._update_access_groups()
        return sites

    def write(self, vals):
        if 'company_id' in vals and vals.get('make_access_group', True):
            self._check_company_of_own_groups(vals['company_id'])
        if 'access_group_ids' in vals:
            vals = dict(vals, access_group_ids=self._keep_groups_taken_off(
                vals['access_group_ids'], vals.get('make_access_group', True)))
        old_parents = self.parent_id
        switched_off = self.browse()
        if not vals.get('make_access_group', True):
            switched_off = self.filtered('make_access_group')
        res = super().write(vals)
        switched_off._unlink_access_groups(switched_off._own_access_groups())
        switched_off._note_groups_that_stay()
        # Doors put on a site or taken off it are followed by hr.rfid.door.
        if not STRUCTURE_FIELDS.isdisjoint(vals):
            (self | old_parents)._update_access_groups()
        return res

    def unlink(self):
        parents = self.parent_id - self
        # A group cannot be deleted while its site asks for one.
        super().write({'make_access_group': False})
        self._unlink_access_groups(self._linked_access_groups())
        res = super().unlink()
        parents._update_access_groups()
        return res

    def get_children_site_ids(self):
        return self.env['hr.rfid.site'].search([('id', 'child_of', self.ids)])

    def get_site_hierarchy(self):
        if not self:
            return {}

        hierarchy = {
            'parent': {
                'id': self.parent_id.id,
                'name': self.parent_id.name,
                'doors': len(self.parent_id.door_ids),
            } if self.parent_id else False,
            'self': {
                'id': self.id,
                'name': self.name,
                'doors': len(self.door_ids),
            },
            'children': [
                {
                    'id': child.id,
                    'name': child.name,
                    'doors': len(child.door_ids)
                } for child in self.child_ids
            ]
        }

        return hierarchy

    def open_child_site_list_action(self):
        self.ensure_one()
        action = self.env['ir.actions.act_window']._for_xml_id('hr_rfid_site_manager.hr_rfid_site_action')
        action['domain'] = [('parent_id', '=', self.id)]
        return action

    def open_door_list_action(self):
        self.ensure_one()
        action = self.env['ir.actions.act_window']._for_xml_id('hr_rfid.hr_rfid_door_action')
        action['domain'] = self._at_this_site_domain()
        return action

    def open_controller_list_action(self):
        self.ensure_one()
        action = self.env['ir.actions.act_window']._for_xml_id('hr_rfid.hr_rfid_ctrl_action')
        action['domain'] = self._at_this_site_domain()
        return action

    def open_webstack_list_action(self):
        self.ensure_one()
        action = self.env['ir.actions.act_window']._for_xml_id('hr_rfid.hr_rfid_webstack_action')
        action['domain'] = self._at_this_site_domain()
        return action

    def open_access_group_list_action(self):
        self.ensure_one()
        action = self.env['ir.actions.act_window']._for_xml_id('hr_rfid.hr_rfid_access_group_action')
        action['domain'] = self._at_this_site_domain()
        return action

    def open_alarm_line_group_list_action(self):
        self.ensure_one()
        action = self.env['ir.actions.act_window']._for_xml_id('hr_rfid.hr_rfid_ctrl_alarm_group_action')
        action['domain'] = self._at_this_site_domain()
        return action

    def arm(self):
        return self.alarm_line_group_ids.arm()

    def disarm(self):
        return self.alarm_line_group_ids.disarm()
