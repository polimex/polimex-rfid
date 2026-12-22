# -*- coding: utf-8 -*-
from odoo import api, fields, models, exceptions, _, SUPERUSER_ID, tools

import logging

from odoo.exceptions import ValidationError

_logger = logging.getLogger(__name__)


class HrRfidWebstackReplaceWiz(models.TransientModel):
    _name = 'hr.rfid.webstack.replace.wiz'
    _description = 'Wizard for replacing one webstack with another'

    source_webstack_id = fields.Many2one(
        comodel_name='hr.rfid.webstack',
        context={'active_test': False},
        help="Old webstack being replaced. Inactive modules are included to allow swap-in of pre-archived devices.",
    )
    destination_webstack_id = fields.Many2one(
        comodel_name='hr.rfid.webstack',
        context={'active_test': False},
        help="New webstack that will take over the controllers. Inactive modules are included so a newly registered device can be activated as part of the swap.",
    )
    source_controller_ids = fields.Many2many(
        comodel_name='hr.rfid.ctrl',
        help="Controllers attached to the source webstack - these will be moved to the destination webstack on confirmation.",
    )
    destination_controller_ids = fields.One2many(
        'hr.rfid.ctrl',
        'webstack_id',
        related='destination_webstack_id.controllers',
        help="Controllers currently attached to the destination webstack - shown for reference so you can spot collisions before clicking Replace.",
    )
    replace_existing = fields.Boolean(
        help="Replace existing controllers in destination module. \n"
             "This will remove the existing controller in destination module. "
             "If it already has a barcode door, the access given to that door "
             "is removed too, and the door of the source module takes its place."
    )
    destination_active_state = fields.Boolean(
        help="The Active state of the destination module.",
        default=True,
    )

    @api.onchange('destination_webstack_id')
    def _onchange_destination_webstack_id(self):
        if self.destination_webstack_id:
            return {'domain': {'source_webstack_id': [('id', '!=', self.destination_webstack_id.id)]}}
        else:
            return {'domain': {'source_webstack_id': []}}

    @api.onchange('source_webstack_id')
    def _onchange_source_webstack_id(self):
        if self.source_webstack_id:
            self.source_controller_ids = [(6, 0, self.source_webstack_id.controllers.ids)]
            return {'domain': {'destination_webstack_id': [('id', '!=', self.source_webstack_id.id)]}}
        else:
            self.source_controller_ids = [(6, 0, [])]
            return {'domain': {'destination_webstack_id': []}}

    def confirm_transfer(self):
        if not self.source_webstack_id or not self.destination_webstack_id:
            raise ValidationError(_('Please select source and destination Module'))
        if self.source_webstack_id == self.destination_webstack_id:
            raise ValidationError(_('Use different modules for this operation!'))
        if self.replace_existing:
            self.destination_webstack_id.controllers.unlink()
        self.source_controller_ids.write({'webstack_id': self.destination_webstack_id.id})
        self.env['hr.rfid.command']._follow_moved_controllers(self.source_controller_ids)
        barcode_door = self.destination_webstack_id._bc_take_over(
            self.source_webstack_id, self.replace_existing)
        # A replacement device keeps serving the same companies as the old one.
        # sudo on the M2M reads: they are filtered by the operator's company
        # visibility, so an incomplete list would be carried over silently.
        # sudo on the write too: whoever may set up both modules does not have
        # to see the other companies to keep serving them.
        (self.source_webstack_id | self.destination_webstack_id).check_access('write')
        shared_companies = self.source_webstack_id.sudo().shared_company_ids
        if shared_companies and not self.destination_webstack_id.sudo().shared_company_ids:
            self.destination_webstack_id.sudo().shared_company_ids = [(6, 0, shared_companies.ids)]
        self.source_webstack_id.active = False
        self.destination_webstack_id.active = self.destination_active_state
        self.destination_webstack_id._ws_publish_next_command()
        base_url = self.env['ir.config_parameter'].sudo().get_param('web.base.url')

        link = f"{base_url}/web#id={self.destination_webstack_id.id}&model=hr.rfid.webstack&view_type=form"
        message = _("Controllers moved to <a href='%s'>Module %s</a>", link, self.destination_webstack_id.display_name)
        self.source_webstack_id.message_post(body=message, message_type='comment')

        link = f"{base_url}/web#id={self.source_webstack_id.id}&model=hr.rfid.webstack&view_type=form"
        message = _("Controllers moved from <a href='%s'>Module %s</a>", link, self.source_webstack_id.display_name)
        self.destination_webstack_id.message_post(body=message, message_type='comment')
        message = _("Controller moved from <a href='%s'>Module %s</a>", link, self.source_webstack_id.display_name)
        for controller in self.source_controller_ids:
            controller.message_post(body=message, message_type='comment')
        if barcode_door:
            message = self.env._(
                'The barcode readers and their door %(door)s moved from module %(old)s to module %(new)s.',
                door=barcode_door.name, old=self.source_webstack_id.display_name,
                new=self.destination_webstack_id.display_name)
            for record in (self.source_webstack_id, self.destination_webstack_id, barcode_door):
                record.message_post(body=message, message_type='comment')
