"""The limits of a temperature controller, each checked by its own range.

A person sets when a cold store or a server room raises an alarm: a high and a
low limit, how far the temperature must come back before the alarm clears
(hysteresis, 0.5 to 9 degrees), and how often the controller reports. A value
the controller cannot hold is refused where it is typed in. What the
controller itself reports is a fact and is always recorded.
"""

from unittest.mock import patch

from odoo.exceptions import ValidationError
from odoo.tests.common import TransactionCase, tagged


@tagged("post_install", "-at_install", "rfid", "rfid_temperature_limits")
class TestTemperatureLimits(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        # The tests read the texts in English, also on a database without it.
        cls.env["res.lang"]._activate_lang("en_US")
        cls.env = cls.env(context=dict(cls.env.context, lang="en_US"))
        cls.webstack = cls.env["hr.rfid.webstack"].create(
            {
                "name": "Limits WS",
                "serial": "991122",
                "key": "A1B2",
                "available": "a",
                "tz": "Europe/Sofia",
            }
        )
        cls.freezer = cls._ctrl(7, "22")

    @classmethod
    def _ctrl(cls, number, hw_version):
        return cls.env["hr.rfid.ctrl"].create(
            {
                "name": "Limits %s" % number,
                "ctrl_id": number,
                "webstack_id": cls.webstack.id,
                "hw_version": hw_version,
                "io_table_lines": 1,
                "io_table": "0000000000000000",
            }
        )

    def _limits_sent(self):
        return (
            self.env["hr.rfid.command"]
            .search(
                [("controller_id", "=", self.freezer.id), ("cmd", "=", "B1")],
                order="id desc",
                limit=1,
            )
            .cmd_data
        )

    def _answer_b1(self, data):
        """The controller answers a B1 command, through the module's own door."""
        command = self.env["hr.rfid.command"].create(
            {
                "webstack_id": self.webstack.id,
                "controller_id": self.freezer.id,
                "cmd": "B1",
                "cmd_data": "01",
                "status": "Process",
            }
        )
        self.webstack.parse_response(
            {
                "convertor": 991122,
                "key": "A1B2",
                "response": {
                    "id": self.freezer.ctrl_id,
                    "c": "B1",
                    "d": data,
                    "e": 0,
                },
            }
        )
        return command

    def test_the_limits_of_a_freezer_are_saved_and_sent(self):
        self.freezer.write(
            {
                "high_temperature": -10,
                "low_temperature": -18,
                "hysteresis": 2,
            }
        )
        self.assertEqual(
            (
                self.freezer.high_temperature,
                self.freezer.low_temperature,
                self.freezer.hysteresis,
            ),
            (-10, -18, 2),
        )
        # 80 in the first byte is the minus sign: -10.0, -18.0, 2.0
        self.assertEqual(self._limits_sent(), "00810081800020")

    def test_the_ends_of_each_range_are_taken(self):
        for field, values in (
            ("hysteresis", (0.5, 9)),
            ("high_temperature", (-55, 125)),
            ("low_temperature", (-55, 125)),
            ("event_interval", (0, 99)),
        ):
            for value in values:
                with self.subTest(field=field, value=value):
                    self.freezer.write({field: value})
                    self.assertEqual(self.freezer[field], value)

    def test_a_value_outside_its_range_is_refused(self):
        for field, values, words in (
            ("hysteresis", (0, 0.4, 9.5, -1), "Hysteresis"),
            ("high_temperature", (-56, 126), "High Temperature"),
            ("low_temperature", (-56, 126), "Low Temperature"),
            ("event_interval", (-16, -1, 100, 256), "interval"),
        ):
            for value in values:
                with (
                    self.subTest(field=field, value=value),
                    patch.object(type(self.freezer), "_base_command") as sent,
                ):
                    with self.assertRaisesRegex(ValidationError, words):
                        self.freezer.write({field: value})
                    # refused before anything reaches the controller
                    sent.assert_not_called()

    def test_one_wrong_value_among_several_controllers_is_refused(self):
        both = self.freezer | self._ctrl(9, "22")
        both.write({"high_temperature": 30, "hysteresis": 1})
        self.assertEqual(both.mapped("high_temperature"), [30, 30])
        for values in ({"hysteresis": 10}, {"high_temperature": 200}):
            with self.subTest(values=values), self.assertRaises(ValidationError):
                both.write(values)

    def test_what_the_controller_reports_is_recorded(self):
        for data, limits in (
            # an ordinary freezer: -10.0, -18.0, 1.0
            ("01810081800010", (-10, -18, 1)),
            # a controller nobody has set up yet
            ("01000000000000", (0, 0, 0)),
            # limits set on the controller itself, beyond what we let in
            ("01126085600010", (126, -56, 1)),
        ):
            with self.subTest(data=data):
                self.assertEqual(self._answer_b1(data).status, "Success")
                self.assertEqual(
                    (
                        self.freezer.high_temperature,
                        self.freezer.low_temperature,
                        self.freezer.hysteresis,
                    ),
                    limits,
                )

    def test_a_limit_is_set_on_a_controller_that_had_none(self):
        """The dead band it reported (0) does not stand in the way, and is sent
        back to it unchanged."""
        self.freezer.write(
            {
                "high_temperature": -10,
                "low_temperature": -18,
                "hysteresis": 2,
            }
        )
        self._answer_b1("01000000000000")
        self.freezer.high_temperature = 30
        self.assertEqual(self._limits_sent(), "00030000000000")

    def test_a_door_controller_has_no_dead_band(self):
        """Zero is its only value, and no limits are sent to it."""
        door_ctrl = self._ctrl(8, "6")
        with patch.object(type(door_ctrl), "_base_command") as sent:
            door_ctrl.write({"hysteresis": 0})
            sent.assert_not_called()
        with self.assertRaises(ValidationError):
            door_ctrl.write({"hysteresis": 50})
