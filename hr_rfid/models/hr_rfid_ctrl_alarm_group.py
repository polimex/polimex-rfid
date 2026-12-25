from odoo import fields, models, api
from .command_right_mixin import RIGHT_ARM_DISARM


class HrRfidCtrlAlarmGroup(models.Model):
    _name = 'hr.rfid.ctrl.alarm.group'
    _description = 'Alarm system groups'
    # The AI connector may find alarm groups by their name.
    _mcp_search_by_name = True
    _inherit = ['mail.thread', 'balloon.mixin', 'hr.rfid.command.right.mixin']

    name = fields.Char(
        required=True,
        help="Enter a descriptive name for this alarm group (e.g., 'First Floor Alarms', 'Warehouse Security', 'Office Area'). Groups help you manage multiple alarms together."
    )
    color = fields.Integer(
        'Color Index', 
        default=0,
        help="Choose a color to visually distinguish this group in the hierarchy view. This helps you quickly identify different security zones or areas."
    )
    company_id = fields.Many2one(
        'res.company',
        string='Company',
        default=lambda self: self.env.company,
        help="The company that owns this alarm group. Used in multi-company setups to separate alarm management by organization."
    )
    state = fields.Selection([
        ('no_alarm', 'No Alarm functionality'),  # 64 ON
        ('arm', 'Armed'),  # 64 ON
        ('disarm', 'Disarmed'),  # 64 OFF
        ('mixed', 'Partially armed'),  # 64 OFF
    ], 
        compute='_compute_states', 
        tracking=True, 
        store=True,
        help="Overall security status of all alarms in this group:\n"
             "• No Alarm functionality - No active alarms in this group\n"
             "• Armed - All alarms are armed and monitoring\n"
             "• Disarmed - All alarms are disarmed\n"
             "• Partially armed - Some alarms are armed, others are disarmed"
    )
    parent_id = fields.Many2one(
        comodel_name='hr.rfid.ctrl.alarm.group',
        help="Parent group for creating hierarchical alarm structures. For example:\n"
             "• Building → Floor → Room\n"
             "• Campus → Building → Department\n"
             "This allows you to arm/disarm entire areas at once."
    )
    child_ids = fields.One2many(
        comodel_name='hr.rfid.ctrl.alarm.group',
        inverse_name='parent_id',
        help="Sub-groups under this group. When you arm/disarm this group, all child groups will also be armed/disarmed. Useful for managing large facilities with multiple security zones."
    )
    alarm_line_ids = fields.One2many(
        comodel_name='hr.rfid.ctrl.alarm',
        inverse_name='alarm_group_id',
        required=True,
        help="Individual alarm sensors that belong to this group. You can:\n"
             "• Add multiple sensors from different controllers\n"
             "• Arm/disarm all sensors at once\n"
             "• Monitor the combined status of all sensors\n"
             "Example: Group all window sensors in 'Perimeter Security'"
    )

    def create_child(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': 'Create Alarm Group',
            'res_model': 'hr.rfid.ctrl.alarm.group',
            'view_mode': 'form',
            'context': {'default_parent_id': self.id},
        }

    def open_alarm_line_list_action(self):
        return {
            'type': 'ir.actions.act_window',
            'name': 'Alarm Lines',
            'res_model': 'hr.rfid.ctrl.alarm',
            'view_mode': 'list,form',
            'domain': [('alarm_group_id', 'in', self.ids)],
            'context': {'create': False},
        }

    @api.depends('alarm_line_ids.state', 'alarm_line_ids.armed')
    def _compute_states(self):
        for g in self:
            armed = any([l.armed == 'arm' for l in g.alarm_line_ids])
            disarmed = any([l.armed == 'disarm' and l.state != 'disabled' for l in g.alarm_line_ids])
            if armed and disarmed:
                g.state = 'mixed'
            elif armed and not disarmed:
                g.state = 'arm'
            elif not armed and disarmed:
                g.state = 'disarm'
            else:
                g.state = 'no_alarm'

    def _lines_of_all_levels(self):
        return self.search([('id', 'child_of', self.ids)]).alarm_line_ids

    def disarm(self):
        self._check_command_right(RIGHT_ARM_DISARM)
        lines = self._lines_of_all_levels()
        return lines.disarm() if lines else self._has_nothing_to_switch()

    def arm(self):
        self._check_command_right(RIGHT_ARM_DISARM)
        lines = self._lines_of_all_levels()
        return lines.arm() if lines else self._has_nothing_to_switch()

    def _has_nothing_to_switch(self):
        return self.balloon_warning(
            title=self.env._('Nothing was switched'),
            message=self.env._('There are no alarm lines in this group and in the groups under it. '
                               'Add lines to it first.'),
        )
