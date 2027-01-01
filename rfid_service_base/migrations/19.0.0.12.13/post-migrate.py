# Polimex Holding Ltd. - https://polimex.co
"""The type of a service now decides whether its visits are counted.

Until this version they were counted whenever "Number of Visits" was filled in,
also for a service "Time based". Such a service becomes "Time and Visits based":
what is sold tomorrow is what was sold yesterday.
"""

import logging

_logger = logging.getLogger(__name__)


def migrate(cr, version):
    if not version:
        return
    cr.execute("""
        UPDATE rfid_service
           SET service_type = 'time_count'
         WHERE service_type = 'time'
           AND visits > 0
     RETURNING id
    """)
    services = [row[0] for row in cr.fetchall()]
    if services:
        _logger.info(
            "Time based services with a number of visits are now Time and Visits based: %s",
            services,
        )
