import logging

_logger = logging.getLogger(__name__)


def migrate(cr, version):
    """Every module has a timezone now. One without it worked in GMT, so it is
    written down as GMT: its controllers keep the time they show."""
    if not version:
        return
    cr.execute(
        """
        UPDATE hr_rfid_webstack
           SET tz = 'GMT'
         WHERE tz IS NULL
     RETURNING name, serial
        """
    )
    modules = [f"{name} ({serial})" for name, serial in cr.fetchall()]
    if modules:
        _logger.warning(
            "Modules without a timezone work in GMT, choose where each one is: %s",
            ", ".join(modules),
        )
