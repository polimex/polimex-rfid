# Copyright 2027 Polimex Holding Ltd.
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
"""A vending machine repeats its input 8 in the place of output 8. It was kept
as said, and the next change of an input would have turned that output over.

An iCON110 or iCON111 with outputs turned over lost them with the first change
of an input, and here they stayed as read before it. Both are asked again."""

from odoo import SUPERUSER_ID, api

INPUT_EIGHT = 1 << 7
OUTPUT_EIGHT = 1 << 21
ALL_OUTPUTS = 0x3FFF << 14


def migrate(cr, version):
    if not version:
        return
    env = api.Environment(cr, SUPERUSER_ID, {"rfid_only_queue": True})
    controllers = env["hr.rfid.ctrl"].with_context(
        active_test=False, from_controller=True
    )
    machines = controllers.search([("hw_version", "=", "16")]).filtered(
        lambda c: c.inputs_mask & INPUT_EIGHT and c.inputs_mask & OUTPUT_EIGHT
    )
    told_elsewhere = controllers.search([("hw_version", "in", ("6", "8"))]).filtered(
        lambda c: c.inputs_mask & ALL_OUTPUTS
    )
    read_wrong = machines | told_elsewhere
    # A change still on its way was made with it.
    read_wrong._hold_back_inputs()
    for machine in machines:
        machine.inputs_mask &= ~OUTPUT_EIGHT
    read_wrong.write({"inputs_known": False})
    read_wrong.filtered("webstack_id.active")._ask_for_the_inputs()
