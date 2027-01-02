# -*- coding: utf-8 -*-
import json
import re
import traceback
import time
import psycopg2

from ..models.hr_rfid_barcode_exchange import compact_json
from ..models.hr_rfid_webstack_io import IO_EVENT
from ..models.hr_rfid_webstack_screen import SAID
from odoo.addons.hr_rfid.models.hr_rfid_webstack import BadTimeException
from odoo.addons.hr_rfid.models.hr_rfid_event_system import HrRfidSystemEvent
from odoo import http, fields, exceptions, _, SUPERUSER_ID
from odoo.http import request, Response
from odoo.tools import consteq
from odoo.addons.hr_rfid.controllers import polimex
from odoo.addons.hr_rfid.models.hr_rfid_event_system import action_selection as system_action_selection

import logging

_logger = logging.getLogger(__name__)

# What a barcode module can send at most, with room to spare. The buffer of its
# reader port holds 6144 bytes, a code is sent twice (``data`` and ``code``) and a
# control character takes six bytes in JSON: about 73 KB. A request carries at
# most 20 scans from its memory, or 20 answers.
BARCODE_BODY_MAX_BYTES = 128 * 1024
BARCODE_MAX_ITEMS = 100


def _ws_db_update_dict():
    return {
        'last_ip':_get_remote_ip_address() ,
        'updated_at': fields.Datetime.now(),
    }


def _get_remote_ip_address():
    if hasattr(request, 'access_route') and request.access_route:
        return request.access_route[-1]
    # elif 'HTTP_X_FORWARDED_FOR' in request.httprequest.environ:
    #     return request.httprequest.environ['HTTP_X_FORWARDED_FOR'].split(',')[0]
    else:
        return request.httprequest.environ['REMOTE_ADDR']


def _number_or_its_text(digits):
    """A number of a JSON document; one too long for Python stays the text it is,
    so only the part of the request that has it cannot be read."""
    try:
        return int(digits)
    except ValueError:
        return digits


def _key_bytes(key):
    """A key as bytes: as text only plain letters can be compared."""
    return str(key).encode('utf-8', 'surrogatepass')


class WebRfidController(http.Controller):

    def _parse_event(self, post_data: dict, webstack):
        """Thin delegate - the parsing core lives on ``hr.rfid.webstack``
        (``models/hr_rfid_webstack_hw_events.py``) so the websocket ingress
        can reuse it. Kept as a method so route overrides that call it keep
        working unchanged."""
        return webstack._hw_parse_event(post_data)

    def _respond_to_ev_64(self, open_door, controller, reader, card, post_data):
        """Thin delegate - core on hr.rfid.webstack (see _hw_respond_to_ev_64)."""
        return controller.webstack_id._hw_respond_to_ev_64(
            open_door, controller, reader, card, post_data)


    @http.route(['/hr/rfid/barcode'], type='http', auth='none', methods=['POST'], cors='*', csrf=False,
                save_session=False, sitemap=False, readonly=False,
                max_content_length=BARCODE_BODY_MAX_BYTES)
    def post_barcode(self, **post):
        """The barcode entry of a module with a barcode reader.

        The module posts the scans of its barcode reader here (``events``) and
        how it carried out our answers (``results``), as JSON, with its serial
        and its key (``security``). The reply is always a bare JSON array of
        commands for the module (a verdict for a scan somebody waits for at
        the reader); an empty array when there is none.

        ``type='http'`` and not ``json2``: the module sends bytes above 0x7F raw
        (a receipt is coded in ISO 8859-5), and ``json2`` reads the body as
        UTF-8 and puts the same sign in the place of every byte that is not
        (``odoo/http/requestlib.py``, ``get_json_data``), so the code would be lost. See
        :meth:`_body_text`.

        A module that is not accepted - unknown serial, wrong key, switched
        off, or a serial that used up its wrong keys - is answered the same way
        in every case: 403 and an empty body, which tells nobody whether the
        serial exists. A body bigger than any a module can send is refused
        before it is read (``max_content_length``, HTTP 413).
        """
        text, latin1 = self._body_text()
        try:
            data = json.loads(text, parse_int=_number_or_its_text)
        except (ValueError, RecursionError):
            return self._barcode_refuse('the body is not JSON')
        return self._barcode_exchange(data, latin1=latin1)

    @staticmethod
    def _body_text():
        """The body of the request as text, and whether it had to be read as
        Latin-1 because it is not UTF-8 (every byte is then kept as a sign of
        its own, so nothing of a code is lost)."""
        raw = request.httprequest.get_data()
        try:
            return raw.decode('utf-8'), False
        except UnicodeDecodeError:
            return raw.decode('latin-1'), True

    @staticmethod
    def _is_barcode_request(data):
        """The shape of a barcode request: serial + security + scans, answers
        or an error of the module, and none of the ``convertor`` of the reports
        of the controllers' modules."""
        return (isinstance(data, dict) and 'convertor' not in data
                and 'serial' in data and 'security' in data
                and ('events' in data or 'results' in data or 'err' in data))

    @staticmethod
    def _may_hold_codes(data):
        """Whether this is a barcode request that lost its serial or its key: it
        is not handled as one, and its scans are still no text for the log. No
        report of a controllers' module has these parts without ``convertor``."""
        return isinstance(data, dict) and 'convertor' not in data and ('events' in data or 'results' in data)

    @staticmethod
    def _serial_for_the_log(data):
        """The serial of a request nobody has checked, when it reads as one."""
        serial = str(data.get('serial'))
        return serial if re.fullmatch('[0-9]{1,6}', serial) else 'unknown'

    def _barcode_refuse(self, unreadable=None):
        """The one answer of a refusal at the barcode entry.

        :param unreadable: what could not be read in a request nobody can be
            told about, because it does not say which module sent it; it goes
            to the log, without what was sent
        """
        if unreadable:
            _logger.info('Barcode request refused: %s (address %s, %s bytes)',
                         unreadable, _get_remote_ip_address(),
                         request.httprequest.content_length)
        return Response('', status=polimex.MODULE_NOT_ACCEPTED_HTTP_STATUS)

    @staticmethod
    def _barcode_reply(commands):
        """The commands for the module as a bare JSON array, compact."""
        return Response(compact_json(commands), status=200,
                        content_type='application/json; charset=utf-8')

    @staticmethod
    def _is_more_than_a_module_sends(data):
        """Whether this barcode request is bigger than any a module can send, so
        that nothing of it is looked at or kept."""
        return (len(request.httprequest.get_data()) > BARCODE_BODY_MAX_BYTES
                or any(isinstance(data.get(name), list) and len(data[name]) > BARCODE_MAX_ITEMS
                       for name in ('events', 'results')))

    @staticmethod
    def _log_barcode_request(serial, data):
        """The line of a barcode request in the log. A code opens a door for
        whoever shows it and the key speaks for the module, so neither is written:
        only how much came and of which types."""
        events, results = data.get('events'), data.get('results')
        events = events if isinstance(events, list) else []
        types = [event.get('type') for event in events if isinstance(event, dict)]
        _logger.info(
            'Barcode request of module %s: %s scans (types %s), %s answers%s',
            serial, len(events),
            sorted({kind for kind in types if type(kind) is int and 0 <= kind <= 7}),
            len(results) if isinstance(results, list) else 0,
            ', an error of the module' if 'err' in data else '')

    @staticmethod
    def _is_an_own_key(key):
        """Whether this is a key the firmware can have as its own: four
        hexadecimal digits, not the factory "0000"."""
        return (isinstance(key, str) and bool(polimex.MODULE_KEY.fullmatch(key))
                and key != polimex.UNPROVISIONED_MODULE_KEY)

    @staticmethod
    def _module_by_serial(serial):
        """The module with this serial, switched off ones too."""
        return request.env['hr.rfid.webstack'].with_user(SUPERUSER_ID).search([
            '|', ('active', '=', True), ('active', '=', False),
            ('serial', '=', str(serial)),
        ])

    def _barcode_exchange(self, data, latin1=False):
        """Authenticate a barcode request, write it down, handle it, answer it.

        The key is checked the way a report is checked (``_authenticate_module``)
        but a refusal is always the same empty 403, and a serial with too many
        wrong keys from this address is refused without looking at its key at
        all. The request is
        written down in a savepoint of its own BEFORE it is handled; a failure
        of the handling is recorded on it and the module is answered with no
        commands - it keeps nothing anyway, and the request stays here to be
        handled again. A conflict of the database is raised for Odoo to run the
        request again.
        """
        if not isinstance(data, dict):
            return self._barcode_refuse('it is not a JSON object')
        if self._is_more_than_a_module_sends(data):
            return self._barcode_refuse('it is too big')
        try:
            number = int(data['serial'])
            if not 0 < number <= 999999:
                raise ValueError('a serial number has six digits')
            serial = str(number)
            kept = json.dumps({name: value for name, value in data.items() if name != 'security'},
                              separators=(',', ':'))
        except (KeyError, TypeError, ValueError, OverflowError, RecursionError):
            return self._barcode_refuse('its serial or its contents cannot be read')
        self._log_barcode_request(serial, data)
        key = data.get('security')
        if isinstance(key, int) and not isinstance(key, bool) and 0 <= key <= 0xFFFF:
            # The results of our answers and an error carry the key as a
            # decimal number (as firmware 1.66 does); the scans carry the same
            # key as four uppercase hexadecimal digits.
            key = '%04X' % key
        Fail = request.env['hr.rfid.barcode.auth.fail']
        ip = _get_remote_ip_address()
        if Fail._bc_is_locked(serial, ip):
            _logger.info('Barcode request of module %s from %s refused: locked after wrong keys', serial, ip)
            return self._barcode_refuse()
        # What is kept of a refused request: the serial, never the key or the scans.
        safe_post_data = {'serial': serial, 'barcode': True}
        if self._is_an_own_key(key):
            webstack, refusal = self._authenticate_module(serial, key, safe_post_data)
        else:
            # Not a key a module can have (and never the factory 0000).
            webstack, refusal = self._module_by_serial(serial), 'key'
            if webstack:
                webstack = webstack._bc_in_company_lang()
                webstack._bc_tell(
                    webstack.env._(
                        'A barcode request of this module was refused: it shows no key of its '
                        'own (0000 or none). Set a key in the settings of the module and enter '
                        'the same key here.'),
                    safe_post_data)
            else:
                _logger.info('Barcode request of module %s from %s refused: not registered here, no key of its own',
                             serial, ip)
        if refusal:
            if refusal in ('unknown', 'key'):
                Fail._bc_record_failure(serial, ip, webstack or None)
            return self._barcode_refuse()

        request.update_env(user=SUPERUSER_ID)
        webstack = request.env['hr.rfid.webstack'].browse(webstack.id)
        webstack._touch_from_device(_ws_db_update_dict())
        with request.env.cr.savepoint():
            exchange = request.env['hr.rfid.barcode.exchange'].create({
                'webstack_id': webstack.id,
                'body': kept,
                'body_is_latin1': latin1,
            })
        return self._barcode_reply(exchange._run())

    def _decode_post(self, post):
        """What the module sent, unwrapped - and, settled here once, the
        shape its reply must have (:meth:`_make_response`).

        The shape is a fact of THIS request, so it is kept on the request. It
        used to be kept on the controller, which is one object for every
        request: a reply decided before its own shape was set went out in the
        shape of whichever module had reported before it. That is what a
        refusal did when another module's override of the route authenticates
        first (hr_rfid_vending) - a 100.1 with a wrong key got the empty reply
        of a 10.3, which it reads as nothing at all.

        Plain wire (owner directive INTEROP 2026-07-13; serial-gate
        2026-07-14): a 100.1 is known by its SERIAL
        (:meth:`~hr.rfid.webstack._serial_is_100_1`), which rides in every
        report, so EVERY exit - the refusals raised while authenticating, the
        errors, the success - reaches it as a full dict it can parse. JSON-RPC
        always wraps and is unaffected.
        """
        if 'jsonrpc' in post:
            # ESP32 JSON-RPC 2.0 format - unwrap params
            data = post.get('params', {})
            shape = {'json_rpc': True, 'id': post.get('id'), 'plain': False,
                     'date_order': polimex.DATE_MONTH_FIRST}
        else:
            data = post or json.loads(request.httprequest.data.decode('utf-8'))
            serial = data.get('convertor') if isinstance(data, dict) else None
            shape = {
                'json_rpc': False,
                'id': None,
                'plain': request.env['hr.rfid.webstack']._serial_is_100_1(serial),
                'date_order': self._date_order_of_a_bare_report(serial),
            }
        request.rfid_reply_shape = shape
        return data

    def _date_order_of_a_bare_report(self, serial):
        """The order of day and month in a report that came without the
        JSON-RPC envelope, when the request itself says it - else nothing.

        A 100.1 writes the date in two ways, and which one is a setting of
        the module, not of its version: with reporting to Odoo switched on it
        sends the JSON-RPC envelope and the month first; left as it leaves
        the factory it reports like the old cloud modules - no envelope, the
        DAY first. Read by its version alone, such a module had the day and
        the month of every passage swapped up to the 12th, and its passages
        refused after it.

        So a report of a 100.1 with no envelope is day first, whatever its
        firmware: its reporting to Odoo never goes without the envelope. The
        module is known by its serial, which rides in every report. The newer
        firmware also names itself in the User-Agent; the older ones (1.66,
        1.69) send no such header, so the name confirms and is not required.
        """
        agent = request.httprequest.headers.get('User-Agent') or ''
        if (request.env['hr.rfid.webstack']._serial_is_100_1(serial)
                or agent.startswith(polimex.PUSH_DRIVER_USER_AGENT)):
            return polimex.DATE_DAY_FIRST
        return None

    def _in_the_date_order_of_this_report(self, webstack):
        """The module, reading dates the way THIS report writes them."""
        order = (getattr(request, 'rfid_reply_shape', None) or {}).get('date_order')
        return webstack.with_context(hw_date_order=order) if order else webstack

    def _reply_with_settings(self, webstack, post_data, result, plain):
        """The reply with what it says besides the answer to the report. A
        command goes alone in a ``plain`` one. A module that does not announce
        that it can send the changes of its inputs and outputs gets the reply it
        always got."""
        if plain and 'cmd' in result:
            result = {'cmd': result['cmd']}
        result = webstack._ws_provision_payload(result)
        if 'heartbeat' in post_data:
            result = {**result, **webstack._io_welcome(post_data)}
        return webstack._screen_add_to_reply(post_data, result)

    def _take_a_block(self, webstack, post_data):
        """What the module keeps until it is answered: a change of its inputs or
        outputs, or what became of a message on its screen."""
        # No command goes with this answer: a command may push the status out of
        # it, and by the status the module knows that the block was taken.
        if IO_EVENT in post_data:
            _logger.info('Inputs or outputs of %s/%s', webstack.name, webstack.company_id.name)
            return {'status': webstack._io_take_block(post_data[IO_EVENT])}
        return {'status': webstack._screen_take_said(post_data[SAID])}

    def _make_response(self, result):
        """Wrap the result for the wire the module speaks. THREE shapes:

        - JSON-RPC 2.0 (ESP32 100.1, ``enable_json_rpc`` + jsonrpc envelope):
          ``{"jsonrpc":"2.0","id":..,"result":{...}}`` - production default.
        - PLAIN (ESP32 100.1 with ``wire=plain``, owner directive INTEROP
          2026-07-13): the FULL result BARE - ``{"status":..,"cmd":..,"ws":..}``
          with NO envelope, so ``result.ws`` provisioning survives. Which of
          the three applies was settled for this request by
          :meth:`_decode_post`, before authentication and parsing. It MUST NOT
          touch the legacy path.
        - Legacy 10.3 (non-jsonrpc, non-100.1): UNCHANGED - empty body when no
          command, else only ``{"cmd":{...}}`` WITHOUT ``status`` (the 10.3
          firmware JSON parser reads tokens[2] for the cmd; a ``status`` key
          shifts positions and raises error 21).
        """
        if isinstance(result, Response):
            return result
        shape = getattr(request, 'rfid_reply_shape', None) or {}
        if shape.get('json_rpc'):
            return Response(
                json.dumps({
                    'jsonrpc': '2.0',
                    'id': shape.get('id'),
                    'result': result,
                }),
                content_type='application/json; charset=utf-8',
            )
        # PLAIN wire - ESP32 (WS-capable) ONLY. Full result bare, envelope-free.
        if shape.get('plain'):
            if isinstance(result, dict):
                return Response(json.dumps(result),
                                content_type='application/json; charset=utf-8')
            return result
        # Legacy module (10.3): the command and nothing else. Its parser finds
        # the command by position, so any other key in the body - "status",
        # or the real-time settings meant for a 100.1 - is a body it cannot
        # read.
        if isinstance(result, dict):
            if 'cmd' in result:
                body = json.dumps({'cmd': result['cmd']})
            else:
                return Response('', status=200)
            return Response(body, content_type='application/json; charset=utf-8')
        return result

    def _refuse_the_module(self):
        """What a module is told when it is not accepted here: nobody
        registered it, it is switched off, or its key is not the one on
        record.

        A module that reads the reply is told ``{"status": 400}``, as it
        always was. An old module (10.3) reads only the status line, and for
        it "HTTP 200" means delivered: answered so, it erased from the
        controller every passage it had tried to hand over, and they were
        gone for good - which is what a site lost for as long as its module
        waited to be registered or switched on. It is refused with a real
        error code instead, keeps its events and offers them again every
        ten seconds or so, until it is accepted (the owner's decision,
        02.12.2026).
        """
        shape = getattr(request, 'rfid_reply_shape', None) or {}
        if shape.get('json_rpc') or shape.get('plain'):
            return self._make_response({'status': 400})
        return Response('', status=polimex.MODULE_NOT_ACCEPTED_HTTP_STATUS)

    def _authenticate_webstack(self, post_data):
        """Find and authenticate the webstack behind a hardware POST.

        Returns a ``(webstack, error_response)`` tuple. On success
        ``error_response`` is ``None``. On failure the webstack may be empty
        (or a record, kept for the system-event log) and ``error_response`` is
        a ready response the caller must return.

        Shared by the base ``/hr/rfid/event`` handler and the
        ``hr_rfid_vending`` override so that BOTH validate the module key with
        a constant-time compare before any event is processed - a forged event
        for a known serial must not be able to drive a controller without the
        key.

        The check itself is :meth:`_authenticate_module`, shared with the
        barcode entry; this wrapper only turns a refusal into the reply the
        report's wire shape expects.
        """
        webstack, refusal = self._authenticate_module(
            post_data['convertor'], post_data.get('key'), post_data,
            wrap=self._in_the_date_order_of_this_report)
        if refusal:
            return webstack, self._refuse_the_module()
        return webstack, None

    def _authenticate_module(self, serial, key, post_data, wrap=None):
        """Find the module by its serial and prove its key.

        The one place that decides whether a POST comes from a module we
        accept, whatever the shape of the POST (a report with ``convertor`` /
        ``key``, a barcode request with ``serial`` / ``security``): the lookup
        (and, when the site allows it, the registration of an unknown module),
        the adoption of a key for a keyless module, the re-keying of a module
        still on the factory key, the constant-time compare and the check that
        the module is switched on.

        :param serial: the serial as the module sent it
        :param key: the key as the module sent it (None when it sent none)
        :param post_data: what is kept in the system events and the log
        :param wrap: optional callable applied to the found module (the date
            order of the report); it is part of what the caller needs back
        :return: ``(webstack, refusal)``. ``refusal`` is None when accepted,
            else ``'unknown'`` (nobody registered it), ``'key'`` (not the key
            on record) or ``'inactive'`` (switched off); the webstack may then
            be empty (unknown) or a record kept for the log.
        """
        webstack = self._module_by_serial(serial)
        if not webstack:
            if request.env['ir.config_parameter'].sudo().get_bool('hr_rfid.save_new_webstacks'):
                Webstack = request.env['hr.rfid.webstack']
                # WS auto-enable (owner 2026-07-14): a 100.1 (serial '4')
                # supports the real-time channel, so turn it on at discovery -
                # no manual "Enable real-time" click needed for WS to come up.
                # The next heartbeat then carries the ws provisioning block
                # (en:1) and the device opens its socket. Opt-out: an admin can
                # still disable it afterwards. Legacy 10.3 (serial not '4')
                # stays HTTP-only.
                ws_on = Webstack._serial_is_100_1(serial)
                webstack = Webstack.sudo().with_context(
                    tz=request.env['res.users'].sudo().browse(2).tz).create({
                        'name': f"Module {serial}",
                        'serial': str(serial),
                        # The column takes four characters, and says so itself
                        # by refusing the request.
                        'key': key and str(key)[:4],
                        'last_ip': _get_remote_ip_address(),
                        'updated_at': fields.Datetime.now(),
                        'available': 'a',
                        'company_id': request.env['res.company'].sudo().search([])[0].id,
                        'ws_enabled': ws_on,
                        'ws_provision_pending': ws_on,
                    })
            else:
                _logger.info('Unknown Module. Received=' + str(post_data))
                return webstack, 'unknown'

        if wrap is not None:
            webstack = wrap(webstack)
        key_text = str(key or '')
        # Only a key the firmware can have is ever taken as the module's own:
        # four hexadecimal digits, not the factory "0000". Anything longer
        # used to be cut to four characters by the field and kept.
        key_secure = self._is_an_own_key(key_text)
        if not webstack.key:
            # First contact for a keyless module. Adopt only a real (NON-zero)
            # key - NEVER persist the insecure '0000' placeholder (owner + FW-Q26,
            # 2026-07-19): the firmware mints a non-zero credential.
            if key_secure:
                webstack.key = key_text
                webstack.available = 'a'
                webstack.message_post(body=_("The Module contacted us and activated."))
            elif webstack.available != 'a':
                # Unprovisioned device (presents '0000'/blank): activate ONCE and
                # keep it keyless + flagged; do NOT re-announce/warn on every
                # heartbeat - the check runs on every POST, so a
                # per-POST warning + chatter would flood the log and grow
                # mail.message unbounded (idempotency).
                webstack.available = 'a'
                _logger.info(
                    'Module %s contacted us with the insecure key %r - kept '
                    'unprovisioned; it needs a real generated key.',
                    webstack.serial, key_text)
        elif str(webstack.key) == polimex.UNPROVISIONED_MODULE_KEY and key_secure:
            # G1 heal: a legacy '0000' module now presents a real generated key ->
            # adopt it (replace the insecure placeholder). '0000' is unprovisioned,
            # so this is a provisioning, not a credential override of a real key;
            # the classic channel is TLS in production.
            webstack.key = key_text
            webstack.message_post(body=_("The Module was re-keyed from the insecure default."))
        # A report that shows no key at all is a report with the wrong key:
        # refused, never an error (anyone can post here without one).
        elif not consteq(_key_bytes(webstack.key), _key_bytes(key_text)):
            webstack._report_a_refusal('key', post_data)
            _logger.info(
                f'Wrong Module key for {webstack.name}/{webstack.company_id.name}! Received=' + str(post_data))
            return webstack, 'key'

        if not webstack.active:
            webstack._touch_from_device(_ws_db_update_dict())
            webstack._report_a_refusal('inactive', post_data)
            return webstack, 'inactive'

        return webstack, None

    # '/v11' is the address the modules of the old cloud were set up with. A
    # 10.3 cannot be given another path from afar, so the path lives for as
    # long as those modules do: the same method, the same key check, the same
    # replies.
    @http.route(['/hr/rfid/event', polimex.OLD_CLOUD_EVENT_PATH], type='json2', auth='none', methods=['POST'], cors='*', csrf=False,
                save_session=False, sitemap=False, readonly=False)
    def post_event(self, **post):
        """
        This method handles the POST request to the '/hr/rfid/event' route. It processes the received data from the request and performs necessary actions based on the data.

        :param post: A dictionary containing the data from the request. If empty, it retrieves the data from the jsonrequest in the request object.
        :return: A dictionary containing the result of the processing.

        """
        post_data = self._decode_post(post)
        is_barcode = self._is_barcode_request(post_data)
        if not is_barcode:
            if self._may_hold_codes(post_data):
                self._log_barcode_request(self._serial_for_the_log(post_data), post_data)
            else:
                _logger.info('Received=%s', post_data)

        if 'convertor' not in post_data:
            if is_barcode:
                # A barcode module that was set up with the address of the old
                # cloud: the same handling as at its own address, and the body
                # read again when the dispatcher lost signs of it.
                text, latin1 = self._body_text()
                if latin1:
                    post_data = self._decode_post(json.loads(text, parse_int=_number_or_its_text))
                return self._barcode_exchange(post_data, latin1=latin1)
            return self._parse_raw_data(post_data)

        webstack_id = request.env['hr.rfid.webstack']
        # The shape of the reply is already settled (_decode_post), so every
        # exit below - the refusals raised INSIDE _authenticate_webstack
        # (wrong key / inactive / unknown module), the 500 and 200 of the
        # except blocks, and the success - reaches a 100.1 as a full dict. An
        # empty reply there cannot tell "keep the event" (500) from "delete
        # it" (200), which is the very loss the 500 exists to prevent.
        # A report that fails here is written down as it came - but only from
        # a module that has proved its key. What a stranger posts at this open
        # endpoint is kept only if the site keeps all its communication.
        authenticated = False
        try:
            webstack_id, auth_error = self._authenticate_webstack(post_data)
            if auth_error is not None:
                return auth_error
            authenticated = True

            # From here on the device has proved its key, and only from here.
            #
            # Why the request needs a user at all: the route is auth='none',
            # because a controller identifies itself with its own key and not
            # with an Odoo login. Everything below already escalates per call
            # with sudo() and works - but the environment of the REQUEST is
            # also the one Odoo flushes into at the END of it (odoo/http:
            # _serve_db -> retrying -> env.cr.flush()). A stored Monetary
            # column then has to ask its currency how to round, that read goes
            # through an access check, and the check needs exactly one user
            # where there is none. update_env re-points
            # transaction.default_env, which is precisely what flush_all()
            # uses - the move core makes on its own public routes
            # (auth_signup/controllers/main.py, web/controllers/home.py).
            #
            # Placed AFTER authentication on purpose: an unauthenticated
            # request - a wrong key, an unknown module, anything a stranger
            # posts at this open endpoint - parses and is refused with no
            # elevated rights at all.
            request.update_env(user=SUPERUSER_ID)

            # One savepoint around the work on the report. When it fails, what
            # it had half done is undone, and the record of the failure below
            # can still be written: after an error from the database nothing
            # more can be written in the transaction until it is taken back to
            # a savepoint. The savepoint also sends the pending writes to the
            # database here, inside the try, so an error that would otherwise
            # surface only when the request ends is caught and recorded too.
            with request.env.cr.savepoint():
                result = {
                    'status': 400
                }

                if 'heartbeat' in post_data:
                    _logger.info('Heartbeat from %s/%s!', webstack_id.name, webstack_id.company_id.name)
                    result = webstack_id.parse_heartbeat(post_data=post_data)
                elif 'event' in post_data:
                    _logger.info(
                        'Event %s (%s) from %s/%s',
                        post_data['event']['event_n'],
                        ''.join(a[1] for a in system_action_selection
                                if a[0] == str(post_data['event']['event_n'])),
                        webstack_id.name, webstack_id.company_id.name)
                    if webstack_id._a_report_already_handled(post_data['event']):
                        # Sent again because our answer did not reach the
                        # module in time: it is told "accepted" once more and
                        # the event is not recorded a second time.
                        _logger.info('The same event again from %s: already handled', webstack_id.name)
                        result = webstack_id.check_for_unsent_cmd(200)
                    else:
                        result = self._parse_event(post_data=post_data, webstack=webstack_id)
                        webstack_id._settle_the_report_claim(post_data['event'], result)
                    webstack_id._forget_a_refused_event(post_data['event'])
                elif 'response' in post_data:
                    _logger.info('Command response from %s/%s', webstack_id.name, webstack_id.company_id.name)
                    result = webstack_id.parse_response(post_data=post_data)
                elif IO_EVENT in post_data or SAID in post_data:
                    result = self._take_a_block(webstack_id, post_data)
                result = self._reply_with_settings(webstack_id, post_data, result, plain=not post)
                webstack_id._touch_from_device(_ws_db_update_dict())
            return self._make_response(result)
        except polimex.RUN_AGAIN_ERRORS:
            # Odoo replays the whole request (odoo/http/retrying.py),
            # and only if this reaches it. Answered here, the passage would be
            # committed without what it was meant to change, and the device's
            # second attempt would be dropped as a duplicate.
            raise
        except (KeyError, exceptions.UserError, exceptions.AccessError, exceptions.AccessDenied,
                exceptions.MissingError, exceptions.ValidationError,
                psycopg2.DataError, ValueError) as e:
            # commented DeferredException ^
            _logger.error(
                f'Caught an exception from {webstack_id.name}/{webstack_id.company_id.name}, returning status=500 and '
                f'creating a system event: %s\n%s',
                str(e),
                traceback.format_exc())

            # _logger.error('Caught an exception, returning status=500 and creating a system event (%s)' % str(e))
            request.env['hr.rfid.event.system'].sudo().with_context(keep_report=authenticated).create({
                'webstack_id': webstack_id and webstack_id.id,
                'timestamp': fields.Datetime.now(),
                'error_description': traceback.format_exc() or str(e),
                'input_js': json.dumps(post_data),
            })
            return self._answer_a_failed_report(webstack_id, post_data, authenticated)
        except BadTimeException:
            _logger.error(f'Caught a time error from {webstack_id.name}/{webstack_id.company_id.name}, returning '
                          f'status=200 and creating a system event')
            t = post_data['event']['date'] + ' ' + post_data['event']['time']
            ev_num = str(post_data['event']['event_n'])
            controller_id = webstack_id.controllers.filtered(lambda r: r.ctrl_id == post_data['event']['id'])
            sys_ev_dict = {
                'webstack_id': webstack_id.id,
                'controller_id': controller_id.id,
                'timestamp': fields.Datetime.now(),
                'event_action': ev_num,
                'error_description': 'Controller sent us an invalid date or time: ' + t,
                'input_js': json.dumps(post_data),
            }
            request.env['hr.rfid.event.system'].sudo().with_context(keep_report=authenticated).create(sys_ev_dict)
            return self._make_response({'status': 200})
        except Exception as e:
            _logger.error(f'Caught an exception from {webstack_id.name}/{webstack_id.company_id.name}, returning '
                          f'status=500 and creating a system event: %s\n%s', str(e),
                          traceback.format_exc())
            # With where it happened, like the handler above: on a module that
            # cannot be told about the error (10.3 reads an empty reply as
            # "accepted"), this record is the only place the report survives.
            request.env['hr.rfid.event.system'].sudo().with_context(keep_report=authenticated).create([{
                'webstack_id': webstack_id and webstack_id.id,
                'timestamp': fields.Datetime.now(),
                'error_description': traceback.format_exc() or str(e),
                'input_js': json.dumps(post_data),
            }])
            return self._answer_a_failed_report(webstack_id, post_data, authenticated)

    def _answer_a_failed_report(self, webstack, post_data, authenticated):
        """What a module is told when the handling of its report failed here.

        A 100.1 reads ``{"status": 500}`` and keeps its event. A 10.3 reads
        only the status line of the reply: "200" means delivered, and it
        erases the event in the controller; anything else means not
        delivered, and it sends the same event again. So for an EVENT of a
        10.3 the reply is a real error code a few times
        (hr.rfid.webstack._refuses_a_failed_event) - a failure that passes
        loses no passage - and after that the empty 200 it always got, so
        that one event that cannot be handled does not hold up the others.

        Everything else is answered as before: a heartbeat or the answer to
        a command is not something the controller keeps, and a module that
        has not proved its key is not counted for. Nor is a controller's
        QUESTION refused (may this card pass, how much credit has it): asked
        again ten seconds later, its answer would open a door or hand out
        credit for somebody who has walked away.
        """
        shape = getattr(request, 'rfid_reply_shape', None) or {}
        old_module = not shape.get('json_rpc') and not shape.get('plain')
        event = post_data.get('event') if isinstance(post_data, dict) else None
        if (old_module and authenticated and webstack
                and isinstance(event, dict)
                and event.get('event_n') != polimex.EVENT_ASKS_THE_SERVER
                and webstack._refuses_a_failed_event(event)):
            _logger.warning(
                'Module %s is told to keep the event of its controller %s and '
                'send it again (at most %d times).',
                webstack.serial, event.get('id'),
                polimex.FAILED_EVENT_REFUSALS_MAX)
            return Response('', status=500)
        return self._make_response({'status': 500})

    def _parse_raw_data(self, post_data: dict):
        """Answer a device that speaks a shape this endpoint does not handle.

        Everything from a webstack carries a 'convertor'; what reaches here
        does not, and there is nothing to do with it but acknowledge it. The
        payload is logged, because a device talking to us in an unknown shape
        is worth seeing in the log, and it is answered 200 - the device has
        done nothing wrong and must not be left retrying.

        A barcode request (``_is_barcode_request``) has no 'convertor' either;
        it is handled before it comes to this.

        :param post_data: what the device sent, already unwrapped
        :return: {'status': 200}
        """
        _logger.info(
            "Device data that this endpoint does not handle (keys: %s); "
            "acknowledged and dropped.", sorted(post_data))
        return {'status': 200}


    def vending_request_for_balance(self):
        raise NotImplementedError('Not implemented')
