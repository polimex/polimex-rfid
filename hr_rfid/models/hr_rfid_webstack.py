# -*- coding: utf-8 -*-
from dateutil.relativedelta import relativedelta

from odoo.addons.hr_rfid.controllers import polimex
from odoo import api, fields, models, exceptions, _, SUPERUSER_ID, tools, Command
from odoo.tools.misc import get_lang
from datetime import datetime, timedelta
import socket
import http.client
import requests
import json
import base64
import pytz

import logging

_logger = logging.getLogger(__name__)

# put POSIX 'Etc/*' entries at the end to avoid confusing users - see bug 1086728
_tzs = [(tz, tz) for tz in sorted(pytz.all_timezones, key=lambda tz: tz if not tz.startswith('Etc/') else '_')]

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

# No connection to the module was made: it is switched off or on another address.
# What `requests` raises is not Python's own ConnectionError.
NO_CONNECTION = (ConnectionError, requests.exceptions.ConnectionError)

# A module that refuses a command is asked again by the next one.
REFUSED_COMMAND_REPEATS_WITHIN_S = 3600


class LoginRefused(exceptions.ValidationError):
    """The module did nothing: the password Odoo has for it is missing or wrong."""

    # The screen shows it as it shows any other message to a person.
    context = {'exception_class': 'odoo.exceptions.ValidationError'}


# The modules with the pages and the reports of the iCON1XX 100.1. The 100.2 is
# the newer one of the same family (its firmware session tried both pages of the
# set up and the restart on the board, 26.12.2026).
MODULES_LIKE_100_1 = ('100.1', '100.2')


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


def _tz_get(self):
    return _tzs


class BadTimeException(Exception):
    pass


class HrRfidWebstack(models.Model):
    _name = 'hr.rfid.webstack'
    _inherit = ['mail.activity.mixin', 'mail.thread', 'balloon.mixin']
    _description = 'Module'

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
    tz = fields.Selection(
        _tz_get,
        string='Timezone',
        default=lambda self: self._context.get('tz'),
        help='Select the timezone where this module is physically located. This ensures accurate time synchronization between the module and Odoo for access logs and schedules.',
    )

    tz_offset = fields.Char(
        string='Timezone offset',
        compute='_compute_tz_offset',
        help='Automatically calculated timezone offset from UTC (e.g., +0200 for UTC+2). Used internally for time synchronization.',
    )
    time_format = fields.Char(
        compute='_compute_time_format',
        help='Time format used by this module based on its hardware version. Automatically determined.',
    )

    serial = fields.Char(
        string='Serial number',
        help='Unique 6-digit serial number printed on the module hardware. This is automatically detected when the module connects to Odoo. Contact support if you need to register a new module.',
        size=6,
        index=True,
        readonly=True,
    )

    key = fields.Char(
        string='Key',
        size=4,
        index=True,
        default='0000',
        help='4-digit security key for module authentication. Change this from the default "0000" to secure your module. The module must have the same key configured.',
        tracking=True,
    )

    active = fields.Boolean(
        string='Active',
        help='Enable this to allow the module to communicate with Odoo. When disabled, the module will not be able to send events or receive commands. Useful for maintenance or troubleshooting.',
        default=False,
        tracking=True,
    )

    version = fields.Char(
        string='Version',
        help='Firmware version running on the module. This is automatically detected. Contact support if an update is needed.',
        size=6,
    )

    hw_version = fields.Char(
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

    last_ip = fields.Char(
        string='Last IP',
        help='The IP address the module last connected from. For modules behind NAT, this is the public IP. For direct connection modules, this is used to send commands.',
        size=26,
    )

    updated_at = fields.Datetime(
        string='Last Update',
        help='Last time this module communicated with Odoo. If this is more than 10 minutes ago, the module may be offline or experiencing connection issues.',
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
        help='Username for accessing the module\'s web interface. Use "admin" for full access or "SDK" for API access only. Must match the username configured in the module.',
        default='admin',
    )

    module_password = fields.Char(
        string='Module Password',
        help='Password for the module\'s web interface. Must match the password configured in the module. Required for direct connection and module configuration.',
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

    last_update = fields.Boolean(
        string='Contacted in last 10 min',
        compute='_compute_last_update',
        store=True,
        help='Indicates if the module has communicated with Odoo in the last 10 minutes. Used to determine if the module is currently online and functioning.',
    )

    commands_count = fields.Char(
        string='Commands count',
        compute='_compute_counts',
        help='Total number of commands sent to this module. Includes pending, successful, and failed commands.',
    )
    system_event_count = fields.Char(
        string='System Events count',
        compute='_compute_counts',
        help='Total number of system events logged by this module. Includes errors, warnings, and diagnostic information.',
    )
    controllers_count = fields.Char(
        string='Controllers count',
        compute='_compute_counts',
        help='Number of controllers currently connected to this module. Each controller manages doors and readers.',
    )

    _sql_constraints = [('rfid_webstack_serial_unique', 'unique(serial)',
                         'Serial number for Module must be unique!')]

    @api.model
    def _notify_inactive(self):
        """
        Notify Inactive

        Notify all records that are inactive and have not been updated within the last 24 hours by creating a todo activity for each record.

        :return: None
        """
        todo_activity_type = self.env.ref('mail.mail_activity_data_todo')

        # Get all records of the model
        all_records = self.search([
            ('active', '=', True),
            ('updated_at', '<', fields.Datetime.now() - relativedelta(days=1)),
        ])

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

    @api.depends('hw_version')
    def _compute_time_format(self):
        for ws in self:
            if (ws.hw_version and ws.hw_version in (*MODULES_LIKE_100_1, '50.1')) or (ws.version and float(ws.version) > 1.40):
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

    @api.depends('updated_at')
    def _compute_last_update(self):
        for r in self:
            if not r.updated_at:
                r.last_update = False
                continue
            ten_min_delay = fields.Datetime.subtract(fields.Datetime.now(), minutes=10)
            r.last_update = r.updated_at > ten_min_delay

    def toggle_ws_active(self):
        for rec in self:
            rec.active = not rec.active

    def action_set_active(self):
        self.active = True

    def action_set_inactive(self):
        self.active = False

    def _get_tz_offset(self):
        self.ensure_one()
        tz_h = int(self.tz_offset[:3], 10)
        tz_m = int(self.tz_offset[3:], 10)
        return timedelta(hours=tz_h, minutes=tz_m)

    def _ask_the_module(self, ask, page, **sent):
        """Send one request, with the login, to a page that may want one.

        :param ask: `requests.get` or `requests.post`
        :raise LoginRefused: the module wants another password
        """
        self.ensure_one()

        def send(user):
            return ask(url=f'http://{self.last_ip}{page}', auth=(user, self.module_password or ''), **sent)

        response = polimex.ask_as_the_right_user(send, page, self.module_username)
        if response.status_code != polimex.LOGIN_REFUSED_HTTP_STATUS:
            return response
        said = {'reason': response.reason, 'code': response.status_code, 'address': self.last_ip}
        if self.behind_nat:
            # Until then the form shows neither the password nor the buttons.
            raise LoginRefused(self.env._(
                'The module refused the password: %(reason)s(%(code)s). On its form in Odoo switch off "Behind NAT" '
                'and write the password set on its own page at http://%(address)s in "Module Password".', **said))
        raise LoginRefused(self.env._(
            'The module refused the password: %(reason)s(%(code)s). Write the password set on its own page '
            'at http://%(address)s in "Module Password" on its form in Odoo.', **said))

    def _read_config(self, timeout):
        """What the module says of itself. This page never wants a login."""
        self.ensure_one()
        response = requests.get(f'http://{self.last_ip}/config.json', timeout=timeout)
        if response.status_code != 200:
            raise exceptions.ValidationError(self.env._('Error response from Webstack. {} ({})').format(
                response.reason, response.status_code))
        return response.json()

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
        return kept

    def _refuses_the_commands(self):
        """Whether the module wants another password for the commands.

        It has two, of `admin` and of `sdk`, and Odoo keeps one. The page that
        is asked only reads. No answer, or any other one, says nothing and goes
        to the log.
        """
        self.ensure_one()
        try:
            status = self._ask_the_module(requests.get, '/sdk/status.json?dev=0', timeout=5).status_code
        except LoginRefused:
            return True
        except requests.exceptions.RequestException as e:
            status = e
        if status != 200:
            _logger.warning('Module %s did not say whether it takes the commands: %s', self.serial, status)
        return False

    @api.model
    def _open_the_modules(self, warning=None):
        """Open the list of the modules, after the warning when there is one."""
        action = self.env['ir.actions.act_window']._for_xml_id('hr_rfid.hr_rfid_webstack_action')
        if not warning:
            return action
        warning['params']['next'] = action
        return warning

    def _open_to_set_it_up(self, refused):
        """The module stays in Odoo: its form opens, with what to do on it.

        :param refused: the LoginRefused with which it was not set up
        """
        self.ensure_one()
        action = self.balloon_warning_sticky(
            title=self.env._('%s was added, but it is not set up yet', self.name),
            message=self.env._(
                '%(why)s Then press "Read controllers" and "Setup module for this odoo".', why=refused))
        action['params']['next'] = self.get_formview_action()
        return action

    def action_set_webstack_settings(self):
        """Set the module up to report here, and say how it went."""
        message, something_is_left, _port_is_taken = self._set_it_up_to_report_here()
        balloon = self.balloon_warning_sticky if something_is_left else self.balloon_success_sticky
        return balloon(title=self.env._('Setup the Module'), message=message)

    def _set_it_up_to_report_here(self):
        """Tell the module to report to this system.

        :return: what to tell the person; whether something is left for them to
                 do; and whether that is, among others, the serial port for
                 controllers: it was left to another device, and controllers
                 connected there are not heard until it is given back to them
        :raise LoginRefused: nothing was set up
        """
        self.ensure_one()
        bad_hosts = ['localhost', '127.0.0.1', '.local']
        odoo_url = str(self.env['ir.config_parameter'].sudo().get_param('web.base.url'))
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
        except LoginRefused:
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
        to_do = []
        if controllers_port_is_taken:
            _logger.warning('Module %s: its serial port for controllers is left to another device', self.serial)
            to_do.append(self.env._(
                'The module is set up for this system, but its serial port for controllers is used by '
                'another device, and it was left so. If controllers are connected to the module, choose '
                'them for that port on the page of the module.'))
        if commands_are_refused:
            to_do.append(self.env._(
                'The module is set up, but it wants a password for the commands, and the one in Odoo is not that '
                'of user sdk. Write the same password for users admin and sdk on the page of the module, and in '
                '"Module Password" on its form in Odoo.'))
        message = ' '.join(to_do) or _(
            'Information sent to the Module. If everything is fine, the Module have to start '
            'communication with this instance. The URL in use is http://%s on port %d.', odoo_url, odoo_port)
        return message, bool(to_do), controllers_port_is_taken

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
                controllers = js['sdk']['devFound']
                if ws.name == f"Module {ws.serial}":
                    ws.name = f"Module {ws.serial} ({js['netConfig']['Host_Name']})"
                if not isinstance(controllers, int):
                    raise exceptions.ValidationError(_('Webstack gave us bad data when requesting /config.json'))

                for dev in range(controllers):
                    response = ws._ask_the_module(requests.get, f'/sdk/status.json?dev={dev}', timeout=5)

                    if response.status_code != 200:
                        raise exceptions.ValidationError(
                            _('Webstack sent us error {}({}) \n'
                              ' while requesting information for controller {}')
                            .format(response.reason, response.status_code, dev))
                    try:
                        ctrl_js = response.json()
                    except Exception as e:
                        _logger.error(str(e))
                        continue
                    if not self.env['hr.rfid.ctrl'].search_count(
                            [('ctrl_id', '=', ctrl_js['dev']['devID']), ('webstack_id', '=', ws.id)]):
                        controller = self.env['hr.rfid.ctrl'].sudo().create([{
                            'name': 'Controller',
                            'ctrl_id': ctrl_js['dev']['devID'],
                            'webstack_id': ws.id,
                        }])
                        controller.read_controller_information_cmd()
            except LoginRefused:
                raise
            except NO_CONNECTION as e:
                raise exceptions.ValidationError(
                    _('Could not connect to the module. \n'
                      "Check if it is turned on or if it's on a different ip:\n") +
                    str(e))
            except KeyError as __:
                message = self.env._('Information returned by the webstack at {} is invalid')
                raise exceptions.ValidationError(message.format(host)) from None
            except polimex.RUN_AGAIN_ERRORS:
                raise
            except Exception as e:
                raise exceptions.ValidationError(_('Unexpected communication error:\n') + str(e))
        if controllers:
            return self.with_context(xml_id='hr_rfid_ctrl_action').return_action_to_open()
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
            user.tz_offset = datetime.now(pytz.timezone(user.tz or 'GMT')).strftime('%z')

    @api.depends('last_ip')
    def _compute_http_link(self):
        for record in self:
            if record.last_ip != '' and record.last_ip is not False:
                link = 'http://' + record.last_ip + '/'
                record.http_link = link
            else:
                record.http_link = ''

    def write(self, vals):
        if 'tz' not in vals:
            return super(HrRfidWebstack, self).write(vals)

        commands_env = self.env['hr.rfid.command']

        for ws in self:
            old_tz = ws.tz
            super(HrRfidWebstack, ws).write(vals)
            new_tz = ws.tz

            if old_tz != new_tz:
                for ctrl in ws.controllers:
                    commands_env.create([{
                        'webstack_id': ctrl.webstack_id.id,
                        'controller_id': ctrl.id,
                        'cmd': 'D7',
                    }])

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
            response = self._in_the_language_of_its_company()._ask_the_module(
                requests.post, '/sdk/cmd.json', json=cmd, timeout=timeout)
            result = None
            if response.status_code == 200:
                result = response.json()
            else:  # response.status_code != 200:
                _logger.error('While trying to send the command to the module, '
                              'it returned code ' + str(response.status_code) + ' with body:\n'
                              + response.content.decode())
                if retry < 3:
                    result = self._execute_direct_cmd(cmd, retry + 1)
                if not result:
                    message = self.env._('While trying to send the command to the module, '
                                         'it returned code {} with body:\n')
                    raise exceptions.ValidationError(
                        message.format(response.status_code) + response.content.decode())
            _logger.info('Direct receiving %s' % str(result))
            return result
        except LoginRefused as refused:
            # Not tried again: the same login is refused the next time too.
            _logger.error('Module %s did not take a command. %s', self.serial, refused)
            self._report_a_refused_command(refused)
        except requests.exceptions.ReadTimeout as __:
            _logger.error(f'Timeout {str(__.args)}')
        # except json.decoder.JSONDecodeError as __:
        #     _logger.error(f'JSON decoder error {str(__.args)} in {}')
        except polimex.RUN_AGAIN_ERRORS:
            raise
        except Exception as e:
            _logger.exception(tools.exception_to_unicode(e))
            # raise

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
            # TODO Direct execution of stored commands
            cmd_response = command_id.webstack_id._execute_direct_cmd({'cmd': command_id.send_command(200)['cmd']})
            if cmd_response:
                command_id.webstack_id.parse_response(cmd_response, direct_cmd=True, command_sent=command_id)
            else:
                command_id.status = 'Wait'
            return cmd_response
        else:
            for ws in self:
                # TODO Store command in model as in execution
                cmd_response = ws._execute_direct_cmd(cmd)
                return cmd_response

    def is_10_3(self):
        """
        Check if the hardware version is '10.3' or the version number is less than 1.40 for all instances of `HrRfidWebstack`.

        :return: True if all instances meet the conditions, False otherwise.
        """
        return all([(ws.hw_version == '10.3') or (float(ws.version) < 1.40) for ws in self])

    def is_50_1(self):
        return all([ws.hw_version == '50.1' for ws in self])

    def is_100_1(self):
        return all([(ws.hw_version in MODULES_LIKE_100_1) and (float(ws.version) > 1.40) for ws in self])

    def _has_the_pages_of_a_100_1(self):
        """Whether the module is set up and restarted at the pages of the 100.1.

        A module that added itself by its first report has not said its kind yet
        (the report does not carry it); then its serial number tells:
        only the modules of this family have one that starts with 4.
        """
        self.ensure_one()
        if self.hw_version:
            return self.hw_version in MODULES_LIKE_100_1
        return (self.serial or '').startswith('4')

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
        An offset is subtracted from 'ws_time' to adjust for the timezone.
        If 't' cannot be converted into a datetime object, a BadTimeException is raised.
        The resulting 'ws_time' is returned.
        """
        self.ensure_one()
        t = f"{post_data['date']} {post_data['time']}"
        t = t.replace('-', '.')  # fix for WiFi module format
        try:
            # _logger.info('------------------------t=%s, format=%s', t, self.time_format)
            ws_time = datetime.strptime(t, self.time_format)
            ws_time -= self._get_tz_offset()
            # _logger.info('------------------------ws_time=%s',ws_time)
        except ValueError:
            raise BadTimeException
        return ws_time

    def get_ws_time_str(self, post_data: dict):
        self.ensure_one()
        return self.get_ws_time(post_data).strftime('%Y-%m-%d %H:%M:%S')

    def _close_undelivered(self, cmd, error=None):
        """Give up a command whose attempts are used up, and say so.

        A change of somebody's access that did not reach the controller must
        not be found only by opening the list of commands. The clock and the
        status are asked again by their schedule and get no line.

        :param error: the code the module gave; None when it never answered
        """
        vals = {'status': 'Failure', 'ex_timestamp': fields.Datetime.now()}
        if error:
            vals['error'] = error
        cmd.write(vals)
        if cmd.cmd in ('D7', 'B3'):
            return
        names = dict(cmd._fields['cmd']._description_selection(self.env))
        what = '%s %s' % (names.get(cmd.cmd, cmd.cmd), cmd.card_number or '')
        cmd.controller_id.report_sys_ev(
            self.env._('No valid answer came to "%(command)s" after %(attempts)s attempts, so it may not have been '
              'carried out. Check the module and the cable between it and the controller.',
              command=what.strip(), attempts=cmd.retries + 1))

    def _hand_over(self, cmd, status_code):
        """The reply that carries a queued command.

        One that cannot be put together is closed: the event it would have
        answered was handled, and must not be refused because of it.
        """
        try:
            with self.env.cr.savepoint():
                return cmd.send_command(status_code)
        except polimex.RUN_AGAIN_ERRORS:
            raise
        except Exception:
            _logger.exception('Command %s of module %s cannot be put together and is closed.', cmd.id, self.serial)
            self._close_undelivered(cmd, '4')
            return {'status': status_code}

    def _retry_command(self, status_code, cmd, event=None, error=None):
        if cmd.retries >= 5:
            self._close_undelivered(cmd, error)
            return self.check_for_unsent_cmd(status_code, event)

        cmd.retries = cmd.retries + 1

        if event is not None:
            event.command_id = cmd
        return self._hand_over(cmd, status_code)

    def check_for_unsent_cmd(self, status_code, event=None):
        """
        :param status_code: The status code of the command to be checked.
        :param event: The corresponding event object. Defaults to None.
        :return: If there are processing commands, it retries the command based on the status code and event.
                 If there are waiting commands, it sends the command based on the status code and event.
                 If there are no commands, it returns the status code.

        """
        self.ensure_one()

        commands_env = self.env['hr.rfid.command'].sudo()
        processing_comm = commands_env.search([
            ('webstack_id', '=', self.id),
            ('status', '=', 'Process'),
        ])

        if len(processing_comm) > 0:
            processing_comm = processing_comm[-1]
            return self._retry_command(status_code, processing_comm, event)

        waiting = [('webstack_id', '=', self.id), ('status', '=', 'Wait')]
        # A door opened or closed from the screen goes before the rest: somebody
        # stands there, and behind the cards of a large change it would open
        # minutes later. Not past an older command about the same output.
        doors = commands_env.search(waiting + [('cmd', '=', 'DB')], order='id asc')
        command_id = doors.filtered(lambda c: not c._waits_behind_another())[:1] \
            or commands_env.search(waiting, order='id asc', limit=1)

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
            'event_action': str event number,
            'error_description': str,
            'input_js': str Input JSON
        }
        '''

        def get_timestamp(data: dict):
            if isinstance(data, dict) and 'event' in data:
                try:
                    return self.get_ws_time_str(data['event'])
                except BadTimeException:
                    return fields.Datetime.now()
            else:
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

    def _in_the_language_of_its_company(self):
        """This module in the language of its company. What it sent comes with no
        language, and what is written about it is for the people there."""
        self.ensure_one()
        company_lang = self.sudo().company_id.partner_id.lang
        return self.with_context(lang=get_lang(self.env, company_lang).code)

    def _report_a_refused_command(self, refused):
        """Write down that the module wants another password for a command.

        Some controllers are asked for their state every 5 minutes: as long as
        the module refuses, it is one row that is counted.
        """
        self.ensure_one()
        return self.with_context(
            rfid_any_payload=True, rfid_repeats_within=REFUSED_COMMAND_REPEATS_WITHIN_S,
        ).report_sys_ev(str(refused), sys_ev_dict={
            # Named, because the search for the same event compares it.
            'event_action': '99',
            'timestamp': fields.Datetime.now(),
        })

    def _report_a_refusal(self, reason, post_data):
        """Write down that a report of this module was not accepted, and why.

        A refused module goes on reporting, every minute or more often: the same
        reason within a few minutes is the same row, whatever the report was.
        """
        self.ensure_one()
        return self.with_context(rfid_any_payload=True).report_sys_ev(reason, post_data=post_data, sys_ev_dict={
            # Named, because the search for the same event compares it.
            'event_action': '99',
            # Now, and not when a passage it hands over happened.
            'timestamp': fields.Datetime.now(),
        })

    def _controller_of(self, event):
        """The controller of this module an event came from, by its address."""
        self.ensure_one()
        return self.sudo().controllers.filtered(lambda c: c.ctrl_id == event.get('id'))[:1]

    def _refuses_a_failed_event(self, event):
        """Whether the module is told to keep an event that failed here."""
        controller = self._controller_of(event)
        return bool(controller) and controller._refuses_a_failed_event(event)

    def _forget_a_refused_event(self, event):
        """The controller's event was handled after all: nothing is refused."""
        controller = self._controller_of(event)
        if controller.refused_event_count:
            controller.write({'refused_event_key': False, 'refused_event_count': 0})

    def parse_heartbeat(self, post_data: dict):
        self.ensure_one()
        self.version = str(post_data['FW'])
        return self.check_for_unsent_cmd(200)

    def parse_response(self, post_data: dict, direct_cmd=False, command_sent=None):
        """
        :param post_data: A dictionary containing the response data received from a request.
        :param direct_cmd: A boolean indicating whether the command was sent directly or not.
        :param command_sent: The command that was sent directly, for an answer that does not say to what it is.
        :return: None

        This method parses the response received from a controller and performs actions based on the command type and response data. It updates the status and response fields of the corresponding command record. If the response indicates an error, it handles the error accordingly. It also updates various fields of the controller based on the response data for different command types.
        """
        self.ensure_one()
        command_env = self.env['hr.rfid.command'].with_user(SUPERUSER_ID)
        response = post_data['response']
        controller = self.controllers.filtered(lambda c: c.ctrl_id == response.get('id', -1)).with_context(
            no_output=True)
        if not controller:
            self.report_sys_ev(_('Module sent us a response from a controller that does not exist'),
                               post_data=post_data)
            return not direct_cmd and self.check_for_unsent_cmd(200)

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
            # Nothing was heard from the controller, and the answer does not say
            # to what. Two commands may be out: it is about the one Odoo has just
            # given in this very conversation, else about the one that went first.
            command = command_sent or command_env.search([
                ('webstack_id', '=', self.id), ('controller_id', '=', controller.id),
                ('status', '=', 'Process')], order='write_date, id', limit=1)

        if len(command) == 0:
            controller.report_sys_ev(_('Controller sent us a response to a command we never sent'))
            return not direct_cmd and self.check_for_unsent_cmd(200)

        # controller not response!
        if response['e'] != 0:
            # 20: the controller did not answer. 22: its answer came damaged, so
            # what it did is not known: sent again too, except for a door, which
            # must not open a second time.
            if response['e'] == 20 or (response['e'] == 22 and command.cmd not in ('DB', 'DB2')):
                # A module that Odoo called takes no command with its answer: it
                # gets this one again, and the try is counted, when it reports.
                if direct_cmd:
                    # For the person who pressed the button and waits for the answer.
                    command.error = str(response['e'])
                    return False
                return self._retry_command(200, command, error=str(response['e']))
            command.write({
                'status': 'Failure',
                'error': str(response['e']),
                'ex_timestamp': fields.Datetime.now(),
                'response': json.dumps(post_data),
            })
            return not direct_cmd and self.check_for_unsent_cmd(200)

        command.write({
            'status': 'Success',
            'error': '0',
            'ex_timestamp': fields.Datetime.now(),
            'response': json.dumps(post_data),
        })

        if response['c'] == 'F0':
            command.parse_f0_response(post_data=post_data)

        if response['c'] == 'F2':
            if len(response['d']) == 10:  # card counter only
                controller.cards_count = polimex.bytes_to_num(response['d'], 0, 5)
                if controller.is_temperature_ctrl():
                    controller.read_cards_cmd(position=1, count=controller.cards_count)
                else:
                    pass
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
        if response['c'] == 'D9' and command._writes_over_alarm_state() and command.cmd_data[:2] != '00':
            controller.change_io_table(command.cmd_data[2:], line=int(command.cmd_data[:2], 16), no_command=True)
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
            if len(byte_data) * polimex.INPUTS_IN_A_MASK_BYTE < min(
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
            apb_mode = response['d']
            for door in controller.door_ids:
                door.apb_mode = (door.number == '1' and (apb_mode & 1)) \
                                or (door.number == '2' and (apb_mode & 2))
        if response['c'] == 'FF': # Read time schedules for outputs
            byte_data = bytes.fromhex(response['d'])
            ts_for_read = set()
            for out in range(controller.outputs if controller.outputs <= 8 else 8):
                if (byte_data[out] & 0x0F) > 0:
                    ts_for_read.add(byte_data[out] & 0x0F)
                    ts_id = self.env['hr.rfid.time.schedule'].with_company(controller.webstack_id.company_id).search(
                        [('number', '=', byte_data[out] & 0x0F)]
                    )
                    if not ts_id:
                        _logger.error(f'Time schedule with number {byte_data[out] & 0x0F} not found for company {controller.company_id.name}')
                        continue
                    controller.with_context({'from_controller':True}).write({
                        'output_ts_ids': [Command.create({
                            'output_number': out + 1,
                            'time_schedule_id': ts_id.id,
                            'controller_id': controller.id,
                        })]
                    })

        if response['c'] == 'B0':
            # Read "cmd":{"id":31,"c":"B0","d":"01"}} - {"c":"B0","d":"01000000","e":0,"id":31}
            # Write "cmd":{"id":5,"c":"B0","d":"00010100"}} - {"c":"B0","d":"00","e":0,"id":5}
            if int(response['d'][0:2]) == 1: # Read
                controller.with_context(readed=True).write({
                    'alarm_lines_setup': '%02x%02x%02x' % (
                        int(response['d'][2:4], 16),
                        int(response['d'][4:6], 16),
                        int(response['d'][6:8], 16)),
                    'alarm_sensor_events': bool(1 if (int(response['d'][6:8], 16) & (1 << 4)) == 1 else 0)
                })
            else: # Write
                pass
        if response['c'] == 'B1':
            if response['d'] != '00':
                # '01 0400 0050 0010'
                high_temp = polimex.get_temperature(int(response['d'][2:4]), int(response['d'][4:6]))
                low_temp = polimex.get_temperature(int(response['d'][6:8]), int(response['d'][8:10]))
                hyst = polimex.get_temperature(int(response['d'][10:12]), int(response['d'][12:14]))
                controller.with_context(readed=True).write({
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
            temperature = (lambda x: int(x, 10) if x.isdigit() else 0)(data[16:20])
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

            if temperature >= 1000:
                temperature -= 1000
                temperature *= -1
            temperature /= 10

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

            controller.write({
                'system_voltage': sys_voltage,
                'input_voltage': input_voltage,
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
                'read_b3_cmd': controller.read_b3_cmd or temperature != 0 or humidity != 0 or controller.enabled_alarm_lines()
            })
            if temperature != 0 or humidity != 0:
                controller.update_th(sensor_number=0, data_dict={
                    't': temperature,
                    'h': humidity,
                })
        if response['c'] == 'D1':
            # 00 00 00 00 01
            if not controller.is_temperature_ctrl:
                controller.cards_count = polimex.bytes_to_num(response['d'], 0, 5)
                db_count = [d.card_rel_id for d in controller.door_ids]
                waiting_cmd = self.env['hr.rfid.command'].search_count(
                    [('controller_id', '=', controller.id), ('status', '=', 'Wait')]) == 0
                if db_count != controller.cards_count and waiting_cmd:
                    controller.report_sys_ev(
                        _('Card count in controller and DB are different. Reload cards to solve the problem'),
                        post_data=post_data)
        if response['c'] == 'DB':
            # 00 00 00 00 01
            out_num = polimex.bytes_to_num(response['d'], 0, 1)
            out_state = polimex.bytes_to_num(response['d'], 2, 1)
            out_timer = len(response['d']) == 6
            if out_num == 99:  # emergency control
                controller._update_input_state(14, out_state)
                # _logger.info('After DB Controller %s emergency state %s', controller.name, controller.emergency_state)
            elif not out_timer and not controller.is_relay_ctrl():
                # A relay controller's DB is not "output N to state S": it is
                # 0x1F (reader and relay mask) or 0x40, the answer to a card
                # it asked about (event 64).
                controller._update_output_state(out_num, out_state)

        return not direct_cmd and self.check_for_unsent_cmd(200)