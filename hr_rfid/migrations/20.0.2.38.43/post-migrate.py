# Copyright 2027 Polimex Holding Ltd.
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
"""With every change of an input the outputs of a controller were written as
not turned over, whatever another program had set. The controllers are asked how
they are, and a change still on its way is made again from the answer."""

from odoo import SUPERUSER_ID, api


def migrate(cr, version):
    if not version:
        return
    env = api.Environment(cr, SUPERUSER_ID, {"rfid_only_queue": True})
    controllers = (
        env["hr.rfid.ctrl"]
        .with_context(active_test=False, from_controller=True)
        .search([("inputs_known", "=", True)])
        .filtered(lambda c: not c._inputs_can_be_written())
    )
    controllers._hold_back_inputs()
    controllers.filtered("webstack_id.active")._ask_for_the_inputs()
