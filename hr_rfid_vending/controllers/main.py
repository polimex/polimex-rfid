# -*- coding: utf-8 -*-
from odoo import http, fields, exceptions, _
from odoo.http import request
from functools import reduce
from odoo.addons.hr_rfid.controllers.main import WebRfidController, BadTimeException

import operator
import datetime
import traceback
import json
import psycopg2
import logging
import time

_logger = logging.getLogger(__name__)


class HrRfidVending(WebRfidController):

    @http.route(['/hr/rfid/event'], type='json', auth='none', methods=['POST'], cors='*', csrf=False,
                save_session=False)
    def post_event(self, **post):
        if not post:
            # Controllers with no odoo functionality use the dd/mm/yyyy format
            post_data = request.jsonrequest
        else:
            post_data = post

        # Without it this is not a report of a module: the base answers it.
        if 'convertor' not in post_data:
            return super().post_event(**post)

        cmd_env = request.env['hr.rfid.command'].sudo()
        ev_env = request.env['hr.rfid.vending.event'].sudo()
        sys_ev_env = request.env['hr.rfid.event.system'].sudo()

        webstack_id = request.env['hr.rfid.webstack'].sudo().search([('serial', '=', str(post_data['convertor']))])
        status_code = 200

        # A sale is money: it is believed only from the module with the right
        # key. The base refuses the other one and writes it down.
        if webstack_id.key and webstack_id.key != post_data.get('key'):
            return super().post_event(**post)

        item_missing_err_str = _('Item number %d missing from vending machine configuration')
        item_cost_diff_err_str = _('Item %s has the cost of %f but vending reported it costs %f!')

        def ret_super():
            return super(HrRfidVending, self).post_event(**post)

        def ret_local(data):
            if not post and 'cmd' in data:
                return {'cmd': data['cmd']}
            return data

        def create_ev(controller, event, card, ev_num, item_sold_id=None, transaction_price=None,
                      item_number=None):
            try:
                event_time = controller.webstack_id.get_ws_time_str(post_data=event)
            except BadTimeException:
                # The money is already in the machine: written down with the time of now.
                controller.report_sys_ev(
                    f"Controller sent us an invalid date or time: {event['date']} {event['time']}", event)
                event_time = fields.Datetime.now()
            ev = {
                'event_action': ev_num,
                'event_time': event_time,
                'controller_id': controller.id,
                'ctrl_addr': controller.ctrl_id,
                'reader_id': controller.reader_ids.filtered(lambda r: r.number == event['reader']).id,
                'input_js': json.dumps(post_data),
            }
            if len(card) > 0:
                ev['card_id'] = card.id
                ev['employee_id'] = card.employee_id.id
            if item_sold_id is not None and len(item_sold_id) > 0:
                ev['item_sold_id'] = item_sold_id.id
            if transaction_price is not None:
                ev['transaction_price'] = transaction_price
            if item_number is not None:
                ev['item_sold'] = item_number
            return ev_env.create(ev)

        def get_item_price(controller, item, event, err_msg):
            """
            Gets an item's balance. If item does not exist, returns 0 and creates a system event with '
            err_msg' as error_description
            :param controller: Controller singleton
            :param item: Item singleton or empty set
            :param event: Event dictionary
            :param err_msg: Error message to be used in the system
                            event in case of the need to create a system event
            :return: 0 if item does not exist, else the cost of the item in human money
            """
            if len(item) == 0:
                controller.report_sys_ev(err_msg, event)
                return -1
            return controller._vending_price_of(item)

        def calc_balance(controller, event, second=False):
            if not second:
                received_balance = int(event['dt'][6:8], 16) * 0x10 + int(event['dt'][8:10], 16)
                return (received_balance * controller.scale_factor) / 100
            else:
                received_balance = int(event['dt'][10:12], 16) * 0x10 + int(event['dt'][12:14], 16)
                return (received_balance * controller.scale_factor) / 100

        def parse_event():
            controller = webstack_id.controllers.filtered(lambda r: r.ctrl_id == post_data['event']['id'])
            event = post_data['event']
            if len(controller) == 0:
                return ret_super()

            # If it's not a vending controller
            if controller.hw_version != '16':
                return ret_super()

            card_env = request.env['hr.rfid.card'].with_company(webstack_id.company_id).sudo()

            # TODO Move into function "deal_with_ev_64"
            if event['event_n'] == 64:
                card = card_env.with_context(active_test=False).search(
                    [('company_id', '=', webstack_id.company_id.id), ('number', '=', event['card'])])

                if len(card) == 0 or len(card.employee_id) == 0:
                    return ret_super()

                emp = card.employee_id

                if emp.hr_rfid_vending_in_attendance is True \
                        and emp.attendance_state != 'checked_in':
                    return ret_super()

                date = controller.webstack_id.get_ws_time(event)
                if date + datetime.timedelta(minutes=5) <= fields.Datetime.now():
                    ev = create_ev(controller, event, card, '64')
                    return ret_local(controller.webstack_id.check_for_unsent_cmd(status_code, ev))

                if event['bos'] < event['tos']:
                    ev = create_ev(controller, event, card, '64')
                    return ret_local(controller.webstack_id.check_for_unsent_cmd(status_code, ev))

                balance_str, balance = card.employee_id.get_employee_balance(controller)
                card_number = reduce(operator.add, list('0' + str(a) for a in card.number), '')

                ev = create_ev(controller, event, card, '64')
                if balance <= 0:
                    return ret_super()
                cmd = cmd_env.create({
                    'webstack_id': webstack_id.id,
                    'controller_id': controller.id,
                    'cmd': 'DB2',
                    'cmd_data': '4000' + card_number + balance_str,
                })
                ev.command_id = cmd
                return ret_local(cmd.send_command(status_code))
            # TODO Move into function "deal_with_ev_47"
            elif event['event_n'] == 47:
                card = card_env.with_context(active_test=False).search(
                    [('company_id', '=', webstack_id.company_id.id), ('number', '=', event['card'])])

                if len(card) == 0:
                    if event['card'] != '0000000000':
                        return ret_super()

                item_number = int(event['dt'][4:6], 16)
                calced_price = calc_balance(controller, event)
                item = None
                purchase_money = calced_price
                item_sold = None
                if item_number != 0:
                    item_sold = item_number
                    row_num = int((item_number - 1) / 4) + 1
                    item_num = item_number - 1
                    item_num %= 4
                    item_num += 1

                    if row_num < 1 or row_num > 18:
                        ev = create_ev(controller, event, card, '-1')
                        return ret_local(controller.webstack_id.check_for_unsent_cmd(status_code, ev))

                    rows_env = request.env['hr.rfid.ctrl.vending.row'].sudo()
                    row = rows_env.search([
                        ('controller_id', '=', controller.id),
                        ('row_num', '=', row_num)
                    ])

                    if len(row) == 0:
                        controller.create_vending_rows()
                        row = rows_env.search([
                            ('controller_id', '=', controller.id),
                            ('row_num', '=', row_num)
                        ])

                    if item_num == 1:
                        item = row.item1
                    elif item_num == 2:
                        item = row.item2
                    elif item_num == 3:
                        item = row.item3
                    else:
                        item = row.item4

                    item_price = get_item_price(controller, item, event, item_missing_err_str % item_number)
                    if item_price >= 0:
                        # In the cash box is what the buyer put in the machine. By a price
                        # list a card pays what the machine showed: the list may have
                        # changed after its prices were sent.
                        if not calced_price or (len(card) > 0 and not controller.pricelist_id):
                            purchase_money = item_price
                        if item_price != calced_price:
                            controller.report_sys_ev(
                                item_cost_diff_err_str % (item.name, item_price, calced_price), event)

                    # TODO Reduce item quantity

                if len(card) > 0:
                    ev = create_ev(controller, event, card, '47', item, purchase_money, item_number=item_sold)
                    card.employee_id.hr_rfid_vending_purchase(purchase_money, ev.id)
                else:
                    controller.cash_contained += purchase_money
                    ev = create_ev(controller, event, card, '47', item, purchase_money, item_number=item_sold)

                return ret_local(controller.webstack_id.check_for_unsent_cmd(status_code, ev))
            # TODO Move into function "deal_with_err_evs"
            elif event['event_n'] in [48, 49]:
                controller.report_sys_ev('Vending machine sent us an error', event)
                return ret_local(controller.webstack_id.check_for_unsent_cmd(status_code))
            elif event['event_n'] == 50:
                card = card_env.with_context(active_test=False).search(
                    [('company_id', '=', webstack_id.company_id.id), ('number', '=', event['card'])])

                if len(card) == 0:
                    if event['card'] != '0000000000':
                        return ret_super()

                item_number = int(event['dt'][4:6], 16)  # must be 99 (0x63)
                recharge_balance = calc_balance(controller, event, True)
                if len(card) > 0 and item_number == 99 and recharge_balance > 0:
                    ev = create_ev(controller, event, card, '50', transaction_price=recharge_balance)
                    card.employee_id.hr_rfid_vending_recharge_balance += ev.transaction_price
                    return ret_local(controller.webstack_id.check_for_unsent_cmd(status_code, ev))
            return ret_super()

        try:
            if 'event' in post_data:
                t0 = time.time()
                _logger.debug('Vending: Received=' + str(post_data))
                # A sale that failed is undone whole: no money moves for it.
                with request.env.cr.savepoint():
                    ret = parse_event()
                t1 = time.time()
                _logger.debug('Took %2.03f time to form response=%s' % ((t1 - t0), str(ret)))
            else:
                ret = ret_super()

            return ret
        except (KeyError, exceptions.UserError, exceptions.AccessError, exceptions.AccessDenied,
                exceptions.MissingError, exceptions.ValidationError,
                psycopg2.DataError, ValueError) as __:
            # commented DeferredException ^
            # TODO Fix sys events!!!====================================================================================
            webstack_id.report_sys_ev(description=traceback.format_exc(),
                                      post_data=json.dumps(post_data))
            _logger.debug('Vending: Caught an exception, returning status=500 and creating a system event')
            return {'status': 500}
        except BadTimeException:
            t = post_data['event']['date'] + ' ' + post_data['event']['time']
            ev_num = str(post_data['event']['event_n'])
            controller = webstack_id.controllers.filtered(lambda r: r.ctrl_id == post_data['event']['id'])
            controller.report_sys_ev(description=f'Controller sent us an invalid date or time: {t}',
                                     post_data=json.dumps(post_data))
            _logger.debug('Caught a time error, returning status=200 and creating a system event')
            return {'status': 200}
