# -*- coding: utf-8 -*-
import json

import werkzeug.wrappers

from odoo import http
import logging

from odoo.http import Response
from odoo.tools import date_utils

_logger = logging.getLogger(__name__)


# def _json_response(self, result=None, error=None):
#     response = {
#         'jsonrpc': '2.0',
#         'id': self.jsonrequest.get('id')
#         }
#     if error is not None:
#         response['error'] = error
#     if result is not None:
#         response['result'] = result
#
#     mime = 'application/json'
#     if not self.jsonrequest.get('id', False) and not self.jsonrequest.get('jsonrpc', False) and (result is not None):
#         # Non RPC Request not needed to respond with RPC structure
#         body = json.dumps(result, default=date_utils.json_default)
#         if result.get('status', False) and len(result) == 1:
#             body = ''
#             return Response(
#                 body, status=result.get('status', 200),
#                 headers=[('Content-Type', mime), ('Content-Length', len(body))]
#             )
#     else:
#         body = json.dumps(response, default=date_utils.json_default)
#
#     return Response(
#         body, status=error and error.pop('http_status', 200) or 200,
#         headers=[('Content-Type', mime), ('Content-Length', len(body))]
#     )

#: The database was busy with the same records through all of Odoo's own tries.
BUSY_DATABASE = ('SerializationFailure', 'DeadlockDetected', 'LockNotAvailable', 'TransactionRollbackError')


def _must_come_again(report, error):
    """Whether a module that reads only the status line must keep its report.

    With "200" it would erase the event from the controller.
    """
    if not error or report.get('id') or report.get('jsonrpc') or 'convertor' not in report:
        return False
    return (error.get('data') or {}).get('name', '').rpartition('.')[2] in BUSY_DATABASE


def _response(self, result=None, error=None):
    if _must_come_again(self.jsonrequest, error):
        return Response('', status=500)

    # A refusal (WebRfidController._refuse_the_module) is a ready reply.
    if isinstance(result, werkzeug.wrappers.Response):
        return result

    response = {'jsonrpc': '2.0', 'id': self.request_id}
    if error is not None:
        response['error'] = error
    if result is not None:
        response['result'] = result

    if not self.jsonrequest.get('id', False) and not self.jsonrequest.get('jsonrpc', False) and (result is not None):
        # Non RPC Request not needed to respond with RPC structure
        # body = json.dumps(result, default=date_utils.json_default)
        response = result
        if result.get('status', False) and len(result) == 1:
            # response = {}
            return Response('', status=200)

    return self.request.make_json_response(response)


setattr(http.JsonRPCDispatcher, '_response', _response)
