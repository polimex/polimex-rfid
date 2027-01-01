# Copyright 2026 Polimex Holding Ltd.
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
"""Say which access groups let a card in out of hours on an iCON115.

Firmware 7.44 and 7.46 read the time schedule of a card wrongly. A new choice of
such a schedule is refused; those made before are named here in the events of the
controller. Nothing is changed and nothing is sent.
"""

from odoo import SUPERUSER_ID, api


def migrate(cr, version):
    if not version:
        return
    env = api.Environment(cr, SUPERUSER_ID, {})
    controllers = env["hr.rfid.ctrl"].search([("hw_version", "=", "11")])
    controllers._tell_schedules_are_misread()
