import json

from odoo.tests.common import HttpCase, tagged

from .controller import RFIDController


@tagged("rfid_webstack")
class ARefusedModuleKeepsItsEvents(RFIDController, HttpCase):
    """An old module reads only the status line: "HTTP 200" means delivered and
    the passage is erased from the controller. Refused, it must hear so."""

    readonly_enabled = False

    def setUp(self):
        super().setUp()
        self._add_iCon110()
        self.webstack = self.c_110.webstack_id
        self.webstack.key = "AB12"

    def _report(self, **changes):
        report = {
            "convertor": self.webstack.serial,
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
                "event_n": 3,
                "id": self.c_110.ctrl_id,
                "reader": 1,
            },
            "key": "AB12",
        }
        report.update(changes)
        return report

    def _post(self, body):
        return self.url_open(
            self.app_url,
            data=json.dumps(body),
            timeout=20,
            headers={"Content-Type": "application/json"},
        )

    def _passages(self):
        return self.env["hr.rfid.event.user"].search_count(
            [("door_id", "in", self.c_110.door_ids.ids)]
        )

    def _written_down(self, text):
        return self.env["hr.rfid.event.system"].search_count(
            [
                ("webstack_id", "=", self.webstack.id),
                ("error_description", "ilike", text),
            ]
        )

    def test_an_accepted_module_is_told_it_is_delivered(self):
        before = self._passages()
        self.assertEqual(self._post(self._report()).status_code, 200)
        self.assertEqual(self._passages(), before + 1)

    def test_another_key(self):
        before = self._passages()
        self.assertEqual(self._post(self._report(key="DEAD")).status_code, 400)
        self.assertEqual(self._passages(), before)
        self.assertEqual(self._written_down("did not match"), 1)

    def test_a_module_that_is_switched_off(self):
        self.webstack.active = False
        before = self._passages()
        self.assertEqual(self._post(self._report()).status_code, 400)
        self.assertEqual(self._passages(), before)
        self.assertEqual(self._written_down("not active"), 1)

    def test_a_module_nobody_registered(self):
        self.env["ir.config_parameter"].sudo().set_param(
            "hr_rfid.save_new_webstacks", "False"
        )
        self.assertEqual(self._post(self._report(convertor="999999")).status_code, 400)

    def test_a_module_that_reads_the_reply_is_told_in_it(self):
        response = self._post(
            {"jsonrpc": "2.0", "id": 7, "params": self._report(key="DEAD")}
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["result"], {"status": 400})
        self.assertEqual(self._written_down("did not match"), 1)
