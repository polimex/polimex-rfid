from odoo import fields, models, api, _, SUPERUSER_ID
from .command_right_mixin import RIGHT_EMERGENCY
from .copy_without import copy_data_without, not_seen

# What the controllers of a group are switched from, and to, for its state. A
# controller in an emergency of its own ('hard') is left to its button.
SWITCHED_FROM_TO = {'normal': ('soft', 'off'), 'emergency': ('off', 'soft')}


class EmergencyGroup(models.Model):
    _name = 'hr.rfid.ctrl.emergency.group'
    _inherit = ['mail.thread', 'balloon.mixin', 'hr.rfid.command.right.mixin']
    _description = 'Emergency signal distribution group'
    # The AI connector may find emergency groups by their name.
    _mcp_search_by_name = True

    name = fields.Char(
        default='Emergency Floor 1',
        tracking=True,
        help="Name of the emergency group (e.g., 'Emergency Floor 1', 'Building A Emergency'). "
             "This helps identify which area or set of controllers this group manages."
    )
    company_id = fields.Many2one(
        comodel_name='res.company',
        string='Company',
        groups='base.group_multi_company',
        default=lambda self: self.env.company,
        help="Company that owns this emergency group. Used to separate emergency groups "
             "between different companies in a multi-company setup."
    )

    controller_ids = fields.One2many(
        comodel_name='hr.rfid.ctrl',
        inverse_name='emergency_group_id',
        tracking=True,
        help="List of controllers that belong to this emergency group. When emergency mode "
             "is activated, all controllers in this group will switch to emergency state together."
    )
    state = fields.Selection([
        ('normal', 'Normal'),
        ('emergency', 'Emergency')
    ],  compute='_compute_state',
        inverse='_inverse_state',
        tracking=True,
        help="Current state of the emergency group:\n"
             "• Normal: All controllers operating normally\n"
             "• Emergency: Emergency mode activated - doors may unlock or follow special rules"
    )
    can_switch_on = fields.Boolean(
        compute='_compute_can_switch',
        help="Computed from the controllers of the group: one is not in emergency, or has not confirmed it yet."
    )
    can_switch_off = fields.Boolean(
        compute='_compute_can_switch',
        help="Computed from the controllers of the group: one is in emergency, or has not confirmed that it ended."
    )

    def copy_data(self, default=None):
        """Who does not see the company duplicates the group too: into their own."""
        return copy_data_without(super().copy_data, default, not_seen(self, ('company_id',)))

    @api.depends('controller_ids.emergency_state', 'controller_ids.input_states')
    def _compute_state(self):
        for g in self:
            new_state = any([c.emergency_state != 'off' for c in g.controller_ids]) and 'emergency' or 'normal'
            if g.state != new_state:
                g._internal_state_change_call(new_state)
            g.state = new_state

    @api.depends('state', 'controller_ids.emergency_state', 'controller_ids.emergency_not_confirmed',
                 'controller_ids.hw_version', 'controller_ids.sw_version')
    def _compute_can_switch(self):
        for g in self:
            not_known = any(g.controller_ids.mapped('emergency_not_confirmed'))
            g.can_switch_on = not_known or g.state == 'normal' or any(
                c.emergency_state == 'off' and c._takes_emergency_from_odoo() for c in g.controller_ids)
            g.can_switch_off = not_known or g.state == 'emergency'

    def _inverse_state(self):
        for g in self:
            controllers = g.controller_ids.with_user(SUPERUSER_ID)
            before, after = SWITCHED_FROM_TO.get(g.state, (None, None))
            # One that has not confirmed the last word may be either way.
            switched = controllers.filtered(
                lambda c, before=before: c.emergency_state == before or (before and c.emergency_not_confirmed))
            # A new group is saved with its state: with nothing to switch,
            # setting it up asks for no right.
            if switched:
                g._check_command_right(RIGHT_EMERGENCY)
                switched.emergency_state = after
        # What it is now is what its controllers are.
        self.invalidate_recordset(['state'])

    def _end_with_the_last_one(self):
        """One of the controllers has no emergency any more. While another one
        still has its own, everybody goes on; one that never reports the end of
        its emergency is not waited for."""
        for g in self:
            if any(c._waits_for_its_fire_alarm() for c in g.controller_ids.with_user(SUPERUSER_ID)):
                g.emergency_on()
            else:
                g.emergency_off()

    def emergency_on(self):
        self._check_command_right(RIGHT_EMERGENCY)
        for g in self:
            g.state = 'emergency'
        not_switched = self.controller_ids.with_user(SUPERUSER_ID).filtered(
            lambda c: c.emergency_state == 'off' and not c._takes_emergency_from_odoo())
        if not_switched:
            return self._and_show_the_new_state(self.balloon_warning_sticky(
                title=self.env._("Not all doors are open"),
                message=self.env._(
                    "These controllers cannot be switched to emergency from here: %(names)s. "
                    "Open their doors on site.", names=', '.join(not_switched.mapped('name'))),
            ))
        return self._and_show_the_new_state(self.balloon_success(
            title=_("The group turn on Emergency Mode Manually"),
            message=_("This will take time. For more information check controller's commands")
        ))

    def emergency_off(self):
        self._check_command_right(RIGHT_EMERGENCY)
        controllers = self.controller_ids.with_user(SUPERUSER_ID)
        told_to_close = controllers.filtered(
            lambda c: (c.emergency_state == 'soft' or c.emergency_not_confirmed) and not c._waits_for_its_fire_alarm())
        for g in self:
            g.state = 'normal'
        held = controllers.filtered(lambda c: c._held_by_its_own_input())
        held.read_status()
        held -= told_to_close
        if held:
            return self._and_show_the_new_state(self.balloon_warning_sticky(
                title=self.env._("Not all doors are closed"),
                message=self.env._(
                    "The fire alarm at these controllers was still on when they last reported, so their doors stay "
                    "open: %(names)s. They are asked again now. If the alarm is over and they are still in "
                    "emergency in a minute, switch it off again.", names=', '.join(held.mapped('name'))),
            ))
        return self._and_show_the_new_state(self.balloon_success(
            title=_("The group turn off Emergency Mode Manually"),
            message=_("This will take time. For more information check controller's commands")
        ))

    def _and_show_the_new_state(self, balloon):
        """A balloon alone leaves the screen as it was before the button."""
        balloon['params']['next'] = {'type': 'ir.actions.act_window_close'}
        return balloon

    def _internal_state_change_call(self, state):
        pass