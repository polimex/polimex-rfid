# Copyright 2026 Polimex Holding Ltd.
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
"""The machine answers what was sent to it about its price table."""

import json

from odoo import fields, models

from .hr_rfid_ctrl import ROW_LENGTH

WRITE_TABLE = "D9"
READ_TABLE = "F9"


class HrRfidCommand(models.Model):
    _inherit = "hr.rfid.command"

    def write(self, vals):
        answered = self.browse()
        if vals.get("status") == "Success":
            answered = self.filtered(
                lambda command: command.status != "Success"
                and command.cmd in (WRITE_TABLE, READ_TABLE)
            )
        # Taken before the core, which drops the answer from the values unless
        # the communication with the modules is kept in the database.
        response = vals.get("response")
        res = super().write(vals)
        answered._vending_note_table(response)
        return res

    def _vending_note_table(self, response=None):
        """Remember the rows of the price table these answers confirm.

        :param response: the answer; the one kept in the command when not given
        """
        for command in self:
            machine = command.controller_id.sudo()
            if not machine._vending_has_price_table():
                continue
            # '00' is the whole table, anything else is one row.
            first = max(int(command.cmd_data[:2], 16), 1)
            written = command.cmd == WRITE_TABLE
            if written:
                table = command.cmd_data[2:]
            else:
                # Closed without an answer, or the answer was not kept: what
                # was read is not known.
                answer = json.loads(response or command.response or "{}")
                table = answer.get("response", {}).get("d") or ""
            machine._vending_note_rows(
                {
                    first + at // ROW_LENGTH: table[at : at + ROW_LENGTH].upper()
                    for at in range(0, len(table), ROW_LENGTH)
                },
                written=written,
                since=command.ex_timestamp or fields.Datetime.now(),
            )
