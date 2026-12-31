from odoo import fields, models, api, _, SUPERUSER_ID
import logging
_logger = logging.getLogger(__name__)


class HrRfidCtrlAlarm(models.Model):
    _name = 'hr.rfid.ctrl.alarm'
    _inherit = ['mail.thread', 'balloon.mixin']
    _description = 'Controller Alarm Lines'
    _order = 'controller_id, line_number'

    name = fields.Char(required=True, help="Friendly name for this line")

    line_number = fields.Integer(help="Line number in the controller")

    state = fields.Selection([
        ('unknown', 'Unknown'),
        ('disabled', 'Disabled'),
        ('short', 'Short'),
        ('normal', 'Normal'),
        ('s1', 'Sensor 1'),
        ('s2', 'Sensor 2'),
        ('s12', 'Sensor 1 and 2'),
        ('open', 'Open'),
      ],
        compute='_compute_states',
        tracking=True,
        compute_sudo=True,
        help="Alarm line state",
    )

    armed = fields.Selection([
        ('no_alarm', 'No Alarm functionality'),  # 64 ON
        ('arm', 'Armed'),  # 64 ON
        ('disarm', 'Disarmed'),  # 64 OFF
        ], compute='_compute_armed', compute_sudo=True, store=True)

    enableAC = fields.Boolean(
        string="Integrate with Access control",
        help='Enable the integration between access control system and alarm functionality of the line in the controller',
        default=False,
        tracking = True
    )
    enableDC = fields.Boolean(
        string="Include Door contact",
        help="Include the door contact in the alarm functionality of the line in the controller",
        default=False,
        tracking = True
    )
    enabled = fields.Boolean(
        default=False,
        help='Enable the alarm line in the controller',
        tracking=True
    )

    siren_state = fields.Boolean(
        help='Alarm Siren state',
        related='controller_id.siren_state'
    )

    controller_id = fields.Many2one(
        comodel_name='hr.rfid.ctrl',
        string='Controller',
        help='Controller that manages the alarm line',
        required=True,
        readonly=True,
        ondelete='cascade',
    )

    control_output = fields.Integer()

    door_id = fields.Many2one(
        comodel_name='hr.rfid.door',
        help='Door related to this alarm line'
    )

    user_event_count = fields.Integer(
        compute='_compute_counters'
    )
    system_event_count = fields.Integer(
        compute='_compute_counters'
    )

    alarm_group_id = fields.Many2one(
        comodel_name='hr.rfid.ctrl.alarm.group'
    )

    def _compute_counters(self):
        for l in self:
            l.user_event_count = self.env['hr.rfid.event.user'].search_count([('alarm_line_id', '=', l.id)])
            l.system_event_count = self.env['hr.rfid.event.system'].search_count([('alarm_line_id', '=', l.id)])

    @api.depends('controller_id.alarm_line_states')
    def _compute_states(self):
        for l in self:
            armed, state = l.controller_id._get_alarm_line_state(l.line_number)
            # _logger.info('%d line in armed:%s and state:%s', l.line_number, armed, state)
            # if state == 'disabled':
            #     l.armed = 'no_alarm'
            # else:
            #     l.armed = armed
            l.state = state
    @api.depends('controller_id.alarm_line_states')
    def _compute_armed(self):
        for l in self:
            armed, state = l.controller_id._get_alarm_line_state(l.line_number)
            # _logger.info('%d line in armed:%s and state:%s', l.line_number, armed, state)
            if state == 'disabled':
                l.armed = 'no_alarm'
            else:
                l.armed = armed
            # l.state = state

    def return_action_to_open(self):
        self.ensure_one()
        xml_id = self.env.context.get('xml_id')
        dom = self.env.context.get('dom')
        key = self.env.context.get('key')
        op = self.env.context.get('op')
        if dom:
            domain = dom
        elif key and op:
            domain = [(key, op, self.id)]
        else:
            domain = [('alarm_line_id', '=', self.id)]
        model = 'hr_rfid'
        if xml_id:
            res = self.env['ir.actions.act_window']._for_xml_id(f"{model}.{xml_id}_action")
            res.update(
                context=dict(self.env.context, default_alarm_line_id=self.id, group_by=False),
                domain=domain
            )
            return res
        return False


    # Commands to lines

    def _command_the_lines(self, state):
        """Arm (1) or disarm (0) the lines.

        :return: the warning about those that did not do it, or nothing
        """
        if not self:
            return self.balloon_warning(
                title=_('Nothing was switched'), message=_('There are no alarm lines here. Add a line first.'))
        said = self.env['hr.rfid.command']._what_is_not_carried_out([
            (line.name, line.controller_id._switch_for_a_person(line.control_output, state, 99))
            for line in self
        ])
        return said and self.balloon_warning_sticky(title=_('Not every alarm line confirmed'), message=said)

    def disarm(self):
        return self._command_the_lines(0) or self.balloon_success(
            title=_('Disarm command success'),
            message=_('Success Line(s) Disarm')
        )

    def arm(self):
        return self._command_the_lines(1) or self.balloon_success(
            title=_('Arm command success'),
            message=_('Success Line(s) Arm')
        )

    def siren_off(self):
        return self.controller_id.with_user(SUPERUSER_ID)._command_the_sirens(0)

    def siren_on(self):
        return self.controller_id.with_user(SUPERUSER_ID)._command_the_sirens(1)

    def write(self, vals):
        res = super(HrRfidCtrlAlarm, self).write(vals)
        if not self.env.context.get('from_controller', False) and set(vals).intersection({'enableAC', 'enableDC', 'enabled'}):
            self.controller_id.write_alarm_line_setup()
        for l in self:
            if set(vals).intersection({'enableAC', 'enableDC', 'enabled', 'state', 'armed'}):
                tmp = l.door_id and l.door_id._compute_alarm_state()
                tmp = l.alarm_group_id and l.alarm_group_id._compute_states()
        return res
