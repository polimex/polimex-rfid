import json
from unittest.mock import patch

from odoo.tests.common import HttpCase, tagged
from odoo.tools import mute_logger

from odoo.addons.hr_rfid.tests.controller import RFIDController


@tagged("rfid_vending", "rfid_vending_key_auth")
class TestVendingKeyAuth(RFIDController, HttpCase):
    """What a vending machine reports is money: it is believed only from the
    module that proves its key."""

    readonly_enabled = False

    def setUp(self):
        super().setUp()
        self._add_Vending()
        self.c_vending.webstack_id.key = "AB12"
        # The unit of the machine, 0.05, is the last byte of its settings.
        self.c_vending.io_table = self.c_vending.io_table[:-4] + "0005"
        self.assertEqual(self.c_vending.scale_factor, 5)
        self.test_employee_id.hr_rfid_vending_add_to_balance(0.15)

    def _ask_for_the_balance(self, **changes):
        report = {
            "convertor": self.c_vending.webstack_id.serial,
            "event": {
                "bos": 1,
                "tos": 1,
                "card": self.test_card_employee.number,
                "cmd": "FA",
                "date": self.test_date_10_3,
                "day": self.test_dow_10_3,
                "dt": "00000000000000",
                "time": self.test_time_10_3,
                "err": 0,
                "event_n": 64,
                "id": self.c_vending.ctrl_id,
                "reader": 1,
            },
            "key": "AB12",
        }
        report.update(changes)
        report = {name: value for name, value in report.items() if value is not None}
        return self.url_open(
            self.app_url,
            data=json.dumps(report),
            timeout=20,
            headers={"Content-Type": "application/json"},
        )

    def _vending_events(self):
        return (
            self.env["hr.rfid.vending.event"]
            .sudo()
            .search_count([("controller_id", "=", self.c_vending.id)])
        )

    def _written_down(self):
        module = self.c_vending.webstack_id
        return (
            self.env["hr.rfid.event.system"]
            .sudo()
            .search_count([("webstack_id", "=", module.id)])
        )

    def _refused_keys(self):
        return (
            self.env["hr.rfid.event.system"]
            .sudo()
            .search_count(
                [
                    ("webstack_id", "=", self.c_vending.webstack_id.id),
                    ("error_description", "ilike", "key and key in json did not match"),
                ]
            )
        )

    def test_the_right_key_gets_the_balance(self):
        before = self._vending_events()
        response = self._ask_for_the_balance()
        self.assertEqual(response.status_code, 200)
        self.assertIn('"DB"', response.text)
        self.assertEqual(self._vending_events(), before + 1)

    def test_a_wrong_key_gets_nothing(self):
        events, refused = self._vending_events(), self._refused_keys()
        response = self._ask_for_the_balance(key="DEAD")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(self._vending_events(), events)
        self.assertEqual(self._refused_keys(), refused + 1)

    def test_a_report_without_a_key_gets_nothing(self):
        events = self._vending_events()
        response = self._ask_for_the_balance(key=None)
        self.assertNotIn('"DB"', response.text)
        self.assertEqual(self._vending_events(), events)

    def test_a_switched_off_module_gets_nothing(self):
        self.c_vending.webstack_id.active = False
        events = self._vending_events()
        response = self._ask_for_the_balance()
        self.assertEqual(response.status_code, 400)
        self.assertEqual(self._vending_events(), events)

    def test_a_check_that_fails_is_written_down(self):
        before = self._written_down()
        events = self._vending_events()
        report = {"event_n": 64, "id": self.c_vending.ctrl_id}
        self._ask_for_the_balance(key="DEAD", event=report)
        self.assertEqual(self._vending_events(), events)
        self.assertEqual(self._written_down(), before + 1)

    @mute_logger(
        "odoo.addons.hr_rfid_vending.controllers.main",
        "odoo.addons.hr_rfid.controllers.main",
    )
    def test_a_sale_that_failed_is_undone_and_comes_again(self):
        """Nothing is taken from the person until the sale is recorded whole."""
        Employee = type(self.env["hr.employee"])
        buys = Employee.hr_rfid_vending_purchase

        def fails(employee, *args, **kwargs):
            buys(employee, *args, **kwargs)
            raise TypeError("it failed after the money was taken")

        event = {
            "bos": 1,
            "tos": 1,
            "card": self.test_card_employee.number,
            "cmd": "FA",
            "date": self.test_date_10_3,
            "day": self.test_dow_10_3,
            "dt": "00000000010000",
            "time": self.test_time_10_3,
            "err": 0,
            "event_n": 47,
            "id": self.c_vending.ctrl_id,
            "reader": 1,
        }
        events = self._vending_events()
        with patch.object(Employee, "hr_rfid_vending_purchase", fails):
            self.assertEqual(self._ask_for_the_balance(event=event).status_code, 500)
        self.employee_balance_is(0.15)
        self.assertEqual(self._vending_events(), events)
        self.assertEqual(self._ask_for_the_balance(event=event).status_code, 200)
        self.assertEqual(self._vending_events(), events + 1)
        self.employee_balance_is(0.10)

    def employee_balance_is(self, balance):
        self.assertAlmostEqual(
            self.test_employee_id.read(["hr_rfid_vending_balance"])[0][
                "hr_rfid_vending_balance"
            ],
            balance,
        )
