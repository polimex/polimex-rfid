# Part of Polimex Modules. See LICENSE file for full copyright and licensing details.
"""What the lines of the balance history were, and which prices the machines took.

Only from what is still there. A line that can no longer be told apart keeps an
empty kind, and a machine without an answered command about its prices has none
confirmed until it answers the next one.
"""

from odoo import SUPERUSER_ID, api


def migrate(cr, version):
    if not version:
        return
    # A sale names the line. Without it the product still does: only a sale
    # has ever put one there.
    cr.execute(
        """
        UPDATE hr_rfid_vending_balance_history
           SET kind = CASE
                WHEN auto_refill_id IS NOT NULL THEN 'refill'
                WHEN balance_change > 0 THEN 'reversal'
                ELSE 'purchase' END
         WHERE kind IS NULL
           AND (auto_refill_id IS NOT NULL
                OR vending_event_id IS NOT NULL
                OR item_id IS NOT NULL)
        """
    )
    cr.execute(
        """
        UPDATE hr_rfid_vending_balance_history AS reversal
           SET reversed_line_id = purchase.id
          FROM hr_rfid_vending_balance_history AS purchase
         WHERE reversal.kind = 'reversal'
           AND reversal.reversed_line_id IS NULL
           AND purchase.kind = 'purchase'
           AND purchase.vending_event_id = reversal.vending_event_id
           AND purchase.employee_id = reversal.employee_id
        """
    )
    env = api.Environment(cr, SUPERUSER_ID, {})
    env["hr.rfid.command"].search(
        [
            ("cmd", "in", ("D9", "F9")),
            ("status", "=", "Success"),
            ("controller_id.vending_rows_held", "=", False),
        ],
        order="ex_timestamp, id",
    )._vending_note_table()
