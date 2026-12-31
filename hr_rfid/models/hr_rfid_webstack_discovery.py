# -*- coding: utf-8 -*-
from odoo import api, fields, models, exceptions, _, SUPERUSER_ID
import socket
import http.client
import json
import logging
import textwrap

from .hr_rfid_webstack import LoginRefused

_logger = logging.getLogger(__name__)

# Of a failure of one found module the message tells the beginning: the rest of
# it is the address and the names the network library gives.
CHARACTERS_OF_A_REASON = 200


class HrRfidWebstackDiscoveryRow(models.TransientModel):
    _name = 'hr.rfid.webstack.discovery.row'
    _description = 'Webstack discovery rows'

    name = fields.Char()
    last_ip = fields.Char(
        readonly=True
    )
    version = fields.Char(
        readonly=True
    )
    hw_version = fields.Char(
        readonly=True
    )
    serial = fields.Char(
        readonly=True
    )
    behind_nat = fields.Boolean(
        readonly=True
    )
    discovery_id = fields.Many2one(
        comodel_name='hr.rfid.webstack.discovery',
        readonly=True,
    )

class HrRfidWebstackDiscovery(models.TransientModel):
    _name = 'hr.rfid.webstack.discovery'
    _description = 'Webstack discovery'

    def _discover_ws(self):
        # TODO get list of stored webstack serials
        udp_sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        udp_sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        udp_sock.bind(("", 30303))

        send_msg = b'Discovery:'
        res = udp_sock.sendto(send_msg, ('<broadcast>', 30303))
        if res is False:
            udp_sock.close()
            return

        added_sn = list()
        ws_env = self.env['hr.rfid.webstack'].sudo()
        ws_env_d = self.env['hr.rfid.webstack.discovery.row'].sudo()
        found_webstacks = []
        for rec in ws_env.search([('|'), ('active', '=', True), ('active', '=', False)]):
            added_sn.append(rec.serial)
        while True:
            udp_sock.settimeout(0.5)
            try:
                data, addr = udp_sock.recvfrom(1024)
                data = data.decode().split('\n')[:-1]
                data = list(map(str.strip, data))
                if (len(data) == 0) or (len(data) > 100) or (data[4] in added_sn):
                    continue
                # print(data[4])
                # if data[4] in added_sn:
                #     continue
                # if len(ws_env.search([('serial', '=', data[4])])) > 0:
                #     continue
                module = {
                    'last_ip': addr[0],
                    'name': data[0],
                    'version': data[3],
                    'hw_version': data[2],
                    'serial': data[4],
                    'behind_nat': False,
                    'discovery_id': self.id,
                    # 'available': 'u',
                }
                env = ws_env_d.sudo()

                module = env.create(module)
                added_sn.append(data[4])
                found_webstacks += [module.id]
                # module.action_check_if_ws_available()

                # try:
                #     module.action_check_if_ws_available()
                # except exceptions.ValidationError as __:
                #     pass
            except socket.timeout:
                break

        udp_sock.close()
        # self.write({"found_webstacks": [(4, module.id)]})
        # self.write({"found_webstacks": [(6, 0, found_webstacks)]})
        # self.found_webstacks.action_check_if_ws_available()
        # return return_wiz_form_view(self._name, self.id)
        return found_webstacks

    found_webstacks = fields.One2many(
        comodel_name='hr.rfid.webstack.discovery.row',
        inverse_name='discovery_id',
        string='Found modules',
        default=_discover_ws,
        help='Modules that were just found during the discovery process',
    )

    what_to_do = fields.Selection(
        selection=[
            ('add', 'Add as Inactive only'),
            ('full', 'Add as Active and read all information')
        ],
        default='add',
        required=True
    )

    def setup_modules(self):
        left_to_do = []
        want_a_password, failed = [], []
        for ws in self.found_webstacks:
            ws_dict = {
                'name': ws.name,
                'version': ws.version,
                'hw_version': ws.hw_version,
                'serial': ws.serial,
                'behind_nat': False,
                'available': 'a',
                'active': True,
                'last_ip': ws.last_ip,
            }
            ws_id = self.env['hr.rfid.webstack'].sudo().create([ws_dict])
            try:
                ws_id.action_check_if_ws_available()
                # Read first: a 10.3 restarts when it is set up.
                not_read = ws_id._read_the_controllers_it_lets()
                _done, left = ws_id._set_it_up_to_report_here()
            except exceptions.UserError as refused:
                # The others are set up all the same.
                _logger.warning('Module %s was found and added, but not set up. %s', ws_id.serial, refused)
                if isinstance(refused, LoginRefused):
                    want_a_password.append(ws.name)
                else:
                    failed.append('%s (%s)' % (
                        ws.name, textwrap.shorten(str(refused), CHARACTERS_OF_A_REASON, placeholder='...')))
                continue
            left |= not_read
            if left:
                left_to_do.append('%s: %s' % (ws.name, ws_id._say_what_is_left(left)))

        title = None
        if want_a_password or failed:
            title = _('Some modules were added, but are not set up yet')
        if failed:
            left_to_do.insert(0, _(
                'These modules were not set up: %(modules)s. When the reason is gone, press "Read controllers" and '
                '"Setup module for this odoo" on the form of each in Odoo.', modules='; '.join(failed)))
        if want_a_password:
            left_to_do.insert(0, _(
                'These modules want a password: %(modules)s. On the form of each in Odoo write the password set on '
                'its own page in "Module Password", then press "Read controllers" and "Setup module for this odoo".',
                modules=', '.join(want_a_password)))
        return self.env['hr.rfid.webstack']._open_the_modules(' '.join(left_to_do), title)


class HrRfidWebstackManualCreate(models.TransientModel):
    _name = 'hr.rfid.webstack.manual.create'
    _description = 'Webstack Manual Creation'

    webstack_name = fields.Char(
        string='Module Name',
        # required=True,
    )

    webstack_serial = fields.Char(
        string='Serial Number',
        required=True,
    )
    behind_nat = fields.Boolean(
        default=True
    )
    local_ip_address = fields.Char(

    )

    @api.onchange('webstack_serial')
    def _webstack_serial_onchange(self):
        if self.webstack_serial:
            self.webstack_name = f"Module {self.webstack_serial}"

    @api.model
    def _set_up(self, module):
        """Read the controllers of a module just added and set it up.

        :return: the action to go on with: the list of the modules, after what
                 is left to do on this one, or its form when it refused the
                 password and is not set up
        """
        module.action_check_if_ws_available()
        not_read = module._read_the_controllers_it_lets()
        try:
            _done, left = module._set_it_up_to_report_here()
        except LoginRefused as refused:
            # It says to read the controllers too: one message for both.
            return module._open_to_set_it_up(refused)
        return module._open_the_modules(module._say_what_is_left(left | not_read))

    def create_webstack(self):
        if self.webstack_serial:
            # The list of modules shows the switched off ones too.
            known = self.env['hr.rfid.webstack'].with_user(SUPERUSER_ID).with_context(active_test=False)
            if not known.search([('serial', '=', self.webstack_serial)]):
                ws_id = self.env['hr.rfid.webstack'].create({
                    'name': self.webstack_name,
                    'serial': self.webstack_serial,
                    'key': False,
                    'active': True,
                    'behind_nat': self.behind_nat,
                    'last_ip': self.local_ip_address
                })
                if not self.behind_nat and ws_id:
                    return self._set_up(ws_id)
            else:
                raise exceptions.ValidationError(_(
                    'A module with this serial number is already registered. Open it from the list of modules; '
                    'if it is not there, it belongs to another company - ask your administrator.'
                ))
        elif self.local_ip_address:  # not used at this moment
            ws_id = self.env['hr.rfid.webstack'].create({
                'name': self.webstack_name,
                'active': True,
                'behind_nat': self.behind_nat,
                'last_ip': self.local_ip_address
            })
            if not self.behind_nat and ws_id:
                return self._set_up(ws_id)
        else:
            raise exceptions.ValidationError(_('Please provide module serial number!'))

        return self.env['hr.rfid.webstack']._open_the_modules()
