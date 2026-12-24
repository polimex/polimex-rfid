# Copyright 2026 Polimex Holding Ltd..
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
from odoo.tests.common import TransactionCase, tagged

DAMAGED = 22
SILENT = 20
ATTEMPTS = 6


@tagged("post_install", "-at_install", "rfid", "rfid_damaged")
class TestADamagedAnswerDropsNoChange(TransactionCase):
    """The controller's answer came damaged (noise on the line, a loose cable).

    One such answer used to close a change of access for good, without a word
    in the controller's log. It is sent again, like a command the controller
    did not answer, and after the last attempt the log says so. A door is not
    opened a second time.
    """

    def setUp(self):
        super().setUp()
        self.module = self.env["hr.rfid.webstack"].create(
            {
                "name": "Damaged Answer Module",
                "serial": "773698",
                "key": "A1B2",
                "hw_version": "10.3",
                "version": "1.35",
                "active": True,
                "behind_nat": True,
                "company_id": self.env.company.id,
            }
        )
        self.ctrl = self.env["hr.rfid.ctrl"].create(
            {
                "name": "Damaged Answer Ctrl",
                "ctrl_id": 36,
                "serial_number": "7736",
                "webstack_id": self.module.id,
                "hw_version": "12",
                "sw_version": "030",
                "mode": 1,
                "inputs": 1,
                "outputs": 1,
                "readers": 2,
            }
        )
        self.env["hr.rfid.command"].search(
            [("webstack_id", "=", self.module.id)]
        ).unlink()

    def _handed(self, cmd, **vals):
        command = self.env["hr.rfid.command"].create(
            dict(vals, webstack_id=self.module.id, controller_id=self.ctrl.id, cmd=cmd)
        )
        command.status = "Process"
        return command

    def _change(self):
        return self._handed(
            "D1",
            card_number="0012340001",
            pin_code="0000",
            ts_code="00000000",
            rights_data=3,
            rights_mask=3,
        )

    def _answer(self, command, error):
        return self.module.parse_response(
            {
                "convertor": self.module.serial,
                "response": {"id": 36, "c": command.cmd, "e": error, "d": ""},
            }
        )

    def _lines(self):
        return (
            self.env["hr.rfid.event.system"]
            .search([("controller_id", "=", self.ctrl.id)])
            .filtered(lambda e: "No valid answer" in (e.error_description or ""))
        )

    def test_the_change_is_sent_again_and_goes_through(self):
        change = self._change()

        again = self._answer(change, DAMAGED)

        self.assertEqual(again["cmd"]["c"], "D1")
        self.assertEqual((change.status, change.retries), ("Process", 1))
        self._answer(change, 0)
        self.assertEqual(change.status, "Success")

    def test_after_the_last_attempt_the_log_says_so(self):
        for error in (DAMAGED, SILENT):
            with self.subTest(error=error):
                before = self._lines()
                change = self._change()
                for _attempt in range(ATTEMPTS):
                    self._answer(change, error)
                self.assertEqual((change.status, change.error), ("Failure", str(error)))
                said = self._lines() - before
                self.assertEqual(len(said), 1)
                self.assertIn("0012340001", said.error_description)

    def test_routine_upkeep_fills_no_log(self):
        clock = self._handed("D7")
        for _attempt in range(ATTEMPTS):
            self._answer(clock, SILENT)

        self.assertEqual(clock.status, "Failure")
        self.assertFalse(self._lines())

    def test_a_door_is_not_opened_a_second_time(self):
        door = self._handed("DB", cmd_data="010103")

        told = self._answer(door, DAMAGED)

        self.assertNotIn("cmd", told or {})
        self.assertEqual((door.status, door.error), ("Failure", str(DAMAGED)))
