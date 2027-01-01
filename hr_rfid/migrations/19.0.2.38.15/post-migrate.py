# Copyright 2026 Polimex Holding Ltd.
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
"""Whoever is told of "Card Denied APB" is told of "Card Denied Interlock" too.

Until this version a refusal because another door is open was recorded as one of
anti-passback, so a notification for the one told of both. Now they are two
kinds; each notification for the first gets one for the second beside it.

A controller that is not managed from here (fire, temperature, power,
input-output) was refused when it said what it is, and stayed one without a
name that is sent the clock every three hours. It is asked once more. One
that a survey of the hardware brought in has its type already: it is only
marked.
"""

import logging

from odoo import SUPERUSER_ID, api

from odoo.addons.hr_rfid.controllers.polimex import NOT_MANAGED_HW_VERSIONS

_logger = logging.getLogger(__name__)


def migrate(cr, version):
    if not version:
        return
    cr.execute("SELECT id FROM hr_rfid_notification WHERE user_event = '4' ORDER BY id")
    added = []
    for (notification,) in cr.fetchall():
        cr.execute(
            """
            INSERT INTO hr_rfid_notification (
                zone_id, notification_type, notify_followers, user_event,
                create_uid, write_uid, create_date, write_date)
            SELECT zone_id, notification_type, notify_followers, '16',
                   create_uid, write_uid, create_date, write_date
              FROM hr_rfid_notification WHERE id = %s
         RETURNING id
            """,
            [notification],
        )
        added.append(cr.fetchone()[0])
        cr.execute(
            """
            INSERT INTO hr_rfid_notification_res_partner_rel
                   (hr_rfid_notification_id, res_partner_id)
            SELECT %s, res_partner_id
              FROM hr_rfid_notification_res_partner_rel
             WHERE hr_rfid_notification_id = %s
            """,
            [added[-1], notification],
        )
    _logger.info("Notifications added for a refusal because of interlocking: %s", added)
    # Commands are only queued: they go out with the next report of the module.
    env = api.Environment(
        cr, SUPERUSER_ID, {"rfid_only_queue": True, "ws_no_publish": True}
    )
    _mark_the_known_ones(env)
    _ask_the_nameless_again(env)


def _mark_the_known_ones(env):
    known = env["hr.rfid.ctrl"].search(
        [
            ("hw_version", "in", NOT_MANAGED_HW_VERSIONS),
            ("readers", "=", 0),
            ("not_managed", "=", False),
        ]
    )
    known._stop_managing()
    _logger.info("Controllers marked as not managed: %s", known.ids)


def _ask_the_nameless_again(env):
    cr = env.cr
    cr.execute(
        """
        SELECT ctrl.id
          FROM hr_rfid_ctrl ctrl
     LEFT JOIN LATERAL (
                SELECT status, error FROM hr_rfid_command
                 WHERE controller_id = ctrl.id AND cmd = 'F0'
              ORDER BY id DESC LIMIT 1
               ) asked ON TRUE
         WHERE COALESCE(ctrl.serial_number, '') = ''
           AND NOT ctrl.not_managed IS TRUE
           -- What is over is kept for 14 days: of an older one nothing is left.
           AND (asked.status IS NULL
                OR (asked.status = 'Failure' AND asked.error = '31'))
        """
    )
    nameless = env["hr.rfid.ctrl"].browse([row[0] for row in cr.fetchall()])
    nameless.read_controller_information_cmd()
    _logger.info("Controllers asked once more what they are: %s", nameless.ids)
