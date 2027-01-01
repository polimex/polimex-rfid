# Part of Polimex Modules. See LICENSE file for full copyright and licensing details.
"""A module Odoo reaches answers while the button is still being pressed.

Its answer is handled inside the sending of the command, before the next line
of whoever sent it. What is noted after the sending would undo the answer: the
group would stay at "Waiting for an Answer" for good, or never end.

What is promised where Odoo reaches the module:

- after the answer the group offers only the opposite button;
- the first answer about the fire alarm ends the emergency of the group;
- without an answer the command waits and nothing is shown as confirmed.
"""

from odoo.tests.common import tagged

from odoo.addons.hr_rfid.tests.emergency import (
    HARDWARE_INPUT,
    SOFTWARE_INPUT,
    STARTED,
    EmergencySite,
)


@tagged("post_install", "-at_install", "rfid", "rfid_emergency_told")
class TestAnEmergencyAnsweredAtOnce(EmergencySite):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.module.write({"active": True, "behind_nat": False})
        cls.ctrl = cls._ctrl(42, "11", "744")

    def setUp(self):
        super().setUp()
        self.silent = False
        self.inputs = 0  # what every controller says of its inputs
        self.sent = []
        self.patch(
            type(self.module),
            "_execute_direct_cmd",
            lambda module, cmd, retry=0: self._controller(**cmd["cmd"]),
        )

    def _controller(self, id, c, d, **more):  # pylint: disable=redefined-builtin
        """The controller at the other end of the direct connection."""
        self.sent.append((id, c, d[:4]))
        if self.silent:
            return None
        relay = id == self.relay.ctrl_id
        data = {
            "DB": "" if relay else d[:4],
            "B3": "%02X%02X" % (self.inputs & 0x7F, self.inputs >> 7) + "0" * 44,
        }[c]
        return {"response": {"id": id, "c": c, "d": data, "e": 0}}

    def _buttons(self):
        self.env.invalidate_all()
        return self.group.can_switch_on, self.group.can_switch_off

    def test_the_answer_leaves_only_the_opposite_button(self):
        for ctrl in (self.ctrl, self.relay):
            with self.subTest(hw_version=ctrl.hw_version):
                self.group.controller_ids = ctrl

                self.group.emergency_on()
                self.assertIn((ctrl.ctrl_id, "DB", "6301"), self.sent)
                self.assertFalse(ctrl.emergency_not_confirmed)
                self.assertEqual(self._buttons(), (False, True))

                self.group.emergency_off()
                self.assertIn((ctrl.ctrl_id, "DB", "6300"), self.sent)
                self.assertFalse(ctrl.emergency_not_confirmed)
                self.assertEqual(self._buttons(), (True, False))

    def test_the_first_answer_ends_the_emergency_of_the_group(self):
        """The relay controller says the end in the words of the start and is
        asked; its answer comes before the asking has returned."""
        self.group.controller_ids = self.relay
        self.inputs = HARDWARE_INPUT
        self._reports(STARTED)
        self.assertEqual(self.group.state, "emergency")

        self.inputs = 0
        self._reports(STARTED, second=20)

        self.assertIn((self.relay.ctrl_id, "B3", ""), self.sent)
        self.assertEqual(self.group.state, "normal")
        self.assertFalse(self.relay.emergency_asked_from)

    def test_without_an_answer_it_waits_and_nothing_is_confirmed(self):
        self.silent = True
        for ctrl in (self.ctrl, self.relay):
            with self.subTest(hw_version=ctrl.hw_version):
                self.group.controller_ids = ctrl

                self.group.emergency_on()

                self.assertIn((ctrl.ctrl_id, "DB", "6301"), self.sent)
                self.assertEqual(self._asked(ctrl).status, "Wait")
                self.assertTrue(ctrl.emergency_not_confirmed)
                self.assertEqual(self._buttons(), (True, True))
                self.assertFalse(self._log(ctrl), "nothing is known yet")

    def test_a_turnstile_is_closed_and_then_asked(self):
        """It never says that its fire alarm is over: only the answer tells."""
        turnstile = self._ctrl(43, "9", "749")
        self.group.controller_ids = turnstile
        turnstile.input_states = SOFTWARE_INPUT | HARDWARE_INPUT

        self.group.emergency_off()

        self.assertEqual(
            self.sent,
            [(turnstile.ctrl_id, "DB", "6300"), (turnstile.ctrl_id, "B3", "")],
        )
        self.assertEqual(self.group.state, "normal")
