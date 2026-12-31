# Part of Polimex Modules. See LICENSE file for full copyright and licensing details.
"""The guard presses "Disarm" and the alarm is disarmed.

On the form of an alarm line the button that disarms was called "Arm", and on
the form of a group each button was hidden exactly when it was needed. Whoever
may change a line or a group saw no button at all on its form.

What is promised, on the forms and on the cards alike:

- a button says what it does;
- what is armed offers to disarm, what is disarmed offers to arm, a group that
  is partly armed offers both, one without alarm lines offers nothing;
- a group with sub-groups offers both: its state speaks of its own lines only;
- switching a group switches the lines of all groups under it, once each.
"""

from lxml import etree

from odoo.tests.common import HttpCase, TransactionCase, new_test_user, tagged
from odoo.tools.safe_eval import safe_eval

ARMED, DISARMED, SWITCHED_OFF = "42", "02", "00"
ICON180_HW = "10"
OFFERED = {
    "arm": {"disarm"},
    "disarm": {"arm"},
    "mixed": {"arm", "disarm"},
    "no_alarm": set(),
}


class GuardedSite(TransactionCase):
    """Two groups under "Building", four alarm lines on one controller."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.module = cls.env["hr.rfid.webstack"].create(
            {
                "name": "Guard WS",
                "serial": "234815",
                "key": "A1B2",
                "tz": "Europe/Sofia",
            }
        )
        cls.ctrl = cls.env["hr.rfid.ctrl"].create(
            {
                "name": "Guard controller",
                "ctrl_id": 61,
                "webstack_id": cls.module.id,
                "hw_version": ICON180_HW,
                "sw_version": "749",
                "mode": 1,
                "inputs": 10,
                "alarm_lines": 4,
                "alarm_line_states": ARMED + DISARMED + ARMED + SWITCHED_OFF,
            }
        )
        cls.building, cls.floor, cls.room = cls.env["hr.rfid.ctrl.alarm.group"].create(
            [
                {"name": "GuardTour Building"},
                {"name": "GuardTour Floor"},
                {"name": "GuardTour Room"},
            ]
        )
        cls.floor.parent_id = cls.building
        cls.room.parent_id = cls.floor
        cls.lines = cls.env["hr.rfid.ctrl.alarm"].create(
            [
                {
                    "name": "GuardTour Line %s" % (i + 1),
                    "line_number": i + 1,
                    "enabled": True,
                    "controller_id": cls.ctrl.id,
                    "control_output": 11 + i,
                    "alarm_group_id": group.id,
                }
                for i, group in enumerate(
                    (cls.floor, cls.room, cls.room, cls.env["hr.rfid.ctrl.alarm.group"])
                )
            ]
        )

    def _switched(self):
        """The outputs switched, with what each was told: 01 armed, 00 disarmed."""
        self.env.invalidate_all()
        return [
            (int(data[:2], 16), data[2:4])
            for data in self.env["hr.rfid.command"]
            .search(
                [("controller_id", "=", self.ctrl.id), ("cmd", "=", "DB")], order="id"
            )
            .mapped("cmd_data")
        ]


@tagged("post_install", "-at_install", "rfid", "rfid_guard_buttons")
class TestAGuardButtonSaysWhatItDoes(GuardedSite):
    def _buttons(self, view):
        """The two buttons of a form as stored: one behind a group is cut out
        of the view served to a user without it."""
        arch = etree.fromstring(self.env.ref(view).get_combined_arch())
        return {
            button.get("name"): button
            for button in arch.xpath(
                "//div[@name='button_box']//button[@name='arm' or @name='disarm']"
            )
        }

    def _offered(self, buttons, **values):
        return {
            name
            for name, button in buttons.items()
            if not safe_eval(button.get("invisible") or "False", values)
        }

    def test_the_form_of_a_line_offers_what_can_be_done(self):
        buttons = self._buttons("hr_rfid.hr_rfid_ctrl_alarm_form_view")
        states = [key for key, _label in self.lines._fields["armed"].selection]
        self.assertEqual(set(states), {"arm", "disarm", "no_alarm"})
        for state in states:
            with self.subTest(state=state):
                self.assertEqual(self._offered(buttons, armed=state), OFFERED[state])

    def test_the_form_of_a_group_offers_what_can_be_done(self):
        buttons = self._buttons("hr_rfid.hr_rfid_ctrl_alarm_group_form_view")
        states = [key for key, _label in self.building._fields["state"].selection]
        self.assertEqual(set(states), set(OFFERED))
        for state in states:
            with self.subTest(state=state):
                self.assertEqual(
                    self._offered(buttons, state=state, child_ids=[]), OFFERED[state]
                )
                self.assertEqual(
                    self._offered(buttons, state=state, child_ids=[7]),
                    {"arm", "disarm"},
                    "what is armed under it is not in its state",
                )

    def test_a_button_is_called_by_what_it_does(self):
        for view in (
            "hr_rfid.hr_rfid_ctrl_alarm_form_view",
            "hr_rfid.hr_rfid_ctrl_alarm_group_form_view",
        ):
            for name, button in self._buttons(view).items():
                with self.subTest(view=view, button=name):
                    self.assertEqual("".join(button.itertext()).strip().lower(), name)
                    self.assertIn(name.upper(), button.get("help"))
                    self.assertNotIn(
                        "oe_read_only",
                        button.get("class"),
                        "hidden from whoever may change the record",
                    )

    def test_no_button_is_kept_for_who_may_only_look(self):
        """oe_read_only hides it from whoever may change the record, and the form
        is always open for them."""
        for view in (
            "hr_rfid.hr_rfid_ctrl_alarm_group_form_view",
            "hr_rfid.hr_view_partner_form_inherit_hr_rfid",
        ):
            arch = etree.fromstring(self.env.ref(view).arch)
            buttons = arch.xpath("//button[contains(@class, 'oe_stat_button')]")
            self.assertGreaterEqual(len(buttons), 3)
            for button in buttons:
                with self.subTest(view=view, button=button.get("name")):
                    self.assertNotIn("oe_read_only", button.get("class"))

    def test_a_group_with_no_lines_at_all_says_so(self):
        """Nothing was armed: that is not a success."""
        empty = self.env["hr.rfid.ctrl.alarm.group"].create({"name": "Empty"})
        self.env["hr.rfid.ctrl.alarm.group"].create(
            {"name": "Empty under it", "parent_id": empty.id}
        )
        for action in (empty.arm(), empty.disarm()):
            self.assertEqual(action["params"]["type"], "warning")
            self.assertIn("no alarm lines", action["params"]["message"])
        self.assertFalse(self._switched())

    def test_a_group_switches_every_group_under_it(self):
        self.building.disarm()
        self.assertEqual(sorted(self._switched()), [(11, "00"), (12, "00"), (13, "00")])

    def test_a_group_arms_every_group_under_it(self):
        action = self.building.arm()

        self.assertEqual(sorted(self._switched()), [(11, "01"), (12, "01"), (13, "01")])
        # The module of this site has not been in touch yet.
        self.assertEqual(action["params"]["type"], "warning")
        for line in self.lines[:3]:
            self.assertIn(line.name, action["params"]["message"])

    def test_a_group_leaves_the_one_above_it_alone(self):
        self.room.arm()
        self.assertEqual(sorted(self._switched()), [(12, "01"), (13, "01")])

    def test_groups_chosen_together_switch_a_line_once(self):
        (self.building | self.room).disarm()
        self.assertEqual(sorted(self._switched()), [(11, "00"), (12, "00"), (13, "00")])


@tagged("post_install", "-at_install", "rfid", "rfid_tour", "rfid_guard_buttons")
class TestTheGuardUsesTheButtons(GuardedSite, HttpCase):
    _registry_readonly_enabled = False

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env["res.lang"]._activate_lang("en_US")
        new_test_user(
            cls.env,
            login="guard_tour",
            lang="en_US",
            tz="Europe/Sofia",
            groups="base.group_user,hr_rfid.hr_rfid_group_manager,"
            "hr_rfid.hr_rfid_view_door_arm_disarm,hr_rfid.hr_rfid_view_emergency_on_off",
        )
        cls.env["hr.rfid.ctrl.emergency.group"].create(
            {"name": "GuardTour Emergency", "controller_ids": [(4, cls.ctrl.id)]}
        )
        cls.lift, cls.old_lift = cls.env["hr.rfid.ctrl"].create(
            [
                {
                    "name": name,
                    "ctrl_id": number,
                    "webstack_id": cls.module.id,
                    "hw_version": "31",
                    "sw_version": sw_version,
                    "mode": 1,
                    "inputs": 5,
                }
                for name, number, sw_version in (
                    ("GuardTour Lift", 62, "752"),
                    ("GuardTour Old Lift", 63, "746"),
                )
            ]
        )
        cls.env["hr.rfid.ctrl.emergency.group"].create(
            {
                "name": "GuardTour Lifts",
                "controller_ids": [(6, 0, (cls.lift | cls.old_lift).ids)],
            }
        )

    def test_the_guard_disarms_an_armed_line(self):
        self.start_tour(
            "/odoo/action-hr_rfid.hr_rfid_ctrl_alarm_action",
            "hr_rfid_guard_disarms_a_line_tour",
            login="guard_tour",
        )
        self.assertEqual(self._switched(), [(11, "00")])

    def test_the_guard_arms_a_group_partly_armed(self):
        self.start_tour(
            "/odoo/action-hr_rfid.hr_rfid_ctrl_alarm_group_action",
            "hr_rfid_guard_arms_a_group_tour",
            login="guard_tour",
        )
        self.assertEqual(sorted(self._switched()), [(12, "01"), (13, "01")])

    def test_the_emergency_is_called_from_the_form_of_its_group(self):
        self.start_tour(
            "/odoo/action-hr_rfid.emergency_group_act",
            "hr_rfid_emergency_from_the_form_tour",
            login="guard_tour",
        )
        self.assertEqual(self._switched(), [(99, "01")])

    def test_the_guard_learns_which_lift_did_not_open(self):
        """One lift opens, the other is too old for it, and the screen says so."""
        self.start_tour(
            "/odoo/action-hr_rfid.emergency_group_act",
            "hr_rfid_emergency_of_the_lifts_tour",
            login="guard_tour",
        )
        self.env.invalidate_all()
        told = self.env["hr.rfid.command"].search(
            [
                ("controller_id", "in", (self.lift | self.old_lift).ids),
                ("cmd", "=", "DB"),
            ]
        )
        self.assertEqual(told.controller_id, self.lift)
        self.assertEqual(told.cmd_data, "6301" + "00" * 12)
