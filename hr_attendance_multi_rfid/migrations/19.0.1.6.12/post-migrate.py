# Polimex Holding Ltd. - https://polimex.co
"""At a door of several zones "Not tracked in this zone" was the last word.

Until this version the zones of a door wrote over each other: a second entry
that one of them had answered with "Already inside" was left with "Not tracked
in this zone" by the next. From now on that reason means that none of them
follows the person, and the days worked out again for a passage told late keep
to it. What was written before may not mean that, so for the days that can
still be worked out again it is cleared: the passage is judged anew if they are.
"""

import logging
from datetime import timedelta

from odoo import SUPERUSER_ID, api, fields

_logger = logging.getLogger(__name__)


def migrate(cr, version):
    env = api.Environment(cr, SUPERUSER_ID, {})
    zones = env["hr.rfid.zone"].with_context(active_test=False)
    several = zones.search([("attendance", "=", True)]).door_ids.filtered(
        lambda door: len(door.zone_ids.filtered("attendance")) > 1
    )
    since = fields.Datetime.now() - timedelta(days=zones._late_passage_replay_days + 2)
    passages = env["hr.rfid.event.user"].search(
        [
            ("door_id", "in", several.ids),
            ("event_time", ">=", since),
            ("no_attendance_reason", "=", "not_tracked_here"),
        ]
    )
    passages.write({"no_attendance_reason": False})
    _logger.info(
        "hr_attendance_multi_rfid 19.0.1.6.12: the reason of %d passage(s) at a "
        "door of several attendance zones is cleared",
        len(passages),
    )
