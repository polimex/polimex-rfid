from odoo.addons.hr_rfid.controllers import polimex
from odoo import fields, models, api, _, exceptions


class HrRfidCtrlIoTableRow(models.TransientModel):
    _name = 'hr.rfid.ctrl.io.table.row'
    _description = 'Controller IO Table row'

    event_codes = [
        ('1', _("Duress")),
        ('2', _("Duress Error")),
        ('3', _("Reader #1 Card OK")),
        ('4', _("Reader #1 Card Error")),
        ('5', _("Reader #1 TS Error")),
        ('6', _("Reader #1 APB Error")),
        ('7', _("Reader #2 Card OK")),
        ('8', _("Reader #2 Card Error")),
        ('9', _("Reader #2 TS Error")),
        ('10', _("Reader #2 APB Error")),
        ('11', _("Reader #3 Card OK")),
        ('12', _("Reader #3 Card Error")),
        ('13', _("Reader #3 TS Error")),
        ('14', _("Reader #3 APB Error")),
        ('15', _("Reader #4 Card OK")),
        ('16', _("Reader #4 Card Error")),
        ('17', _("Reader #4 TS Error")),
        ('18', _("Reader #4 APB Error")),
        ('19', _("Emergency Input")),
        ('20', _("Arm On Siren")),
        ('21', _("Exit Button 1")),
        ('22', _("Exit Button 2")),
        ('23', _("Exit Button 3")),
        ('24', _("Exit Button 4")),
        ('25', _("Door Overtime")),
        ('26', _("Door Forced Open")),
        ('27', _("On Delay")),
        ('28', _("Off Delay")),
    ]

    event_number = fields.Selection(
        selection=event_codes,
        string='Event Number',
        help='What the outs are set to when this event occurs',
        required=True,
        readonly=True,
    )

    # Range is from 00 to 99
    out8 = fields.Integer(string='Out8', required=True)
    out7 = fields.Integer(string='Out7', required=True)
    out6 = fields.Integer(string='Out6', required=True)
    out5 = fields.Integer(string='Out5', required=True)
    out4 = fields.Integer(string='Out4', required=True)
    out3 = fields.Integer(string='Out3', required=True)
    out2 = fields.Integer(string='Out2', required=True)
    out1 = fields.Integer(string='Out1', required=True)


class HrRfidCtrlIoTableWiz(models.TransientModel):
    _name = 'hr.rfid.ctrl.io.table.wiz'
    _description = 'Controller IO Table Wizard'

    def _default_ctrl(self):
        return self.env['hr.rfid.ctrl'].browse(self._context.get('active_ids'))

    def _generate_io_table(self, default=False):
        rows_env = self.env['hr.rfid.ctrl.io.table.row'].sudo()
        row_len = 8 * 2  # 8 outs, 2 symbols each to display the number
        ctrl = self._default_ctrl()

        if not ctrl.io_table or len(ctrl.io_table) % row_len != 0 or default:
            # fix if the module can't read io table we use default io table
            io_table = polimex.get_default_io_table(ctrl.hw_version, ctrl.mode)
            if not io_table:
                raise exceptions.UserError(_('There are no factory defaults for this type of controller.'))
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
        required=True
    )

    io_row_ids = fields.Many2many(
        'hr.rfid.ctrl.io.table.row',
        string='IO Table',
        default=_generate_io_table,
    )

    outs = fields.Integer(
        default=_default_outs,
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
                    raise exceptions.ValidationError(_(
                        'Out8 of the row "On Delay" can be from 0 to 15: 1 for line 1, 2 for line 2, 4 for line 3 '
                        'and 8 for line 4, added together.'))
                alarm_lines = '%02X' % row.out8

        self.controller_id.change_io_table(new_io_table, alarm_lines=alarm_lines)
