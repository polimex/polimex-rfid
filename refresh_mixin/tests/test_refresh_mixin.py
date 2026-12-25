import logging
from types import SimpleNamespace
from unittest.mock import Mock, call, patch

import psycopg2

from odoo.exceptions import AccessError, ConcurrencyError
from odoo.models import get_public_method
from odoo.tests import common, tagged

from .common import a_consumer


@tagged("post_install", "-at_install", "refresh_mixin")
class TestRefreshMixin(common.TransactionCase):
    """Unit coverage for the refresh.mixin abstract model.

    The mixin's send_notice() helper is what every consumer model relies
    on. We exercise it directly with a stubbed recordset shape so the
    tests do not depend on which downstream module (e.g.
    hr_rfid_refresh_views) is installed alongside.
    """

    def _patch_bus(self):
        bus_cls = type(self.env["bus.bus"])
        return patch.object(bus_cls, "_sendone")

    def _make_stub(
        self,
        *,
        has_company=True,
        realtime_refresh=True,
        ids=(1, 2),
        extra_payload=None,
        companies=None,
    ):
        """Stub a recordset shape for send_notice().

        The company is a REAL res.company recordset: send_notice works on
        recordsets (sudo/filtered/ids), so a duck-typed object would test a
        contract nobody implements. `companies` overrides get_company_ids to
        cover a consumer whose record concerns several companies (shared
        hardware); by default the stub exercises the mixin's own single-company
        delegation.
        """
        Mixin = self.env["refresh.mixin"]

        company = self.env.company
        company.realtime_refresh = realtime_refresh
        stub = SimpleNamespace(
            _name=Mixin._name,
            _fields=({"company_id": object()} if has_company else {}),
            ids=list(ids),
            company_id=company if has_company else False,
            env=self.env,
            get_company_id=lambda: (
                company if has_company else self.env["res.company"]
            ),
            _get_refresh_payload_extra=lambda: (extra_payload or {}),
        )
        stub.get_company_ids = (
            (lambda: companies)
            if companies is not None
            else (lambda: Mixin.get_company_ids.__func__(stub))
        )
        self.company = company
        return stub, Mixin

    def test_send_notice_emits_record_changed_for_write(self):
        stub, Mixin = self._make_stub()
        with self._patch_bus() as mock_send:
            Mixin.send_notice.__func__(stub, "write")
        self.assertEqual(mock_send.call_count, 1)
        channel, notif_type, payload = mock_send.call_args.args[:3]
        self.assertEqual(channel, "polimex.refresh.mixin")
        self.assertEqual(notif_type, "polimex.refresh.mixin.record_changed")
        self.assertEqual(payload["operation"], "write")
        self.assertEqual(payload["record_ids"], [1, 2])
        self.assertEqual(payload["company_id"], self.company.id)
        self.assertEqual(payload["company_ids"], [self.company.id])

    def test_send_notice_emits_record_created_for_create(self):
        stub, Mixin = self._make_stub()
        with self._patch_bus() as mock_send:
            Mixin.send_notice.__func__(stub, "create")
        self.assertEqual(mock_send.call_count, 1)
        _, notif_type, payload = mock_send.call_args.args[:3]
        self.assertEqual(notif_type, "polimex.refresh.mixin.record_created")
        self.assertEqual(payload["operation"], "create")

    def test_send_notice_skipped_when_realtime_refresh_disabled(self):
        stub, Mixin = self._make_stub(realtime_refresh=False)
        with self._patch_bus() as mock_send:
            Mixin.send_notice.__func__(stub, "write")
        self.assertEqual(mock_send.call_count, 0)

    def test_send_notice_skipped_when_no_company_field(self):
        stub, Mixin = self._make_stub(has_company=False)
        with self._patch_bus() as mock_send:
            Mixin.send_notice.__func__(stub, "write")
        self.assertEqual(mock_send.call_count, 0)

    def test_unresolvable_company_does_not_warn(self):
        # A record whose company cannot be resolved is expected control flow
        # (global record, camera event with no populated relations, ...): the
        # refresh is skipped silently. It must NOT be logged at WARNING - that
        # floods the operator log on a normal create/write path.
        stub, Mixin = self._make_stub(has_company=False)
        logger = logging.getLogger("odoo.addons.refresh_mixin.models.refresh_mixin")
        with self._patch_bus(), self.assertNoLogs(logger, level="WARNING"):
            Mixin.send_notice.__func__(stub, "write")

    def test_extra_payload_is_merged(self):
        stub, Mixin = self._make_stub(
            extra_payload={"is_alert": True, "priority": 5},
        )
        with self._patch_bus() as mock_send:
            Mixin.send_notice.__func__(stub, "write")
        _, _, payload = mock_send.call_args.args[:3]
        self.assertTrue(payload["is_alert"])
        self.assertEqual(payload["priority"], 5)

    def test_payload_lists_every_company_concerned(self):
        """A record shared between companies (e.g. one access-control module
        serving two tenants) must reach the screens of ALL of them: the payload
        carries the full list, and `company_id` stays for older clients."""
        second = self.env["res.company"].create({"name": "Refresh Mixin Co 2"})
        second.realtime_refresh = True
        stub, Mixin = self._make_stub()
        both = self.env.company | second
        stub.get_company_ids = lambda: both
        with self._patch_bus() as mock_send:
            Mixin.send_notice.__func__(stub, "write")
        _, _, payload = mock_send.call_args.args[:3]
        self.assertEqual(set(payload["company_ids"]), set(both.ids))
        self.assertIn(payload["company_id"], both.ids)

    def test_only_companies_with_realtime_refresh_are_notified(self):
        """A company that switched realtime off is dropped from the list even
        when it shares the record."""
        quiet = self.env["res.company"].create({"name": "Refresh Mixin Quiet"})
        quiet.realtime_refresh = False
        stub, Mixin = self._make_stub()
        stub.get_company_ids = lambda: self.env.company | quiet
        with self._patch_bus() as mock_send:
            Mixin.send_notice.__func__(stub, "write")
        _, _, payload = mock_send.call_args.args[:3]
        self.assertEqual(payload["company_ids"], [self.company.id])

    # --- _refresh_ignore_fields: telemetry writes must stay off the bus ---

    def _notice_required(self, vals, *, ignore=frozenset(), on_write=True):
        Mixin = self.env["refresh.mixin"]
        stub = SimpleNamespace(
            _refresh_on_write=on_write,
            _refresh_ignore_fields=ignore,
        )
        return Mixin._refresh_notice_required.__func__(stub, vals)

    def test_telemetry_only_write_is_silent(self):
        """A device reporting 'still alive' every minute must not persist a
        bus row per report - that is what flooded bus_bus on a fleet of devices
        (~200K rows/day). A write touching ONLY ignored fields is silent."""
        self.assertFalse(
            self._notice_required(
                {"last_heartbeat": "2026-08-10 10:00:00"},
                ignore=frozenset({"last_heartbeat"}),
            )
        )

    def test_real_change_still_notifies_even_with_telemetry_aboard(self):
        """The dispatcher must learn IMMEDIATELY when a guard's phone loses
        GPS - a write mixing telemetry with a real state change notifies."""
        self.assertTrue(
            self._notice_required(
                {"last_heartbeat": "2026-08-10 10:00:00", "app_gps": False},
                ignore=frozenset({"last_heartbeat"}),
            )
        )

    def test_models_without_ignore_fields_keep_notifying(self):
        """Every existing consumer (hr_rfid doors, events, areas...) declares
        no ignore set - their behavior must not change."""
        self.assertTrue(self._notice_required({"name": "Door 1"}))

    def test_refresh_on_write_false_stays_silent(self):
        """A model that opted out of write notifications entirely
        (_refresh_on_write = False, e.g. NFC tags) must stay silent no
        matter what is written."""
        self.assertFalse(self._notice_required({"name": "Tag"}, on_write=False))

    def test_empty_write_keeps_notifying(self):
        """Deliberately pinned boundary: write({}) notified before this
        change and still does - the ignore set only silences writes that
        actually name ignored fields."""
        self.assertTrue(self._notice_required({}, ignore=frozenset({"last_heartbeat"})))

    def test_a_client_cannot_send_the_notice(self):
        """The notice makes every open dashboard of the model reload, so
        only the server sends it, on create and write. A remote caller
        (RPC, a button, the web client) is refused. The judge is the
        framework's own gate for remote calls, on the mixin and on a
        model that inherits it; the model's ordinary methods stay open."""
        with self.assertRaises(AccessError):
            get_public_method(self.env["refresh.mixin"], "send_notice")
        consumer = a_consumer(self.env)
        with self.assertRaises(AccessError):
            get_public_method(self.env[consumer], "send_notice")
        self.assertTrue(get_public_method(self.env[consumer], "write"))

    def test_write_consults_the_gate_on_a_real_consumer(self):
        """Wire-level proof in THIS repo: write() must ask
        _refresh_notice_required and honor its verdict. A merge that
        reverts write() to the unconditional `if self._refresh_on_write`
        form keeps every stub test green - only this test catches it."""
        consumer = a_consumer(self.env)
        cls = type(self.env[consumer])
        with (
            patch.object(cls, "_refresh_notice_required", return_value=False) as gate,
            patch.object(cls, "send_notice") as notice,
        ):
            self.env[consumer].browse().write({})
        gate.assert_called_once_with({})
        notice.assert_not_called()
        with (
            patch.object(cls, "_refresh_notice_required", return_value=True),
            patch.object(cls, "send_notice") as notice,
        ):
            self.env[consumer].browse().write({})
        notice.assert_called_once_with("write")

    def test_a_new_record_is_announced_only_when_the_model_asks(self):
        """A list of events shows the new ones at once; a list of cards does
        not reload for each new card."""
        consumer = a_consumer(self.env)
        cls = type(self.env[consumer])
        for asks in (True, False):
            with (
                self.subTest(asks=asks),
                patch.object(cls, "_refresh_on_create", asks),
                patch.object(cls, "send_notice") as notice,
            ):
                self.env[consumer].create([])
                self.assertEqual(notice.mock_calls, [call("create")] if asks else [])

    def test_a_lost_transaction_is_repeated_not_logged(self):
        """The extra data reads the database. When two people save at once the
        whole request is repeated by the server; the person sees no error."""
        stub, Mixin = self._make_stub()
        for error in (psycopg2.errors.SerializationFailure(), ConcurrencyError()):
            stub._get_refresh_payload_extra = Mock(side_effect=error)
            with (
                self.subTest(error=error),
                self._patch_bus(),
                self.assertRaises(type(error)),
            ):
                Mixin.send_notice.__func__(stub, "write")

    def test_a_faulty_extra_does_not_stop_the_refresh(self):
        stub, Mixin = self._make_stub()
        stub._get_refresh_payload_extra = Mock(side_effect=ValueError("broken"))
        logger = "odoo.addons.refresh_mixin.models.refresh_mixin"
        with self._patch_bus() as mock_send, self.assertLogs(logger, "WARNING"):
            Mixin.send_notice.__func__(stub, "write")
        self.assertEqual(mock_send.call_count, 1)
