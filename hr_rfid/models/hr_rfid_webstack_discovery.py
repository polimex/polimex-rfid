# -*- coding: utf-8 -*-
from odoo import api, fields, models, exceptions, SUPERUSER_ID
import socket
import http.client
import json
import logging

from .hr_rfid_webstack import LoginRefused

_logger = logging.getLogger(__name__)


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
                data = data.decode(errors='ignore').split('\n')[:-1]
                data = list(map(str.strip, data))
                if (len(data) == 0) or (len(data) > 100) or (data[4] in added_sn):
                    continue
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
        port_is_taken = wants_password = self.env['hr.rfid.webstack'].sudo()
        failed = []
        for ws in self.found_webstacks:
            ws_dict = {
                'name': ws.name,
                'version': ws.version,
                'hw_version': ws.hw_version,
                'serial': ws.serial,
                'behind_nat': True,
                'available': 'a',
                'active': True,
                'last_ip': ws.last_ip,
            }
            ws_id = self.env['hr.rfid.webstack'].sudo().create([ws_dict])
            # Behind NAT the controllers come with the reports of the module and
            # its commands need no password; its own pages may still want one.
            try:
                ws_id.action_check_if_ws_available()
                _message, _something_is_left, taken = ws_id._set_it_up_to_report_here()
            except exceptions.UserError as refused:
                # The others are set up all the same: they report here already.
                _logger.warning('Module %s was found and added, but not set up. %s', ws_id.serial, refused)
                if isinstance(refused, LoginRefused):
                    wants_password |= ws_id
                else:
                    failed.append(f'{ws_id.name} ({ws_id.last_ip}): {" ".join(str(refused).split())}')
                continue
            if taken:
                port_is_taken |= ws_id

        to_do = []
        if wants_password:
            # The form shows the password and the buttons only without NAT.
            to_do.append(self.env._(
                'These modules want a password: %(modules)s. On the form of each in Odoo switch off "Behind NAT", '
                'write the password set on its own page in "Module Password", then press "Read controllers" and '
                '"Setup module for this odoo".',
                modules=', '.join(wants_password.mapped('name'))))
        if failed:
            to_do += failed + [self.env._(
                'When a module answers again, switch off "Behind NAT" on its form in Odoo and press "Setup module '
                'for this odoo".')]
        if port_is_taken:
            to_do.append(self.env._(
                'The serial port for controllers of these modules is used by another device, and it was left so: '
                '%(modules)s. If controllers are connected to them, choose controllers for that port on the page '
                'of each module.', modules=', '.join(port_is_taken.mapped('name'))))
        warning = None
        if to_do:
            title = (self.env._('Some modules were added, but are not set up yet') if wants_password or failed
                     else self.env._('Setup the Module'))
            warning = port_is_taken.balloon_warning_sticky(title=title, message=' '.join(to_do))
        return port_is_taken._open_the_modules(warning)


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

        :return: the action to go on with: the list of the modules, after a
                 warning when something is left to do on this one, or its form
                 when it refused the password and is not set up
        """
        module.action_check_if_ws_available()
        controllers_are_read = True
        try:
            module.get_controllers()
        except LoginRefused:
            controllers_are_read = False
        try:
            message, something_is_left, _port_is_taken = module._set_it_up_to_report_here()
        except LoginRefused as refused:
            # It says to read the controllers too: one message for both.
            return module._open_to_set_it_up(refused)
        if not controllers_are_read:
            message += ' ' + self.env._(
                'Its controllers were not read: once the password is right, press "Read controllers" on its form '
                'in Odoo.')
        warning = None
        if something_is_left or not controllers_are_read:
            warning = module.balloon_warning_sticky(title=self.env._('Setup the Module'), message=message)
        return module._open_the_modules(warning)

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
                raise exceptions.ValidationError(self.env._(
                    'A module with this serial number is already registered. Open it from the list of modules; '
                    'if it is not there, it belongs to another company - ask your administrator.'
                ))
        elif self.local_ip_address:  # not used at this moment
            ws_id = self.env['hr.rfid.webstack'].create({
                'name': self.webstack_name,
                'active': True,
                'behind_nat': True,
                # 'behind_nat': self.behind_nat,
                'last_ip': self.local_ip_address
            })
            if not self.behind_nat and ws_id:
                return self._set_up(ws_id)
        else:
            raise exceptions.ValidationError(self.env._('Please provide module serial number!'))

        return self.env['hr.rfid.webstack']._open_the_modules()
