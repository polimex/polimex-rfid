# Copyright 2026 Polimex Holding Ltd.
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
"""A module with a barcode reader, as the tests see it.

The documents are the ones its firmware sends (the contract of the module's
barcode exchange): the scans carry ``serial`` as a number and ``security`` as
four hexadecimal characters, the answers and the errors carry ``serial`` as
text and ``security`` as a decimal number.
"""

import json
import time
from unittest.mock import patch

from odoo import Command
from odoo.tools import mute_logger

from odoo.addons.hr_rfid.tests.common import RFIDHttpCase

EXCHANGE_LOGGER = "odoo.addons.hr_rfid.models.hr_rfid_barcode_exchange"
SCAN_LOGGER = "odoo.addons.hr_rfid.models.hr_rfid_barcode_scan"
BARCODE_URL = "/hr/rfid/barcode"
SERIAL = 481234
KEY = "1A2B"
KEY_AS_NUMBER = 6699
PREFIX = "?"


class BarcodeCase(RFIDHttpCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        # The tests read English, whatever the language of the database.
        cls.env["res.lang"]._activate_lang("en_US")
        cls.company = cls.env.company
        cls.company.partner_id.lang = "en_US"
        cls.module = cls._a_module(str(SERIAL), KEY)
        cls.Scan = cls.env["hr.rfid.barcode.scan"]
        cls.Exchange = cls.env["hr.rfid.barcode.exchange"]
        cls.UserEvent = cls.env["hr.rfid.event.user"]
        cls.SystemEvent = cls.env["hr.rfid.event.system"]
        cls.barcode_type = cls.env.ref("hr_rfid.hr_rfid_card_type_barcode")
        cls.test_department_id.hr_rfid_allowed_access_groups = [
            Command.link(cls.test_ag_partner_1.id)
        ]
        cls.employee_card = cls._a_barcode_card(
            "1111122222", employee_id=cls.test_employee_id.id
        )
        cls.client_card = cls._a_barcode_card(
            "1111133333", contact_id=cls.test_partner.id
        )

    @classmethod
    def _a_module(cls, serial, key, company=None, **vals):
        return cls.env["hr.rfid.webstack"].create(
            {
                "name": "Barcode Module %s" % serial,
                "serial": serial,
                "key": key,
                "company_id": (company or cls.company).id,
                "available": "a",
                "tz": "Europe/Sofia",
                "active": True,
                **vals,
            }
        )

    @classmethod
    def _a_barcode_card(cls, number, **owner):
        return cls.env["hr.rfid.card"].create(
            {
                "number": number,
                "card_input_type": "w34",
                "card_type": cls.barcode_type.id,
                "company_id": cls.company.id,
                **owner,
            }
        )

    @classmethod
    def _open_the_door_to_everybody(cls, module=None):
        """The installer puts the door of the barcode readers in the access
        groups of the employees and of the clients."""
        module = module or cls.module
        door = module._bc_reader(1).door_ids
        module._bc_reader(2)
        for group in (cls.test_ag_employee_1, cls.test_ag_partner_1):
            group.add_doors(door)
        return door

    def setUp(self):
        super().setUp()
        self.scans_shown = 0
        # Outside a scheduler, _commit_progress commits; the test keeps its
        # transaction (sms_twilio/tests/test_sms_twilio.py does the same).
        self.patch(
            self.registry["ir.cron"],
            "_commit_progress",
            lambda cron, processed=0, remaining=None, **kwargs: 1,
        )

    # -- what a module sends -------------------------------------------
    def _post(self, document, url=BARCODE_URL):
        body = document if isinstance(document, bytes) else json.dumps(document)
        response = self.url_open(
            url, data=body, timeout=60, headers={"Content-Type": "application/json"}
        )
        self.env.invalidate_all()
        return response

    def _scans(self, events, module=None, key=KEY, url=BARCODE_URL):
        """The document of the scans."""
        serial = int((module or self.module).serial)
        return self._post({"events": events, "security": key, "serial": serial}, url)

    def _quick(self, code, reader=1, event_type=2, ago=0, **more):
        """The one event of a scan somebody waits for at the reader; every
        next one is a second later, as people pass.

        What the module could check but not find (type 2) comes as read and,
        in ``code``, without the prefix; a code of a wrong length (6) without
        the prefix in both; a wrong prefix (7) and a clock that is not set (3)
        only as read - so for these ``code`` is what the reader read. Newer
        software that finds its prefix sends (3) like (2), with the kind of the
        code: ``_quick(code, event_type=3, bc_t=1)``."""
        self.scans_shown += 1
        checked = event_type in (2, 6) or (event_type == 3 and more.get("bc_t"))
        event = {
            "bc_t": 1 if checked else 0,
            "data": PREFIX + code if checked and event_type != 6 else code,
            "hardware": 2,
            "q": 1,
            "timestamp": 0
            if event_type == 3
            else int(time.time()) - 5 + self.scans_shown - ago,
            "type": event_type,
            "where": reader,
        }
        if checked:
            event["code"] = code
        event.update(more)
        return event

    def _kept(self, code, event_type, ago, port=0):
        """An event of a batch, from the memory of the module."""
        return {
            "bc_t": 0,
            "data": code,
            "hardware": 2,
            "timestamp": int(time.time()) - ago,
            "type": event_type,
            "where": port,
        }

    def _ask(self, code, reader=1, **more):
        """Somebody shows a code at the reader: the one command that comes back."""
        reply = self._scans([self._quick(code, reader, **more)])
        self.assertEqual(reply.status_code, 200, reply.text)
        commands = reply.json()
        self.assertEqual(len(commands), 1, "a scan somebody waits for is answered")
        return commands[0]

    def _report(self, command, result=0):
        """The module says how it carried out our answer."""
        line = {"id": command["id"], "result": result}
        if result == 0:
            line["data"] = 17
        reply = self._post(
            {
                "results": [line],
                "security": KEY_AS_NUMBER,
                "serial": str(SERIAL),
            }
        )
        self.assertEqual((reply.status_code, reply.json()), (200, []))
        return reply

    def _break_the_handling(self):
        return patch.object(
            type(self.env["hr.rfid.barcode.validator"]),
            "_bc_decide",
            side_effect=RuntimeError("the validator broke"),
        )

    def _a_failed_request(self, code, module=None, key=KEY, **more):
        """A scan whose handling breaks: the request stays, failed."""
        with self._break_the_handling(), mute_logger(EXCHANGE_LOGGER):
            reply = self._scans([self._quick(code, **more)], module=module, key=key)
        self.assertEqual((reply.status_code, reply.json()), (200, []))
        exchange = self.Exchange.search([("state", "=", "failed")], limit=1)
        self.assertEqual(exchange.webstack_id, module or self.module)
        return exchange

    # -- what became of it ----------------------------------------------
    def _keep_what_modules_say(self):
        """The setting that keeps the raw text of a report on its system event."""
        self.env["ir.config_parameter"].sudo().set_param(
            "hr_rfid.save_webstack_communications", "true"
        )

    def _module_events(self, module=None):
        """What the system events of the module say."""
        return self.SystemEvent.search(
            [("webstack_id", "=", (module or self.module).id)]
        ).mapped("error_description")

    def _actions(self, card):
        """What the events of this card say, oldest first."""
        return self.UserEvent.search([("card_id", "=", card.id)], order="id").mapped(
            "event_action"
        )

    def _scan_of(self, command):
        return self.Scan.browse(command["id"])
