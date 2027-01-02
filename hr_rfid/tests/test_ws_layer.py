# Copyright 2026 Polimex Holding Ltd..
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
"""Unit tests for the WebSocket (Odoo bus) transport layer - package A of
docs/odoo-bus/ODOO_BUS_ODOO_PLAN.md (esp32 repo); wire contract in
ODOO_BUS_PROTOCOL_SPEC.md."""
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import Mock, patch

from odoo import fields
from odoo.tests.common import tagged

from odoo.addons.hr_rfid.models import hr_rfid_webstack_ws
from odoo.addons.hr_rfid.models.hr_rfid_webstack_ws import BYE, WS_PROTO_VERSION
from odoo.addons.hr_rfid.tests.common import RFIDAppCase
from odoo.addons.hr_rfid.tests.ws_common import RealTimeModule

import logging

_logger = logging.getLogger(__name__)


@tagged('standard', 'post_install', '-at_install', 'rfid', 'rfid_ws')
class TestWsLayer(RFIDAppCase):
    """Channel naming, publish helper, presence, provisioning, a new key."""

    def _ws(self):
        return self.test_webstack_10_3_id

    # ------------------------------------------------------------------
    # Enable / disable / re-key
    # ------------------------------------------------------------------

    def test_enable_does_not_mint_a_secret(self):
        ws = self._ws()
        self.assertFalse(ws.ws_enabled)
        key_before = ws.sudo().key
        ws.action_ws_enable()
        self.assertTrue(ws.ws_enabled)
        self.assertTrue(ws.ws_provision_pending)
        # The module makes its own key and a person approves it.
        self.assertEqual(ws.sudo().key, key_before,
                         'the key for the reports over HTTP is not touched')
        self.assertEqual(ws.ws_key_state, 'none')

    def test_disable_keeps_key(self):
        ws = self._ws()
        ws.action_ws_enable()
        key = ws.sudo().key
        ws.action_ws_disable()
        self.assertFalse(ws.ws_enabled)
        self.assertEqual(ws.sudo().key, key, 'disable must not clear the key')

    def test_a_connected_module_is_told_that_real_time_is_off(self):
        """It hears a goodbye it can believe and its connection is closed: then it
        reports over HTTP. Left connected, nobody would listen to it."""
        ws = self._ws()
        module = RealTimeModule.live(ws)
        connection = SimpleNamespace(
            _channels={('db', ws._ws_channel())}, _disconnect=Mock())
        with (
            patch.object(type(self.env['bus.bus']), '_sendone') as sendone,
            patch.object(hr_rfid_webstack_ws, '_websocket_instances', [connection]),
        ):
            ws.action_ws_disable()
        ((kind, said),) = [
            module.take(*call.args[-3:]) for call in sendone.call_args_list
            if str(call.args[-3]).startswith('hr_rfid#')]
        self.assertEqual((kind, said['reason']), (BYE, 'disabled'))
        connection._disconnect.assert_called_once()

    def test_a_new_key_forgets_both_keys(self):
        """A module that was reset comes with other ones: the short one is taken
        from its next report over HTTP, the secure one waits for a person."""
        ws = self._ws()
        RealTimeModule.live(ws)
        self.assertTrue(ws.sudo().key)
        self.assertEqual(ws.ws_key_state, 'allowed')
        ws.action_ws_rekey()
        self.assertFalse(ws.sudo().key)
        self.assertEqual(ws.ws_key_state, 'none')
        self.assertTrue(ws.ws_provision_pending)

    # ------------------------------------------------------------------
    # Channel + publish helper
    # ------------------------------------------------------------------

    def test_only_the_module_can_name_its_channel(self):
        ws = self._ws()
        module = RealTimeModule.live(ws)
        self.assertEqual(
            ws._ws_channel(), 'hr_rfid#%s#%s' % (ws.serial, module.own_channel))
        self.assertNotEqual(module.own_channel, ws.sudo().key)

    def _nothing_goes_out(self, ws):
        with patch.object(type(self.env['bus.bus']), '_sendone') as sendone:
            self.assertFalse(ws._ws_send('hr_rfid.sync', {'pending_cmds': 1}))
        sendone.assert_not_called()

    def test_send_requires_enabled(self):
        ws = self._ws()
        RealTimeModule.live(ws)
        ws.sudo().ws_enabled = False
        self._nothing_goes_out(ws)

    def test_send_requires_a_live_connection(self):
        """Real time turned on and the short key known are not one."""
        ws = self._ws()
        ws.action_ws_enable()
        self.assertTrue(ws.sudo().key)
        self._nothing_goes_out(ws)

    def test_send_publishes_on_device_channel(self):
        ws = self._ws()
        module = RealTimeModule.live(ws)
        with patch.object(type(self.env['bus.bus']), '_sendone') as sendone:
            self.assertTrue(ws._ws_send('hr_rfid.sync', {'pending_cmds': 2}))
        (call,) = sendone.call_args_list
        kind, payload = module.take(*call.args[-3:])
        self.assertEqual((kind, payload['pending_cmds']), ('hr_rfid.sync', 2))

    def test_nothing_goes_out_after_a_new_key_was_asked_for(self):
        ws = self._ws()
        RealTimeModule.live(ws)
        ws.action_ws_rekey()
        self._nothing_goes_out(ws)

    # ------------------------------------------------------------------
    # Presence
    # ------------------------------------------------------------------

    def test_ws_online_compute_and_search(self):
        ws = self._ws()
        Webstack = self.env['hr.rfid.webstack']
        self.assertFalse(ws.ws_online, 'disabled -> offline')
        ws.action_ws_enable()
        self.assertFalse(ws.ws_online, 'no activity yet -> offline')
        ws._ws_touch()
        self.assertTrue(ws.ws_online)
        self.assertIn(ws, Webstack.search([('ws_online', '=', True)]))
        # stale activity -> offline (older than 2 heartbeat intervals)
        ws.sudo().ws_last_seen = fields.Datetime.now() - timedelta(
            seconds=3 * ws._ws_hb_interval())
        ws.invalidate_recordset(['ws_online'])
        self.assertFalse(ws.ws_online)
        self.assertIn(ws, Webstack.search([('ws_online', '=', False)]))
        self.assertNotIn(ws, Webstack.search([('ws_online', '=', True)]))

    # ------------------------------------------------------------------
    # Provisioning over the classic HTTP reply (SPEC §10)
    # ------------------------------------------------------------------

    def test_provision_payload_only_when_pending(self):
        ws = self._ws()
        base = {'status': 200}
        self.assertEqual(ws._ws_provision_payload(base), base,
                         'nothing pending -> untouched reply')
        ws.action_ws_enable()   # sets ws_provision_pending
        result = ws._ws_provision_payload(base)
        self.assertEqual(result['status'], 200)
        block = result['ws']
        self.assertEqual(block['en'], 1)
        # No secret travels down: the module makes its key itself.
        self.assertEqual(sorted(block), ['db', 'en', 'proto', 'url'])
        self.assertEqual(block['db'], self.env.cr.dbname)
        self.assertTrue(block['url'])
        self.assertEqual(block['proto'], WS_PROTO_VERSION)
        # the original dict is not mutated (the reply may be reused)
        self.assertNotIn('ws', base)

