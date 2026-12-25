# Copyright 2026 Polimex Holding Ltd.
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
"""One paid package of visits, used with a card at one door and with a code
on the phone at another - and what is left of it when the module at the door
with the card had no connection."""

from datetime import timedelta
from zoneinfo import ZoneInfo

from odoo import fields
from odoo.tests.common import tagged

from odoo.addons.hr_rfid.tests.barcode import BarcodeCase
from odoo.addons.hr_rfid.tests.hardware import one_door


@tagged("post_install", "-at_install", "rfid", "rfid_barcode", "rfid_one_subscription")
class TestOneSubscriptionCardAndCode(BarcodeCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._open_the_door_to_everybody()
        cls.turnstile, cls.way_in, _out = one_door(cls.env, "Turnstile", "7401", 1)
        cls.test_ag_partner_1.add_doors(cls.turnstile)
        cls.access = cls.test_partner_ag_rel
        cls.access.write({"visits_counting": True, "permitted_visits": 2})
        cls.card = cls.test_card_partner

    def _passes_with_the_card(self, minutes_ago=0):
        """The controller let the card in; the module says so, now or later."""
        moment = (
            (fields.Datetime.now() - timedelta(minutes=minutes_ago))
            .replace(tzinfo=ZoneInfo("UTC"))
            .astimezone(ZoneInfo("Europe/Sofia"))
        )
        module = self.turnstile.controller_id.webstack_id
        reply = self._post(
            {
                "convertor": module.serial,
                "key": module.key,
                "event": {
                    "bos": 1,
                    "tos": 1,
                    "card": self.card.number,
                    "cmd": "FA",
                    "time": moment.strftime("%H:%M:%S"),
                    "date": moment.strftime("%m.%d.%y"),
                    "day": moment.isoweekday(),
                    "dt": "00000000000000",
                    "err": 0,
                    "event_n": 3,
                    "id": self.turnstile.controller_id.ctrl_id,
                    "reader": 1,
                },
            },
            url="/hr/rfid/event",
        )
        self.assertEqual(reply.status_code, 200, reply.text)

    def _is_in_the_controller(self):
        return self.turnstile in self.card.door_rel_ids.door_id

    def test_the_card_and_the_code_take_from_the_same_visits(self):
        self.assertTrue(self._is_in_the_controller())
        code = self.client_card.barcode_number

        self._report(self._ask(code))
        self.assertEqual(self.access.visits_counter, 1)
        self.assertTrue(self._is_in_the_controller())
        self._passes_with_the_card()

        self.assertEqual(self.access.visits_counter, 2)
        self.assertFalse(self._is_in_the_controller(), "the card is taken off")
        self.assertEqual(self._ask(code)["cmd"]["type"], 1, "the code is refused")

    def test_the_visits_over_the_paid_ones_without_a_connection(self):
        """The controller knows the card, not how many visits are left: it lets
        it in every time until the module is back. Every passage is recorded,
        the paid visits are used up, and the card is taken off only then."""
        for minutes_ago, still_in in (
            (50, True),
            (40, False),
            (30, False),
            (20, False),
        ):
            self._passes_with_the_card(minutes_ago)
            self.assertEqual(self._is_in_the_controller(), still_in, minutes_ago)

        self.assertEqual(self._actions(self.card), ["1"] * 4)
        self.assertEqual(self.access.visits_counter, 2)
        self.assertEqual(self._ask(self.client_card.barcode_number)["cmd"]["type"], 1)
