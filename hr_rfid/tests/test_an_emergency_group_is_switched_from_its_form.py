"""Whoever opens an emergency group can switch its emergency from there.

The form of a group carried two buttons, "Emergency On" and "Emergency
Off", and showed neither: each was hidden in both states a group can be in.
The emergency could be switched only from the cards of the groups.

What is promised:

- a group in its normal state offers to switch the emergency on, and only
  that;
- a group in emergency offers to switch it off, and only that;
- each asks before it acts, and the question says which of the two it is;
- both are for the people who may switch the emergency, nobody else.
"""

from lxml import etree

from odoo.tests.common import TransactionCase, tagged
from odoo.tools.safe_eval import safe_eval

from odoo.addons.hr_rfid.tests.emergency import SOFTWARE_INPUT

STATES = ("normal", "emergency")
MAY_SWITCH = "hr_rfid.hr_rfid_view_emergency_on_off"


@tagged("post_install", "-at_install", "rfid", "rfid_emergency_form")
class TestAnEmergencyGroupIsSwitchedFromItsForm(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        Group = cls.env["hr.rfid.ctrl.emergency.group"]
        cls.states = [key for key, _label in Group._fields["state"].selection]
        cls.module = cls.env["hr.rfid.webstack"].create(
            {"name": "Form WS", "serial": "234816", "key": "A1B2"}
        )
        # The buttons as the form is stored: a button behind a group is cut
        # out of the view served to a user without it.
        arch = etree.fromstring(
            cls.env.ref("hr_rfid.emergency_group_form_view").get_combined_arch()
        )
        cls.buttons = {
            button.get("name"): button
            for button in arch.xpath(
                "//div[@name='button_box']//button[@name='emergency_on'"
                " or @name='emergency_off']"
            )
        }

    def _shown(self, name, state):
        hidden = self.buttons[name].get("invisible")
        group = self.env["hr.rfid.ctrl.emergency.group"].create(
            {
                "name": "Form Group",
                "controller_ids": [
                    (
                        0,
                        0,
                        {
                            "name": "Form Controller",
                            "ctrl_id": 9,
                            "webstack_id": self.module.id,
                            "hw_version": "11",
                            "sw_version": "744",
                            "inputs": 5,
                            "input_states": SOFTWARE_INPUT * (state == "emergency"),
                        },
                    )
                ],
            }
        )
        self.assertEqual(group.state, state)
        return not (
            hidden
            and safe_eval(
                hidden,
                {
                    field: group[field]
                    for field in ("state", "can_switch_on", "can_switch_off")
                },
            )
        )

    def test_whoever_may_change_the_group_sees_its_controllers_in_emergency(self):
        """The form is always open for them, and what is only for reading is hidden."""
        arch = etree.fromstring(
            self.env.ref("hr_rfid.emergency_group_form_view").get_combined_arch()
        )
        state = arch.xpath("//field[@name='controller_ids']//field")
        self.assertIn("emergency_state", [field.get("name") for field in state])
        for parent in state[0].iterancestors():
            self.assertNotIn("oe_read_only", parent.get("class") or "")

    def test_the_states_of_a_group_are_the_two_the_form_knows(self):
        """NEGATIVE: a third state would need a button of its own."""
        self.assertEqual(tuple(self.states), STATES)

    def test_a_normal_group_offers_to_switch_the_emergency_on(self):
        self.assertTrue(self._shown("emergency_on", "normal"))
        self.assertFalse(self._shown("emergency_off", "normal"))

    def test_a_group_in_emergency_offers_to_switch_it_off(self):
        self.assertTrue(self._shown("emergency_off", "emergency"))
        self.assertFalse(self._shown("emergency_on", "emergency"))

    def test_each_asks_first_and_says_which_it_is(self):
        on = self.buttons["emergency_on"].get("confirm")
        off = self.buttons["emergency_off"].get("confirm")

        self.assertTrue(on)
        self.assertTrue(off)
        self.assertNotEqual(on, off)
        self.assertIn(" off ", off)

    def test_both_are_for_those_who_may_switch_the_emergency(self):
        for button in self.buttons.values():
            self.assertEqual(button.get("groups"), MAY_SWITCH)
