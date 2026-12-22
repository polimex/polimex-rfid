# Part of Polimex Modules. See LICENSE file for full copyright and licensing details.
"""The balance changes from before get the product sold: it was never filled."""


def migrate(cr, version):
    if not version:
        return
    cr.execute(
        """
        UPDATE hr_rfid_vending_balance_history AS history
           SET item_id = sale.item_sold_id
          FROM hr_rfid_vending_event AS sale
         WHERE sale.id = history.vending_event_id
           AND sale.item_sold_id IS NOT NULL
           AND history.item_id IS NULL
        """
    )
