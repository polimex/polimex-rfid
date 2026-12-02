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

from odoo.tests.common import tagged

from .test_a_module_reports_and_is_answered import ConversationCase

GRANTED_AT_THE_FIRST_READER = 3
TEMPERATURE_NORMAL = 52
NO_CARD = "0000000000"


@tagged("post_install", "-at_install", "rfid", "rfid_conversation", "rfid_extra_data")
class TestTheExtraDataOfAnEventIsReadByWhoSentIt(ConversationCase):
    def _event(self, ctrl_number, event_n, extra, card=NO_CARD, reader=1):
        return self.say(
            self.new,
            {
                "event": {
                    "id": ctrl_number,
                    "cmd": "FA",
                    "tos": 9,
                    "bos": 8,
                    "err": 0,
                    "event_n": event_n,
                    "reader": reader,
                    "card": card,
                    "dt": extra,
                    "date": "03.15.26",
                    "time": "10:00:00",
                    "day": 7,
                }
            },
            json_rpc=True,
        )

    def _passages(self):
        return self.UserEvent.search([("door_id", "=", self.new_door.id)])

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
                "webstack_id": self.new.id,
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
