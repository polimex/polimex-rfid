# Part of Polimex Modules. See LICENSE file for full copyright and licensing details.
"""A vending machine behind a module that Odoo does not accept is refused as any
other, and a sale that could not be handled is written down for the operator."""

import json
from datetime import datetime
from unittest.mock import patch

from odoo.tests.common import HttpCase, tagged
from odoo.tools import mute_logger

CARD = "0012340009"
MAIN = "odoo.addons.hr_rfid_vending.controllers.main"


@tagged("post_install", "-at_install", "rfid", "rfid_vending")
class TestARefusedVendingModuleIsSeen(HttpCase):
    def setUp(self):
        super().setUp()
        self.env["res.lang"]._activate_lang("en_US")
        self.env.company.partner_id.lang = "en_US"
        self.module = self.env["hr.rfid.webstack"].create(
            {
                "name": "Canteen",
                "serial": "470311",
                "key": "AB12",
                "hw_version": "10.3",
                "version": "1.35",
                "tz": "UTC",
                "active": True,
            }
        )
        self.machine = self.env["hr.rfid.ctrl"].create(
            {
                "name": "Coffee",
                "ctrl_id": 5,
                "webstack_id": self.module.id,
                "hw_version": "16",
            }
        )
        self.env["hr.rfid.reader"].create(
            {
                "name": "Coffee reader",
                "number": 1,
                "reader_type": "0",
                "controller_id": self.machine.id,
            }
        )
        self.buyer = self.env["hr.employee"].create({"name": "Buyer"})
        self.env["hr.rfid.card"].create({"number": CARD, "employee_id": self.buyer.id})
        self.env["hr.rfid.command"].search(
            [("webstack_id", "=", self.module.id)]
        ).unlink()

    def _sells(self, bare=False, key="AB12", without=None, **changes):
        """The machine sold something for the card, for 10 units."""
        now = datetime.utcnow()
        event = {
            "bos": 1,
            "tos": 1,
            "card": CARD,
            "cmd": "FA",
            "date": now.strftime("%m.%d.%y"),
            "day": 1,
            "dt": "000000000A0000",
            "time": now.strftime("%H:%M:%S"),
            "err": 0,
            "event_n": 47,
            "id": self.machine.ctrl_id,
            "reader": 1,
            **changes,
        }
        event.pop(without, None)
        report = {"convertor": self.module.serial, "key": key, "event": event}
        self.env.flush_all()
        reply = self.url_open(
            "/hr/rfid/event",
            data=json.dumps(report if bare else {"jsonrpc": "2.0", "params": report}),
            timeout=30,
            headers={"Content-Type": "application/json"},
        )
        self.env.invalidate_all()
        return reply

    def _sales(self):
        return self.env["hr.rfid.vending.event"].search(
            [("controller_id", "=", self.machine.id)]
        )

    def _rows(self):
        return self.env["hr.rfid.event.system"].search(
            [("webstack_id", "=", self.module.id)]
        )

    def test_an_accepted_module_records_the_sale(self):
        """NEGATIVE: with the envelope and without it, as before."""
        for bare in (False, True):
            with self.subTest(bare=bare):
                self._sales().unlink()
                self.assertEqual(self._sells(bare).status_code, 200)
                self.assertEqual(self._sales().employee_id, self.buyer)
                self.assertFalse(self._rows())

    def test_a_module_that_has_no_key_yet_sells_as_before(self):
        """NEGATIVE: a module just set up has not said its key to Odoo."""
        self.module.key = False
        self._sells()
        self.assertEqual(len(self._sales()), 1)

    def test_a_refused_module_is_seen_and_sells_nothing(self):
        for key, active, why in (
            ("DEAD", True, "Webstack key and key in json did not match"),
            ("AB12", False, "Webstack is not active"),
        ):
            for bare in (False, True):
                with self.subTest(why=why, bare=bare):
                    self._rows().unlink()
                    self.module.active = active
                    reply = self._sells(bare, key)
                    if bare:
                        self.assertEqual(reply.status_code, 400)
                    else:
                        self.assertEqual(reply.json()["result"], {"status": 400})
                    self.assertFalse(self._sales())
                    self.assertEqual(self._rows().mapped("error_description"), [why])

    def test_a_report_of_another_device_is_answered(self):
        """NEGATIVE: a device that is not a module sends no number of one."""
        reply = self.url_open(
            "/hr/rfid/event",
            data=json.dumps({"something": "else"}),
            headers={"Content-Type": "application/json"},
        )
        self.assertEqual((reply.status_code, reply.text), (200, ""))

    @mute_logger(MAIN)
    def test_a_sale_that_could_not_be_handled_is_written_down(self):
        Employee = type(self.env["hr.employee"])
        with patch.object(
            Employee, "hr_rfid_vending_purchase", side_effect=ValueError("no such sale")
        ):
            reply = self._sells()
        self.assertEqual(reply.json().get("result"), {"status": 500})
        self.assertIn("no such sale", self._rows().error_description)
        self.assertEqual(self._rows().controller_id, self.machine)
        self.assertFalse(self._sales())

    @mute_logger(MAIN, "odoo.sql_db")
    def test_a_sale_the_database_refuses_is_written_down(self):
        """The card is of a visitor, and only employees have a balance."""
        visitor = self.env["res.partner"].create({"name": "Visitor"})
        card = self.env["hr.rfid.card"].create(
            {"number": "0012340010", "contact_id": visitor.id}
        )
        reply = self._sells(card=card.number)
        self.assertEqual(reply.json().get("result"), {"status": 500})
        self.assertIn("employee_id", self._rows().error_description)
        self.assertFalse(self._sales())

    @mute_logger(MAIN)
    def test_a_sale_that_leaves_something_out_is_written_down(self):
        for missing in ("date", "dt", "card"):
            with self.subTest(missing=missing):
                self._rows().unlink()
                reply = self._sells(without=missing)
                self.assertEqual(reply.json().get("result"), {"status": 500})
                self.assertIn(f"KeyError: '{missing}'", self._rows().error_description)
                self.assertFalse(self._sales())

    @mute_logger(MAIN)
    def test_a_sale_for_cash_that_failed_leaves_the_cash_box_as_it_was(self):
        before = self.machine.cash_contained
        for wrong in ({"without": "reader"}, {"date": "99.99.99"}):
            with self.subTest(wrong=wrong):
                self._sells(card="0000000000", **wrong)
                self.assertEqual(self.machine.cash_contained, before)
                self.assertFalse(self._sales())

    def test_a_sale_for_cash_is_in_the_cash_box_at_the_price_reported(self):
        """An item that is not in the price table, and a sale with no item."""
        # The machine counts money in units of 5 hundredths: row 0x14, byte 7.
        self.machine.io_table = "0" * 316 + "0005"
        price = 10 * 5 / 100
        for dt in ("000005000A0000", "000000000A0000"):
            with self.subTest(dt=dt):
                before = self.machine.cash_contained
                self._sales().unlink()
                self._sells(card="0000000000", dt=dt)
                self.assertAlmostEqual(self.machine.cash_contained - before, price)
                self.assertAlmostEqual(self._sales().transaction_price, price)

    @mute_logger(MAIN)
    def test_a_sale_with_a_wrong_time_is_written_down(self):
        reply = self._sells(date="99.99.99")
        self.assertEqual(reply.json().get("result"), {"status": 200})
        row = self._rows()
        self.assertIn("invalid date or time: 99.99.99", row.error_description)
        self.assertEqual((row.event_action, row.controller_id), ("47", self.machine))
