from odoo import api, models


class HrRfidWebstack(models.Model):
    _inherit = "hr.rfid.webstack"

    @api.model
    def _screens_are_welcome(self):
        """This module has something to say, so the modules are told that Odoo
        talks to their screens."""
        return True

    def _screen_say_after_event(self, screen, event):
        said = super()._screen_say_after_event(screen, event)
        return said or screen._say_after(event)
