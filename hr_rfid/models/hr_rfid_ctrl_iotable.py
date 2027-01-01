from odoo.addons.hr_rfid.controllers import polimex
from odoo import fields, models, api, _, exceptions

from .command_right_mixin import RIGHT_ARM_DISARM


class HrRfidCtrlIoTableRow(models.TransientModel):
    _name = 'hr.rfid.ctrl.io.table.row'
    _description = 'Controller IO Table row'

    event_codes = [
        ('1', "Duress"),
        ('2', "Duress Error"),
        ('3', "Reader #1 Card OK"),
        ('4', "Reader #1 Card Error"),
        ('5', "Reader #1 TS Error"),
        ('6', "Reader #1 APB Error"),
        ('7', "Reader #2 Card OK"),
        ('8', "Reader #2 Card Error"),
        ('9', "Reader #2 TS Error"),
        ('10', "Reader #2 APB Error"),
        ('11', "Reader #3 Card OK"),
        ('12', "Reader #3 Card Error"),
        ('13', "Reader #3 TS Error"),
        ('14', "Reader #3 APB Error"),
        ('15', "Reader #4 Card OK"),
        ('16', "Reader #4 Card Error"),
        ('17', "Reader #4 TS Error"),
        ('18', "Reader #4 APB Error"),
        ('19', "Emergency Input"),
        ('20', "Arm On Siren"),
        ('21', "Exit Button 1"),
        ('22', "Exit Button 2"),
        ('23', "Exit Button 3"),
        ('24', "Exit Button 4"),
        ('25', "Door Overtime"),
        ('26', "Door Forced Open"),
        ('27', "On Delay"),
        ('28', "Off Delay"),
    ]

    event_number = fields.Selection(
        selection=event_codes,
        string='Event Number',
        help='What the outs are set to when this event occurs',
        required=True,
        readonly=True,
    )

    # Range is from 00 to 99
    out8 = fields.Integer(
        string='Out8', required=True,
        help="Output #8 setting for this event (0-99). Bound to a relay / output by the controller's wiring.",
    )
    out7 = fields.Integer(
        string='Out7', required=True,
        help="Output #7 setting for this event (0-99).",
    )
    out6 = fields.Integer(
        string='Out6', required=True,
        help="Output #6 setting for this event (0-99).",
    )
    out5 = fields.Integer(
        string='Out5', required=True,
        help="Output #5 setting for this event (0-99).",
    )
    out4 = fields.Integer(
        string='Out4', required=True,
        help="Output #4 setting for this event (0-99).",
    )
    out3 = fields.Integer(
        string='Out3', required=True,
        help="Output #3 setting for this event (0-99).",
    )
    out2 = fields.Integer(
        string='Out2', required=True,
        help="Output #2 setting for this event (0-99).",
    )
    out1 = fields.Integer(
        string='Out1', required=True,
        help="Output #1 setting for this event (0-99).",
    )


class HrRfidCtrlIoTableWiz(models.TransientModel):
    _name = 'hr.rfid.ctrl.io.table.wiz'
    _description = 'Controller IO Table Wizard'

    def _default_ctrl(self):
        return self.env['hr.rfid.ctrl'].browse(self.env.context.get('active_ids'))

    def _generate_io_table(self, default=False):
        rows_env = self.env['hr.rfid.ctrl.io.table.row'].sudo()
        row_len = 8 * 2  # 8 outs, 2 symbols each to display the number
        ctrl = self._default_ctrl()

        if not ctrl.io_table or len(ctrl.io_table) % row_len != 0 or default:
            # fix if the module can't read io table we use default io table
            io_table = polimex.get_default_io_table(ctrl.hw_version, ctrl.mode)
            if not io_table:
                raise exceptions.UserError(self.env._('There are no factory defaults for this type of controller.'))
            if ctrl._keeps_alarm_state_in_io_table() and len(ctrl.io_table or '') == len(io_table):
                # Which alarm lines are on is not a setting to go back to.
                for line in polimex.ALARM_STATE_IO_LINES:
                    start = row_len * (line - 1)
                    io_table = io_table[:start] + ctrl.io_table[start:start + 8] + io_table[start + 8:]
        else:
            io_table = ctrl._io_table_with_delays_asked()
        rows = rows_env

        for i in range(0, len(ctrl.io_table or io_table), row_len):
            creation_dict = {'event_number': str(int(i / row_len) + 1)}
            for j in range(8, 0, -1):
                index = i + ((8 - j) * 2)
                creation_dict['out' + str(j)] = int(io_table[index:index + 2], 16)
            rows += rows_env.create(creation_dict)

        return rows

    def _default_outs(self):
        ctrl = self._default_ctrl()
        if ctrl.is_relay_ctrl(): # Relay controllers
            return 4
        return self._default_ctrl().outputs

    controller_id = fields.Many2one(
        'hr.rfid.ctrl',
        default=_default_ctrl,
        required=True,
        help="Controller being edited. Set automatically from the active record when the wizard opens.",
    )

    io_row_ids = fields.Many2many(
        'hr.rfid.ctrl.io.table.row',
        string='IO Table',
        default=_generate_io_table,
        help="One row per event code (Duress, Card OK, etc.) with the values written to each of the 8 outputs when that event fires.",
    )

    outs = fields.Integer(
        default=_default_outs,
        help="Number of output columns shown in the table (4 for relay controllers, otherwise inherited from the controller's hardware capabilities).",
    )

    keeps_alarm_state = fields.Boolean(
        string='Shows Alarm Lines',
        compute='_compute_keeps_alarm_state',
        help='Set when the controller keeps in this table which of its alarm lines are on: of the rows "On Delay" and '
             '"Off Delay" only the delays are then saved.',
    )

    switches_alarm_lines = fields.Boolean(
        compute='_compute_keeps_alarm_state',
        help='Set when the alarm lines of the controller are switched on and off only in this table, with Out8 of the '
             'row "On Delay".',
    )

    alarm_lines_shown = fields.Integer(
        string='Alarm Lines When Opened',
        default=lambda self: self._default_alarm_lines_shown(),
        help='Out8 of the row "On Delay" when the table was opened. The alarm lines are switched only if it is '
             'changed; otherwise they stay as they are on the controller.',
    )

    def _default_alarm_lines_shown(self):
        ctrl = self._default_ctrl()
        if len(ctrl) != 1 or not ctrl._switches_alarm_lines_in_io_table():
            return 0
        start = 16 * (polimex.ALARM_LINES_IO_LINE - 1)
        return int((ctrl.io_table and ctrl._io_table_with_delays_asked()[start:start + 2]) or '0', 16)

    @api.depends('controller_id')
    def _compute_keeps_alarm_state(self):
        for wiz in self:
            wiz.keeps_alarm_state = wiz.controller_id._keeps_alarm_state_in_io_table()
            wiz.switches_alarm_lines = wiz.controller_id._switches_alarm_lines_in_io_table()

    def load_system_defaults(self):
        self.io_row_ids = self._generate_io_table(default=True)
        act_id = self.env.ref('hr_rfid.hr_rfid_controller_io_table_wiz_action').sudo().read()[0]
        act_id['res_id'] = self.id
        return act_id

    def save_table(self):
        self.ensure_one()

        new_io_table = alarm_lines = ''

        for row in self.io_row_ids:
            outs = [row.out8, row.out7, row.out6, row.out5, row.out4, row.out3, row.out2, row.out1]
            for out in outs:
                if out < 0 or out > 99:
                    raise exceptions.ValidationError(
                        _('%d is not a valid number for the io table. Valid values range from 0 to 99') % out
                    )
                new_io_table += '%02X' % out

            if self.switches_alarm_lines and row.event_number == str(polimex.ALARM_LINES_IO_LINE) \
                    and row.out8 != self.alarm_lines_shown:
                if row.out8 > 15:
                    raise exceptions.ValidationError(self.env._(
                        'Out8 of the row "On Delay" can be from 0 to 15: 1 for line 1, 2 for line 2, 4 for line 3 '
                        'and 8 for line 4, added together.'))
                alarm_lines = '%02X' % row.out8

        if alarm_lines:
            self.controller_id._check_command_right(RIGHT_ARM_DISARM)
        self.controller_id.change_io_table(new_io_table, alarm_lines=alarm_lines)
