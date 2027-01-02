# Copyright 2027 Polimex Holding Ltd.
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
"""The simulated module of ``tools/`` is let in and served as a real one.

Only the network is replaced: what it sends goes into the entry of the real-time
connection, and it reads what Odoo publishes on the channels it listens on."""

import importlib.util
import itertools
import json
import time
from types import SimpleNamespace
from unittest.mock import patch

from odoo.tests import tagged
from odoo.tools.misc import file_path

from odoo.addons.hr_rfid.tests.common import RFIDAppCase
from odoo.addons.hr_rfid.tests.ws_common import RealTimeModule, approve


class Line:
    """The connection: in place of the simulator's own ``WsClient``."""

    def __init__(self, webstack):
        self.webstack = webstack
        # Lends the way in; who speaks is the simulator.
        self.entry = RealTimeModule(webstack.env, webstack.serial)
        self.channels, self.waiting, self.number = [], [], 0

    def send_text(self, text):
        frame = json.loads(text)
        if frame["event_name"] == "subscribe":
            self.channels = frame["data"]["channels"]
            return
        for channel, kind, payload in self.entry.serve_raw(frame["data"]):
            if channel in self.channels:
                self.number += 1
                message = {"type": kind, "payload": json.loads(json.dumps(payload))}
                self.waiting.append({"id": self.number, "message": message})

    def recv_text(self, timeout=None):
        if not self.waiting:
            raise TimeoutError("nothing was published for the module")
        return json.dumps([self.waiting.pop(0)])


@tagged("standard", "post_install", "-at_install", "rfid", "rfid_ws")
class TestTheSimulatorSpeaksAsAModule(RFIDAppCase):
    def test_it_is_approved_and_walks_through_its_scenario(self):
        webstack = self.test_webstack_10_3_id
        webstack.action_ws_enable()
        spec = importlib.util.spec_from_file_location(
            "odoo_bus_device_sim", file_path("hr_rfid/tools/odoo_bus_device_sim.py")
        )
        simulator = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(simulator)
        device = simulator.Device(
            SimpleNamespace(
                http="http://localhost",
                ws="ws://localhost",
                db=self.env.cr.dbname,
                serial=webstack.serial,
                key=webstack.sudo().key,
                secret=None,
                approve_wait=60,
                polimex_ws=file_path("polimex_ws"),
            )
        )
        approved = []

        def wait(seconds):
            """A person looks at the form while the simulator waits."""
            if webstack.ws_key_state == "waiting":
                approved.append(webstack.ws_check_code)
                approve(webstack)

        seconds = itertools.count(1798884000)
        localtime = time.localtime

        def a_second_later(*moment):
            """Every look at the clock falls in another second."""
            return localtime(*moment or (next(seconds),))

        def checkin(_device, _extra):
            return webstack._ws_provision_payload({"status": 200})

        def connect(simulated):
            simulated.ws = Line(webstack)

        with (
            patch.object(simulator.Device, "http_checkin", checkin),
            patch.object(simulator.Device, "connect_ws", connect),
            patch.object(simulator.time, "sleep", wait),
            patch.object(simulator.time, "localtime", a_second_later),
            patch.object(simulator, "log"),
        ):
            failures = simulator.scenario_single(device)
        self.assertEqual(failures, [])
        self.assertEqual(
            approved,
            [device.signing.check_code(device.secret, device.serial)],
            "a person approved the key of the simulator, once",
        )
        self.assertTrue(webstack.ws_online)
