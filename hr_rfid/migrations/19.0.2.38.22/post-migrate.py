# Copyright 2026 Polimex Holding Ltd.
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
"""Say which controllers keep a door closed in an emergency.

The factory I/O table of an iCON130 with two or three doors left the last door
out of the emergency input. Nothing is sent from here: which doors open is put
right by a person, with the button on the controller.
"""

from odoo import SUPERUSER_ID, api


def migrate(cr, version):
    if not version:
        return
    env = api.Environment(cr, SUPERUSER_ID, {})
    controllers = env["hr.rfid.ctrl"].search([("hw_version", "=", "17")])
    controllers.filtered("leaves_a_door_closed")._tell_a_door_stays_closed()
