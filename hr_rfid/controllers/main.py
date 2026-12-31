# -*- coding: utf-8 -*-
import json
import traceback
import time
import psycopg2

from odoo.addons.hr_rfid.models.hr_rfid_webstack import BadTimeException
from odoo.addons.hr_rfid.models.hr_rfid_event_system import HrRfidSystemEvent
from odoo import http, fields, exceptions, _, SUPERUSER_ID
from odoo.http import request
from odoo.tools import consteq
from odoo.addons.hr_rfid.controllers import polimex
from odoo.addons.hr_rfid.models.hr_rfid_event_system import action_selection as system_action_selection

import logging

_logger = logging.getLogger(__name__)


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


class WebRfidController(http.Controller):

    def _parse_event(self, post_data: dict, webstack):
        # Helpers
        ctrl_env = request.env['hr.rfid.ctrl'].sudo().with_user(SUPERUSER_ID)
        card_env = request.env['hr.rfid.card'].sudo().with_user(SUPERUSER_ID)
        workcodes_env = request.env['hr.rfid.workcode'].sudo().with_user(SUPERUSER_ID)
        ev_env = request.env['hr.rfid.event.user'].sudo().with_user(SUPERUSER_ID)

        # Find Controller
        controller_id = ctrl_env.search([
            ('ctrl_id', '=', post_data['event']['id']),
            ('webstack_id', '=', webstack.id),
        ]).with_context(no_output=True)
        # Create new controller if needed
        if len(controller_id) == 0 and post_data['event']['id']:
            controller_id = controller_id.create({
                'name': 'Controller',
                'ctrl_id': post_data['event']['id'],
                'webstack_id': webstack.id,
            })
            command = controller_id.read_controller_information_cmd()
            # EXIT New controller and we need setup information first
            return command.send_command(400)

        # Find the Card
        card_num = post_data['event']['card']
        is_card_event = card_num != '0000000000'
        if is_card_event:
            card_id = card_env.with_context(active_test=False).search([
                ('internal_number', '=', post_data['event']['card']),
                ('company_id', '=', webstack.company_id.id)
            ])
            if len(card_id) > 1:
                _logger.error(f'More than one card with the same number {card_num}')
        else:
            card_id = None

        # Get Event ID
        event_action = post_data['event']['event_n']

        # Find Reader
        reader_num = post_data['event']['reader']
        if event_action == 64:
            reader_num = controller_id._reader_asking_in_event_64(reader_num, post_data['event']['dt'])
        reader_b6 = False
        if reader_num == 0:
            if int(post_data['event']['event_n']) in range(3, 18):
                reader_num = ((post_data['event']['event_n'] - 3) // 4) + 1
        else:
            reader_b6 = reader_num & 64 == 64
            reader_num = reader_num & 0x07
        reader_id = controller_id.reader_ids.filtered(lambda r: r.number == reader_num)

        if not reader_id and is_card_event:
            controller_id.report_sys_ev('Could not find a reader with that id', post_data=post_data)
            return webstack.check_for_unsent_cmd(200)

        # Find PIN code or additional data for event
        dt = post_data['event']['dt'] or None
        temp_data = None
        # Only a temperature controller writes a temperature there: for a
        # door controller these bytes are a PIN, hexadecimal data or nothing.
        if controller_id.is_temperature_ctrl():
            temp_data = polimex.get_temperature(
                int(post_data['event']['dt'][0:2]),
                int(post_data['event']['dt'][2:4])
            )

        # Find Door ID
        door = None
        if reader_id and reader_id.door_id:  # regular door
            door = reader_id.door_id
        elif controller_id.is_relay_ctrl():  # relay door
            door = controller_id._door_named_by_event(post_data['event'], reader_id, card_id)
            if not door and card_id:  # relay door
                door = reader_id.door_ids.filtered(lambda d: d.id in card_id.door_ids.mapped('id'))
                # door = set(card_id.door_ids) & set(reader_id.door_ids)
                if len(door) > 1:
                    card_door_ids = card_id and card_id.door_ids or []
                    door = set(door) & set(card_door_ids)
                    if len(door) == 1:
                        door = reader_id.door_ids and reader_id.door_ids[0] or None
                    else:
                        door = None
                    # TODO Debug and test relay controller with this event
                    # Received={"convertor": 446111, "event": {"bos": 3, "card": "0023023153", "cmd": "FA", "date": "01.08.22", "day": 6, "dt": "00000000000000000000010100000205060000000002", "err": 0, "event_n": 3, "id": 40, "reader": 0, "time": "14:59:35", "tos": 23}, "key": "44FC"}
                    if isinstance(door, set) and len(door) > 0:
                        door = door.pop()
                    else:
                        door = None
                    # -----------------MUST rework!!!!!!!!!!!!!

        # ==============EVENTS Parser======================================================
        # Durres OK, Durres Error
        if event_action in [1, 2]:
            sys_event_dict = {
                'door_id': door and door.id or False,
                'timestamp': webstack.get_ws_time_str(post_data=post_data['event']),
                'event_action': str(event_action),
                'input_js': card_num,
            }

            event = controller_id.report_sys_ev(
                description=_('Duress mode'),
                post_data=post_data,
                sys_ev_dict=sys_event_dict
            )
            # _logger.error('Not Implemented event 1 or 2 (Duress mode)')
            return webstack.check_for_unsent_cmd(200)
        # Card Events
        elif event_action in range(3, 19):
            ue_event_action = str(((event_action - 3) % 4) + 1)
            if is_card_event and card_id:  # Card event with valid card
                if ue_event_action == '1' and controller_id.is_turnstile_ctrl():
                    # A turnstile tells whether the arms turned (bit 6 of the
                    # reader byte): an accepted card nobody passed with is no
                    # passage. An old module sends no reader byte (0), and
                    # with it nothing about the arms.
                    arms_turned = reader_b6 if post_data['event']['reader'] else None
                    ue_event_action = controller_id._turnstile_granted_action(
                        arms_turned, post_data, door)
                event_dict = {
                    'ctrl_addr': controller_id.ctrl_id,
                    'door_id': door and door.id or False,
                    'reader_id': reader_id.id,
                    'card_id': card_id and card_id.id or None,
                    'event_time': webstack.get_ws_time_str(post_data=post_data['event']),
                    'event_action': ue_event_action,
                    'more_json': json.dumps(post_data),
                }

                if reader_id.mode == '03' and not controller_id.is_vending_ctrl():  # Card and workcode
                    wc = workcodes_env.search([
                        ('workcode', '=', dt),
                        ('company_id', '=', webstack.company_id.id)
                    ])
                    if len(wc) == 0:
                        event_dict['workcode'] = dt
                    else:
                        event_dict['workcode_id'] = wc.id

                card_id.get_owner(event_dict)
                event = ev_env.create(event_dict)
                if event.event_action == '1' and event.contact_id:
                    ag_rel = event.contact_id.hr_rfid_access_group_ids.filter_by_door(event.door_id, True)
                    # lambda agr: event.door_id in agr.access_group_id.door_ids.mapped('door_id') and state)
                    # if ag_rel and ag_rel.visits_counting:
                    if ag_rel and reader_id and reader_id.reader_type == '0':
                        # Handle multiple access group relations for the same door
                        if len(ag_rel) > 1:
                            _logger.warning('Multiple active access group relations (%s) found for contact %s and door %s. Incrementing visits for all relations.',
                                          ag_rel.ids, event.contact_id.name, event.door_id.name)
                        for rel in ag_rel:
                            rel.visits_counter += 1
            elif is_card_event and not card_id:  # Card event with unknown card
                sys_event_dict = {
                    'door_id': door and door.id or False,
                    'timestamp': webstack.get_ws_time_str(post_data=post_data['event']),
                    'event_action': str(event_action),
                    'card_number': card_num or None,
                    'input_js': card_num,
                }

                event = controller_id.report_sys_ev(
                    description=_('Could not find the card'),
                    post_data=post_data,
                    sys_ev_dict=sys_event_dict
                )
            else:
                sys_event_dict = {
                    'door_id': door and door.id or False,
                    'timestamp': webstack.get_ws_time_str(post_data=post_data['event']),
                    'event_action': str(event_action),
                    'card_number': card_num or None,
                    'input_js': card_num,
                }

                event = controller_id.report_sys_ev(
                    description=_('Card event without card number'),
                    post_data=post_data,
                    sys_ev_dict=sys_event_dict
                )
            return webstack.check_for_unsent_cmd(200)
        # Emergency open
        elif event_action in [19]:
            software = reader_b6
            state = reader_num > 0
            msg = _("Emergency from %s %s",
                    software and _("Software") or _("Hardware"),
                    state and _("Activated") or _("Deactivated"))

            sys_event_dict = {
                'timestamp': webstack.get_ws_time_str(post_data=post_data['event']),
                'event_action': str(event_action),
                'error_description': msg
                # 'input_js': card_num,
            }
            event = controller_id.report_sys_ev(
                description=msg,
                post_data=post_data,
                sys_ev_dict=sys_event_dict
            )
            if not software:
                controller_id._update_input_state(controller_id.inputs, int(state))
            # else:
            #     controller_id._update_input_state(14, int(state))

            if controller_id.emergency_group_id and not software:
                if state:
                    controller_id.emergency_group_id.emergency_on()
                else:
                    controller_id.emergency_group_id.emergency_off()

            return webstack.check_for_unsent_cmd(200)
        # Exit button Open Door(1234) from IN(1234
        elif event_action in [21, 22, 23, 24]:
            sys_event_dict = {
                # TODO Reader number in relay controller hold the door 1 or 2!!!!!
                'door_id': door and door.id or False,
                'timestamp': webstack.get_ws_time_str(post_data=post_data['event']),
                'event_action': '21',
            }
            event = controller_id.report_sys_ev(
                description=_('Exit button %d pressed ', event_action-20),
                post_data=post_data,
                sys_ev_dict=sys_event_dict
            )
            return webstack.check_for_unsent_cmd(200)
        # Door N Overtime
        elif event_action in [25]:
            sys_event_dict = {
                'door_id': door and door.id or False,
                'timestamp': webstack.get_ws_time_str(post_data=post_data['event']),
                'event_action': str(event_action),
            }
            event = controller_id.report_sys_ev(
                description=_('The door is still opened'),
                post_data=post_data,
                sys_ev_dict=sys_event_dict
            )

            return controller_id.read_status().send_command(200)
        # Forced Open Door N
        elif event_action in [26]:
            sys_event_dict = {
                'door_id': door and door.id or False,
                'timestamp': webstack.get_ws_time_str(post_data=post_data['event']),
                'event_action': str(event_action),
            }
            event = controller_id.report_sys_ev(
                description=_('The door is opened by force/key'),
                post_data=post_data,
                sys_ev_dict=sys_event_dict
            )
            return webstack.check_for_unsent_cmd(200)
        # DELAY ZONE ON (if out) Z4,Z3,Z2,Z1
        elif event_action in [27]:
            raise Exception('Not Implemented (DELAY ZONE ON (if out) Z4,Z3,Z2,Z1)')
        # DELAY ZONE OFF (if out) Z4,Z3,Z2,Z1
        elif event_action in [28]:
            raise Exception('Not Implemented (DELAY ZONE OFF (if out) Z4,Z3,Z2,Z1)')
        # External control: the doors or an output were opened without a card.
        # iCON180 up to 7.48 and the temperature controller with outputs up to
        # 7.44 send 29, the builds after them 32. Every 32 that means "arm or
        # disarm denied" (iCON115 and iCON180 up to 7.41) names the card; those
        # are read below.
        elif event_action == 29 or (event_action == 32 and not is_card_event):
            controller_id.report_sys_ev(
                'External control', post_data=post_data, sys_ev_dict={'event_action': '29'}
            )
            return webstack.check_for_unsent_cmd(200)
        # Power On controller
        elif event_action in [30]:
            controller_id.report_sys_ev('Controller restarted or Power Fail', post_data=post_data)
            return controller_id.synchronize_clock_cmd().send_command(200)
        # Open/Close Door From PC
        elif event_action in [31]:
            # iCON115 Siren Output = 4
            # iCON115 Z1 Output = 5 Arm/Disarm
            # iCON180 Siren Output = 10
            # iCON180 Z1 Out 11 ..14 Arm/Disarm
            # iCON115Relay 00 00 00  00 00 00  00 00 00  00 00 01
            sys_event_dict = {
                'door_id': door and door.id or False,
                'timestamp': webstack.get_ws_time_str(post_data=post_data['event']),
                'event_action': str(event_action),
            }
            event = controller_id.report_sys_ev(
                description=_('Output control from Software'),
                post_data=post_data,
                sys_ev_dict=sys_event_dict
            )

            return controller_id.read_status().send_command(200)
        # SOT Denied (iCON115, iCON180 up to 7.41): arm/disarm attempt refused by controller.
        # Same semantics as event 33 (Zone Arm/Disarm Denied) — card event with
        # direction derived from current zone state (line_id.armed).
        # Falls back to a system event when no cardholder is known.
        elif event_action in [32]:
            if is_card_event and card_id:
                line_id = controller_id.alarm_line_ids.filtered(
                    lambda l: l.line_number == reader_num)
                event_dict = {
                    'ctrl_addr': controller_id.ctrl_id,
                    'door_id': door and door.id or False,
                    'reader_id': reader_id.id,
                    'alarm_line_id': line_id.id,
                    'card_id': card_id and card_id.id or None,
                    'event_time': webstack.get_ws_time_str(post_data=post_data['event']),
                    'event_action': line_id.armed == 'arm' and '15' or '5',
                    'more_json': json.dumps(post_data),
                }

                if reader_id.mode == '03' and not controller_id.is_vending_ctrl():  # Card and workcode
                    wc = workcodes_env.search([
                        ('workcode', '=', dt),
                        ('company_id', '=', webstack.company_id.id)
                    ])
                    if len(wc) == 0:
                        event_dict['workcode'] = dt
                    else:
                        event_dict['workcode_id'] = wc.id

                ev_env.create(event_dict)
                return webstack.check_for_unsent_cmd(200)
            # No cardholder identified — record as system event so the
            # controller still gets a 200 and stops retrying.
            try:
                reader_byte = int(post_data['event'].get('reader', 0))
            except (TypeError, ValueError):
                reader_byte = 0
            msg = _('Arm denied') if reader_byte & 0x10 else _('Disarm denied')
            sys_event_dict = {
                'door_id': door and door.id or False,
                'timestamp': webstack.get_ws_time_str(post_data=post_data['event']),
                'event_action': str(event_action),
                'error_description': msg,
            }
            controller_id.report_sys_ev(
                description=msg,
                post_data=post_data,
                sys_ev_dict=sys_event_dict,
            )
            return webstack.check_for_unsent_cmd(200)
        # Zone Arm/Disarm Denied
        elif event_action in [33]:
            if is_card_event and card_id:
                line_id = controller_id.alarm_line_ids.filtered(lambda l: l.line_number == reader_num)
                event_dict = {
                    'ctrl_addr': controller_id.ctrl_id,
                    'door_id': door and door.id or False,
                    'reader_id': reader_id.id,
                    'alarm_line_id': line_id.id,
                    'card_id': card_id and card_id.id or None,
                    'event_time': webstack.get_ws_time_str(post_data=post_data['event']),
                    'event_action': line_id.armed == 'arm' and '15' or '5',
                    'more_json': json.dumps(post_data),
                }

                if reader_id.mode == '03' and not controller_id.is_vending_ctrl():  # Card and workcode
                    wc = workcodes_env.search([
                        ('workcode', '=', dt),
                        ('company_id', '=', webstack.company_id.id)
                    ])
                    if len(wc) == 0:
                        event_dict['workcode'] = dt
                    else:
                        event_dict['workcode_id'] = wc.id

                # card_id.get_owner(event_dict)
                event = ev_env.create(event_dict)
                return webstack.check_for_unsent_cmd(200)
            # Refused for a card nobody here knows, or with no card at all:
            # still what the controller reported, and kept as that.
            controller_id.report_sys_ev(
                description=request.env._('Could not find the card') if is_card_event else 'Arm/Disarm denied',
                post_data=post_data,
                sys_ev_dict={
                    'door_id': door and door.id or False,
                    'timestamp': webstack.get_ws_time_str(post_data=post_data['event']),
                    'event_action': str(event_action),
                    'card_number': card_num if is_card_event else None,
                },
            )
            return webstack.check_for_unsent_cmd(200)
        # Siren On/Off, Zone Alarm, Zone Arm/Disarm
        elif event_action in [20, 34, 35]:
            # reader_num = line_number
            # PIN last 2 digits = line_statu
            line_id = controller_id.alarm_line_ids.filtered(lambda l: l.line_number == reader_num)
            line_status = dt and dt[2:] or None
            # siren = bool(event_action == 20 and line_id)
            siren = bool(event_action == 20 and reader_b6)
            # siren = bool(event_action == 20 and reader_num != 0)
            if line_id:
                new_states = []
                for i in range(4):
                    if i + 1 == line_id.line_number:
                        new_states.append(line_status)
                    else:
                        new_states.append(controller_id.alarm_line_states[i * 2:i * 2 + 2])
                controller_id.alarm_line_states = ''.join(new_states)

            event_dict = {
                'door_id': line_id and line_id.door_id and line_id.enableAC and line_id.door_id.id or None,
                'alarm_line_id': line_id and line_id.id or None,
            }
            if is_card_event:  # User event only for event 35
                event_dict.update({
                    'ctrl_addr': controller_id.ctrl_id,
                    'card_id': card_id and card_id.id or None,
                    'reader_id': reader_id and reader_id.id or None,
                    'event_time': webstack.get_ws_time_str(post_data['event']),
                    'event_action': line_id.armed == 'arm' and '10' or '11'
                })
                card_id.get_owner(event_dict)
                event = ev_env.create(event_dict)
            else:  # System Event for event 20 and 34
                event_dict.update({
                    'controller_id': controller_id.id,
                    'timestamp': webstack.get_ws_time_str(post_data['event']),
                    'event_action': str(event_action),
                    'siren': siren,
                    'error_description': line_id and f"{line_id.state} / {line_id.armed}" or ''
                })
                event = controller_id.report_sys_ev(_('Hardware Event'), post_data=post_data, sys_ev_dict=event_dict)
                controller_id.siren_state = siren

            # return controller_id.read_status().send_command(200)
            return webstack.check_for_unsent_cmd(200)
        # Hotel reader events
        elif event_action in [36, 37, 38]:
            pin = post_data['event']['dt']
            if reader_id:
                controller_id._keep_hotel_state(event_action, reader_id.number, int(pin) == 1)
            event_dict = {
                'ctrl_addr': controller_id.ctrl_id,
                'door_id': reader_id.door_id.id,
                'reader_id': reader_id.id,
                'event_time': webstack.get_ws_time_str(post_data['event']),
                'event_action': str(8 - int(pin)) if event_action == 36 else '12' if event_action == 38 else '9',
            }
            if (event_dict['event_action'] in ['8', '9']) and not card_id:  # Card Denied Insert or Ejected unknown card
                sys_event_dict = {
                    'door_id': door and door.id or False,
                    'timestamp': webstack.get_ws_time_str(post_data=post_data['event']),
                    'event_action': event_dict['event_action'],
                    'card_number': card_num or None,
                    'input_js': card_num,
                }

                event = controller_id.report_sys_ev(
                    description=_('Could not find the card'),
                    post_data=post_data,
                    sys_ev_dict=sys_event_dict
                )
                return webstack.check_for_unsent_cmd(200)
            if event_action in [38]:  # button
                event_dict['more_json'] = json.dumps({"state": int(pin) == 1})
            # if event_action in [37]:  # eject
            #     event_dict['more_json'] = json.dumps({"eject": reader.id})
            # if event_action in [36] and event_dict['event_action'] == 7:  # Insert
            #     event_dict['more_json'] = json.dumps({"insert": reader.id})
            if card_id:
                card_id.get_owner(event_dict)
                event = ev_env.create(event_dict)
            else:  # Card event with unknown card
                sys_event_dict = {
                    'door_id': door and door.id or False,
                    'timestamp': webstack.get_ws_time_str(post_data=post_data['event']),
                    'event_action': str(event_action),
                    'card_number': card_num or None,
                    'input_js': card_num,
                }

                event = controller_id.report_sys_ev(
                    description=_('Could not find the card'),
                    post_data=post_data,
                    sys_ev_dict=sys_event_dict
                )
            return webstack.check_for_unsent_cmd(200)
        # Temperature Control
        elif event_action in [51, 52, 53, 54]:
            # ('51', _('Temperature High')),        # System Event, Temperature Event
            # ('52', _('Temperature Normal')),      # Temperature Event
            # ('53', _('Temperature Low')),         # System Event, Temperature Event
            # ('54', _('Temperature Error')),       # System Event
            if event_action in [51, 53, 54]:  # System Event
                controller_id.report_sys_ev(
                    description=_('Event from Temperature Sensor'),
                    post_data=post_data
                )

            if event_action in [51, 52, 53]:  # Temperature Event
                th_id = controller_id._find_th_sensor(internal_number=reader_num)
                if th_id:
                    th_id.write_log(
                        webstack.get_ws_time_str(post_data=post_data['event']),
                        {'t': temp_data}
                    )

            return webstack.check_for_unsent_cmd(200)
        # Cloud request 64
        elif event_action in [64]:
            if not card_id:
                sys_event_dict = {
                    'door_id': door and door.id or False,
                    'timestamp': webstack.get_ws_time_str(post_data=post_data['event']),
                    'event_action': str(event_action),
                    'card_number': card_num or None,
                }
                event = controller_id.report_sys_ev(
                    description=_('Could not find the card'),
                    post_data=post_data,
                    sys_ev_dict=sys_event_dict
                )
                return webstack.check_for_unsent_cmd(200)
            if controller_id.is_vending_ctrl():
                return self.vending_request_for_balance()
            else:
                # External db event, controller requests for permission to open or close door
                ag_ids = card_id.get_owner().hr_rfid_access_group_ids
                ret = request.env['hr.rfid.access.group.door.rel'].sudo().search([
                    ('access_group_id', 'in', ag_ids.mapped('access_group_id.id')),
                    ('door_id', 'in', controller_id._doors_answering_to(reader_id).ids)
                ])
                flag = True
                if len(ret) > 0:
                    if card_id.get_owner()._name == 'hr.employee':
                        flag = 0 == len(
                            ret.access_group_id._calc_last_user_event_in_ag(employee_id=card_id.get_owner()))
                    else:
                        flag = 0 == len(ret.access_group_id._calc_last_user_event_in_ag(partner_id=card_id.get_owner()))

                return self._respond_to_ev_64(len(ret) > 0 and card_id.active is True and flag,
                                              controller_id, reader_id, card_id, post_data)
        # Don't know what is this. Just report it
        else:
            try:
                controller_id.report_sys_ev(_('Unknown event. Please contact with your support!'), post_data=post_data)
            finally:
                return webstack.check_for_unsent_cmd(200)

    def _respond_to_ev_64(self, open_door, controller, reader, card, post_data):
        """
        :param open_door: True if door should be opened, False otherwise
        :param controller: The RFID controller object
        :param reader: The RFID reader object
        :param card: The RFID card object
        :param post_data: The data received from the POST request

        :return: Response code from sending the command
        """
        cmd_env = request.env['hr.rfid.command'].sudo()
        ev_env = request.env['hr.rfid.event.user'].sudo()
        cmd = {
            'webstack_id': controller.webstack_id.id,
            'controller_id': controller.id,
            'cmd': 'DB',
            'status': 'Process',
            'ex_timestamp': fields.Datetime.now(),
        }
        if controller.is_relay_ctrl():
            opened = controller.door_ids.browse()
            if open_door is True:
                user_doors = card.get_owner().get_doors()
                opened = controller._doors_answering_to(reader).filtered(lambda d: d in user_doors)
            cmd['cmd_data'] = controller._relay_answer_to_event_64(reader, card, opened)
        else:
            # The reader the card was shown at and the verdict, in one byte.
            cmd['cmd_data'] = '40%02X00' % ((3 if open_door is True else 4) + 4 * (reader.number - 1))
        event = {
            'ctrl_addr': controller.ctrl_id,
            'door_id': reader.door_id.id,
            'reader_id': reader.id,
            'card_id': card.id,
            'event_time': controller.webstack_id.get_ws_time_str(post_data=post_data['event']),
            'event_action': '64',
        }
        card.get_owner(event)
        cmd = cmd_env.create(cmd)
        event['command_id'] = cmd.id
        ev_env.create(event)
        return cmd.send_command(200)

    @http.route(['/hr/rfid/barcode'], type='json', auth='none', methods=['POST'], cors='*', csrf=False,
                save_session=False, sitemap=False, readonly=False)
    def post_barcode(self, **post):
        """
        :param post: Dictionary of parameters sent in the POST request.
        :return: List of dictionaries with barcode data.

        This method is used to handle barcode data sent in a POST request. It receives a dictionary of parameters in the `post` parameter. The method processes the barcode data and returns a list of dictionaries with barcode information.

        The barcode data is expected to be sent in the following format:
        {
            "cmd": {
                "reader": <reader_id>,
                "type": <barcode_type>
            }
        }

        The method logs the received barcode data and returns a response with barcode information for further processing.

        Example usage:
        ```
        import requests

        url = 'http://example.com/hr/rfid/barcode'
        barcode_data = {
            "cmd": {
                "reader": 1,
                "type": 0
            }
        }
        response = requests.post(url, json=barcode_data)
        barcode_info = response.json()
        ```
        """
        # request.session.should_save = False
        return
        _logger.info(request.jsonrequest)
        return [{
            "id": 1,
            "method": "POST",
            "body": {"cmd": {"reader": 1, "type": 0}}
        }]

    def _decode_post(self, post):
        if not post:
            # Controllers with no odoo functionality use the dd/mm/yyyy format
            # Decode a to get a string
            decoded_string = request.httprequest.data.decode('utf-8')
            # Parse the string into a JSON object
            return json.loads(decoded_string)
        else:
            return post

    def _refuse_the_module(self):
        """What a module is told when it is not accepted here: nobody
        registered it, it is switched off, or its key is another one.

        An old module reads only the status line, and "HTTP 200" means
        delivered: it would erase from the controller every passage it tried
        to hand over. With a real error code it keeps them and offers them
        again until it is accepted.
        """
        if self._reads_only_the_status_line():
            return http.Response('', status=400)
        return {'status': 400}

    def _reads_only_the_status_line(self):
        """Whether the report comes from a module that reads no reply body."""
        report = request.dispatcher.jsonrequest
        return not (report.get('id') or report.get('jsonrpc'))

    def _find_webstack(self, post_data):
        """The module with the serial of the report, a switched off one too."""
        return request.env['hr.rfid.webstack'].with_user(SUPERUSER_ID).search([
            '|', ('active', '=', True), ('active', '=', False),
            ('serial', '=', str(post_data['convertor']))
        ])

    def _authenticate_webstack(self, post_data):
        """The module a report comes from, proved by its key.

        Returns the module and the reply of a refusal, None when it is
        accepted. Called by every module that answers /hr/rfid/event itself
        (hr_rfid_vending), before it believes anything in the report.
        """
        webstack_id = self._find_webstack(post_data)
        if not webstack_id:
            if request.env['ir.config_parameter'].sudo().get_param('hr_rfid.save_new_webstacks') in ['true', 'True',
                                                                                                     '1']:
                new_webstack_dict = {
                    'name': f"Module {post_data['convertor']}",
                    'serial': str(post_data['convertor']),
                    'key': post_data['key'],
                    'last_ip': _get_remote_ip_address(),
                    'updated_at': fields.Datetime.now(),
                    'available': 'a',
                    'company_id': request.env['res.company'].sudo().search([])[0].id,
                }
                webstack_id = request.env['hr.rfid.webstack'].sudo().with_context(
                    tz=request.env['res.users'].sudo().browse(2).tz).create(new_webstack_dict)
            else:
                _logger.info('Unknown Module. Received=%s', post_data)
                return webstack_id, self._refuse_the_module()

        if not webstack_id.key:
            webstack_id.key = post_data['key']
            webstack_id.available = 'a'
            webstack_id.message_post(
                body=request.env._("The Module contacted us and activated.")
            )

        elif not consteq(webstack_id.key.encode(), str(post_data['key']).encode()):
            told = webstack_id._in_the_language_of_its_company()
            told._report_a_refusal(told.env._('Webstack key and key in json did not match'), post_data)
            _logger.info(
                'Wrong Module key for %s/%s! Received=%s',
                webstack_id.name, webstack_id.company_id.name, post_data)
            return webstack_id, self._refuse_the_module()

        if not webstack_id.active:
            webstack_id.write(_ws_db_update_dict())
            told = webstack_id._in_the_language_of_its_company()
            told._report_a_refusal(told.env._('Webstack is not active'), post_data)
            return webstack_id, self._refuse_the_module()

        # The route has no user of its own (auth='none'), and hr of this version
        # asks one for his groups at every read of an employee.
        request.update_env(user=SUPERUSER_ID)
        return webstack_id, None

    @http.route(['/hr/rfid/event'], type='json', auth='none', methods=['POST'], cors='*', csrf=False,
                save_session=False, sitemap=False, readonly=False)
    def post_event(self, **post):
        """
        This method handles the POST request to the '/hr/rfid/event' route. It processes the received data from the request and performs necessary actions based on the data.

        :param post: A dictionary containing the data from the request. If empty, it retrieves the data from the jsonrequest in the request object.
        :return: A dictionary containing the result of the processing.

        """
        post_data = self._decode_post(post)
        _logger.info('Received=' + str(post_data))

        if 'convertor' not in post_data:
            return self._parse_raw_data(post_data)

        # Known before the check, so that an error in it is written to its module.
        webstack_id = self._find_webstack(post_data)
        proved = False
        try:
            webstack_id, refusal = self._authenticate_webstack(post_data)
            if refusal is not None:
                return refusal
            proved = True

            result = {
                'status': 400
            }

            if 'heartbeat' in post_data:
                _logger.info(f'Heartbeat from {webstack_id.name}/{webstack_id.company_id.name}!')
                result = webstack_id.parse_heartbeat(post_data=post_data)
            elif 'event' in post_data:
                _logger.info(f'Event (%s) from {webstack_id.name}/{webstack_id.company_id.name}' % (
                    ''.join([a[1] for a in system_action_selection if
                             a[0] == str(post_data['event']['event_n'])])
                )
                             )
                # What a failure had half done is undone: the module sends the
                # event again, and it must not be recorded twice.
                with request.env.cr.savepoint():
                    result = self._parse_event(post_data=post_data, webstack=webstack_id)
                    webstack_id._forget_a_refused_event(post_data['event'])
            elif 'response' in post_data:
                _logger.info(f'Command response from {webstack_id.name}/{webstack_id.company_id.name}')
                result = webstack_id.parse_response(post_data=post_data)
            if not post and 'cmd' in result:
                result = {'cmd': result['cmd']}
            webstack_id.write(_ws_db_update_dict())
            return result
        except polimex.RUN_AGAIN_ERRORS:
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
            request.env['hr.rfid.event.system'].sudo().create({
                'webstack_id': webstack_id.id,
                'timestamp': fields.Datetime.now(),
                'error_description': traceback.format_exc() or str(e),
                'input_js': json.dumps(post_data),
            })
            return self._answer_a_failed_report(webstack_id, post_data, proved)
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
            request.env['hr.rfid.event.system'].sudo().create(sys_ev_dict)
            return {'status': 200}
        except Exception as e:
            _logger.error(f'Caught an exception from {webstack_id.name}/{webstack_id.company_id.name}, returning '
                          f'status=500 and creating a system event: %s\n%s', str(e),
                          traceback.format_exc())
            request.env['hr.rfid.event.system'].sudo().create([{
                'webstack_id': webstack_id.id,
                'timestamp': fields.Datetime.now(),
                'error_description': str(e),
                'input_js': json.dumps(post_data),
            }])
            return self._answer_a_failed_report(webstack_id, post_data, proved)

    def _answer_a_failed_report(self, webstack, post_data, proved):
        """What a module is told when the handling of its report failed here.

        An old module reads only the status line: "200" erases the event from
        the controller, anything else has it sent again. So it hears a real
        error a few times and then "200", or one event that cannot be handled
        would hold up all the others. A controller's QUESTION (may this card
        pass, how much credit has it) is not kept: answered ten seconds later
        it would open a door for somebody who has walked away.
        """
        event = post_data.get('event')
        if proved and isinstance(event, dict) and self._reads_only_the_status_line():
            if (event.get('event_n') != polimex.EVENT_ASKS_THE_SERVER
                    and webstack._refuses_a_failed_event(event)):
                _logger.warning(
                    'Module %s is told to keep the event of its controller %s and send it again (at most %d times).',
                    webstack.serial, event.get('id'), polimex.FAILED_EVENT_REFUSALS_MAX)
                return http.Response('', status=500)
            return {'status': 200}
        return {'status': 500}

    def _parse_raw_data(self, post_data: dict):
        """
        Parses the raw data received from the RFID webstack.

        :param post_data: The raw data received from the RFID webstack.
        :return: If the 'serial', 'security', and 'events' keys are present in the post_data dictionary, it calls the _parse_barcode_device method with the post_data. Otherwise, it returns a dictionary with a 'status' key set to 200.

        :rtype: dict
        """
        if 'serial' in post_data and 'security' in post_data and 'events' in post_data:
            return self._parse_barcode_device(post_data)

        return {'status': 200}

    def _parse_barcode_device(self, post_data: dict):
        """
        :param post_data: A dictionary containing the post data received from the barcode device. It should have the following keys:
            - 'serial': The serial number of the barcode device.
            - 'security': The security key of the barcode device.
        :return: A dictionary containing the parsed data from the barcode device.

        The method creates a new record in the 'hr.rfid.raw.data' table with the provided post data. It sets the 'do_not_save' field to True, the 'identification' field with the serial number, and the 'data' field with the serialized post data.

        After creating the record, it retrieves the 'return_data' field value from the created record. If the 'do_not_save' field was set to True, the record is unlinked, meaning it gets deleted from the database.

        Finally, the method returns the parsed data from the barcode device as a dictionary. The 'return_data' field value is deserialized from JSON to a dictionary using the 'json.loads()' method.
        """
        ret = request.env['hr.rfid.raw.data'].create([{
            'do_not_save': True,
            'identification': post_data['serial'],
            'security': post_data['security'],
            'data': json.dumps(post_data),
        }])

        ret_data = ret.return_data

        if ret.do_not_save is True:
            ret.unlink()

        return json.loads(ret_data)

    def vending_request_for_balance(self):
        raise NotImplementedError('Not implemented')
