# Copyright 2026 Polimex Holding Ltd.
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
"""From this version the check of every minute also starts a card with an empty
start, as the hint of the field says. A card without a start that is off with
its end still ahead was never started by the check. Nobody noted who stopped
it, so it may be a lost card: it is noted as stopped by hand and stays off
until its dates change or somebody switches it on.
"""

import logging

from odoo import SUPERUSER_ID, api

_logger = logging.getLogger(__name__)


def migrate(cr, version):
    if not version:
        return
    cr.execute(
        """
        UPDATE hr_rfid_card
           SET stopped_by = 'hand'
         WHERE active IS NOT TRUE
           AND stopped_by IS NULL
           AND activate_on IS NULL
           AND (deactivate_on IS NULL OR deactivate_on > NOW() AT TIME ZONE 'UTC')
     RETURNING id
        """
    )
    noted = sorted(card_id for (card_id,) in cr.fetchall())
    cards = api.Environment(cr, SUPERUSER_ID, {})["hr.rfid.card"].browse(noted)
    cards._told_stopped_at_the_update()
    _logger.info(
        "%d switched off cards without a start are noted as stopped by hand. Look "
        "whether one of them got a new end and somebody waits for it: %s",
        len(noted),
        noted,
    )
