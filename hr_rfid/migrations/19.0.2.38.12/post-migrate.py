# Copyright 2026 Polimex Holding Ltd.
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
"""A notification for a card that asks Odoo is told of every such card.

The request of a known card is recorded as an event of the person, the one of
an unknown card as an event of the system; both have the number 64. Until this
version a notification for the one was told of the other too. Now the kind of
the event counts, so the notifications made before ask for both. One that has
another event on its other side keeps it, and gets a second one beside it.

64 is the only number that can be chosen on both sides of a notification.
"""

import logging

from odoo.tools import SQL

_logger = logging.getLogger(__name__)


def migrate(cr, version):
    if not version:
        return
    cr.execute(
        """
        UPDATE hr_rfid_notification
           SET user_event = '64',
               system_event = '64'
         WHERE (system_event = '64' AND user_event IS NULL)
            OR (user_event = '64' AND system_event IS NULL)
     RETURNING id
        """
    )
    asked_for = [row[0] for row in cr.fetchall()]
    for this_side, other_side in (
        ("system_event", "user_event"),
        ("user_event", "system_event"),
    ):
        cr.execute(
            SQL(
                """
                SELECT id FROM hr_rfid_notification
                 WHERE %s = '64' AND %s IS NOT NULL AND %s != '64'
                 ORDER BY id
                """,
                SQL.identifier(this_side),
                SQL.identifier(other_side),
                SQL.identifier(other_side),
            )
        )
        for (notification,) in cr.fetchall():
            cr.execute(
                SQL(
                    """
                    INSERT INTO hr_rfid_notification (
                        zone_id, notification_type, notify_followers, %s,
                        create_uid, write_uid, create_date, write_date)
                    SELECT zone_id, notification_type, notify_followers, '64',
                           create_uid, write_uid, create_date, write_date
                      FROM hr_rfid_notification WHERE id = %s
                 RETURNING id
                    """,
                    SQL.identifier(other_side),
                    notification,
                )
            )
            second = cr.fetchone()[0]
            cr.execute(
                """
                INSERT INTO hr_rfid_notification_res_partner_rel
                       (hr_rfid_notification_id, res_partner_id)
                SELECT %s, res_partner_id
                  FROM hr_rfid_notification_res_partner_rel
                 WHERE hr_rfid_notification_id = %s
                """,
                [second, notification],
            )
            asked_for.append(second)
    _logger.info(
        "Notifications that ask for the requests of known and unknown cards now: %s",
        sorted(asked_for),
    )
