# -*- coding: utf-8 -*-
"""Hardware event-parsing core of ``hr.rfid.webstack``.

Moved (behaviour-preserving) out of ``controllers/main.py`` so that BOTH
ingress paths share ONE implementation:

- the HTTP route ``/hr/rfid/event`` (``WebRfidController`` stays a thin
  decode/auth/encode wrapper and delegates here), and
- the websocket layer (``ir.websocket`` device messages - see
  ``docs/odoo-bus/ODOO_BUS_ODOO_PLAN.md`` in the esp32 repo, package A).

The method bodies are a mechanical transplant of the controller code:
``request.env`` -> ``self.env``, the ``webstack`` argument -> ``self``.
No semantic change is intended; the full hr_rfid test suite is the
regression gate.
"""
import json
import logging

from odoo import models, fields, _, SUPERUSER_ID
from odoo.addons.hr_rfid.controllers import polimex

_logger = logging.getLogger(__name__)


class HrRfidWebstackHwEvents(models.Model):
    _inherit = 'hr.rfid.webstack'

    def _hw_vending_request_for_balance(self, controller=None, post_data=None):
        """A vending machine asks for credit on a site without the vending add-on.

        The base module has no vending logic. ``hr_rfid_vending`` answers the
        reports of vending controllers before the core reads them
        (its own ``_hw_parse_event``), whichever way they came, so only a
        site without that add-on gets here: the request is kept in the
        controller's log and accepted, with no credit. It used to raise - and
        an error tells the module to keep the report, so it would have
        repeated this one for ever and sent nothing after it.
        """
        if controller:
            controller.report_sys_ev(self.env._(
                'A vending machine asked how much credit a card has, and '
                'the vending add-on is not installed here'), post_data=post_data)
        return self.check_for_unsent_cmd(200)

    def _hw_description_is_on_its_way(self, controller, again=False):
        """Has the controller been asked what it is, with the answer still to come?

        A controller is first known only by its number - from the list of what
        the module sees on its line, or from its first report. Until it has
        answered what it is (F0) it has no readers, and a card used at it
        cannot be placed. If nobody has asked it yet, it is asked here.

        A question that already ended without describing the controller is
        NOT asked again from here: a controller that will not say what it is
        must not hold back everything else the module has to report. The
        operator asks again from the controller's form.

        :param again: ask also after a question that has ended; the answer is
            then not waited for
        """
        self.ensure_one()
        asked = self.env['hr.rfid.command'].sudo().search([
            ('webstack_id', '=', self.id),
            ('controller_id', '=', controller.id),
            ('cmd', '=', 'F0'),
        ], order='id desc', limit=1)
        if not asked:
            controller.read_controller_information_cmd()
            return True
        if asked.status in ('Wait', 'Process'):
            return True
        if again:
            controller.read_controller_information_cmd()
        return False

    def _hw_keep_what_may_be_a_fire(self, controller, post_data):
        """It is not known yet whether this is a fire panel. A new module keeps
        its report (400) and sends it again; an old one (10.3) cannot be told
        that, so the report is written down here and is read when the
        controller says what it is (hr.rfid.ctrl._recognised_as)."""
        event = post_data['event']
        if event['event_n'] in polimex.FIRE_PANEL_EVENTS and not self._hw_is_written_down(controller, event):
            controller.with_context(keep_report=True, sys_ev_own_row=True).report_sys_ev(
                self.env._('It is not known yet what controller sent this report. If it is a fire panel, it may be a '
                           'fire: look at the panel.'),
                post_data=post_data,
                sys_ev_dict={
                    'event_action': str(event['event_n']),
                    'timestamp': self._time_of_report(event, controller),
                    'waits_for_type': True,
                })
        elif event['event_n'] == 30:
            # Its start says how to read the first test of the battery.
            controller.report_sys_ev('Controller restarted or Power Fail', post_data=post_data)

    def _hw_is_written_down(self, controller, event):
        """Told to keep a report, the module sends it again, and by then it may
        have been read from what was written down."""
        kept = self.env['hr.rfid.event.system'].sudo().search([
            ('controller_id', '=', controller.id),
            ('input_js', 'like', '"event_n"'),
            ('create_date', '>', fields.Datetime.subtract(fields.Datetime.now(), days=1)),
        ])
        return any(json.loads(row.input_js).get('event') == event for row in kept)

    def _hw_resolve_workcode(self, event_dict, dt, card_id):
        """Fill the work code of a card event into ``event_dict``.

        Work codes belong to a company, and two companies may use one number.
        On a shared module the badging person may belong to a sharing company:
        the code of the card owner's company is taken, only without one that
        of the module owner's, and last a code that is for every company.
        """
        own_company = card_id.company_id if card_id else self.company_id
        codes = self.env['hr.rfid.workcode'].sudo().with_user(SUPERUSER_ID).search([
            ('workcode', '=', dt),
            ('company_id', 'in', [*(own_company | self.company_id).ids, False]),
        ])
        of = codes.grouped('company_id')
        wc = own_company and of.get(own_company) or of.get(self.company_id) or codes
        if wc:
            event_dict['workcode_id'] = wc.id
        else:
            event_dict['workcode'] = dt

    def _companies_served(self):
        """The company of the module and the companies it is shared with.

        sudo: a guard may write on a door and may not read its module, and the
        companies it is shared with are filtered by the company visibility of
        the environment.
        """
        module = self.sudo()
        return (module.company_id | module.shared_company_ids).sudo(self.env.su)

    def _find_card_by_number(self, number, is_granted_here):
        """The card with this number among the companies the module serves
        (archived ones too), or an empty record.

        Cards are unique per (internal_number, company), so several are found
        only when sharing companies hold the same number. Granted duplicates
        are blocked at grant time, so at most one of these can open doors
        here - pick deterministically: the granted one wins, then the owner
        company's, then the first one.

        :param is_granted_here: tells of a card whether it is granted where it
            was shown
        """
        self.ensure_one()
        cards = self.env['hr.rfid.card'].sudo().with_context(active_test=False).search([
            ('internal_number', '=', number),
            ('company_id', 'in', self._companies_served().ids),
        ])
        if len(cards) > 1:
            granted = cards.filtered(is_granted_here)
            if len(granted) > 1:
                # The collision guard makes this impossible for data
                # created after it shipped - legacy rows can still carry
                # two granted twins, and the [:1] pick below would then
                # attribute events by record id. Loud, but cannot flood:
                # healthy data never reaches this branch.
                _logger.warning(
                    'Two granted cards share number %s on shared module %s; '
                    'attributing to the first one. Review the grants of the '
                    'sharing companies.', number, self.name)
            owned = cards.filtered(lambda c: c.company_id == self.company_id)
            cards = (granted or owned or cards)[:1]
            _logger.debug(
                'Card %s exists in several companies of the shared module %s; '
                'attributed the event to card %s', number, self.name, cards.id)
        return cards

    def _hw_keep_with_no_known_card(self, controller, post_data, card_num, about, description=None):
        """Keep what a controller reported about a card nobody here knows.

        :param about: the door and the alarm line it happened at
        """
        return controller.report_sys_ev(
            description=description or self.env._('Could not find the card'),
            post_data=post_data,
            sys_ev_dict={
                **about,
                'timestamp': self.get_ws_time_str(post_data=post_data['event']),
                'event_action': str(post_data['event']['event_n']),
                'card_number': card_num or None,
                'input_js': card_num,
            },
        )

    def _hw_parse_event(self, post_data: dict):
        self.ensure_one()
        # Helpers
        ctrl_env = self.env['hr.rfid.ctrl'].sudo().with_user(SUPERUSER_ID)
        ev_env = self.env['hr.rfid.event.user'].sudo().with_user(SUPERUSER_ID)

        # Find Controller - (ctrl_id, webstack_id) is logically unique,
        # so limit=1 lets PostgreSQL stop after the first match.
        controller_id = ctrl_env.search([
            ('ctrl_id', '=', post_data['event']['id']),
            ('webstack_id', '=', self.id),
        ], limit=1).with_context(no_output=True)
        # Create new controller if needed
        if len(controller_id) == 0 and post_data['event']['id']:
            self._hold_while_a_controller_is_added()
            controller_id = controller_id.create({
                'name': polimex.NEW_CONTROLLER_NAME,
                'ctrl_id': post_data['event']['id'],
                'webstack_id': self.id,
            })
            self._hw_keep_what_may_be_a_fire(controller_id, post_data)
            command = controller_id.read_controller_information_cmd()
            # EXIT New controller and we need setup information first
            return self._reply_with_command(command, 400)

        # Find the Card. The module may be shared with other companies, so the
        # card can belong to the owner OR to any company in the sharing list.
        card_num = post_data['event']['card']
        is_card_event = card_num != polimex.NO_CARD
        if is_card_event:
            card_id = self.with_user(SUPERUSER_ID)._find_card_by_number(
                card_num,
                lambda c: controller_id in c.door_rel_ids.door_id.controller_id)
        else:
            card_id = None

        # Get Event ID
        event_action = post_data['event']['event_n']

        # The fire panel means something else by the same numbers
        if event_action in polimex.FIRE_PANEL_EVENTS and controller_id:
            # Where another one has answered, the one with doors may be back.
            is_known = controller_id.hw_version or controller_id.not_managed_type
            if not is_known or controller_id.another_one_answers:
                # Before the question: a module Odoo reaches answers it at once.
                self._hw_keep_what_may_be_a_fire(controller_id, post_data)
                is_asked = self._hw_description_is_on_its_way(
                    controller_id, again=controller_id.not_managed or controller_id.another_one_answers)
                return self.check_for_unsent_cmd(400 if is_asked else 200)
        kind, said, readable = controller_id._fire_panel_event(post_data['event'])
        if kind:
            if not self._hw_is_written_down(controller_id, post_data['event']):
                # Every change is a row: the power lost twice in five minutes is
                # not one event, and what stands on top must be how it is now.
                controller_id.with_context(sys_ev_own_row=True, keep_report=not readable).report_sys_ev(
                    said, post_data=post_data, sys_ev_dict={
                        'event_action': kind,
                        'timestamp': self._time_of_report(post_data['event'], controller_id),
                        'siren': kind == 'fire',
                    })
            return self.check_for_unsent_cmd(200)

        # Find Reader
        reader_num = post_data['event']['reader']
        if event_action == 64:
            reader_num = controller_id._reader_asking_in_event_64(reader_num, post_data['event']['dt'])
        reader_b6 = False
        if reader_num == 0:
            if int(post_data['event']['event_n']) in range(3, 19):
                reader_num = ((post_data['event']['event_n'] - 3) // 4) + 1
        else:
            reader_b6 = reader_num & 64 == 64
            reader_num = reader_num & 0x07
        reader_id = controller_id.reader_ids.filtered(lambda r: r.number == reader_num)

        if not reader_id and is_card_event:
            if not controller_id.hw_version and self._hw_description_is_on_its_way(controller_id):
                # Known only by its number so far, so it has no readers to
                # find. The module is told to keep the passage (400) until the
                # controller has said what it is. An old module cannot be told
                # that, so the report is written down as it came.
                controller_id.with_context(keep_report=True).report_sys_ev(
                    self.env._('A card was used at a controller that has not '
                               'described itself yet. The report is kept here.'),
                    post_data=post_data)
                return self.check_for_unsent_cmd(400)
            controller_id.report_sys_ev('Could not find a reader with that id', post_data=post_data)
            return self.check_for_unsent_cmd(200)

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
                'timestamp': self.get_ws_time_str(post_data=post_data['event']),
                'event_action': str(event_action),
                'input_js': card_num,
            }

            event = controller_id.report_sys_ev(
                description=_('Duress mode'),
                post_data=post_data,
                sys_ev_dict=sys_event_dict
            )
            self._screen_event_written(event, reader_id, post_data['event'])
            # _logger.error('Not Implemented event 1 or 2 (Duress mode)')
            return self.check_for_unsent_cmd(200)
        # Card Events
        elif event_action in range(3, 19):
            ue_event_action = str(((event_action - 3) % 4) + 1)
            if ue_event_action == '4' and controller_id._refuses_for_an_open_door():
                ue_event_action = '16'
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
                    'event_time': self.get_ws_time_str(post_data=post_data['event']),
                    'event_action': ue_event_action,
                    'more_json': json.dumps(post_data),
                }

                if reader_id.mode == '03' and not controller_id.is_vending_ctrl():  # Card and workcode
                    self._hw_resolve_workcode(event_dict, dt, card_id)

                card_id.get_owner(event_dict)
                event = ev_env.create(event_dict)
                event._count_the_visit(reader_id)
            elif is_card_event and not card_id:  # Card event with unknown card
                sys_event_dict = {
                    'door_id': door and door.id or False,
                    'timestamp': self.get_ws_time_str(post_data=post_data['event']),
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
                    'timestamp': self.get_ws_time_str(post_data=post_data['event']),
                    'event_action': str(event_action),
                    'card_number': card_num or None,
                    'input_js': card_num,
                }

                event = controller_id.report_sys_ev(
                    description=_('Card event without card number'),
                    post_data=post_data,
                    sys_ev_dict=sys_event_dict
                )
            self._screen_event_written(event, reader_id, post_data['event'])
            return self.check_for_unsent_cmd(200)
        # Emergency open
        elif event_action in [19]:
            software, state, may_be_the_end = controller_id._emergency_in_event_19(reader_num, reader_b6, dt)
            msg = _("Emergency from %s %s",
                    software and _("Software") or _("Hardware"),
                    state and _("Activated") or _("Deactivated"))
            if may_be_the_end and controller_id.emergency_state == 'hard':
                msg = self.env._(
                    'The emergency signal changed. The controller is asked whether it ended; '
                    'the doors stay open until it answers.')

            sys_event_dict = {
                'timestamp': self.get_ws_time_str(post_data=post_data['event']),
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
                    controller_id.emergency_group_id._end_with_the_last_one()
            if may_be_the_end:
                controller_id._ask_whether_the_emergency_lasts()

            return self.check_for_unsent_cmd(200)
        # Exit button Open Door(1234) from IN(1234
        elif event_action in [21, 22, 23, 24]:
            sys_event_dict = {
                # TODO Reader number in relay controller hold the door 1 or 2!!!!!
                'door_id': door and door.id or False,
                'timestamp': self.get_ws_time_str(post_data=post_data['event']),
                'event_action': '21',
            }
            # Which button: the controller writes it in the reader byte. The
            # event number says it only by accident - an iCON110 records the
            # button of its second door as event 21 with reader 2, and used
            # to be shown as "button 1". A relay controller is the exception
            # (protocol team, 27.11.2026): it keeps no reader in the record
            # and fills the byte from the event number, in some builds the
            # other way round - there the event number is the one to go by.
            button = event_action - 20
            if reader_num and not controller_id.is_relay_ctrl():
                button = reader_num
            event = controller_id.report_sys_ev(
                description=self.env._('Exit button %d pressed ', button),
                post_data=post_data,
                sys_ev_dict=sys_event_dict
            )
            return self.check_for_unsent_cmd(200)
        # Door N Overtime
        elif event_action in [25]:
            sys_event_dict = {
                'door_id': door and door.id or False,
                'timestamp': self.get_ws_time_str(post_data=post_data['event']),
                'event_action': str(event_action),
            }
            event = controller_id.report_sys_ev(
                description=_('The door is still opened'),
                post_data=post_data,
                sys_ev_dict=sys_event_dict
            )

            return self._reply_with_command(controller_id.read_status(), 200)
        # Forced Open Door N
        elif event_action in [26]:
            sys_event_dict = {
                'door_id': door and door.id or False,
                'timestamp': self.get_ws_time_str(post_data=post_data['event']),
                'event_action': str(event_action),
            }
            event = controller_id.report_sys_ev(
                description=_('The door is opened by force/key'),
                post_data=post_data,
                sys_ev_dict=sys_event_dict
            )
            return self.check_for_unsent_cmd(200)
        # DELAY ZONE ON / OFF, Z4,Z3,Z2,Z1. Nothing here acts on the delay of
        # an alarm zone, but the report is a fact about the site and is kept
        # as one, under its own event name. It used to raise "Not
        # Implemented", which answers the module with an error: a module that
        # keeps a report until it is accepted would send this one for ever and
        # nothing after it.
        elif event_action in [27, 28]:
            controller_id.report_sys_ev(
                description=self.env._('Alarm zone delay reported by the controller'),
                post_data=post_data,
                sys_ev_dict={
                    'door_id': door and door.id or False,
                    'timestamp': self.get_ws_time_str(post_data=post_data['event']),
                    'event_action': str(event_action),
                },
            )
            return self.check_for_unsent_cmd(200)
        # External control: the doors or an output were opened without a card.
        # iCON180 up to 7.48 and the temperature controller with outputs up to
        # 7.44 send 29, the builds after them 32. Every 32 that means "arm or
        # disarm denied" (iCON115 and iCON180 up to 7.41) names the card; those
        # are read below.
        elif event_action == 29 or (event_action == 32 and not is_card_event):
            controller_id.report_sys_ev(
                'External control', post_data=post_data, sys_ev_dict={'event_action': '29'}
            )
            return self.check_for_unsent_cmd(200)
        # Power On controller
        elif event_action in [30]:
            controller_id.report_sys_ev('Controller restarted or Power Fail', post_data=post_data)
            return self._reply_with_command(controller_id.synchronize_clock_cmd(), 200)
        # Open/Close Door From PC
        elif event_action in [31]:
            # iCON115 Siren Output = 4
            # iCON115 Z1 Output = 5 Arm/Disarm
            # iCON180 Siren Output = 10
            # iCON180 Z1 Out 11 ..14 Arm/Disarm
            # iCON115Relay 00 00 00  00 00 00  00 00 00  00 00 01
            sys_event_dict = {
                'door_id': door and door.id or False,
                'timestamp': self.get_ws_time_str(post_data=post_data['event']),
                'event_action': str(event_action),
            }
            event = controller_id.report_sys_ev(
                description=_('Output control from Software'),
                post_data=post_data,
                sys_ev_dict=sys_event_dict
            )

            return self._reply_with_command(controller_id.read_status(), 200)
        # SOT Denied (iCON115, iCON180 up to 7.41): arm/disarm attempt refused by controller.
        # Same semantics as event 33 (Zone Arm/Disarm Denied) - card event with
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
                    'event_time': self.get_ws_time_str(post_data=post_data['event']),
                    'event_action': line_id.armed == 'arm' and '15' or '5',
                    'more_json': json.dumps(post_data),
                }

                if reader_id.mode == '03' and not controller_id.is_vending_ctrl():  # Card and workcode
                    self._hw_resolve_workcode(event_dict, dt, card_id)

                event = ev_env.create(event_dict)
                self._screen_event_written(event, reader_id, post_data['event'])
                return self.check_for_unsent_cmd(200)
            # No cardholder identified - record as system event so the
            # controller still gets a 200 and stops retrying.
            try:
                reader_byte = int(post_data['event'].get('reader', 0))
            except (TypeError, ValueError):
                reader_byte = 0
            msg = _('Arm denied') if reader_byte & 0x10 else _('Disarm denied')
            sys_event_dict = {
                'door_id': door and door.id or False,
                'timestamp': self.get_ws_time_str(post_data=post_data['event']),
                'event_action': str(event_action),
                'error_description': msg,
            }
            event = controller_id.report_sys_ev(
                description=msg,
                post_data=post_data,
                sys_ev_dict=sys_event_dict,
            )
            self._screen_event_written(event, reader_id, post_data['event'])
            return self.check_for_unsent_cmd(200)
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
                    'event_time': self.get_ws_time_str(post_data=post_data['event']),
                    'event_action': line_id.armed == 'arm' and '15' or '5',
                    'more_json': json.dumps(post_data),
                }

                if reader_id.mode == '03' and not controller_id.is_vending_ctrl():  # Card and workcode
                    self._hw_resolve_workcode(event_dict, dt, card_id)

                # card_id.get_owner(event_dict)
                event = ev_env.create(event_dict)
                self._screen_event_written(event, reader_id, post_data['event'])
                return self.check_for_unsent_cmd(200)
            else:
                # Refused for a card nobody here knows, or with no card at
                # all. It is still what the controller reported and is kept
                # as that. It used to raise, and an error tells the module
                # to keep the report - so it would have sent this one for
                # ever and nothing after it.
                event = self._hw_keep_with_no_known_card(
                    controller_id, post_data, card_num, {'door_id': door and door.id or False},
                    None if is_card_event
                    else self.env._('Arming or disarming was refused, and the report names no card'))
                self._screen_event_written(event, reader_id, post_data['event'])
                return self.check_for_unsent_cmd(200)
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
            if is_card_event and not card_id:
                event = self._hw_keep_with_no_known_card(controller_id, post_data, card_num, event_dict)
            elif is_card_event:  # User event only for event 35
                event_dict.update({
                    'ctrl_addr': controller_id.ctrl_id,
                    'card_id': card_id.id,
                    'reader_id': reader_id and reader_id.id or None,
                    'event_time': self.get_ws_time_str(post_data['event']),
                    'event_action': line_id.armed == 'arm' and '10' or '11'
                })
                card_id.get_owner(event_dict)
                event = ev_env.create(event_dict)
            else:  # System Event for event 20 and 34
                event_dict.update({
                    'controller_id': controller_id.id,
                    'timestamp': self.get_ws_time_str(post_data['event']),
                    'event_action': str(event_action),
                    'siren': siren,
                    'error_description': line_id and f"{line_id.state} / {line_id.armed}" or ''
                })
                event = controller_id.report_sys_ev(_('Hardware Event'), post_data=post_data, sys_ev_dict=event_dict)
                controller_id.siren_state = siren

            self._screen_event_written(event, reader_id, post_data['event'])
            # return controller_id.read_status().send_command(200)
            return self.check_for_unsent_cmd(200)
        # Hotel reader events
        elif event_action in [36, 37, 38]:
            pin = post_data['event']['dt']
            if reader_id:
                controller_id._keep_hotel_state(event_action, reader_id.number, int(pin) == 1)
            event_dict = {
                'ctrl_addr': controller_id.ctrl_id,
                'door_id': reader_id.door_id.id,
                'reader_id': reader_id.id,
                'event_time': self.get_ws_time_str(post_data['event']),
                'event_action': str(8 - int(pin)) if event_action == 36 else '12' if event_action == 38 else '9',
            }
            if (event_dict['event_action'] in ['8', '9']) and not card_id:  # Card Denied Insert or Ejected unknown card
                sys_event_dict = {
                    'door_id': door and door.id or False,
                    'timestamp': self.get_ws_time_str(post_data=post_data['event']),
                    'event_action': event_dict['event_action'],
                    'card_number': card_num or None,
                    'input_js': card_num,
                }

                event = controller_id.report_sys_ev(
                    description=_('Could not find the card'),
                    post_data=post_data,
                    sys_ev_dict=sys_event_dict
                )
                self._screen_event_written(event, reader_id, post_data['event'])
                return self.check_for_unsent_cmd(200)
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
                    'timestamp': self.get_ws_time_str(post_data=post_data['event']),
                    'event_action': str(event_action),
                    'card_number': card_num or None,
                    'input_js': card_num,
                }

                event = controller_id.report_sys_ev(
                    description=_('Could not find the card'),
                    post_data=post_data,
                    sys_ev_dict=sys_event_dict
                )
            self._screen_event_written(event, reader_id, post_data['event'])
            return self.check_for_unsent_cmd(200)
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
                        self.get_ws_time_str(post_data=post_data['event']),
                        {'t': temp_data}
                    )

            return self.check_for_unsent_cmd(200)
        # Cloud request 64
        elif event_action in [64]:
            if not card_id:
                sys_event_dict = {
                    'door_id': door and door.id or False,
                    'timestamp': self.get_ws_time_str(post_data=post_data['event']),
                    'event_action': str(event_action),
                    'card_number': card_num or None,
                }
                event = controller_id.report_sys_ev(
                    description=_('Could not find the card'),
                    post_data=post_data,
                    sys_ev_dict=sys_event_dict
                )
                self._screen_event_written(event, reader_id, post_data['event'])
                return self.check_for_unsent_cmd(200)
            if controller_id.is_vending_ctrl():
                return self._hw_vending_request_for_balance(controller_id, post_data)
            else:
                # External db event: the controller keeps no cards and asks
                # whether this one may pass, at the controller's local time.
                doors = card_id._doors_it_opens_now(
                    controller_id._doors_answering_to(reader_id), controller_id.webstack_id._local_now())
                return self._hw_respond_to_ev_64(bool(doors), controller_id, reader_id, card_id, post_data,
                                                 doors=doors)
        # Don't know what is this. Just report it
        else:
            try:
                controller_id.report_sys_ev(_('Unknown event. Please contact with your support!'), post_data=post_data)
            finally:
                return self.check_for_unsent_cmd(200)

    def _hw_respond_to_ev_64(self, open_door, controller, reader, card, post_data, doors=None):
        """
        :param open_door: True if door should be opened, False otherwise
        :param controller: The RFID controller object
        :param reader: The RFID reader object
        :param card: The RFID card object
        :param post_data: The data received from the POST request
        :param doors: The doors the card opens now (relay controllers open
            only these). Without it, every door of the owner's groups.

        :return: Response code from sending the command
        """
        cmd_env = self.env['hr.rfid.command'].sudo()
        ev_env = self.env['hr.rfid.event.user'].sudo()
        cmd = {
            'webstack_id': controller.webstack_id.id,
            'controller_id': controller.id,
            'cmd': 'DB',
            'status': 'Process',
            'ex_timestamp': fields.Datetime.now(),
            # The answer to "may this card pass" belongs to the moment the
            # card was shown. Left without a reply it is closed, never sent
            # again later: a door must not be released minutes after the
            # person has walked away.
            'single_attempt': True,
        }
        if controller.is_relay_ctrl():
            opened = controller.door_ids.browse()
            if open_door is True:
                user_doors = card.get_owner().get_doors() if doors is None else doors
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
            # The person waits at the door: a wrong clock is no reason not to answer.
            'event_time': controller.webstack_id._time_of_report(post_data['event'], controller),
            'event_action': '64',
        }
        card.get_owner(event)
        cmd = cmd_env.create(cmd)
        event['command_id'] = cmd.id
        self._screen_event_written(ev_env.create(event), reader, post_data['event'])
        return cmd.send_command(200)
