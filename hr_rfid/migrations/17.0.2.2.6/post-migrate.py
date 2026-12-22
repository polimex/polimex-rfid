# Part of Polimex Modules. See LICENSE file for full copyright and licensing details.
"""I/O tables not delivered yet to an iCON180 or a hotel RF189.

Written as they are, they would switch the controller's alarm lines off: rows
27 and 28 hold which of them are on. They are asked again the new way, which
reads the two rows first.
"""

from odoo import SUPERUSER_ID, api

from odoo.addons.hr_rfid.controllers import polimex


def migrate(cr, version):
    if not version:
        return
    env = api.Environment(cr, SUPERUSER_ID, {})
    waiting = env["hr.rfid.command"].search(
        [
            ("cmd", "=", "D9"),
            ("status", "in", ("Wait", "Process")),
            (
                "controller_id.hw_version",
                "in",
                polimex.ALARM_STATE_IN_IO_TABLE_HW_VERSIONS,
            ),
        ],
        order="id",
    )
    for command in waiting.filtered(lambda c: c._writes_over_alarm_state()):
        command.status = "Failure"
        command.resend_action()
