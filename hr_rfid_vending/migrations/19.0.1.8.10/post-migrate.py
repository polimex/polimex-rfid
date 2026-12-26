# Copyright 2026 Polimex Holding Ltd.
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
"""The demo machine can be sent new prices.

A real machine says itself how many rows its price table has (20 in every
firmware). The demo one never did, so every table was refused. It also sold a
desk and a conference table, at prices no machine can show. The demo records
are not loaded again, so the ones already there are corrected here. What
somebody has put there since stays.
"""

from odoo.tools import SQL


def migrate(cr, version):
    if not version:
        return
    cr.execute(
        """
        UPDATE hr_rfid_ctrl AS machine
           SET io_table_lines = 20
          FROM ir_model_data AS name
         WHERE name.module = 'hr_rfid_vending'
           AND name.name = 'demo_ctrl_vending'
           AND name.model = 'hr.rfid.ctrl'
           AND name.res_id = machine.id
           AND COALESCE(machine.io_table_lines, 0) = 0
           AND length(machine.io_table) = 20 * 16
        """
    )
    for item, product in (
        ("item1", "product_product_4_product_template"),
        ("item2", "product_product_11_product_template"),
    ):
        cr.execute(
            SQL(
                """
                UPDATE hr_rfid_ctrl_vending_row AS row
                   SET %(item)s = NULL
                  FROM ir_model_data AS row_name, ir_model_data AS product_name
                 WHERE row_name.module = 'hr_rfid_vending'
                   AND row_name.name = 'demo_vending_row_2'
                   AND row_name.model = 'hr.rfid.ctrl.vending.row'
                   AND row_name.res_id = row.id
                   AND product_name.module = 'product'
                   AND product_name.name = %(product)s
                   AND product_name.model = 'product.template'
                   AND product_name.res_id = row.%(item)s
                """,
                item=SQL.identifier(item),
                product=product,
            )
        )
