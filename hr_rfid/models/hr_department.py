# -*- coding: utf-8 -*-
from odoo import api, fields, models, exceptions
from odoo.tools import format_list
import logging

from .copy_without import copy_data_without, not_seen

_logger = logging.getLogger(__name__)


class HrDepartment(models.Model):
    _inherit = "hr.department"

    hr_rfid_default_access_group = fields.Many2one(
        'hr.rfid.access.group',
        string='Default Access Group',
        help='New employees in this department will automatically receive this access group. '
             'This ensures they have the basic door access needed for their work area from day one.',
        ondelete='set null',
        copy=True,
        tracking=True,
        groups="hr_rfid.hr_rfid_group_officer"
    )

    hr_rfid_allowed_access_groups = fields.Many2many(
        'hr.rfid.access.group',
        string='Available Access Groups',
        help='Define which access groups can be assigned to employees in this department. '
             'This helps maintain security by limiting access options to relevant areas only. '
             'For example, IT department can access server rooms, while HR can access personnel files.',
        ondelete='cascade',
        copy=True,
        groups="hr_rfid.hr_rfid_group_officer"
    )

    @api.constrains('hr_rfid_default_access_group')
    def _check_hr_rfid_default_access_group(self):
        for dep in self:
            cur_acc_gr = dep.hr_rfid_default_access_group
            allowed_acc_gr_ids = dep.hr_rfid_allowed_access_groups

            if (len(cur_acc_gr) != 0) and (cur_acc_gr not in allowed_acc_gr_ids):
                raise exceptions.ValidationError(self.env._('Default access group must be one of the access groups in the list of allowed access groups!'))

    @api.onchange('hr_rfid_allowed_access_groups')
    def _hr_rfid_allowed_access_groups_onchange(self):
        cur_acc_gr = self.hr_rfid_default_access_group
        if len(cur_acc_gr) != 0 and cur_acc_gr not in self.hr_rfid_allowed_access_groups:
            self.hr_rfid_default_access_group = None

    def _give_default_access_group(self):
        """The people of the department who have no access group get its default
        one; who has any keeps what they have."""
        for dep in self:
            for emp in dep.member_ids:
                if not emp.hr_rfid_access_group_ids:
                    emp.add_acc_gr(dep.hr_rfid_default_access_group)

    def copy_data(self, default=None):
        """The copy gets the access groups when whoever makes it may see them."""
        return copy_data_without(super().copy_data, default, not_seen(
            self, ('hr_rfid_default_access_group', 'hr_rfid_allowed_access_groups')))

    def write(self, vals):
        ret = super(HrDepartment, self).write(vals)

        if self.env.context.get('no_hardware_commands'):
            # Data being carried in from elsewhere. The rights of the people
            # come from THERE and are already written down; deciding any of
            # them here means the system that arrives is not the system that
            # left. Measured while moving a 27-tenant cloud: setting a
            # department's allowed groups handed six people the department's
            # default group - six doors that opened for them here and did not
            # over there - and the same branch takes away any right whose
            # group is not on the list it has just been given.
            # hr.employee.create is guarded the same way and for the same
            # reason; this was the half of the mechanism left open.
            return ret

        if 'hr_rfid_allowed_access_groups' in vals:

            to_unlink = self.env['hr.rfid.access.group.employee.rel']
            for dep in self:
                acc_gr_rels = dep.mapped('member_ids').mapped('hr_rfid_access_group_ids')
                for rel in acc_gr_rels:
                    if rel.access_group_id not in dep.hr_rfid_allowed_access_groups:
                        to_unlink += rel
            to_unlink.unlink()

            if self.hr_rfid_default_access_group not in self.hr_rfid_allowed_access_groups:
                self.hr_rfid_default_access_group = None
            if len(self.hr_rfid_default_access_group) == 0 and len(self.hr_rfid_allowed_access_groups) > 0:
                self.hr_rfid_default_access_group = self.hr_rfid_allowed_access_groups[0]
                self._give_default_access_group()

        return ret

    def unlink(self):
        for dep in self:
            map(lambda r: r.hr_rfid_access_group_ids.unlink(), dep.member_ids)

        res = super(HrDepartment, self).unlink()
        return res


class HrDepartmentAccGrWizard(models.TransientModel):
    _name = 'hr.department.acc.grs'
    _description = 'Department Access Group Configuration'

    def _default_dep(self):
        return self.env['hr.department'].browse(self.env.context.get('active_ids'))

    def _get_current_access_group(self):
        return self._default_dep().hr_rfid_allowed_access_groups

    dep_id = fields.Many2one(
        'hr.department',
        string='Department',
        required=True,
        default=_default_dep,
        help="Department this wizard run targets. Set automatically from the selected record(s); read-only for the user.",
    )

    acc_grs = fields.Many2many(
        'hr.rfid.access.group',
        string='Department Access Groups',
        help='Select all access groups that should be available for employees in this department. '
             'Only these groups can be assigned to department members.',
        default=_get_current_access_group,
    )

    def add_acc_grs(self):
        self.ensure_one()
        self.dep_id.hr_rfid_allowed_access_groups = self.acc_grs


class HrDepartmentDefAccGrWizard(models.TransientModel):
    _name = 'hr.department.def.acc.gr'
    _inherit = ['balloon.mixin']
    _description = 'Set Department Default Access Group'

    def _default_dep(self):
        return self.env['hr.department'].browse(self.env.context.get('active_ids'))

    dep_id = fields.Many2one(
        'hr.department',
        string='Department',
        required=True,
        default=_default_dep,
        help="Department this wizard run targets. Set automatically from the selected record(s); read-only for the user.",
    )

    def_acc_gr = fields.Many2one(
        'hr.rfid.access.group',
        string='New Default Access Group',
        help='Choose the access group that new employees will automatically receive. '
             'This should include the basic areas they need to access for their daily work.',
        required=True,
    )

    def change_default_access_group(self):
        self.ensure_one()
        self.dep_id.hr_rfid_default_access_group = self.def_acc_gr
        self.dep_id._give_default_access_group()

    def change_and_apply_def_acc_gr(self):
        self.ensure_one()
        self.dep_id.hr_rfid_default_access_group = self.def_acc_gr

        members = self.dep_id.member_ids
        members.add_acc_gr(self.def_acc_gr)
        return self._name_those_without_access(members)

    def _name_those_without_access(self, members):
        """Who already had the group keeps the date until which it was given.
        When that date has passed they are still let in nowhere: say so."""
        expired = members._whose_access_has_expired(self.def_acc_gr)
        if not expired:
            return None
        action = self.balloon_warning_sticky(
            self.env._('Expired access'),
            self.env._(
                'The access to "%(group)s" has expired for: %(names)s. To let them in again, '
                'set a new date with "Mass Add/Remove", or leave the date empty there for '
                'permanent access.',
                group=self.def_acc_gr.name, names=format_list(self.env, expired.mapped('name'))))
        action['params']['next'] = {'type': 'ir.actions.act_window_close'}
        return action


class HrDepartmentMassAccGrsWiz(models.TransientModel):
    _name = 'hr.department.mass.wiz'
    _description = 'Bulk Access Group Management for Department'

    def _default_dep(self):
        return self.env['hr.department'].browse(self.env.context.get('active_ids'))

    dep_id = fields.Many2one(
        'hr.department',
        string='Department',
        required=True,
        default=_default_dep,
        help="Department this wizard run targets. Set automatically from the selected record(s); read-only for the user.",
    )

    acc_gr_ids = fields.Many2many(
        'hr.rfid.access.group',
        string='Access Groups',
        help='Select one or more access groups to add or remove from department employees. '
             'This is useful for granting temporary access or updating permissions in bulk.',
    )

    expiration = fields.Datetime(
        string='Access Expiration',
        help='Set an expiration date for these access rights (optional). '
             'Perfect for temporary projects, visitor access, or time-limited assignments. '
             'Leave empty for permanent access.',
    )

    exclude_ids = fields.Many2many(
        'hr.employee',
        string='Exclude Employees',
        help='Select specific employees who should NOT receive these access changes. '
             'Useful when updating an entire department except for a few individuals.',
    )

    def add_acc_grs(self):
        self.ensure_one()

        employees = self.dep_id.member_ids

        # if self.exclude_employees is True:
        employees = employees - self.exclude_ids

        # Left empty it is False: permanent access, as the field says.
        employees.add_acc_gr(self.acc_gr_ids, self.expiration)

    def remove_acc_grs(self):
        self.ensure_one()

        employees = self.dep_id.member_ids

        # if self.exclude_employees is True:
        employees = employees - self.exclude_ids

        employees.remove_acc_gr(self.acc_gr_ids)


class HrDepartmentAddDefAccGrWizard(models.TransientModel):
    _name = 'hr.department.add.def.acc.grs'
    _description = 'Add and Set Default Access Group'

    def _default_dep(self):
        return self.env['hr.department'].browse(self.env.context.get('active_ids'))

    dep_id = fields.Many2one(
        'hr.department',
        string='Department',
        required=True,
        default=_default_dep,
        help="Department this wizard run targets. Set automatically from the selected record(s); read-only for the user.",
    )

    acc_gr = fields.Many2one(
        'hr.rfid.access.group',
        string='New Access Group',
        help='This access group will be added to the department\'s available groups '
             'AND set as the default for new employees. Existing employees without '
             'access groups will also receive this group.',
        required=True,
    )

    def add_and_set_default_access_group(self):
        self.ensure_one()
        # In one write: a default has to be among the available groups, and
        # available groups without a default choose one of their own.
        self.dep_id.write({
            'hr_rfid_allowed_access_groups': [fields.Command.link(self.acc_gr.id)],
            'hr_rfid_default_access_group': self.acc_gr.id,
        })
        self.dep_id._give_default_access_group()
