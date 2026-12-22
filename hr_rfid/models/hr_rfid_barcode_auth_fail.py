"""Wrong keys at the barcode endpoint, counted per module serial and address.

A module key is four hexadecimal digits - 65 536 values - so it can be tried
out. After BARCODE_AUTH_FAIL_LIMIT wrong keys for one serial from one address
within BARCODE_AUTH_FAIL_WINDOW_S seconds that serial is refused from that address
for the rest of the window, whatever key it then shows; the module's owner is told
once by a system event. The module itself, which asks from another address, is never
refused for the wrong keys of a stranger: a serial is no secret, and otherwise
anybody who knows it could keep the door shut. The lock lasts the whole window from
the last wrong key that was counted; while it lasts nothing more is counted. The
pattern is the one of the rate limit of the one-time codes
(``auth_totp/models/res_users.py``:
``TOTP_RATE_LIMITS``, ``_totp_rate_limit``, rows of
``auth.totp.rate.limit.log``): one short-lived row per failure, the rows of
the serial and the address are the verdict.
"""

import ipaddress
import logging
from datetime import timedelta

from odoo import api, fields, models

_logger = logging.getLogger(__name__)

# Wrong keys of one serial from one address that lock it there, and for how long they
# are counted (and the lock lasts).
BARCODE_AUTH_FAIL_LIMIT = 10
BARCODE_AUTH_FAIL_WINDOW_S = 600
# The table is filled by strangers (any serial is accepted as a name here), so
# it has a ceiling: past it a failure of a serial nobody registered is refused as
# usual but not written. The failures of a registered module are always written
# (ten of an address lock it), so filling the table never leaves a module unguarded.
BARCODE_AUTH_FAIL_MAX_ROWS = 20000
# Whoever has one IPv6 address has the whole network of this size.
IPV6_NETWORK_BITS = 64


def _one_sender(ip):
    """The address as the wrong keys are counted by it: an IPv6 one with its
    whole network."""
    try:
        address = ipaddress.ip_address(ip)
    except ValueError:
        return ip or "unknown"
    if address.version == 4:
        return str(address)
    if address.ipv4_mapped:
        return str(address.ipv4_mapped)
    # Without the zone a link-local address may carry.
    network = (int(address), IPV6_NETWORK_BITS)
    return str(ipaddress.IPv6Network(network, strict=False))


# Not a wizard: transient only so that its rows go away by themselves.
class HrRfidBarcodeAuthFail(models.TransientModel):  # pylint: disable=no-wizard-in-models
    _name = "hr.rfid.barcode.auth.fail"
    _description = "Barcode Authentication Failure"
    # The daily clean-up of transient records removes the rows older than their
    # age limit (an hour by default, longer than the window). Until it runs
    # they stay, so what is counted is told by the time of the row.

    serial = fields.Char(
        required=True,
        help="The serial the request gave.",
    )
    ip = fields.Char(
        string="Address",
        required=True,
        help="The address the request came from; of an IPv6 address, its network.",
    )

    _serial_ip_create_date_idx = models.Index("(serial, ip, create_date)")

    @api.model
    def _bc_is_locked(self, serial, ip):
        """Whether this serial has used up its wrong keys from this address: the
        last ten came within the window, and the window since the last one is not
        over."""
        fails = self.sudo().search(
            [("serial", "=", serial), ("ip", "=", _one_sender(ip))],
            order="create_date desc, id desc",
            limit=BARCODE_AUTH_FAIL_LIMIT,
        )
        if len(fails) < BARCODE_AUTH_FAIL_LIMIT:
            return False
        window = timedelta(seconds=BARCODE_AUTH_FAIL_WINDOW_S)
        last = fails[0].create_date
        return (
            last - fails[-1].create_date <= window
            and fields.Datetime.now() - last <= window
        )

    @api.model
    def _bc_record_failure(self, serial, ip, webstack=None):
        """Count one wrong key of ``serial``; tell the module's owner once, when
        the serial becomes locked for this address (``webstack`` is the module when
        it exists)."""
        Fail = self.sudo()
        if (
            not webstack
            and Fail.search_count([], limit=BARCODE_AUTH_FAIL_MAX_ROWS)
            >= BARCODE_AUTH_FAIL_MAX_ROWS
        ):
            _logger.warning(
                "Barcode authentication failures: the table is full, a failure is not written."
            )
            return
        sender = _one_sender(ip)
        Fail.create({"serial": serial, "ip": sender})
        if webstack and Fail._bc_is_locked(serial, ip):
            webstack = webstack.sudo()._bc_in_company_lang()
            webstack._bc_tell(
                webstack.env._(
                    "The barcode requests of this module from the address %(address)s are "
                    "refused for %(minutes)s minutes: %(count)s wrong keys in a row. If this "
                    "is the address of the module, enter the same key in the module and "
                    "here; if not, somebody is trying to guess the key, and the module "
                    "works on.",
                    address=sender,
                    minutes=BARCODE_AUTH_FAIL_WINDOW_S // 60,
                    count=BARCODE_AUTH_FAIL_LIMIT,
                ),
                {"serial": serial, "ip": sender},
            )
