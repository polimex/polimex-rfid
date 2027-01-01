# Part of Polimex Modules. See LICENSE file for full copyright and licensing details.
"""A controller that is not managed from here is asked once more what it is.

Until this version only its name said it. Its type is kept from now on, because
the fire panel means a fire by an event that is a siren for the others.
"""

import logging

from odoo import SUPERUSER_ID, api

_logger = logging.getLogger(__name__)


def migrate(cr, version):
    if not version:
        return
    # Commands are only queued: they go out with the next report of the module.
    env = api.Environment(
        cr, SUPERUSER_ID, {"rfid_only_queue": True, "ws_no_publish": True}
    )
    of_no_type = env["hr.rfid.ctrl"].search(
        [
            ("not_managed", "=", True),
            ("not_managed_type", "=", False),
            ("hw_version", "=", False),
        ]
    )
    of_no_type.read_controller_information_cmd()
    _logger.info("Controllers asked once more what they are: %s", of_no_type.ids)
