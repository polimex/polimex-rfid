from odoo import fields, models, api, _, SUPERUSER_ID
from .copy_without import copy_data_without, not_seen


class EmergencyGroup(models.Model):
    _name = 'hr.rfid.ctrl.emergency.group'
    _inherit = ['mail.thread', 'balloon.mixin']
    _description = 'Emergency signal distribution group'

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

    def _command_the_emergency(self, state):
        """Start (1) or end (0) the emergency at the controllers that are not
        in that state yet, or did not confirm that they are.

        :return: pairs of the name of a controller and the command given to it
        """
        now = 'off' if state else 'soft'
        return self.controller_ids.with_user(SUPERUSER_ID).filtered(
            lambda c: c.emergency_state == now or (c.emergency_state != 'hard' and c._emergency_is_not_confirmed())
        )._command_the_emergency(state)

    def _inverse_state(self):
        for g in self:
            g._command_the_emergency(g.state == 'emergency' and 1 or 0)

    def _tell_the_emergency(self, state, title):
        if not self.controller_ids:
            return self.balloon_warning(
                title=self.env._('Nothing was switched'),
                message=self.env._('No controller is set here.'),
            )
        said = self.env['hr.rfid.command']._what_is_not_carried_out(self._command_the_emergency(state))
        held = not state and self.controller_ids.sudo().filtered(lambda c: c.emergency_state == 'hard')
        if held:
            said = ' '.join(filter(None, [said, self.env._(
                'These controllers have an emergency of their own, from the fire alarm connected to them. '
                'It ends there: %s.', ', '.join(held.mapped('name')))]))
        for g in self.with_user(self.env.uid or SUPERUSER_ID).sudo():
            # Who did it stays written, and what went wrong too: nobody is at
            # the screen when a controller starts it.
            g.message_post(body=' '.join(filter(None, [title + '.', said])))
        if said:
            return self.balloon_warning_sticky(title=self.env._('Not every controller confirmed'), message=said)
        return self.balloon_success(
            title=title,
            message=self.env._("This will take time. For more information check controller's commands"),
        )

    def emergency_on(self):
        return self._tell_the_emergency(1, self.env._("The group turn on Emergency Mode Manually"))

    def emergency_off(self):
        return self._tell_the_emergency(0, self.env._("The group turn off Emergency Mode Manually"))

    def _internal_state_change_call(self, state):
        pass