# Part of Polimex Modules. See LICENSE file for full copyright and licensing details.
"""A card with no end date is switched on at its start from this version on.

Who stopped a card is noted only since 19.0.2.36.29. A card stopped before that
looks the same as one that waits for its start: switched off, nobody noted. If
its start has already passed it opens nothing today - a lost card among them -
and it must not begin to open by itself. A card whose start is still ahead is
left to wait for it.
"""

import logging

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
           AND deactivate_on IS NULL
           AND (activate_on IS NULL OR activate_on <= NOW() AT TIME ZONE 'UTC')
     RETURNING id, COALESCE(activate_on > create_date, FALSE)
        """
    )
    noted = sorted(cr.fetchall())
    _logger.info(
        "%d switched off cards with no end date are noted as stopped by hand: %s",
        len(noted),
        [card_id for card_id, _began_later in noted],
    )
    _logger.info(
        "Of them these were made to begin later and may never have been switched "
        "on, look whether somebody waits for them: %s",
        [card_id for card_id, began_later in noted if began_later],
    )
