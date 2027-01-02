# Copyright 2026 Polimex Holding Ltd.
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
"""Doors and outputs opened without a card are not somebody's refusal.

An iCON180 up to 7.48 reports "all doors opened by the external input" with
code 29, from 7.49 with code 32. The temperature controller with outputs moved
its "output switched by the time schedule" the same way in 7.45. Code 32 used
to mean only "arming or disarming refused", and that one always names the card.
Read in the sources of the controllers (24.12.2026).
"""

import json

from odoo.tests.common import HttpCase, tagged

from .common import read_english

NO_CARD = "0000000000"
ALL_DOORS = 15
SWITCHED_ON = 64


@tagged("standard", "post_install", "-at_install", "rfid_events")
class TestDoorsOpenedWithoutACard(HttpCase):
    # The endpoint writes records; HttpCase is read-only by default from 18.
    _registry_readonly_enabled = False

    def setUp(self):
        super().setUp()
        read_english(self.env)

    def _controller(self, hw_version, sw_version):
        module = self.env["hr.rfid.webstack"].create(
            {"name": "Module", "serial": "1000032", "key": "0000", "active": True}
        )
        return self.env["hr.rfid.ctrl"].create(
            {
                "name": "Controller",
                "ctrl_id": 1,
                "webstack_id": module.id,
                "hw_version": hw_version,
                "sw_version": sw_version,
            }
        )

    def _report(self, controller, code, card, reader, time="14:30:00"):
        """Post the event as the module does and return what the log holds."""
        response = self.url_open(
            "/hr/rfid/event",
            data=json.dumps(
                {
                    "convertor": controller.webstack_id.serial,
                    "key": controller.webstack_id.key,
                    "event": {
                        "id": controller.ctrl_id,
                        "cmd": "FA",
                        "tos": 1,
                        "bos": 1,
                        "event_n": code,
                        "time": time,
                        "day": 4,
                        "date": "24.12.26",
                        "card": card,
                        "reader": reader,
                        "dt": "0000",
                        "err": 0,
                    },
                }
            ),
            headers={"Content-Type": "application/json"},
        )
        self.assertEqual(response.status_code, 200)
        rows = self.env["hr.rfid.event.system"].search(
            [("webstack_id", "=", controller.webstack_id.id)]
        )
        return [
            (row.controller_id, row.event_action, row.error_description) for row in rows
        ]

    def test_doors_opened_from_outside_read_the_same_on_old_and_new_icon180(self):
        """The guard sees "External control", whatever the firmware is."""
        for code, firmware in ((29, "748"), (32, "749")):
            with self.subTest(firmware=firmware):
                controller = self._controller("10", firmware)
                self.assertEqual(
                    self._report(controller, code, NO_CARD, ALL_DOORS),
                    [(controller, "29", "External control")],
                )
                controller.webstack_id.unlink()

    def test_an_output_switched_by_the_schedule_is_not_a_refused_disarming(self):
        """Output 3 of the temperature controller goes on by its schedule."""
        controller = self._controller("23", "745")
        self.assertEqual(
            self._report(controller, 32, NO_CARD, 3 + SWITCHED_ON),
            [(controller, "29", "External control")],
        )

    def test_an_unknown_card_refused_at_a_zone_still_reads_as_refused(self):
        """An older iCON180 names the card it did not let arm the zone."""
        controller = self._controller("10", "741")
        if not controller.reader_ids:
            self.env["hr.rfid.reader"].create(
                {
                    "name": "R1",
                    "number": 1,
                    "reader_type": "0",
                    "controller_id": controller.id,
                }
            )
        self.assertEqual(
            self._report(controller, 32, "9999999998", 1 + 16),
            [(controller, "32", "Arm denied")],
        )
        self.assertIn(
            (controller, "33", "Could not find the card"),
            self._report(controller, 33, "9999999998", 1 + 16),
        )

    def test_a_known_person_refused_at_a_zone_is_named(self):
        """An older iCON180 refused this person at the zone: it is on their name."""
        controller = self._controller("10", "741")
        if not controller.reader_ids:
            self.env["hr.rfid.reader"].create(
                {
                    "name": "R1",
                    "number": 1,
                    "reader_type": "0",
                    "controller_id": controller.id,
                }
            )
        person = self.env["res.partner"].create(
            {"name": "Guard", "company_id": self.env.company.id}
        )
        card = self.env["hr.rfid.card"].create(
            {
                "number": "1000000032",
                "card_input_type": "w34",
                "contact_id": person.id,
                "company_id": self.env.company.id,
            }
        )
        controller.alarm_line_ids.unlink()
        zone = self.env["hr.rfid.ctrl.alarm"].create(
            {"name": "Zone 1", "line_number": 1, "controller_id": controller.id}
        )
        for armed, refused, time in (
            ("disarm", "5", "14:30:00"),
            ("arm", "15", "14:45:00"),
        ):
            with self.subTest(zone=armed):
                zone.armed = armed
                known = self.env["hr.rfid.event.user"].search(
                    [("card_id", "=", card.id)]
                )
                self.assertEqual(self._report(controller, 32, card.number, 1, time), [])
                event = (
                    self.env["hr.rfid.event.user"].search([("card_id", "=", card.id)])
                    - known
                )
                self.assertEqual(
                    (len(event), event.event_action, event.contact_id),
                    (1, refused, person),
                )
