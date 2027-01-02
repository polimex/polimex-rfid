# -*- coding: utf-8 -*-
from dateutil.relativedelta import relativedelta

from odoo.addons.hr_rfid.controllers import polimex
from odoo.addons.base.models.res_partner import _tz_get
from odoo import api, fields, models, exceptions, _, SUPERUSER_ID, tools, Command
from .cut_char import CutChar
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo
import socket
import http.client
import psycopg2
import requests
import json
import base64

import logging

_logger = logging.getLogger(__name__)

# Upper bound on the controllers a single heartbeat may provision - defence in
# depth against an oversized/hostile `controllers` array from an (authenticated)
# module. The hardware bus tops out at 64 devices (`maxDevInList` in the module
# SDK), so a larger list is never a real bus and is ignored wholesale.
MAX_DETECTED_CONTROLLERS = 64
# What a 100.1 writes for the command when the controller stayed silent (e=20)
# or its answer came damaged (e=22), so that the answer has no code of its own.
ANSWER_WITHOUT_A_COMMAND = '00'
SERIAL_PORT_OF_THE_CONTROLLERS = 2
# The serial ports of a 100.1 as the set up wants them: the controllers on
# theirs (usage 1), the other one free (usage 0).
SET_UP_SERIAL_PORTS = (
    {"br": 9600, "db": 3, "fc": 0, "ft": 122, "port": 0, "pr": 0, "rt": False, "sb": 1, "usage": 0},
    {"br": 9600, "db": 3, "fc": 0, "ft": 122, "port": SERIAL_PORT_OF_THE_CONTROLLERS, "pr": 0, "rt": False, "sb": 1, "usage": 1},
)
# Any other usage is a device of its own on the port: a barcode reader, a cash
# register, a terminal.
SERIAL_USAGES_OF_THE_SET_UP = (0, 1)

# Not a fault of the module or its connection: two people saved the same record
# at once, which Odoo repeats by itself; the serial number is already taken,
# which Odoo says in its own words; or the person has no right to save it.
NOT_THE_MODULE = (
    *polimex.RUN_AGAIN_ERRORS,
    psycopg2.IntegrityError,
    exceptions.AccessError,
)

# No connection to the module was made: it is switched off or on another address.
# What `requests` raises is not Python's own ConnectionError.
NO_CONNECTION = (ConnectionError, requests.exceptions.ConnectionError)


class LoginRefused(exceptions.ValidationError):
    """The module did nothing: the password Odoo has for it is missing or wrong,
    or it is new and has none yet. A person puts it right."""

    # The screen shows it as it shows any other message to a person.
    context = {'exception_class': 'odoo.exceptions.ValidationError'}


class HasNoPasswordYet(LoginRefused):
    """The module is new: it takes nothing until a person sets its password."""


# The modules with the pages and the reports of the iCON1XX 100.1. The 100.2 is
# the newer one of the same family (its firmware session tried both pages of the
# set up and the restart on the board, 26.12.2026).
MODULES_LIKE_100_1 = ('100.1', '100.2')

# How long a module may stay silent before a presence scan counts it as a miss.
# Comfortably above the 60 s heartbeat Odoo provisions (`_setup_module`,
# 'thb': 60), so a single dropped check-in is never enough on its own.
PRESENCE_WINDOW_MINUTES = 10

# ...and how many scans in a row must miss before the operator is told the
# module is dark. Only Odoo-provisioned modules are guaranteed to beat every
# minute: a module behind NAT is configured by hand on the device itself, and
# one whose interval exceeds the window would otherwise flip green/orange on
# every pass - an indicator nobody would trust. Coming back is not delayed by
# this: the first check-in clears it immediately.
PRESENCE_MISSES_BEFORE_DARK = 3


def get_local_ip():
    """Return the IP address of the machine running the code.

    The method uses a socket to connect to a non-existent IP address (10.255.255.255) with a timeout of 0 seconds.
    This ensures that the socket does not actually establish a connection.
    By calling `getsockname()` on the socket, the local IP address is retrieved.

    :return: The local IP address as a string.
    """
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.settimeout(0)
    try:
        # doesn't even have to be reachable
        s.connect(('10.255.255.255', 1))
        IP = s.getsockname()[0]
    except Exception:
        IP = '127.0.0.1'
    finally:
        s.close()
    return IP


class BadTimeException(Exception):
    pass


class HrRfidWebstack(models.Model):
    _name = 'hr.rfid.webstack'
    _inherit = ['mail.activity.mixin', 'mail.thread', 'balloon.mixin']
    _description = 'Module'
    # The AI connector may find modules by their name.
    _mcp_search_by_name = True

    _serial_uniq = models.Constraint(
        "UNIQUE (serial)",
        "A module with this serial number already exists!")

    name = fields.Char(
        string='Name',
        help='Enter a descriptive name to identify this module (e.g., "Main Building Module" or "Warehouse Gate Module"). This helps you manage multiple modules in your system.',
        required=True,
        index=True,
        tracking=True,
    )
    company_id = fields.Many2one('res.company',
                                 string='Company',
                                 help='Select which company this module belongs to. Controllers and access rights will be managed within this company context.',
                                 default=lambda self: self.env.company)
    shared_company_ids = fields.Many2many(
        comodel_name='res.company',
        relation='hr_rfid_webstack_shared_company_rel',
        column1='webstack_id',
        column2='company_id',
        string='Shared With',
        help='Other companies that use this module together with the owner company. '
             'They can see its controllers, doors and readers and grant access to '
             'their own people with their own access groups. Setting up the module '
             'and its hardware, and how long its events are kept, stay with the '
             'owner company.',
        tracking=True,
    )
    tz = fields.Selection(
        _tz_get,
        string='Timezone',
        required=True,
        default=lambda self: self._timezone_to_offer(self.env.company),
        help='Select the timezone where this module is physically located. This ensures accurate time synchronization between the module and Odoo for access logs and schedules.',
    )

    tz_offset = fields.Char(
        string='Timezone offset',
        compute='_compute_tz_offset',
        help='Automatically calculated timezone offset from UTC (e.g., +0200 for UTC+2) as it is now. For information: times are converted by the timezone itself.',
    )
    time_format = fields.Char(
        compute='_compute_time_format',
        help='Time format used by this module based on its hardware version. Automatically determined.',
    )

    serial = CutChar(
        string='Serial number',
        help='Unique 6-digit serial number printed on the module hardware. This is automatically detected when the module connects to Odoo. Contact support if you need to register a new module.',
        size=6,
        index=True,
        readonly=True,
    )

    # `key` is a DELEGATED field: it lives on the shared per-serial
    # polimex.ws.endpoint (module polimex_ws) so a device that is both an AC
    # module and an IoT gateway shares ONE credential (the double-key fix). It
    # is read/written transparently as `webstack.key`; the storage is the
    # endpoint. See hr_rfid_webstack_ws.py for the _inherits delegation. It is
    # for the reports over HTTP: a module without one takes the key it shows on
    # its first report (_authenticate_webstack) rather than defaulting to "0000".

    active = fields.Boolean(
        string='Active',
        help='Enable this to allow the module to communicate with Odoo. When disabled, the module will not be able to send events or receive commands. Useful for maintenance or troubleshooting.',
        default=False,
        tracking=True,
    )

    version = CutChar(
        string='Version',
        help='Firmware version running on the module. This is automatically detected. Contact support if an update is needed.',
        size=6,
    )

    hw_version = CutChar(
        string='Hardware Version',
        help='Hardware model/version of the module (e.g., 10.3, 50.1, 100.1, 100.2). This determines the module\'s capabilities and supported features.',
        size=6,
    )

    behind_nat = fields.Boolean(
        string='Behind NAT',
        help='Enable if the module is behind a firewall/router (most common). When enabled, the module initiates connection to Odoo. When disabled, Odoo can directly connect to the module\'s IP address.',
        required=True,
        default=True,
    )

    last_ip = CutChar(
        string='Last IP',
        help='The IP address the module last connected from. For modules behind NAT, this is the public IP. For direct connection modules, this is used to send commands.',
        size=26,
    )

    updated_at = fields.Datetime(
        string='Last Update',
        help='Last time this module communicated with Odoo. If this is more than 10 minutes ago, the module may be offline or experiencing connection issues.',
    )

    line_taken_until = fields.Datetime(
        string='Commands Rest Until',
        help='Set when the module says that the line to its controllers is in use: firmware is being written to '
             'a controller, or a program is connected to the controllers through the module. Until this moment '
             'changes of cards and settings wait; then the first of them is offered to the module again.',
        readonly=True,
        copy=False,
    )

    controllers = fields.One2many(
        'hr.rfid.ctrl',
        'webstack_id',
        string='Controllers',
        help='List of access control devices connected to this module. Each controller manages doors, readers, and access permissions. Click "Read controllers" to auto-detect connected devices.'
    )

    http_link = fields.Char(
        compute='_compute_http_link',
        help='Direct web interface link to the module. Only available when "Behind NAT" is disabled. Click to access the module\'s configuration page.',
    )

    module_username = fields.Selection(
        selection=[('admin', 'admin'), ('sdk', 'SDK')],
        string='Module Username',
        help='The user Odoo tries when the module refuses its usual one. A module has two: "admin" for its own settings and "SDK" for reading and commands; Odoo uses the right one by itself.',
        default='admin',
    )

    module_password = fields.Char(
        string='Module Password',
        help='The password set on the module\'s own page. Odoo sends it when it connects to the module directly: to set it up, to read its controllers and for commands. Leave it empty if the module asks for none.',
        default='',
    )

    available = fields.Selection(
        selection=[
            ('u', 'Unavailable'),
            ('a', 'Available')
        ],
        string='Available?',
        help='Connection status indicator:\n• Available (green): Module is online and responding\n• Unavailable (red): Module is offline or not responding\nUpdated when using "Test module connection" button.',
        default='u',
    )

    presence_misses = fields.Integer(
        string='Missed presence checks',
        readonly=True,
        default=0,
        help='How many presence scans in a row found this module silent. '
             'Reset by the next contact; the module is reported as dark only '
             'once the count reaches its limit.',
    )

    last_update = fields.Boolean(
        string='Contacted recently',
        readonly=True,
        help='Whether the module is currently reachable. Set when it checks in '
             'and cleared by the presence scan once it has been silent for too '
             'long - a module that goes dark cannot report it itself.',
    )

    commands_count = fields.Integer(
        string='Commands count',
        compute='_compute_counts',
        help='Total number of commands sent to this module. Includes pending, successful, and failed commands.',
    )
    system_event_count = fields.Integer(
        string='System Events count',
        compute='_compute_counts',
        help='Total number of system events logged by this module. Includes errors, warnings, and diagnostic information.',
    )
    controllers_count = fields.Integer(
        string='Controllers count',
        compute='_compute_counts',
        help='Number of controllers currently connected to this module. Each controller manages doors and readers.',
    )

    _rfid_webstack_serial_unique = models.Constraint(
        'UNIQUE(serial)',
        'Serial number for Module must be unique!'
    )

    def _is_reachable(self, window_minutes=PRESENCE_WINDOW_MINUTES):
        """Has this module been heard from within the window?

        Transport-aware on purpose: a module on the real-time channel never
        writes ``updated_at`` (the websocket ingress stamps ``ws_last_seen``
        instead), so a check on the HTTP timestamp alone would report every
        healthy real-time module as dead.
        """
        self.ensure_one()
        if self.ws_online:
            return True
        deadline = fields.Datetime.subtract(fields.Datetime.now(), minutes=window_minutes)
        return bool(self.updated_at and self.updated_at > deadline)

    def _controller_of(self, event):
        """The controller of this module an event came from, by its address."""
        self.ensure_one()
        if not isinstance(event, dict):
            return self.env['hr.rfid.ctrl']
        address = event.get('id')
        return self.sudo().controllers.filtered(lambda c: c.ctrl_id == address)[:1]

    def _refuses_a_failed_event(self, event):
        """Count one more failure of this event; say whether the module keeps it.

        The count is the controller's (hr.rfid.ctrl._refuses_a_failed_event):
        an old module repeats the event at the head of a controller's memory,
        and after a refusal it may come back with the head of ANOTHER of its
        controllers first. An event from an address that is no controller of
        this module cannot be counted, and is accepted as before.
        """
        self.ensure_one()
        controller = self._controller_of(event)
        return bool(controller) and controller._refuses_a_failed_event(event)

    def _hold_while_a_controller_is_added(self):
        """Call before adding a controller that was looked for and not found.

        Two reports of one module handled at the same moment - the first event
        of a new controller sent twice, or an event and a heartbeat - both
        find no controller at that address, and both would add it: nothing in
        the database forbids two at one address. Writing the module's row
        makes the second wait for the first, and then PostgreSQL refuses it,
        because the row changed after it began. Odoo runs it again
        (odoo/http/retrying.py) and it finds the controller.
        """
        self.ensure_one()
        self.env.cr.execute(
            'UPDATE hr_rfid_webstack SET id = id WHERE id = %s', [self.id])

    def _add_controller_at(self, address):
        """Add the controller the module has at this address, unless it is
        here already, and ask it what it is."""
        self.ensure_one()
        Controller = self.env['hr.rfid.ctrl'].sudo()
        if Controller.search_count(
                [('ctrl_id', '=', address), ('webstack_id', '=', self.id)], limit=1):
            return
        self._hold_while_a_controller_is_added()
        Controller.create({
            'name': polimex.NEW_CONTROLLER_NAME,
            'ctrl_id': address,
            'webstack_id': self.id,
        }).read_controller_information_cmd()

    def _report_key(self, event):
        """What tells this report of a controller's event from its repeat.

        The controller, the place of the event in the controller's memory, the
        controller's own date and time of it and what the event is - the same
        key as over the real-time channel (hr.rfid.ws.dedup). None for a report that
        is answered every time it comes: a question (may this card pass, how
        much credit has it) is asked again only when the answer did not arrive,
        and a report without its place in the memory, or one that cannot be
        keyed (hr.rfid.ws.dedup._claim_key), is handled as it always was.
        """
        self.ensure_one()
        try:
            ctrl_num = int(event.get('id'))
            event_n = int(event.get('event_n'))
        except (AttributeError, TypeError, ValueError):
            return None
        if event_n == polimex.EVENT_ASKS_THE_SERVER:
            return None
        key = self.env['hr.rfid.ws.dedup']._claim_key(event)
        if not key or not key[0]:
            # No place in the memory: it cannot be told from another event
            # of the same second.
            return None
        return (ctrl_num, *key)

    def _a_report_already_handled(self, event):
        """True for a report of an event that was already handled here.

        A module that does not get our answer in time sends the same event
        again, while the first report may still be on its way through here;
        both used to be recorded. The first report of an event claims it
        before it is handled, so a repeat - also one that arrives at the same
        moment - finds the claim and is not handled a second time.
        """
        key = self._report_key(event)
        if not key:
            return False
        return self.env['hr.rfid.ws.dedup']._is_handled_or_claim(self, *key)

    def _settle_the_report_claim(self, event, result):
        """Give the claim back when the event was not accepted after all.

        A module told anything but "accepted" keeps the event and sends it
        again, and that repeat must then be handled.
        """
        if isinstance(result, dict) and result.get('status') == 200:
            return
        key = self._report_key(event)
        if key:
            self.env['hr.rfid.ws.dedup']._release(self, *key)

    def _forget_a_refused_event(self, event):
        """The controller's event was handled after all: nothing is refused."""
        self.ensure_one()
        controller = self._controller_of(event)
        if controller.refused_event_count:
            controller.write({'refused_event_key': False, 'refused_event_count': 0})

    def _touch_from_device(self, vals):
        """Record a check-in, and announce it only if the module was dark.

        The stamps in ``vals`` are telemetry and deliberately do not reach the
        monitoring screens. But a module coming BACK is news, and it is news
        nobody else can deliver: the presence scan below would find the module
        already reachable and have nothing to write. So the up-transition rides
        along on this very write, as a field the gate does not ignore.
        """
        self.ensure_one()
        if not self.last_update:
            vals = dict(vals, last_update=True)
        if self.presence_misses:
            # Start the tolerance from scratch, or a module that flaps twice in
            # a row would be declared dark on its first miss the second time.
            vals = dict(vals, presence_misses=0)
        return self.write(vals)

    @api.model
    def _cron_check_presence(self):
        """Turn the ABSENCE of device traffic into something the operator sees.

        No bus message can announce silence: the device that should send it is
        precisely the one that stopped talking. Hence a server-side scan, the
        same shape core uses for unjustified absence
        (``hr_attendance._cron_absence_detection``).

        Only real changes are written, so a healthy fleet costs zero writes and
        zero bus rows. One module failing must not leave the rest of the fleet
        on a stale state until someone notices, so each is isolated.
        """
        for module in self.search([('active', '=', True)]):
            try:
                with self.env.cr.savepoint():
                    module._apply_presence_check()
            except Exception:
                _logger.warning(
                    'Presence check failed for module %s (id=%s); its state is '
                    'left as it was and the scan continues with the rest',
                    module.name, module.id, exc_info=True)

    def _apply_presence_check(self):
        """One module's verdict for this pass.

        Going dark needs `PRESENCE_MISSES_BEFORE_DARK` misses in a row, so a
        module whose check-in interval is longer than the window is tolerated
        instead of flapping. Coming back needs nothing: any contact clears both
        the counter and the flag. Once a module IS reported dark nothing more is
        written, so a site that is off for a week costs one write, not one per
        scan.
        """
        self.ensure_one()
        if self._is_reachable():
            vals = {}
            if self.presence_misses:
                vals['presence_misses'] = 0
            if not self.last_update:
                vals['last_update'] = True
            if vals:
                self.write(vals)
        elif self.last_update:
            misses = self.presence_misses + 1
            vals = {'presence_misses': misses}
            if misses >= PRESENCE_MISSES_BEFORE_DARK:
                vals['last_update'] = False
            self.write(vals)

    @api.model
    def _notify_inactive(self):
        """
        Notify Inactive

        Notify all records that are inactive and have not been updated within the last 24 hours by creating a todo activity for each record.

        :return: None
        """
        todo_activity_type = self.env.ref('mail.mail_activity_data_todo')

        # Get all records of the model. Reachability is checked per record
        # rather than in the domain because a real-time module reports over the
        # websocket and never writes updated_at - selecting on that column alone
        # would raise a daily Todo for every healthy module on the WS fleet.
        # A module that has NEVER checked in is not a communication failure -
        # it is an unfinished installation, and the old SQL domain excluded it
        # for free (NULL < x is never true). Keep that, or every module created
        # by the discovery wizard would nag its followers within the minute.
        all_records = self.search([('active', '=', True), ('updated_at', '!=', False)]).filtered(
            lambda m: not m._is_reachable(window_minutes=24 * 60))

        for record in all_records:
            todo_activity = record.activity_ids.filtered(lambda a: a.activity_type_id == todo_activity_type)
            if not todo_activity:
                for follower in record.message_follower_ids:
                    # If the follower is a user
                    user = self.env['res.users'].search([('partner_id', '=', follower.partner_id.id)], limit=1)
                    if user:
                        # Set the user's language in the context
                        lang_context = self.env.context.copy()
                        lang_context['lang'] = user.lang or 'en_US'

                        # Create the activity with the new context
                        self.env['mail.activity'].with_context(lang_context).create({
                            'activity_type_id': todo_activity_type.id,
                            'res_id': record.id,
                            'res_model_id': self.env['ir.model']._get(self._name).id,
                            'user_id': user.id,
                            'summary': _('Todo Check communication or contact with support team'),
                            'note': _(
                                'This is a automatic Todo activity based on communication statistics with the module.')
                        })

    @api.depends('hw_version', 'version')
    @api.depends_context('hw_date_order')
    def _compute_time_format(self):
        # What the report itself says about its dates comes first
        # (controllers/main.py, _date_order_of_a_bare_report): the version
        # cannot tell the two ways a 100.1 writes them apart.
        told = polimex.DATE_FORMAT_OF_ORDER.get(self.env.context.get('hw_date_order'))
        for ws in self:
            if told:
                ws.time_format = told
                continue
            # The FW version comes verbatim from the device; a non-numeric
            # value must not poison this compute (and with it every event
            # parse) - _version_num falls back to 0.0 -> legacy format.
            new_fw = ws._version_num() > 1.40
            if (ws.hw_version and ws.hw_version in (*MODULES_LIKE_100_1, '50.1')) or new_fw:
                ws.time_format = '%m.%d.%y %H:%M:%S'
            elif ws.hw_version in ['10.3']:
                ws.time_format = '%d.%m.%y %H:%M:%S'
            else:
                ws.time_format = '%d.%m.%y %H:%M:%S'

    @api.depends('controllers')
    def _compute_counts(self):
        for a in self:
            a.commands_count = self.env['hr.rfid.command'].search_count([('webstack_id', '=', a.id)])
            a.system_event_count = self.env['hr.rfid.event.system'].search_count([('webstack_id', '=', a.id)])
            a.controllers_count = len(a.controllers)

    def return_action_to_open(self):
        """ This opens the xml view specified in xml_id for the current app """
        self.ensure_one()
        xml_id = self.env.context.get('xml_id')
        dom = self.env.context.get('dom')
        key = self.env.context.get('key')
        op = self.env.context.get('op')
        if dom:
            domain = dom
        elif key and op:
            domain = [(key, op, self.id)]
        else:
            domain = [('webstack_id', '=', self.id)]
        model = 'hr_rfid'
        if xml_id:
            res = self.env['ir.actions.act_window']._for_xml_id(model + '.' + xml_id)
            res.update(
                context=dict(self.env.context, default_webstack_id=self.id, group_by=False),
                domain=domain
            )
            return res
        return False

    def toggle_ws_active(self):
        for rec in self:
            rec.active = not rec.active

    def action_set_active(self):
        self.active = True

    def action_set_inactive(self):
        self.active = False

    def _local_now(self):
        """The time on the module's controllers now: the clock they are set
        to (D7) and the time their schedules are read against."""
        self.ensure_one()
        return self._clock_at(fields.Datetime.now())

    def _clock_at(self, moment):
        """What the module's controllers showed at ``moment`` (UTC)."""
        self.ensure_one()
        zone = ZoneInfo(self.tz or 'GMT')
        return moment.replace(tzinfo=UTC).astimezone(zone).replace(tzinfo=None)

    def _utc_of_the_clock(self, local):
        """The moment (UTC) at which the module's controllers showed ``local``.

        A controller has no idea of summer time: its clock is moved when Odoo
        next sets it (D7). So of the hour that comes twice in autumn the second
        is meant only when it is what is on the clock now, up to five minutes
        ahead of ours, the event being reported within an hour; an event kept
        longer was kept by a controller out of touch, whose clock nobody had
        moved back. For the same reason an hour that is skipped in spring was shown by a clock not yet moved.
        """
        self.ensure_one()
        zone = ZoneInfo(self.tz or 'GMT')
        # With the offset from before a change of the clock and from after it.
        before, after = (
            local.replace(tzinfo=zone, fold=fold).astimezone(UTC).replace(tzinfo=None) for fold in (0, 1))
        if after > before:  # the hour that comes twice
            if after - polimex.CLOCK_AHEAD <= fields.Datetime.now() <= after + timedelta(hours=1):
                return after
        # An ordinary hour (both are one), or a skipped one.
        return before

    def _ask_the_module(self, ask, page, **sent):
        """Send one request, with the login, to a page that may want one.

        :param ask: `requests.get` or `requests.post`
        :raise LoginRefused: the module wants another password, or has none yet
                             (HasNoPasswordYet)
        """
        self.ensure_one()

        def send(user):
            return ask(url=f'http://{self.last_ip}{page}', auth=(user, self.module_password or ''), **sent)

        response = polimex.ask_as_the_right_user(send, page, self.module_username)
        if response.status_code == 401:
            said = {'reason': response.reason, 'code': response.status_code, 'address': self.last_ip}
            if self.behind_nat:
                # Until then the form shows neither the password nor the buttons.
                raise LoginRefused(self.env._(
                    'The module refused the password: %(reason)s(%(code)s). On its form in Odoo switch off '
                    '"Behind NAT" and write the password set on its own page at http://%(address)s in '
                    '"Module Password".', **said))
            raise LoginRefused(self.env._(
                'The module refused the password: %(reason)s(%(code)s). Write the password set on its own page '
                'at http://%(address)s in "Module Password" on its form in Odoo.', **said))
        if polimex.has_no_password_yet(response):
            self._say_it_has_no_password_yet()
        return response

    def _say_it_has_no_password_yet(self):
        """Works for the refusal of a page and for what /config.json says."""
        if self.behind_nat:
            raise HasNoPasswordYet(self.env._(
                'The module is new and works only after it gets an administrator password. '
                'Open its page at http://%(address)s and set the password, then on its form in Odoo switch off '
                '"Behind NAT" and write it in "Module Password".', address=self.last_ip))
        raise HasNoPasswordYet(self.env._(
            'The module is new and works only after it gets an administrator password. '
            'Open its page at http://%(address)s and set the password, then write it in "Module Password" '
            'on its form in Odoo.', address=self.last_ip))

    def _read_config(self, timeout):
        """What the module says of itself. This page never wants a login."""
        self.ensure_one()
        response = requests.get(f'http://{self.last_ip}/config.json', timeout=timeout)
        if response.status_code != 200:
            raise exceptions.ValidationError(self.env._(
                'The module answered with an error: %(reason)s(%(code)s)',
                reason=response.reason, code=response.status_code))
        config = response.json()
        if self._says_it_has_no_number_yet(config):
            raise exceptions.ValidationError(self._what_a_missing_number_means())
        return config

    def _go_on_only_with_a_password(self, config):
        """A new module says in /config.json that it has no password yet."""
        if config.get('mustSetPassword'):
            self._say_it_has_no_password_yet()

    def _serial_ports_after_the_set_up(self, config):
        """The serial ports as the set up sends them.

        A port somebody gave to another device goes back as the module says it
        is: the set up is about the controllers, and the barcode reader or the
        cash register on the other port has to go on working. Both ports are
        always sent - older firmware applies the settings only then.

        :param config: what the module says in /config.json
        :return: the ports to send, and whether the one for controllers was
                 left to another device
        """
        self.ensure_one()
        said = {
            port.get('port'): port for port in config.get('uartConfig') or []
            if isinstance(port, dict) and 'usage' in port}
        unsaid = [str(port['port']) for port in SET_UP_SERIAL_PORTS if port['port'] not in said]
        if unsaid:
            _logger.warning('Module %s does not say what is on its serial ports %s: they are set up as before',
                            self.serial, ', '.join(unsaid))
        kept = {
            number: port for number, port in said.items() if port['usage'] not in SERIAL_USAGES_OF_THE_SET_UP}
        ports = [
            {name: kept.get(port['port'], port).get(name, wanted) for name, wanted in port.items()}
            for port in SET_UP_SERIAL_PORTS]
        return ports, SERIAL_PORT_OF_THE_CONTROLLERS in kept

    def _what_the_set_up_keeps(self, config):
        """What was chosen on the module's own page, as its form takes it.

        The module switches off what the form does not name, so the set up has
        to say again what it does not mean to change.

        :param config: what the module says in /config.json
        """
        settings = config.get('sdkSettings') or {}
        unsaid = [name for name in ('checkbox_SDK_Password_Require', 'checkbox_Enable_TCP_Bridge')
                  if name not in settings]
        if unsaid:
            # The 10.3 and the 100.1 say both. Another kind is set up as before.
            _logger.warning('Module %s does not say its %s: it is set up as before', self.serial, ', '.join(unsaid))
        # The bridge gives anybody on the network the line to the controllers,
        # with no password, and Odoo does not use it. A module that does not
        # speak of it gets it on, as always: another system may be using it.
        kept = {'br': int(settings.get('checkbox_Enable_TCP_Bridge', 'checked') == 'checked')}
        if settings.get('checkbox_SDK_Password_Require') == 'checked':
            kept['spr'] = 1
        # Some firmware says only the port.
        if settings.get('checkbox_Enable_custom_Bridge_port', 'checked') == 'checked' and settings.get('Bridge_PORT'):
            kept.update(brp=1, brpr=settings['Bridge_PORT'])
        # Only a 100.1 waits for a server that understands these reports; for
        # a 10.3 the set up goes on switching them off, as it always has.
        if (self._has_the_pages_of_a_100_1()
                and settings.get('checkbox_Enable_HTTP_IO_Event_Server_Push') == 'checked'):
            kept['sets'] = 1
        return kept

    def _refuses_the_commands(self):
        """Whether the module wants another password for the commands.

        It has two, of `admin` and of `sdk`, and Odoo keeps one. The page that
        is asked only reads. No answer, or any other one, says nothing and goes
        to the log.
        """
        self.ensure_one()
        try:
            said = self._ask_the_module(requests.get, '/sdk/status.json?dev=0', timeout=5).status_code
        except HasNoPasswordYet as e:
            said = e
        except LoginRefused:
            return True
        except requests.exceptions.RequestException as e:
            said = e
        if said != 200:
            _logger.warning('Module %s did not say whether it takes the commands: %s', self.serial, said)
        return False

    def _open_to_set_it_up(self, refused):
        """The module stays in Odoo: its form opens, with what to do on it."""
        self.ensure_one()
        action = self.balloon_warning_sticky(
            title=self.env._('%s was added, but it is not set up yet', self.name),
            message=self.env._(
                '%(why)s Then press "Read controllers" and "Setup module for this odoo".', why=refused))
        action['params']['next'] = {
            'type': 'ir.actions.act_window',
            'res_model': self._name,
            'res_id': self.id,
            'views': [[False, 'form']],
            'target': 'current',
        }
        return action

    def action_set_webstack_settings(self):
        """Set the module up to report here, and say how it went."""
        message, left_to_do = self._set_it_up_to_report_here()
        balloon = self.balloon_warning_sticky if left_to_do else self.balloon_success_sticky
        return balloon(title=self.env._('Setup the Module'), message=message)

    def _set_it_up_to_report_here(self):
        """Tell the module to report to this system.

        :return: what to tell the person, and what is left for them to do:
                 'port' - the serial port for controllers was left to another
                 device, and controllers connected there are not heard until a
                 person gives it back to them; 'password' - the module wants
                 another password for the commands
        """
        self.ensure_one()
        bad_hosts = ['localhost', '127.0.0.1', '.local']
        odoo_url = self.env['ir.config_parameter'].sudo().get_str('web.base.url')
        odoo_port = len(odoo_url.split(':')) == 3 and int(odoo_url.split(':')[2], 10) or 80
        odoo_protocol = odoo_url.split('//')[0]
        if any([odoo_url.find(bh) < 0 for bh in bad_hosts]):
            local_ip = get_local_ip()
            new_odoo_url = f"{local_ip}"
            if odoo_url == new_odoo_url:
                raise exceptions.ValidationError(
                    _('Your current setup not permit this operation. You need to do it manually.\n '
                      'Please call your support team for more information!'))
            else:
                odoo_url = new_odoo_url
                _logger.info(f"After investigation, the system url is: {odoo_url}")
        odoo_url += '/hr/rfid/event'

        config_params_dict = {
            'sdk': 1, 'stsd': 1, 'sdts': 1, 'stsu': odoo_url, 'prt': str(odoo_port),
            'hb': 1, 'thb': 60, 'odoo': 1,
        }
        controllers_port_is_taken = False
        try:
            config = self._read_config(timeout=5)
            self._go_on_only_with_a_password(config)
            config_params_dict.update(self._what_the_set_up_keeps(config))
            if self._has_the_pages_of_a_100_1():
                ports, controllers_port_is_taken = self._serial_ports_after_the_set_up(config)
                response = self._ask_the_module(requests.post, '/protect/uart/conf', json=ports, timeout=2)
                if response.status_code != 200:
                    raise exceptions.ValidationError(
                        _('''Error received while trying to setup the module!\n 
                          (/protect/uart/conf) returned {reason}({code}) with body:\n''').format(
                            reason=response.reason, code=response.status_code) +
                        response.text
                    )
            if self.hw_version == '10.3':
                del config_params_dict['odoo']
            response = self._ask_the_module(
                requests.post, '/protect/config.htm', data=config_params_dict, timeout=2)
            if response.status_code != 200:
                raise exceptions.ValidationError(_('''While trying to setup /protect/config.htm the module\n
                                                 error returned {reason}({code}) with body:\n''').format(
                    reason=response.reason, code=response.status_code) +
                                                 response.text)
            # Before the restart: a 10.3 does not answer for a while after it.
            # The commands to a module behind NAT travel in the answers to its
            # own reports: they need no password.
            commands_are_refused = not self.behind_nat and self._refuses_the_commands()
            if self.hw_version == '10.3':
                self._ask_to_restart()
        except exceptions.UserError:
            raise
        except NO_CONNECTION as e:
            raise exceptions.ValidationError(_('Could not connect to the module. \n'
                                               "Check if it is turned on or if it's on a different ip.\n") +
                                             f"({str(e)})")
        except (socket.error, socket.gaierror, socket.herror) as e:
            raise exceptions.ValidationError(_('Error while trying to connect to the module.'
                                               ' Information:\n') + str(e))
        except Exception as e:
            raise exceptions.ValidationError(_('Error while trying to connect to the module.'
                                               ' Information:\n') + str(e))
        self.key = None
        if self.ws_enabled:
            # Once set up, the module takes the next address of the real-time
            # connection it is told, whatever it remembers: tell it again.
            self.sudo().ws_provision_pending = True
        to_do = {}
        if controllers_port_is_taken:
            _logger.warning('Module %s: its serial port for controllers is left to another device', self.serial)
            to_do['port'] = self.env._(
                'The module is set up for this system, but its serial port for controllers is used by '
                'another device, and it was left so. If controllers are connected to the module, choose '
                'them for that port on the page of the module.')
        if commands_are_refused:
            to_do['password'] = self._what_the_commands_want()
        message = ' '.join(to_do.values()) or self.env._(
            'The settings are sent to the module. If everything is fine, it starts to report to this system, '
            'to http://%(address)s on port %(port)s.', address=odoo_url, port=odoo_port)
        return message, set(to_do)

    def _what_the_commands_want(self):
        """What a person does about a module that refuses the commands."""
        return self.env._(
            'The module is set up, but it wants a password for the commands, and the one in Odoo is not that '
            'of user sdk. Write the same password for users admin and sdk on the page of the module, and in '
            '"Module Password" on its form in Odoo.')

    def action_check_if_ws_available(self):
        for ws in self:
            try:
                js = ws._read_config(timeout=5)
                module = {
                    'version': js['sdk']['sdkVersion'],
                    'hw_version': js['sdk']['sdkHardware'],
                    'serial': js['convertor'],
                    'available': 'a',
                }
                ws.write(module)
                ws._go_on_only_with_a_password(js)
            except (exceptions.UserError, *NOT_THE_MODULE):
                raise
            except NO_CONNECTION as e:
                raise exceptions.ValidationError(
                    _('Could not connect to the module. \n'
                      "Check if it is turned on or if it's on a different ip.\n") +
                    f"({str(e)})")
            except KeyError as e:
                raise exceptions.ValidationError(_('Information returned by the webstack invalid: \n') + str(e))
            except Exception as e:
                raise exceptions.ValidationError(_('Module connection error:\n') + str(e))
        return self.balloon_success(
            title=_('Check connection to the Module'),
            message=_('Everything looks just great!')
        )

    def get_controllers(self):
        """
        Retrieve the list of controllers from the webstack.

        :return: an action to open the controller view if controllers are found, or a warning balloon message if no controllers are detected or the webstack is archived.
        """
        controllers = None
        for ws in self:
            if ws.behind_nat or not ws.active:
                continue
            host = str(ws.last_ip)
            try:
                js = ws._read_config(timeout=2)
                ws._go_on_only_with_a_password(js)
                ws._bc_on_config(js)
                controllers = js['sdk']['devFound']
                if ws.name == f"Module {ws.serial}":
                    ws.name = f"Module {ws.serial} ({js['netConfig']['Host_Name']})"
                if not isinstance(controllers, int):
                    raise exceptions.ValidationError(_('Webstack gave us bad data when requesting /config.json'))

                addresses = []
                for dev in range(controllers):
                    response = ws._ask_the_module(requests.get, f'/sdk/status.json?dev={dev}', timeout=5)

                    if response.status_code != 200:
                        raise exceptions.ValidationError(_('Webstack sent us error {}({}) \n'
                                                           ' while requesting information for controller {}')
                                                         .format(response.reason, response.status_code, dev))
                    try:
                        ctrl_js = response.json()
                    except Exception as e:
                        _logger.error(str(e))
                        continue
                    addresses.append(ctrl_js['dev']['devID'])
                # Added after the module has answered for all of them: from the
                # first one added, the module's own reports wait for this.
                for address in addresses:
                    ws._add_controller_at(address)
            except (exceptions.UserError, *NOT_THE_MODULE):
                raise
            except NO_CONNECTION as e:
                raise exceptions.ValidationError(
                    _('Could not connect to the module. \n'
                      "Check if it is turned on or if it's on a different ip:\n") +
                    str(e))
            except KeyError:
                raise exceptions.ValidationError(self.env._(
                    'Information returned by the webstack at %(address)s is invalid', address=host)) from None
            except Exception as e:
                raise exceptions.ValidationError(_('Unexpected communication error:\n') + str(e))
        if controllers:
            return self.with_context(xml_id='hr_rfid_ctrl_action').return_action_to_open()
        elif not self.controllers and self.filtered(lambda ws: ws.active and not ws.behind_nat).barcode_reader_ids:
            return self._and_show_the_new_state(self.balloon_success(
                title=self.env._('Reading controllers from the Module'),
                message=self.env._('The module has barcode readers and no controllers. '
                          'You will find the readers and their door on its Barcode page.')
            ))
        else:
            return self.balloon_warning(
                title=_('Reading controllers from the Module'),
                message=_('No controllers detected in the Module or the Module is Archived')
            )

    def reboot_cmd(self):
        """Restart the module and say so; a module that cannot be is refused."""
        self.ensure_one()
        try:
            self._ask_to_restart()
        except exceptions.UserError:
            raise
        except NO_CONNECTION as e:
            message = self.env._('Could not connect to the module. \n'
                        "Check if it is turned on or if it's on a different ip.\n")
            raise exceptions.ValidationError(message + f"({e})") from e
        except Exception as e:
            message = self.env._('Error while trying to connect to the module. Information:\n')
            raise exceptions.ValidationError(message + str(e)) from e
        return self.balloon_success_sticky(
            title=self.env._('Reboot the Module'),
            message=self.env._('The module was rebooted. It takes up to 10 sec to restore the work conditions')
        )

    def _ask_to_restart(self):
        """Send the module the restart its kind understands."""
        self.ensure_one()
        if self._has_the_pages_of_a_100_1():
            ask, page = requests.get, '/protect/restart'
        elif self.hw_version == '10.3':
            ask, page = requests.post, '/protect/reboot.cgi'
        elif not self.hw_version:
            raise exceptions.UserError(self.env._(
                'The module was not restarted: its type is not known yet. '
                'If Odoo can reach the module at its address, switch off "Behind NAT", press "Test module connection" '
                'and restart the module again. If the test fails, switch "Behind NAT" on again and restart the module '
                'from its own page.'))
        else:
            raise exceptions.UserError(self.env._(
                'The module was not restarted: Odoo cannot restart this type of module. '
                "Restart it from the module's own page."))
        response = self._ask_the_module(ask, page, timeout=2)
        if response.status_code != 200:
            message = self.env._('Error received while trying to reboot the module!\n \n'
                        '                              Return {reason}({code}) with body:\n')
            answer = message.format(reason=response.reason, code=response.status_code)
            raise exceptions.ValidationError(answer + response.text)

    @api.depends('tz')
    def _compute_tz_offset(self):
        for user in self:
            user.tz_offset = datetime.now(ZoneInfo(user.tz or 'GMT')).strftime('%z')

    @api.depends('last_ip')
    def _compute_http_link(self):
        for record in self:
            if record.last_ip != '' and record.last_ip is not False:
                link = 'http://' + record.last_ip + '/'
                record.http_link = link
            else:
                record.http_link = ''

    def _check_owner_only_change(self):
        """Ownership, sharing and deletion of a module are reserved for the
        owner company. Without this guard a manager of a company the module is
        merely shared with could re-own the device (write company_id), drop
        the owner from it or delete it altogether."""
        if self.env.su or self.env.user.has_group('base.group_system'):
            return
        for ws in self:
            if ws.company_id and ws.company_id not in self.env.user.company_ids:
                raise exceptions.AccessError(self.env._(
                    'Only the company that owns the module "%s" can change its '
                    'owner or sharing, or delete it.', ws.name))

    def _rel_of_its_doors_domain(self):
        """The relations (``door_id``) of the doors of this module: those of its
        controllers and the one of its barcode readers."""
        self.ensure_one()
        return [
            '|',
            ('door_id.webstack_id', '=', self.id),
            ('door_id.reader_ids.barcode_webstack_id', '=', self.id),
        ]

    def _revoke_shared_company_access(self, companies):
        """A company removed from the sharing list loses every grant its
        access groups hold on this module's doors. The unlink cascade drops
        the card-door relations and queues the remove-card commands."""
        self.ensure_one()
        self.env['hr.rfid.access.group.door.rel'].sudo().search([
            *self._rel_of_its_doors_domain(),
            ('access_group_id.company_id', 'in', companies.ids),
        ]).unlink()
        # Post-condition sweep: the cascade above skips cards that are not
        # "ready" right now (e.g. expired but not yet deactivated by the cron)
        # and stale grant rows without a covering access-group link. Their
        # unlink() queues the remove-card commands itself.
        self.env['hr.rfid.card.door.rel'].sudo().search([
            *self._rel_of_its_doors_domain(),
            ('card_id.company_id', 'in', companies.ids),
        ]).unlink()
        # sudo: the acting user may be an owner-company manager who cannot
        # read the removed company's record; the note must still name it.
        self.message_post(body=self.env._(
            'Sharing removed for %s. Their access to the doors of this module '
            'was revoked.', ', '.join(companies.sudo().mapped('name'))))

    @api.constrains('shared_company_ids')
    def _check_shared_card_number_collisions(self):
        # Defence in depth: the per-grant check lives on hr.rfid.card.door.rel;
        # this catches a sharing change that would legalise an already
        # conflicting grant set (e.g. re-adding a company via import paths).
        # NB: a Many2many READ is filtered by the reader's company visibility,
        # so every internal read of shared_company_ids goes through sudo.
        for ws in self:
            if ws.sudo().shared_company_ids:
                doors = ws.controllers.door_ids | ws.barcode_reader_ids.door_ids
                doors.card_rel_ids._check_shared_module_card_collision()

    def _take_away_unseen_shared_companies(self, commands, before):
        """Take away the companies ``commands`` took away and core left.

        Core keeps a linked record the person cannot see. A manager of the
        owner seldom sees the company the module is shared with, and a company
        that stays there keeps opening the doors. Called after the write, so
        the right to change the module is already checked.
        """
        self.ensure_one()
        _records, [(_record, commands)] = (
            self._fields['shared_company_ids']._parse_write_commands([(self, commands)]))
        wanted = set(before.ids)
        for command in commands:
            if command[0] == Command.SET:
                wanted = set(command[2])
            elif command[0] == Command.CLEAR:
                wanted = set()
            elif command[0] == Command.LINK:
                wanted.add(command[1])
            elif command[0] in (Command.UNLINK, Command.DELETE):
                wanted.discard(command[1])
        unseen = self.sudo()
        left = (before & unseen.shared_company_ids).filtered(lambda company: company.id not in wanted)
        if not left:
            return True
        return super(HrRfidWebstack, unseen).write(
            {'shared_company_ids': [Command.unlink(company.id) for company in left]})

    def _timezone_to_offer(self, company):
        return self.env.context.get('tz') or company.sudo().partner_id.tz or 'GMT'

    @api.model_create_multi
    def create(self, vals_list):
        # A module that registers itself does it without a current company: what
        # is offered is of the company it is written in.
        companies = self.env['res.company']
        return super().create([
            vals if vals.get('tz') else dict(vals, tz=self._timezone_to_offer(
                companies.browse(vals.get('company_id')) or self.env.company))
            for vals in vals_list
        ])

    def write(self, vals):
        if 'company_id' in vals or 'shared_company_ids' in vals:
            self._check_owner_only_change()
        # Snapshot what the post-write reactions need to compare against.
        # sudo on the M2M: its read is filtered by the reader's company
        # visibility, so an owner manager who cannot see the removed company
        # would otherwise compute an empty diff and skip the revocation.
        old_shared = ({ws: ws.sudo().shared_company_ids for ws in self}
                      if 'shared_company_ids' in vals else {})
        old_tz = {ws: ws.tz for ws in self} if 'tz' in vals else {}

        res = super(HrRfidWebstack, self).write(vals)
        for ws, shared in old_shared.items():
            ws._take_away_unseen_shared_companies(vals['shared_company_ids'], shared)

        commands_env = self.env['hr.rfid.command']
        for ws, tz in old_tz.items():
            if tz == ws.tz:
                continue
            for ctrl in ws.controllers._commanded_with('D7'):
                commands_env.create([{
                    'webstack_id': ctrl.webstack_id.id,
                    'controller_id': ctrl.id,
                    'cmd': 'D7',
                }])
        for ws, shared in old_shared.items():
            removed = shared - ws.sudo().shared_company_ids
            if removed:
                ws._revoke_shared_company_access(removed)
        return res

    def unlink(self):
        self._check_owner_only_change()
        # The door of the barcode readers hangs on no controller, so nothing
        # deletes it with the module. After the module: PostgreSQL checks the
        # scans again when their door goes, and then they are gone already.
        doors = self.sudo().barcode_reader_ids.door_ids
        res = super().unlink()
        doors._bc_unlink_without_readers()
        return res

    # Commands to all controllers in webstack
    def _sync_clocks(self):
        for ws in self:
            ws.controllers.synchronize_clock_cmd()

    # Log system event for this webstack/s
    def sys_log(self, error_description, input_json=None):
        """
        :param error_description: (str) Description of the error that occurred.
        :param input_json: (str) JSON input for the logs.
        :return: None

        This method is used to log system errors and input JSON in the HR RFID webstack. It creates a new record in the 'hr.rfid.event.system' model with the following fields:
        - webstack_id: The ID of the current webstack.
        - timestamp: The current date and time.
        - error_description: The description of the error that occurred.
        - input_json: The input JSON for the logs.

        Example Usage:
            hr_rfid_webstack = HrRfidWebstack()
            hr_rfid_webstack.sys_log("Error occurred", "{\"key\": \"value\"}")
        """
        for ws in self:
            self.env['hr.rfid.event.system'].sudo().create({
                'webstack_id': ws.id,
                'timestamp': fields.Datetime.now(),
                'error_description': error_description,
                'input_js': input_json,
            })

    @api.private
    @api.model
    def sync_all_clocks(self):
        for ws in self.env['hr.rfid.webstack'].search([('active', '=', True)]):
            ws.controllers.synchronize_clock_cmd()

    # Communication helpers
    def _execute_direct_cmd(self, cmd: dict, retry=0):
        """
        :param cmd: A dictionary containing the command to be executed
        :param retry: Number of times to retry the command if it fails (default is 0)
        :return: The result of the command execution

        This method is used to execute a command directly to a remote module using HTTP requests.
        The command is provided as a dictionary in the `cmd` parameter. The `retry` parameter specifies the number of times to retry the command if it fails.

        Example usage:
            cmd = {
                'cmd': {
                    'c': 'F9',
                    'param1': 'value1',
                    'param2': 'value2'
                }
            }
            result = self._execute_direct_cmd(cmd, retry=3)
        """
        self.ensure_one()
        timeout = 2
        try:
            _logger.info('Direct sending %s' % str(cmd))
            if cmd['cmd']['c'] in ['F9']:
                timeout = 5
            response = self._ask_the_module(requests.post, '/sdk/cmd.json', json=cmd, timeout=timeout)
            result = None
            if response.status_code == 200 or self._says_the_line_is_taken(response):
                result = response.json()
            else:  # response.status_code != 200:
                _logger.error('While trying to send the command to the module, '
                              'it returned code ' + str(response.status_code) + ' with body:\n'
                              + response.content.decode())
                # What the module forbids now it forbids the next time too.
                if retry < 3 and response.status_code != 403:
                    result = self._execute_direct_cmd(cmd, retry + 1)
                if not result:
                    raise exceptions.ValidationError(self.env._(
                        'While trying to send the command to the module, it returned code %(code)s with body:\n',
                        code=response.status_code) + response.content.decode())
            _logger.info('Direct receiving %s' % str(result))
            return result
        except LoginRefused:
            raise
        except requests.exceptions.ReadTimeout as e:
            _logger.error('Timeout %s', e.args)
        # except json.decoder.JSONDecodeError as __:
        #     _logger.error(f'JSON decoder error {str(__.args)} in {}')
        except Exception as e:
            _logger.exception(tools.exception_to_unicode(e))
            # raise

    @api.model
    def _says_the_line_is_taken(self, response):
        """The module refused a direct command with 503 and the reason in it.

        An answer like any other, only not worth repeating at once.
        """
        if response.status_code != 503:
            return False
        try:
            return str(response.json()['response']['e']) in polimex.ERRORS_LINE_TAKEN
        except (ValueError, KeyError, TypeError):
            return False

    @api.private
    def direct_execute(self, cmd: dict, command_id: models.Model = None):
        """
        :param cmd: A dictionary that contains the command to be executed.
        :param command_id: (optional) A model instance representing a stored command.
        :return: The response from the command execution.

        This method is used to execute a command directly. If the parameter "command_id" is provided, the method will execute the stored command represented by that model instance. If no "command_id" is provided, the method will execute the command specified in the "cmd" parameter.

        If "command_id" is provided, the method will execute the stored command by calling the "_execute_direct_cmd" method of the associated "webstack_id" model instance, passing the command as a parameter. The method will then check if a response is received and call the "parse_response" method of the "webstack_id" model instance to process the response. If no response is received, the status of the "command_id" will be set to "Wait". The method will return the response from the command execution.

        If no "command_id" is provided, the method will execute the command by calling the "_execute_direct_cmd" method of the current model instance, passing the command as a parameter. The method will then return the response from the command execution.
        """
        if command_id:
            # Whoever queued it had the right; handing it over notes on it that
            # it went out and what was answered.
            command_id = command_id.sudo()
            cmd_response = None
            try:
                cmd_response = command_id.webstack_id._execute_direct_cmd(
                    {'cmd': command_id.send_command(200)['cmd']})
                if cmd_response:
                    command_id.webstack_id.parse_response(
                        cmd_response, direct_cmd=True, command=command_id.sudo())
                else:
                    command_id._not_delivered_directly()
            except LoginRefused as refused:
                _logger.warning('Command %s was not taken by module %s: %s',
                                command_id.cmd, command_id.webstack_id.serial, refused)
                command_id._not_delivered_directly(refused)
            except Exception as e:
                _logger.error('Direct execute failed for command %s on %s: %s',
                              command_id.cmd, command_id.controller_id.name, e)
                command_id._not_delivered_directly()
            return cmd_response
        else:
            for ws in self:
                # TODO Store command in model as in execution
                cmd_response = ws._execute_direct_cmd(cmd)
                return cmd_response

    def _version_num(self):
        """FW version as a float, 0.0 for a missing / non-numeric value.

        The version string comes verbatim from the device (the classic
        heartbeat ``FW`` and the websocket ``hello`` ``fw``), so it is
        untrusted input and must never raise into a compute or a command
        builder. Single source of the parse for ``is_10_3`` / ``is_100_1`` /
        ``_compute_time_format``.
        """
        self.ensure_one()
        try:
            return float(self.version) if self.version else 0.0
        except (TypeError, ValueError):
            return 0.0

    def is_10_3(self):
        """
        Check if the hardware version is '10.3' or the version number is less than 1.40 for all instances of `HrRfidWebstack`.

        :return: True if all instances meet the conditions, False otherwise.
        """
        return all([(ws.hw_version == '10.3') or (ws._version_num() < 1.40) for ws in self])

    def is_50_1(self):
        return all([ws.hw_version == '50.1' for ws in self])

    def is_100_1(self):
        return all([(ws.hw_version in MODULES_LIKE_100_1) and (ws._version_num() > 1.40) for ws in self])

    def _has_the_pages_of_a_100_1(self):
        """Whether the module is set up and restarted at the pages of the 100.1.

        A module that added itself by its first report has not said its kind yet
        (the report does not carry it); then its serial number tells.
        """
        self.ensure_one()
        if self.hw_version:
            return self.hw_version in MODULES_LIKE_100_1
        return self._serial_is_100_1(self.serial)

    @api.model
    def _serial_is_100_1(self, serial):
        """SSOT device-model test: an iCON1XX 100.1 (100.2 too) is identified by its SERIAL.

        Owner 2026-07-14: every 100.1 ships a serial starting with '4'; neither
        legacy 10.3 nor 50.1 ever do. The serial rides in the ``convertor``
        field of EVERY device POST (and is set at auto-create), so a 100.1 is
        identified from the very FIRST packet of a fresh HTTP re-discovery -
        before hw_version (absent over the HTTP heartbeat) or version (absent
        until the first heartbeat parse) exist. Taking the serial as the
        argument (not a record) lets a caller decide from
        ``post_data['convertor']`` before the webstack is even authenticated.

        Two uses, both keyed off this single fact:
        - PLAIN wire (INTEROP 2026-07-13): a 100.1 gets the bare plain-JSON
          reply; without this the plain ack collapsed to the legacy empty-body
          path and a re-discovered 100.1 command hung in "Process". Legacy 10.3
          (serial not '4') stays on the cmd-only wire.
        - WS AUTO-ENABLE (owner 2026-07-14): a 100.1 supports the real-time
          channel, so it is turned on automatically at discovery (opt-out) -
          no manual "Enable real-time" click needed for it to come up.
        """
        return (str(serial) if serial else '').startswith('4')

    @api.model
    def _has_no_number_yet(self, hw_version, serial):
        """Whether a module that answered on the network has no serial number yet.

        The 100.2 gets its number at the factory. Until then every such module
        says 0, so nothing tells one from another, and it reports to no server.
        A 100.1 makes its number from its network address and never says 0. The
        10.3 and the 50.1 are taken at their word, as before.
        """
        return hw_version in MODULES_LIKE_100_1 and str(serial).strip() == '0'

    @api.model
    def _says_it_has_no_number_yet(self, config):
        """The same, from /config.json. A firmware that does not say whether the
        number was issued has the number it says."""
        return config.get('serial_issued') == 0

    @api.model
    def _what_a_missing_number_means(self):
        return self.env._(
            'This module has no serial number yet. It gets one at the factory, and until then it sends nothing '
            'to Odoo. Contact the supplier of the module.')

    def _line_rests(self):
        """The module said lately that the line to its controllers is in use."""
        self.ensure_one()
        until = self.sudo().line_taken_until
        return bool(until) and until > fields.Datetime.now()

    def in_cmd_execution(self):
        return self.env['hr.rfid.command'].search_count([
            ('webstack_id', 'in', self.mapped('id')),
            ('status', '=', 'Process')
        ]) > 0

    def count_cmds_in(self, seconds=10):
        dt = fields.Datetime.now() - relativedelta(seconds=seconds)
        return self.env['hr.rfid.command'].with_user(
            SUPERUSER_ID).search_count([
            ('webstack_id', 'in', self.ids),
            ('ex_timestamp', '>', dt)
        ])

    def is_limit_executed_cmd_reached(self):
        """
        Check if the limit of executed commands has been reached.

        :return: True if the limit is reached, False otherwise
        """
        return self.count_cmds_in(
            polimex.MAX_DIRECT_EXECUTE_TIME) > polimex.MAX_DIRECT_EXECUTE or self.in_cmd_execution()

    def get_ws_time(self, post_data: dict):
        """
        :param post_data: A dictionary containing 'date' and 'time' as keys, with their corresponding values.
        :return: A datetime object representing the time retrieved from the web service.

        This method takes in a dictionary of post_data, containing the date and time retrieved from the web service.
        It ensures that there is only one record in the current model instance.
        The 'date' and 'time' values are combined into a string 't', with a format fix for the WiFi module.
        The 't' string is then converted into a datetime object 'ws_time' using the self.time_format specified in the model.
        It is turned into UTC by the clock of its own day, not of today (_utc_of_the_clock).
        If 't' cannot be converted into a datetime object, a BadTimeException is raised.
        The resulting 'ws_time' is returned.
        """
        self.ensure_one()
        t = f"{post_data['date']} {post_data['time']}"
        t = t.replace('-', '.')  # fix for WiFi module format
        try:
            # _logger.info('------------------------t=%s, format=%s', t, self.time_format)
            ws_time = datetime.strptime(t, self.time_format)
            ws_time = self._utc_of_the_clock(ws_time)
            # _logger.info('------------------------ws_time=%s',ws_time)
        except ValueError:
            raise BadTimeException
        return ws_time

    def get_ws_time_str(self, post_data: dict):
        self.ensure_one()
        return self.get_ws_time(post_data).strftime('%Y-%m-%d %H:%M:%S')

    def _time_of_report(self, event: dict, controller=None):
        """When it happened, or now if the clock of the controller is wrong.

        :param controller: write in its system events that its clock is wrong
        """
        try:
            return self.get_ws_time_str(event)
        except BadTimeException:
            if controller:
                controller._report_a_wrong_clock(event)
            return fields.Datetime.now()

    def _hand_over(self, command, status_code):
        """The reply that carries this command to the module.

        One that cannot be put together (a field its bytes need is empty) is
        closed. The report it would have answered was handled, and must not be
        undone and refused because of a command that has nothing to do with it.
        """
        try:
            with self.env.cr.savepoint():
                return command.send_command(status_code)
        except polimex.RUN_AGAIN_ERRORS:
            raise
        except Exception:
            _logger.exception(
                'Command %s of module %s cannot be put together and is closed.',
                command.id, self.serial)
            command._close_unanswered(polimex.ERROR_NOT_BUILT)
            return {'status': status_code}

    def _retry_command(self, status_code, cmd, event=None, error=polimex.ERROR_NO_ANSWER):
        """A command went without an answer: hand it over again, or give it up.

        Reached two ways: the module says the controller stayed silent (e=20)
        or its answer came damaged (e=22), or the command has outlived the time a module needs to answer
        (check_for_unsent_cmd). Given up, it is closed with its reason
        (hr.rfid.command._close_unanswered) and the queue moves on in the same
        reply.

        :param error: the reason recorded if this is the end of the command
        """
        if not cmd._may_be_sent_again():
            cmd._close_unanswered(error)
            return self.check_for_unsent_cmd(status_code, event)

        cmd.retries = cmd.retries + 1
        if cmd._gives_way_to_an_emergency():
            return self.check_for_unsent_cmd(status_code, event)

        if event is not None:
            event.command_id = cmd
        return self._hand_over(cmd, status_code)

    def _reply_with_command(self, command, status_code):
        """Answer the module's report with this command - if it is free to take it.

        Some reports are answered with a command of their own: a controller
        that has just powered up gets the clock, an unknown one is asked what
        it is, a door left open has its state read. While another command is
        still out, a second one handed over next to it could not be told apart
        when the answers come back (they are matched by controller and kind of
        command), and the first would be sent again in its place. So it then
        waits its turn in the queue like any other, and behind an emergency.

        A command that is no longer waiting was already delivered straight to
        the module on the way here (hr.rfid.ctrl._base_command, for a module
        Odoo can reach) and must not go out a second time.
        """
        self.ensure_one()
        if command.status == 'Wait' and not self.in_cmd_execution() and not command._held_by_the_line() \
                and not command.sudo()._next_about_an_emergency(self):
            return self._hand_over(command, status_code)
        return self.check_for_unsent_cmd(status_code)

    @api.private
    def check_for_unsent_cmd(self, status_code, event=None):
        """What goes back to a module that has just reported: a command, or nothing.

        One command is out at a time. While the module may still be carrying it
        out (hr.rfid.command._is_still_awaited) nothing else is handed over and
        it is not sent again - a module flushing a backlog of events reports
        many times a second, and each of those reports used to resend the same
        command and count as a failed attempt. Once it has clearly gone
        unanswered it is sent again or given up, and the next one in the queue
        (hr.rfid.command._next_waiting) takes its place.

        :param status_code: what the module is told about its own report
        :param event: the passage this reply answers, linked to the command
        :return: {'status': ..} with 'cmd' when a command goes out
        """
        self.ensure_one()

        # Websocket event-batch seam: over WS a queued command is delivered as
        # its own hr_rfid.cmd publish (create-publish / sync-on-connect /
        # re-publish cron), NOT piggybacked per event. Without this guard,
        # EACH event in a batch would re-enter here, flip/retry the same
        # pending command and burn its retry budget to a false silent Failure
        # (the batch is one transaction - the device cannot answer between
        # events). The handler runs the piggyback for at most the first event
        # of a batch (ws_skip_piggyback set once a command was captured).
        if self.env.context.get('ws_skip_piggyback'):
            return {'status': status_code}

        commands_env = self.env['hr.rfid.command'].sudo()
        out = commands_env.search([
            ('webstack_id', '=', self.id),
            ('status', '=', 'Process'),
        ], order='id asc')

        # Normally one. More than one is what an answer bound to a moment
        # leaves behind when its own reply never came (a door release the
        # controller asked for), next to a queued command.
        # One command out at a time: while the module may still be working on
        # any of them, nothing else goes out - not even a retry of an older one.
        if any(command._is_still_awaited() for command in out):
            return {'status': status_code}

        overdue = commands_env
        for command in out:
            if command._may_be_sent_again():
                overdue |= command
            else:
                command._close_unanswered()
        if overdue:
            return self._retry_command(status_code, overdue[0], event)

        command_id = commands_env._next_waiting(self)

        if not command_id:
            return {'status': status_code}

        if event is not None:
            event.command_id = command_id.id
        return self._hand_over(command_id, status_code)

    def report_sys_ev(self, description, post_data=None, controller_id=None, sys_ev_dict: dict = None):
        '''
        Create System event
        Dict = {
            'webstack_id': id,                  * auto
            'controller_id': id,                * auto
            'door_id': id,
            'alarm_line_id': id,
            'timestamp': timestamp,             * auto
            'event_action': a key of action_selection (hr.rfid.event.system),
            'error_description': str,
            'input_js': str Input JSON
        }
        '''

        def get_timestamp(data: dict):
            if isinstance(data, dict) and 'event' in data:
                return self._time_of_report(data['event'])
            return fields.Datetime.now()

        self.ensure_one()
        sys_ev_env = self.env['hr.rfid.event.system'].sudo()
        if sys_ev_dict:
            if controller_id:
                sys_ev_dict['controller_id'] = controller_id.id
            sys_ev_dict['webstack_id'] = self.id
            if not 'timestamp' in sys_ev_dict:
                sys_ev_dict['timestamp'] = get_timestamp(post_data)
            if not 'input_js' in sys_ev_dict:
                sys_ev_dict['input_js'] = json.dumps(post_data)
            if not 'error_description' in sys_ev_dict:
                sys_ev_dict['error_description'] = description
            return sys_ev_env.create(sys_ev_dict)
        sys_ev = {
            'webstack_id': self.id,
            'error_description': description,
            'input_js': json.dumps(post_data),
        }

        if isinstance(post_data, dict) and 'event' in post_data:
            sys_ev['timestamp'] = get_timestamp(post_data)
            sys_ev['event_action'] = str(post_data['event']['event_n'])
        else:
            sys_ev['timestamp'] = fields.Datetime.now()

        if controller_id is not None:
            sys_ev['controller_id'] = controller_id.id

        return sys_ev_env.create(sys_ev)
        # sys_ev_env.refresh_views()

    def _report_a_refusal(self, reason, post_data):
        """Write down that a report of this module was not accepted, and why.

        A refused module goes on reporting, every minute or more often: the same
        reason within a few minutes is the same row, whatever the report was.

        :param reason: 'key' - it showed another key; 'inactive' - it is
                       switched off here
        """
        # In one language, whoever asks: the text is what makes it the same row.
        told = self._bc_in_company_lang()
        said = {
            'key': told.env._('Webstack key and key in json did not match'),
            'inactive': told.env._('Webstack is not active'),
        }[reason]
        # Now, and not when a passage it hands over happened.
        return told.with_context(rfid_any_payload=True)._bc_tell(
            said, post_data, timestamp=fields.Datetime.now())

    @api.private
    def parse_heartbeat(self, post_data: dict):
        self.ensure_one()
        # Write the firmware version only when it actually changed. The value is
        # the same string on every heartbeat, but the assignment still goes
        # through Field.__set__ -> write() (odoo/orm/fields.py), so an
        # unconditional write broadcasts a dashboard refresh once per module per
        # heartbeat - measured at 92% of all the bus traffic this module set
        # produces. A firmware CHANGE is genuine news and still notifies.
        # Compare like with like: the field truncates at its size, so an
        # untruncated payload would never equal the stored value and the guard
        # would silently degrade back into a write on every heartbeat.
        # The version comes as text, as a number, or not at all: the oldest
        # modules send no "FW" in their heartbeat. A heartbeat without it is
        # still a heartbeat, and what is known of the module stays as it is.
        reported = post_data.get('FW')
        if reported not in (None, ''):
            version = str(reported)[:self._fields['version'].size]
            if self.version != version:
                self.version = version
        # New firmware reports the controllers it currently detects on the bus in
        # the heartbeat. Pre-provision any we don't have locally yet so their
        # setup (F0) is queued proactively, before their first event, instead of
        # being onboarded lazily on that event. The queued F0 is delivered by the
        # check_for_unsent_cmd(200) below - no explicit send (see the method doc).
        self._provision_detected_controllers(post_data.get('controllers'))
        self._ws_note_refused_address(post_data.get('ws_refused'))
        self._note_no_password(post_data.get('health'))
        self._take_health_from_heartbeat(post_data)
        return self.check_for_unsent_cmd(200)

    def _provision_detected_controllers(self, detected_ids):
        """Onboard controllers the module reports as detected in its heartbeat
        (the ``controllers`` array) but that we do not have locally yet.

        Mirrors the manual discovery path :meth:`get_controllers` and the lazy
        event-path onboarding (``controllers/main.py`` ``_parse_event``), minus
        the inline command fire: create the ``hr.rfid.ctrl`` record and call
        :meth:`~odoo.addons.hr_rfid.models.hr_rfid_ctrl.HrRfidController.read_controller_information_cmd`
        to QUEUE the F0 (read information). We deliberately do NOT ``send_command``
        it - the ``check_for_unsent_cmd(200)`` that :meth:`parse_heartbeat` returns
        drains the queued F0 into the heartbeat response naturally.

        Add-only: a controller that drops out of the array is never removed (it
        may be temporarily offline yet still configured). No-op on old firmware
        that sends no ``controllers`` key. Works behind NAT because the heartbeat
        is module -> server (unlike :meth:`get_controllers`, which polls the
        module and cannot reach a NAT-ed webstack).

        :param detected_ids: list of RS-485 controller IDs from the heartbeat,
            or ``None``/empty on firmware that does not report them.
        """
        self.ensure_one()
        # Present only in new-firmware heartbeats; old firmware omits the key
        # entirely (post_data.get(...) -> None). Be strict about the shape so a
        # missing or malformed field can never break heartbeat command delivery.
        if not detected_ids or not isinstance(detected_ids, (list, tuple)):
            return
        if len(detected_ids) > MAX_DETECTED_CONTROLLERS:
            # A real bus never has this many - treat an oversized list as
            # malformed/hostile and skip it rather than mass-creating records.
            _logger.warning(
                "Webstack %s reported %d controllers in its heartbeat "
                "(hardware max %d); ignoring the oversized list.",
                self.name, len(detected_ids), MAX_DETECTED_CONTROLLERS)
            return
        known_ids = set(self.controllers.mapped('ctrl_id'))
        for ctrl_id in detected_ids:
            # Accept only a real, non-zero integer ID. 0 is the broadcast /
            # no-controller address (same guard the event path applies to
            # post_data['event']['id']); bool is an int subclass so exclude it.
            # Anything else in a stray payload is silently skipped.
            if not isinstance(ctrl_id, int) or isinstance(ctrl_id, bool) or not ctrl_id:
                continue
            if ctrl_id in known_ids:
                continue
            # Pre-provisioning is purely opportunistic: if it fails, the
            # controller is still onboarded lazily on its first event
            # (controllers/main.py::_parse_event). Keep each one strictly
            # best-effort inside a savepoint so one bad entry can never abort the
            # heartbeat's primary job - delivering queued commands via the
            # check_for_unsent_cmd(200) that parse_heartbeat returns. A savepoint
            # is required so a DB-level error does not leave the cursor aborted.
            try:
                with self.env.cr.savepoint():
                    self._add_controller_at(ctrl_id)
            except polimex.RUN_AGAIN_ERRORS:
                # Another report of this module was being handled at the same
                # moment. Odoo runs this one again, and it will then see the
                # controller if the other one has added it.
                raise
            except Exception:
                _logger.warning(
                    "Webstack %s: could not pre-provision controller %s from the "
                    "heartbeat; it will be onboarded on its first event instead.",
                    self.name, ctrl_id, exc_info=True)
                continue
            known_ids.add(ctrl_id)

    @api.private
    def parse_response(self, post_data: dict, direct_cmd=False, command=None):
        """
        :param post_data: A dictionary containing the response data received from a request.
        :param direct_cmd: A boolean indicating whether the command was sent directly or not.
        :param command: Optional pre-matched command record (the websocket
            path correlates by command id - SPEC §5.4 ``cid``); when omitted
            the command is looked up by (controller, cmd) exactly as before.
        :return: None

        This method parses the response received from a controller and performs actions based on the command type and response data. It updates the status and response fields of the corresponding command record. If the response indicates an error, it handles the error accordingly. It also updates various fields of the controller based on the response data for different command types.
        """
        self.ensure_one()
        command_env = self.env['hr.rfid.command'].with_user(SUPERUSER_ID)
        response = post_data['response']
        controller = self.controllers.filtered(lambda c: c.ctrl_id == response.get('id', -1)).with_context(
            no_output=True)
        if not controller and response.get('e'):
            # A module that did not take the command answers for itself, with
            # no controller in it (id 255, command FF). It is about what it was
            # given last: with something else still out, it takes no more.
            if command is None and str(response['e']) in (*polimex.ERRORS_LINE_TAKEN, polimex.ERROR_NO_ROOM):
                command = command_env.search([
                    ('webstack_id', '=', self.id), ('status', '=', 'Process')], order='id desc', limit=1) or None
            if command:
                controller = command.controller_id.with_context(no_output=True)
        if not controller:
            self.report_sys_ev(_('Module sent us a response from a controller that does not exist'),
                               post_data=post_data)
            return not direct_cmd and self.check_for_unsent_cmd(200)

        if command is None:
            command = command_env.search([('webstack_id', '=', self.id),
                                          ('controller_id', '=', controller.id),
                                          ('status', '=', 'Process'),
                                          ('cmd', '=', response['c']), ], limit=1)

            if len(command) == 0 and response['c'] == 'DB':
                command = command_env.search([('webstack_id', '=', self.id),
                                              ('controller_id', '=', controller.id),
                                              ('status', '=', 'Process'),
                                              ('cmd', '=', 'DB2'), ], limit=1)

            if not command and response['e'] and response['c'] == ANSWER_WITHOUT_A_COMMAND:
                # Nothing was heard from the controller, and the answer does not
                # say to what. Taken for an answer to nothing, it would hold
                # back the commands of every other controller of the module.
                # Two may be out (a door answered at once, next to one of the
                # queue): it is about the one that went out first.
                command = command_env.search([
                    ('webstack_id', '=', self.id), ('controller_id', '=', controller.id),
                    ('status', '=', 'Process')], order='sent_at, id', limit=1)

        if len(command) == 0:
            controller.report_sys_ev(_('Controller sent us a response to a command we never sent'))
            return {'status': 200}

        error = str(response['e'])
        if command._finds_the_line_taken(error):
            command._wait_for_the_line(error, post_data)
            return not direct_cmd and self.check_for_unsent_cmd(200)
        if self.line_taken_until and error != polimex.ERROR_NO_ROOM and not direct_cmd:
            # Not on a call of ours: a conflict on the module's row would have
            # the request run again, and the door opened a second time. The
            # rest ends by itself within the minute.
            self.sudo().line_taken_until = False

        if command._brought_no_data(response):
            command._read_again_under_a_new_number(post_data)
            return not direct_cmd and self.check_for_unsent_cmd(200)

        # controller not response!
        if response['e'] != 0:
            unheard = error in (polimex.ERROR_CONTROLLER_SILENT, polimex.ERROR_ANSWER_DAMAGED)
            if unheard and not direct_cmd:
                return self._retry_command(200, command, error=error)
            if (unheard or error == polimex.ERROR_NO_ROOM) and command._may_be_sent_again():
                # Back to wait its turn instead of Failure.
                # e=24: device command buffer momentarily full (NO_QUADRANT -
                # the module stages at most 4 commands; INTEROP 2026-07-13),
                # transient by contract.
                # e=20 on this path: the controller stayed silent (e=22: its
                # answer came damaged) to a command that was delivered on its
                # own (the real-time channel, or a module Odoo reaches). No reply of ours carries a command
                # there, so handing it over again in place would only mark it
                # sent, and the queue would wait for an answer to nothing.
                # The websocket chain (_ws_publish_next_command), the
                # republish cron or the module's next report delivers it.
                # A command that goes out once (an answer of the moment) or
                # has used its attempts falls through and is closed.
                command.write({
                    'status': 'Wait',
                    'retries': command.retries + 1,
                    'response': json.dumps(post_data),
                })
                return not direct_cmd and self.check_for_unsent_cmd(200)
            if unheard:
                command._close_unanswered(error)
                return False
            command.write({
                'status': 'Failure',
                'error': error,
                'ex_timestamp': fields.Datetime.now(),
                'response': json.dumps(post_data),
            })
            if error == polimex.ERROR_NO_ROOM:
                command._say_the_moment_passed()
            command._explain_a_refused_card_schedule()
            if command.cmd == 'D9':
                controller._io_rows_were_refused(command)
            return not direct_cmd and self.check_for_unsent_cmd(200)

        command.write({
            'status': 'Success',
            'ex_timestamp': fields.Datetime.now(),
            'response': json.dumps(post_data),
        })

        if response['c'] == 'F0':
            # May remove the controller, and this command with it.
            command.parse_f0_response(post_data=post_data)
        if response['c'] == 'DC' and command._erases_the_cards():
            controller._cards_were_erased(command)

        if response['c'] == 'F2':
            if len(response['d']) == 10:  # card counter only
                controller._cards_were_counted(polimex.bytes_to_num(response['d'], 0, 5))
                if controller.is_temperature_ctrl():
                    controller.read_cards_cmd(position=1, count=controller.cards_count)
            else:  # card list
                if controller.is_temperature_ctrl():
                    sensors = []
                    for block in [response['d'][i * 36:i * 36 + 36] for i in range(0, len(response['d']) // 36)]:
                        barray = polimex.str_hex_to_array(block)
                        sensor_uid = ''.join([f'{c:x}' for c in barray[0:16]])
                        sensor_id = barray[16]
                        sensor_flag = barray[17]
                        # controller.update_th(0, {
                        #     't': temperature,
                        #     'h': humidity,
                        # })
                        th_id = controller.sensor_ids.filtered(lambda s: s.uid == sensor_uid)
                        if not th_id:
                            self.env['hr.rfid.ctrl.th'].create({
                                'name': _('External Sensor %s connected to %s') % (
                                    len(controller.with_context(active_test=False).sensor_ids),
                                    controller.name
                                ),
                                'uid': sensor_uid,
                                'internal_number': sensor_id,
                                'active': sensor_flag == 1,
                                'controller_id': controller.id,
                                'sensor_number': len(controller.with_context(active_test=False).sensor_ids),
                            })
                        # if not th_id:
                        #     controller.write({
                        #         'sensor_ids': [(0, 0, {
                        #             'name': _('External Sensor {} on {}').format(len(controller.sensor_ids),
                        #                                                          controller.name),
                        #             'uid': sensor_uid,
                        #             'internal_number': sensor_id,
                        #             'active': sensor_flag == 1,
                        #             'controller_id': controller.id,
                        #             'sensor_number': len(controller.sensor_ids),
                        #         })]
                        #     })
                    pass
                else:
                    pass
        if response['c'] == 'F6':
            data = response['d']
            readers = [None, None, None, None]
            for it in controller.reader_ids:
                readers[it.number - 1] = it
            for i in range(4):
                if readers[i] is not None:
                    vals = {'no_d6_cmd': True}
                    schedule_setting = data[i * 6 + 2:i * 6 + 6]
                    if len(schedule_setting) == 4:
                        vals['schedule_setting'] = schedule_setting
                    # A mode chosen in Odoo while the schedule setting was
                    # not known yet stays: it is sent below, not replaced.
                    if not readers[i].mode_waits_to_be_sent:
                        vals['mode'] = str(data[i * 6:i * 6 + 2])
                    readers[i].write(vals)
            waiting = controller.reader_ids.filtered('mode_waits_to_be_sent')
            if waiting and all(controller.reader_ids.mapped('schedule_setting')):
                controller._send_readers_mode()
        if response['c'] == 'D9':
            controller._io_rows_were_written(command)
        if response['c'] == 'F9':
            if command.cmd_data != '00':  # receiving single line from IOTable
                line = int(command.cmd_data, 16)
                controller.change_io_table(
                    new_io_table=response['d'] if command.alarm_delays_asked
                    else controller._with_rows_still_waiting(response['d'], line),
                    line=line, no_command=True)
                if command.alarm_delays_asked:
                    controller._write_alarm_delays(command)
            else:
                controller.write({
                    'io_table': controller._with_rows_still_waiting(response['d'])
                })
        if response['c'] == 'FB':
            byte_data = bytes.fromhex(response['d'] or '')
            input_masks = polimex.input_masks_from_bytes(byte_data)
            if not controller._inputs_can_be_written():
                # A change made before anything was known of the inputs is not
                # newer than the answer, it waits for it.
                controller._hold_back_inputs()
            if controller.another_one_answers:
                # These are the inputs of the one that answers in its place.
                controller._ask_for_the_inputs()
            elif len(byte_data) * polimex.INPUTS_IN_A_MASK_BYTE < min(
                    controller.inputs, polimex.INPUT_MASK_BYTES * polimex.INPUTS_IN_A_MASK_BYTE):
                # Nothing is said of the last inputs: they stay not known, and
                # the screen says so.
                _logger.warning(
                    'Controller %s answered with %d bytes for its %d inputs: not taken.',
                    controller.id, len(byte_data), controller.inputs)
            # Changed after the reading was asked: this is the state before it.
            elif not command_env.search_count([
                ('controller_id', '=', controller.id), ('cmd', '=', 'DD'),
                ('status', 'in', ('Wait', 'Process')), ('id', '>', command.id),
            ], limit=1):
                controller.process_input_masks(input_masks, output_relay_mask=byte_data[2:])
        if response['c'] == 'FC':
            # One byte of flags: bit 0 checks the pair of readers of door 1,
            # bit 1 the pair of door 2 - the same numbers the door's own
            # setting writes with DE. Reading the controller's state is not a
            # change of it, so no command goes back.
            apb_flags = bytes.fromhex(response['d'] or '')
            if apb_flags:
                for door in controller.door_ids.with_context(no_hardware_commands=True):
                    door.apb_mode = (
                        door.number in (1, 2)
                        and len(door.reader_ids) > 1
                        and bool(apb_flags[0] & door.number)
                    )
        # Read time schedules for outputs. A change still on its way is newer.
        if response['c'] == 'FF' and not command_env.search_count([
            ('controller_id', '=', controller.id), ('cmd', '=', 'DF'),
            ('status', 'in', ('Wait', 'Process')),
        ], limit=1):
            byte_data = bytes.fromhex(response['d'])
            company = self.company_id
            rows = {row.output_number: row for row in controller.output_ts_ids}
            for out in range(controller._outputs_with_schedule()):
                if not byte_data[out] & 0x0F and out + 1 in rows:
                    # It goes by no schedule there.
                    controller.with_context(from_controller=True).write({
                        'output_ts_ids': [Command.delete(rows[out + 1].id)]})
                if (byte_data[out] & 0x0F) > 0:
                    # Every company has its own schedule with this number.
                    ts_id = self.env['hr.rfid.time.schedule'].search([
                        ('number', '=', byte_data[out] & 0x0F),
                        ('company_id', 'in', (company.id, False)),
                    ]).sorted(lambda ts: not ts.company_id)[:1]
                    if not ts_id:
                        _logger.error(
                            'Time schedule with number %d not found for company %s',
                            byte_data[out] & 0x0F, company.name)
                        controller.report_sys_ev(self.env._(
                            'Output %(output)d of the controller works by time schedule number %(number)d, and there '
                            'is none with this number in Odoo. Create it, or decide on another one, and choose it for '
                            'the output in the form of the controller.',
                            output=out + 1, number=byte_data[out] & 0x0F))
                        continue
                    row = rows.get(out + 1)
                    values = {'output_number': out + 1, 'time_schedule_id': ts_id.id}
                    controller.with_context(from_controller=True).write({
                        'output_ts_ids': [
                            Command.update(row.id, values) if row else Command.create(values)]
                    })

        if response['c'] == 'B0':
            # Read "cmd":{"id":31,"c":"B0","d":"01"}} - {"c":"B0","d":"01000000","e":0,"id":31}
            # Write "cmd":{"id":5,"c":"B0","d":"00010100"}} - {"c":"B0","d":"00","e":0,"id":5}
            # A change still on its way is newer than what was read.
            if int(response['d'][0:2]) == 1 and not command_env.search_count([
                ('controller_id', '=', controller.id), ('cmd', '=', 'B0'),
                ('cmd_data', '!=', '01'), ('status', 'in', ('Wait', 'Process')),
            ], limit=1):
                setup = '%02x%02x%02x' % (
                    int(response['d'][2:4], 16),
                    int(response['d'][4:6], 16),
                    int(response['d'][6:8], 16))
                if setup == controller.alarm_lines_setup:
                    controller.update_alarm_lines_setup()
                else:
                    controller.with_context(readed=True).write({'alarm_lines_setup': setup})
        if response['c'] == 'B1':
            if response['d'] != '00':
                # '01 0400 0050 0010'
                high_temp, low_temp, hyst = polimex.read_temperature_limits(response['d'])
                controller.with_context(readed=True).write({
                    'temperature_limits_size': len(response['d']) // 2,
                    'high_temperature': high_temp,
                    'low_temperature': low_temp,
                    'hysteresis': hyst
                })
        if response['c'] == 'B3':
            data = response['d']
            # 0000 0100 0711 0000 0000 0000 000000000000000000000000
            # '5a0000000719000000000000020202020000000000000000' iCON180
            input_states = (int(data[0:2], 16) & 0x7f) + ((int(data[2:4], 16) & 0x7f) << 7)
            output_states = (int(data[4:6], 16) & 0x7f) + ((int(data[6:8], 16) & 0x7f) << 7)
            usys = [int(data[8:10], 16), int(data[10:12], 16)]
            uin = [int(data[12:14], 16), int(data[14:16], 16)]
            temperature = polimex.get_status_temperature(data[16:20])
            humidity = (lambda x: int(x, 10) if x.isdigit() else 0)(data[20:24])
            Z1 = int(data[24:26], 16)
            Z2 = int(data[26:28], 16)
            Z3 = int(data[28:30], 16)
            Z4 = int(data[30:32], 16)

            TOS = int(data[32:34], 16) * 10000 \
                  + int(data[34:36], 16) * 1000 \
                  + int(data[36:38], 16) * 100 \
                  + int(data[38:40], 16) * 10 \
                  + int(data[40:42], 16)

            hotel = [int(data[42:44], 16), int(data[44:46], 16), int(data[46:48], 16)]

            humidity /= 10

            sys_voltage = ((usys[0] & 0xF0) >> 4) * 1000
            sys_voltage += (usys[0] & 0x0F) * 100
            sys_voltage += ((usys[1] & 0xF0) >> 4) * 10
            sys_voltage += (usys[1] & 0x0F)
            sys_voltage = (sys_voltage * 8) / 500

            input_voltage = ((uin[0] & 0xF0) >> 4) * 1000
            input_voltage += (uin[0] & 0x0F) * 100
            input_voltage += ((uin[1] & 0xF0) >> 4) * 10
            input_voltage += (uin[1] & 0x0F)
            input_voltage = (input_voltage * 8) / 500

            # The status poll runs every 5 minutes for the lifetime of the
            # installation. Its analog readings (voltages) differ on every read
            # and are declared telemetry, but the state it carries alongside -
            # inputs, outputs, alarm zones - is exactly what a monitoring
            # dispatcher watches. Write only what CHANGED, so an uneventful poll
            # carries telemetry alone and stays off the bus, while a real state
            # change still announces itself immediately.
            state = {
                'input_states': input_states,
                'output_states': output_states,
                'alarm_line_states': "{:02x}".format(Z1) + "{:02x}".format(Z2) + "{:02x}".format(Z3) + "{:02x}".format(
                    Z4),
                # Which readers answer right now, not how many there are: 0 is a
                # broken line. A hotel controller stays one until F0 reports
                # another device in its place.
                'hotel_readers': hotel[0] or controller.hotel_readers,
                # A reader that stopped answering keeps the mark of its card.
                'hotel_readers_card_presence': hotel[1] & hotel[0],
                'hotel_readers_buttons_pressed': hotel[2],
                'read_b3_cmd': bool(controller.read_b3_cmd or temperature != 0 or humidity != 0
                                    or controller.enabled_alarm_lines()),
            }
            telemetry = {'system_voltage': sys_voltage, 'input_voltage': input_voltage}
            emergency_on_its_way = controller._emergency_on_its_way()
            if emergency_on_its_way:
                # Read before it is switched: shown is what was asked for.
                bit = 1 << (polimex.EMERGENCY_FROM_ODOO_INPUT - 1)
                state['input_states'] = input_states & ~bit | controller.input_states & bit
            else:
                state['emergency_not_confirmed'] = False
            changed = {name: value for name, value in state.items() if controller[name] != value}
            controller.write({**changed, **telemetry})
            if not emergency_on_its_way:
                controller._settle_the_emergency(command)
            if temperature != 0 or humidity != 0:
                controller.update_th(sensor_number=0, data_dict={
                    't': temperature,
                    'h': humidity,
                })
        # A relay controller's DB is not "output N to state S": it is 0x1F
        # (reader and relay mask), 0x40, the answer to a card it asked about
        # (event 64), or its emergency - and it answers with no data.
        if response['c'] == 'DB' and command._is_emergency():
            controller._emergency_was_switched(command)
        elif response['c'] == 'DB' and not controller.is_relay_ctrl():
            # Which output, which way and for how long is what the command said:
            # the answer has no time, and an iCON130 mixes the other two in it
            # (11 is output 1, switched on).
            told = command.cmd_data or response['d']
            out_num, out_state = int(told[:2], 16), int(told[2:4], 16)
            if out_num == polimex.EMERGENCY_OUTPUT:
                controller._update_input_state(polimex.EMERGENCY_FROM_ODOO_INPUT, out_state)
            else:
                controller._output_was_switched(out_num, out_state, int(told[4:6] or '0', 16))

        return not direct_cmd and self.check_for_unsent_cmd(200)
