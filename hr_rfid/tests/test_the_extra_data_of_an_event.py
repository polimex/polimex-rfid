"""The extra data of an event means what the controller that sent it means.

Every event carries a few extra bytes. A temperature controller puts the
measured temperature there; a door controller puts the PIN that was typed, or
nothing at all; a module of the new kind writes those bytes in hexadecimal,
so they may hold letters.

Read as a temperature whoever sent them, the bytes of a door controller that
were not two decimal numbers failed the whole report: the passage was not
recorded and the module was answered with an error.

What is promised:

- a passage is recorded whatever its extra data holds - letters included;
- a passage with no extra data at all is recorded;
- a temperature controller still has its reading written in the history of
  the sensor that took it.
"""

import json

from odoo.tests.common import HttpCase, tagged

GRANTED_AT_THE_FIRST_READER = 3
TEMPERATURE_NORMAL = 52
NO_CARD = "0000000000"


@tagged("post_install", "-at_install", "rfid", "rfid_extra_data")
class TestTheExtraDataOfAnEvent(HttpCase):
    readonly_enabled = False

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        for xmlid in (
            "hr_rfid.hr_rfid_read_ctrl_status_cron",
            "hr_rfid.hr_rfid_sync_ctrl_clock_cron",
            "hr_rfid.hr_rfid_set_card_active_inactive_status",
        ):
            cls.env.ref(xmlid).active = False
        company = cls.env.ref("base.main_company")
        cls.module = cls.env["hr.rfid.webstack"].create(
            {
                "name": "Extra Data Module",
                "serial": "234735",
                "key": "A1B2",
                "hw_version": "10.3",
                "version": "1.35",
                "active": True,
                "tz": "Europe/Sofia",
                "company_id": company.id,
            }
        )
        cls.ctrl = cls.env["hr.rfid.ctrl"].create(
            {
                "name": "Extra Data Door Ctrl",
                "ctrl_id": 34,
                "serial_number": "7734",
                "webstack_id": cls.module.id,
                "hw_version": "12",
                "sw_version": "030",
                "mode": 1,
                "inputs": 1,
                "outputs": 1,
                "readers": 1,
            }
        )
        cls.door = cls.env["hr.rfid.door"].create(
            {"name": "Extra Data Door", "number": 1, "controller_id": cls.ctrl.id}
        )
        cls.env["hr.rfid.reader"].create(
            {
                "name": "R1",
                "number": 1,
                "reader_type": "0",
                "mode": "01",
                "controller_id": cls.ctrl.id,
                "door_id": cls.door.id,
            }
        )
        employee = cls.env["hr.employee"].create({"name": "Somebody With A Badge"})
        cls.card = cls.env["hr.rfid.card"].create(
            {
                "number": "0012340735",
                "employee_id": employee.id,
                "company_id": company.id,
            }
        )

    def _event(self, ctrl_number, event_n, extra, card=NO_CARD):
        response = self.url_open(
            "/hr/rfid/event",
            data=json.dumps(
                {
                    "convertor": self.module.serial,
                    "key": self.module.key,
                    "event": {
                        "id": ctrl_number,
                        "cmd": "FA",
                        "tos": 9,
                        "bos": 8,
                        "err": 0,
                        "event_n": event_n,
                        "reader": 1,
                        "card": card,
                        "dt": extra,
                        "date": "15.03.26",
                        "time": "10:00:00",
                        "day": 7,
                    },
                }
            ),
            timeout=60,
            headers={"Content-Type": "application/json"},
        )
        self.env.cache.invalidate()
        self.assertEqual(response.status_code, 200, response.text[:2000])
        return response

    def _passages(self):
        return self.env["hr.rfid.event.user"].search([("door_id", "=", self.door.id)])

    def test_a_passage_with_letters_in_its_extra_data_is_recorded(self):
        self._event(34, GRANTED_AT_THE_FIRST_READER, "0A1F", card=self.card.number)

        self.assertEqual(len(self._passages()), 1)

    def test_a_passage_with_no_extra_data_is_recorded(self):
        self._event(34, GRANTED_AT_THE_FIRST_READER, "", card=self.card.number)

        self.assertEqual(len(self._passages()), 1)

    def test_a_temperature_controller_has_its_reading_kept(self):
        """NEGATIVE: for the controller that measures, the bytes are a temperature."""
        thermometer = self.env["hr.rfid.ctrl"].create(
            {
                "name": "Thermometer",
                "ctrl_id": 35,
                "serial_number": "7735",
                "webstack_id": self.module.id,
                "hw_version": "22",
                "sw_version": "740",
            }
        )
        sensor = self.env["hr.rfid.ctrl.th"].create(
            {
                "name": "Cold Room",
                "sensor_number": 1,
                "internal_number": "1",
                "controller_id": thermometer.id,
            }
        )

        self._event(35, TEMPERATURE_NORMAL, "0235")

        self.assertEqual(sensor.temperature, 23.5)
        history = self.env["hr.rfid.ctrl.th.log"].search([("th_id", "=", sensor.id)])
        self.assertEqual(history.mapped("temperature"), [23.5])
