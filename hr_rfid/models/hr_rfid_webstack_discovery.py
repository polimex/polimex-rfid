# -*- coding: utf-8 -*-
import http.client
import json
import logging
import socket

from odoo import SUPERUSER_ID, api, exceptions, fields, models

from .hr_rfid_webstack import LoginRefused

_logger = logging.getLogger(__name__)


class HrRfidWebstackDiscoveryRow(models.TransientModel):
    _name = 'hr.rfid.webstack.discovery.row'
    _description = 'Webstack discovery rows'

    name = fields.Char(
        help="Module name as reported in the UDP discovery beacon.",
    )
    last_ip = fields.Char(
        readonly=True,
        help="IP address from which the module's discovery beacon was received.",
    )
    version = fields.Char(
        readonly=True,
        help="Firmware/software version reported by the discovered module.",
    )
    hw_version = fields.Char(
        readonly=True,
        help="Hardware version reported by the discovered module.",
    )
    serial = fields.Char(
        readonly=True,
        help="Serial number reported by the discovered module - used as the unique key when adopting the module into the registered list.",
    )
    behind_nat = fields.Boolean(
        readonly=True,
        help="Discovery flag indicating whether the module sits behind a NAT and must initiate the connection itself.",
    )
    discovery_id = fields.Many2one(
        comodel_name='hr.rfid.webstack.discovery',
        readonly=True,
        help="Discovery wizard run that found this module.",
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
                if (len(data) == 0) or (len(data) > 100):
                    continue
                # Modules without a number all say 0: their addresses tell them apart.
                known_by = addr[0] if ws_env._has_no_number_yet(data[2], data[4]) else data[4]
                if known_by in added_sn:
                    continue
                # if len(ws_env.search([('serial', '=', data[4])])) > 0:
                #     continue
                module = {
                    'last_ip': addr[0],
                    'name': data[0],
                    'version': data[3],
                    'hw_version': data[2],
                    'serial': data[4],
                    # It has just answered Odoo on the local network.
                    'behind_nat': False,
                    'discovery_id': self.id,
                    # 'available': 'u',
                }
                env = ws_env_d.sudo()

                module = env.create(module)
                added_sn.append(known_by)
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
        default='full',
        required=True,
        help="What Process does with the modules in the list. Inactive only: they are written down and nothing is "
             "sent to them, for a site that is not ready yet. Active: each one is told to report to this Odoo and "
             "its controllers are read.",
    )

    def setup_modules(self):
        active = self.what_to_do == 'full'
        without_a_number = self.found_webstacks.filtered(
            lambda found: self.env['hr.rfid.webstack']._has_no_number_yet(found.hw_version, found.serial))
        modules = self.env['hr.rfid.webstack'].sudo().create([{
            'name': ws.name,
            'version': ws.version,
            'hw_version': ws.hw_version,
            'serial': ws.serial,
            'behind_nat': ws.behind_nat,
            'available': 'a',
            'active': active,
            'last_ip': ws.last_ip,
        } for ws in self.found_webstacks - without_a_number])
        action = self.env.ref('hr_rfid.hr_rfid_webstack_action').sudo().read()[0]
        to_set_up = modules if active else modules.browse()
        refusals = []
        port_is_taken = refuse_commands = modules.browse()
        for module in to_set_up:
            try:
                module.action_check_if_ws_available()
                # Read first: a 10.3 restarts when it is set up.
                module.get_controllers()
                _message, left_to_do = module._set_it_up_to_report_here()
                if 'port' in left_to_do:
                    port_is_taken |= module
                # Without controllers nothing has asked for the password yet.
                if 'password' in left_to_do:
                    refuse_commands |= module
            except exceptions.UserError as refused:
                # The others are set up all the same.
                _logger.warning('Module %s was found and added, but not set up: %s', module.serial, refused)
                refusals.append((module, refused))
        refused_modules = modules.browse().union(*(module for module, _refused in refusals))
        alone = (to_set_up - refused_modules).filtered(
            lambda module: not module.controllers and not module.barcode_reader_ids)
        # A module that only reads barcodes needs no port for controllers.
        port_is_taken = port_is_taken.filtered(
            lambda module: module.controllers or not module.barcode_reader_ids)
        others = alone | port_is_taken | refuse_commands or without_a_number
        if len(refusals) == 1 and not others:
            module, refused = refusals[0]
            return module._open_to_set_it_up(refused)
        if not refusals and not others:
            return action
        if refusals:
            title = self.env._('Some modules were added, but are not set up yet')
        elif without_a_number:
            title = self.env._('Some modules were not added')
        elif alone:
            title = self.env._('No controllers were found')
        else:
            title = self.env._('Setup the Module')
        said = modules.balloon_warning_sticky(
            title=title, message=self._what_to_do_with(
                refusals, alone - port_is_taken, without_a_number, port_is_taken, refuse_commands))
        said['params']['next'] = action
        return said

    @api.model
    def _what_to_do_with(self, refusals, alone, without_a_number, port_is_taken, refuse_commands):
        """What a person does about the modules that are not ready.

        :param refusals: pairs of a module and what it was refused with
        :param alone: the modules that are set up and have no controllers
        :param without_a_number: the found ones that were not added, because
                                 they have no serial number yet
        :param port_is_taken: the modules whose serial port for controllers
                              was left to another device, except those that
                              only read barcodes
        :param refuse_commands: the modules that are set up and want a password
                                for the commands
        """
        said = []
        password = [module.name for module, refused in refusals if isinstance(refused, LoginRefused)]
        if password:
            said.append(self.env._(
                'These modules want a password: %(modules)s. Set it on the page of each module if it has none, '
                'and write it in "Module Password" on its form in Odoo.', modules=', '.join(password)))
        said += [
            f'{module.name} ({module.last_ip}): {" ".join(str(refused).split())}'
            for module, refused in refusals if not isinstance(refused, LoginRefused)]
        said += [f'{module.name} ({module.last_ip}): {module._what_the_commands_want()}' for module in refuse_commands]
        if refusals:
            said.append(self.env._(
                'Then press "Read controllers" and "Setup module for this odoo" on the form of each.'))
        if alone:
            said.append(self.env._(
                'These modules were added and set up, but have no controllers: %(modules)s. Let each module '
                'find its controllers on its own page, then press "Read controllers" on its form in Odoo.',
                modules=', '.join(alone.mapped('name'))))
        if port_is_taken:
            said.append(self.env._(
                'The serial port for controllers of these modules is used by another device, and it was left so: '
                '%(modules)s. If controllers are connected to them, choose controllers for that port on the page of '
                'each module, then press "Read controllers" on its form in Odoo.',
                modules=', '.join(port_is_taken.mapped('name'))))
        if without_a_number:
            said.append(self.env._(
                'These modules have no serial number yet and were not added: %(modules)s. They get one at the '
                'factory, and until then they send nothing to Odoo. Contact the supplier of the modules.',
                modules=', '.join(f'{found.name} ({found.last_ip})' for found in without_a_number)))
        return ' '.join(said)


class HrRfidWebstackManualCreate(models.TransientModel):
    _name = 'hr.rfid.webstack.manual.create'
    _description = 'Webstack Manual Creation'

    webstack_name = fields.Char(
        string='Module Name',
        help="Friendly name for the module (e.g. 'Warehouse Gate Module'). Auto-filled from the serial if left empty.",
    )

    webstack_serial = fields.Char(
        string='Serial Number',
        required=True,
        help="Serial number printed on the module's label. Must be unique across the database; used as the key to talk to the device.",
    )
    behind_nat = fields.Boolean(
        default=True,
        help="Check if the module sits behind a NAT and Odoo cannot reach its IP directly. In that case the module initiates the connection; otherwise Odoo dials out via Last IP.",
    )
    local_ip_address = fields.Char(
        help="Required when Behind NAT is off - the LAN IP at which Odoo can reach the module to send commands.",
    )

    @api.onchange('webstack_serial')
    def _webstack_serial_onchange(self):
        if self.webstack_serial:
            self.webstack_name = f"Module {self.webstack_serial}"

    def create_webstack(self):
        warning = False
        if self.webstack_serial:
            # Odoo asks a module it reaches for its number; here nobody would.
            if self.behind_nat and self.webstack_serial.strip() == '0':
                raise exceptions.UserError(self.env['hr.rfid.webstack']._what_a_missing_number_means())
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
                    try:
                        ws_id.action_check_if_ws_available()
                        ws_id.get_controllers()
                        message, left_to_do = ws_id._set_it_up_to_report_here()
                        if left_to_do:
                            warning = ws_id.balloon_warning_sticky(
                                title=self.env._('Setup the Module'), message=message)
                    except LoginRefused as refused:
                        return ws_id._open_to_set_it_up(refused)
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
                ws_id.action_check_if_ws_available()
                ws_id.get_controllers()
                ws_id.action_set_webstack_settings()
        else:
            raise exceptions.ValidationError(self.env._('Please provide module serial number!'))

        action = self.env.ref('hr_rfid.hr_rfid_webstack_action').sudo().read()[0]
        if warning:
            warning['params']['next'] = action
            return warning
        return action
