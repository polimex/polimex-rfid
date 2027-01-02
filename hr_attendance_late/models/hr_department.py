from odoo import api, fields, models, _
from odoo.exceptions import ValidationError
from odoo.addons.hr_rfid.models.copy_without import copy_data_without, not_seen


class Department(models.Model):
    _name = "hr.department"
    _inherit = "hr.department"

    ignore_early_come_time = fields.Float(
        help='Times smaller than this will be ignored in the calculations on a daily basis.', digits=(2, 2),
        default=lambda s: 10 / 60, copy=True, groups='hr_attendance.group_hr_attendance_officer')
    ignore_late_time = fields.Float(
        help='Times smaller than this will be ignored in the calculations on a daily basis.', digits=(2, 2),
        default=lambda s: 5 / 60, copy=True, groups='hr_attendance.group_hr_attendance_officer')
    ignore_early_leave_time = fields.Float(
        help='Times smaller than this will be ignored in the calculations on a daily basis.', digits=(2, 2),
        default=lambda s: 0 / 60, copy=True, groups='hr_attendance.group_hr_attendance_officer')
    ignore_overtime = fields.Float(
        help='Times smaller than this will be ignored in the calculations on a daily basis.', digits=(2, 2),
        default=lambda s: 15 / 60, copy=True, groups='hr_attendance.group_hr_attendance_officer')
    ignore_extra_time = fields.Float(
        help='Times smaller than this will be ignored in the calculations on a daily basis.', digits=(2, 2),
        default=lambda s: 10 / 60, copy=True, groups='hr_attendance.group_hr_attendance_officer')

    def copy_data(self, default=None):
        """The copy gets the limits when whoever makes it may see them."""
        return copy_data_without(super().copy_data, default, not_seen(self, (
            'ignore_early_come_time', 'ignore_late_time', 'ignore_early_leave_time', 'ignore_overtime',
            'ignore_extra_time')))
