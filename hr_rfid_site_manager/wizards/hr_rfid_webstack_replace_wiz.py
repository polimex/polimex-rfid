# Part of Polimex Modules. See LICENSE file for full copyright and licensing details.
from odoo import models


class HrRfidWebstackReplaceWiz(models.TransientModel):
    _inherit = "hr.rfid.webstack.replace.wiz"

    def confirm_transfer(self):
        # At the end, not when the controllers move: in between the new module
        # is not shared yet, and the groups would drop the doors and take them
        # back with the default schedule.
        res = super().confirm_transfer()
        self.destination_webstack_id._doors_of_the_module()._follow_the_companies_of_the_module()
        return res
