# -*- coding: utf-8 -*-
import json

import werkzeug.wrappers

from odoo import http
import logging

from odoo.http import Response

from .controllers import polimex

_logger = logging.getLogger(__name__)

#: Where the modules send their reports.
REPORTS_PATH = '/hr/rfid/event'
#: The database was busy with the same records through all of Odoo's own tries.
BUSY_DATABASE = tuple(error.__name__ for error in polimex.RUN_AGAIN_ERRORS)


def _is_a_bare_report(self):
    """An old module sends its report alone and knows no envelope of JSON-RPC."""
    return self.request.httprequest.path == REPORTS_PATH and polimex.is_bare(self.jsonrequest)


def _must_come_again(error):
    """Whether a module that reads only the status line must keep its report.

    With "200" it would erase the event from the controller.
    """
    return (error.get('data') or {}).get('name', '').rpartition('.')[2] in BUSY_DATABASE


def _response(self, result=None, error=None):
    # A refusal (WebRfidController._refuse_the_module) is a ready reply.
    if isinstance(result, werkzeug.wrappers.Response):
        return result

    if _is_a_bare_report(self):
        if error is not None and _must_come_again(error):
            return Response('', status=500)
        if isinstance(result, dict):
            if list(result) == ['status']:
                # Handled: only a refusal has another code.
                return Response('', status=200)
            return self.request.make_json_response(result)

    request_id = self.jsonrequest.get('id')
    response = {'jsonrpc': '2.0', 'id': request_id}
    if error is not None:
        response['error'] = error
        error.pop('http_status', None)
    if result is not None:
        response['result'] = result

    return self.request.make_json_response(response)

setattr(http.JsonRPCDispatcher, '_response', _response)

# class CustomRoot(http.Root):

    # def get_request(self, httprequest):
    #     _logger.info('+++++++++++++++Custom root working!!!')
    #     return super(CustomRoot, self).get_request(httprequest)
        # deduce type of request
        # if httprequest.mimetype in ("application/json", "application/json-rpc"):
        #     return JsonRequest(httprequest)
        # else:
        #     return HttpRequest(httprequest)



# http.Root = CustomRoot
# http.root = CustomRoot()