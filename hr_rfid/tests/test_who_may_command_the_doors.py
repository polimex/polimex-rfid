# Copyright 2026 Polimex Holding Ltd..
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
"""A door, an alarm line and the emergency obey only who has the right to them.

Three rights of a user say who opens and closes the doors, who arms the alarm
and sounds the siren, and who switches the emergency. The buttons are shown by
them; a command that comes another way - the program interface, a field written
directly, the window with the chosen doors - asks for the same right.

- without the right the command is refused, the refusal names the right to ask
  for, and nothing is sent to the controller;
- with it everything works as before, for the least user who can see the door;
- nobody commands the hardware of a company they do not work in;
- the hardware itself needs no right: an emergency button on the wall still
  switches the whole group.
"""

from unittest.mock import patch

from lxml import etree

from odoo.exceptions import AccessError, ValidationError
from odoo.fields import Command
from odoo.models import get_public_method
from odoo.tests import HttpCase
from odoo.tests.common import new_test_user, tagged

from odoo.addons.hr_rfid.tests.test_webstack_sharing import SharedModuleCase

OPEN_CLOSE = "hr_rfid.hr_rfid_view_door_open_close"
ARM_DISARM = "hr_rfid.hr_rfid_view_door_arm_disarm"
EMERGENCY = "hr_rfid.hr_rfid_view_emergency_on_off"
SIREN_OUTPUT = 10


class CommandedHardwareCase(SharedModuleCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.lobby = cls._controller("Lobby controller", 71)
        cls.annex = cls._controller("Annex controller", 72)
        cls.door = cls.env["hr.rfid.door"].create(
            {"name": "Lobby", "number": 1, "controller_id": cls.lobby.id}
        )
        cls.line = cls.env["hr.rfid.ctrl.alarm"].create(
            {
                "name": "Lobby motion",
                "line_number": 1,
                "control_output": 11,
                "controller_id": cls.lobby.id,
                "door_id": cls.door.id,
            }
        )
        cls.alarm_group = cls.env["hr.rfid.ctrl.alarm.group"].create(
            {
                "name": "Ground floor alarm",
                "company_id": cls.company_a.id,
                "alarm_line_ids": [Command.set(cls.line.ids)],
            }
        )
        cls.emergency_group = cls.env["hr.rfid.ctrl.emergency.group"].create(
            {
                "name": "Fire",
                "company_id": cls.company_a.id,
                "controller_ids": [Command.set((cls.lobby | cls.annex).ids)],
            }
        )
        cls.env.flush_all()

    @classmethod
    def _controller(cls, name, number):
        return cls.env["hr.rfid.ctrl"].create(
            {
                "name": name,
                "ctrl_id": number,
                "hw_version": "11",
                "sw_version": "740",
                "inputs": 14,
                "outputs": 12,
                "alarm_lines": 4,
                "webstack_id": cls.test_webstack_10_3_id.id,
            }
        )

    @classmethod
    def _person(cls, label, role, *rights, company=None):
        company = company or cls.company_a
        return new_test_user(
            cls.env,
            login=f"commands_{label}",
            groups=",".join(
                ["base.group_user", f"hr_rfid.hr_rfid_group_{role}", *rights]
            ),
            company_id=company.id,
            company_ids=[Command.set(company.ids)],
            lang="en_US",
        )

    def _commands(self):
        self.env.flush_all()
        return self.env["hr.rfid.command"].search(
            [("controller_id", "in", (self.lobby | self.annex).ids)]
        )

    def _refuses(self, call, right):
        """The command is refused by the name of the right, and none is made."""
        before = self._commands()
        self.env.invalidate_all()
        # Caught inside assertRaises the savepoint would hide a command made
        # before the refusal, so what is left behind is looked at within it.
        with self.assertRaises(AccessError) as caught, self.cr.savepoint():
            try:
                call()
            except AccessError:
                self.assertEqual(
                    self._commands(), before, "a command went out all the same"
                )
                raise
        self.assertIn(
            self.env.ref(right).with_context(lang="en_US").name, str(caught.exception)
        )

    def _sends(self, call, *data):
        """The command goes out, with the first byte (the output) it is about."""
        before = self._commands()
        self.env.invalidate_all()
        call()
        made = (self._commands() - before).filtered(lambda c: c.cmd == "DB")
        self.assertEqual(sorted(made.mapped("cmd_data")), sorted(data))
        made.unlink()


@tagged(
    "standard",
    "post_install",
    "-at_install",
    "rfid",
    "rfid_security",
    "rfid_command_right",
)
class TestWhoMayCommandTheDoors(CommandedHardwareCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.guard = cls._person("guard", "viewer")
        cls.officer = cls._person("officer", "officer")
        cls.manager = cls._person("manager", "manager")
        cls.doorman = cls._person("doorman", "viewer", OPEN_CLOSE)
        cls.alarmist = cls._person("alarmist", "viewer", ARM_DISARM)
        cls.fireman = cls._person("fireman", "viewer", EMERGENCY)

    def _window(self, user):
        return (
            self.env["hr.rfid.door.open.close.wiz"]
            .with_user(user)
            .create({"doors": [Command.set(self.door.ids)], "time": 5})
        )

    # Doors

    def test_a_guard_without_the_right_opens_and_closes_no_door(self):
        """Whoever only watches the doors, or sets them up, does not open them."""
        for user in (
            self.guard,
            self.officer,
            self.manager,
            self.alarmist,
            self.fireman,
        ):
            door = self.door.with_user(user)
            for call in (door.open_door, door.close_door):
                with self.subTest(user=user.login, call=call.__name__):
                    self._refuses(call, OPEN_CLOSE)

    def test_who_has_the_right_opens_and_closes_the_door(self):
        door = self.door.with_user(self.doorman)
        output = "%02x" % self.door.lock_output
        self._sends(door.open_door, output + "01%02X" % (door.lock_time or 0))
        self._sends(door.close_door, output + "0000")

    def test_what_the_system_does_by_itself_needs_no_right(self):
        """A report of the hardware comes in on behalf of nobody in particular."""
        output = "%02x" % self.door.lock_output
        door = self.door.with_user(self.guard).sudo()
        self._sends(door.open_door, output + "01%02X" % (door.lock_time or 0))

    def test_the_lock_is_not_switched_by_writing_its_state(self):
        """A guard may write on a door; its lock is not among it."""
        for value in (True, False):
            with self.subTest(value=value):
                self._refuses(
                    lambda v=value: self.door.with_user(self.guard).write(
                        {"lock_state": v}
                    ),
                    OPEN_CLOSE,
                )
        self.door.with_user(self.guard).write({"name": "Lobby East"})
        self.assertEqual(self.door.name, "Lobby East")
        before = self._commands()
        self.door.with_user(self.doorman).lock_state = True
        self.assertTrue(self._commands() - before)

    def test_the_window_for_several_doors_is_for_who_has_the_right(self):
        with self.assertRaises(AccessError):
            self._window(self.guard)
        window = self._window(self.doorman)
        output = "%02x" % self.door.lock_output
        self._sends(window.open_doors, output + "0105")
        self._sends(window.close_doors, output + "0000")

    def test_the_window_asks_again_when_the_right_was_taken_away(self):
        window = self._window(self.doorman)
        self.doorman.group_ids = [Command.unlink(self.env.ref(OPEN_CLOSE).id)]
        for call in (window.open_doors, window.close_doors):
            with self.subTest(call=call.__name__):
                self._refuses(call, OPEN_CLOSE)

    def test_the_window_is_offered_to_who_may_use_it(self):
        """The Action menu of the doors names it only for them."""
        actions = self.env["ir.actions.actions"]
        ours = self.env.ref("hr_rfid.hr_rfid_door_open_close_wiz_act_window")
        for user, offered in ((self.guard, False), (self.doorman, True)):
            with self.subTest(user=user.login):
                shown = (
                    actions.with_user(user)
                    .get_bindings("hr.rfid.door")
                    .get("action", [])
                )
                self.assertEqual(ours.id in [action["id"] for action in shown], offered)

    def test_an_output_is_not_switched_from_outside(self):
        """The method that switches any output of a controller is for the
        programs of the system, not for the program interface."""
        with self.assertRaises(AccessError):
            get_public_method(self.lobby, "change_output_state")

    # Alarm and siren

    def test_the_alarm_is_armed_only_with_the_right(self):
        records = (self.door, self.line, self.alarm_group)
        for user in (
            self.guard,
            self.officer,
            self.manager,
            self.doorman,
            self.fireman,
        ):
            for record in records:
                names = (
                    ("arm_door", "disarm_door")
                    if record == self.door
                    else ("arm", "disarm")
                )
                for name in names:
                    with self.subTest(user=user.login, record=record._name, call=name):
                        self._refuses(getattr(record.with_user(user), name), ARM_DISARM)

    def test_who_has_the_right_arms_and_disarms(self):
        for record in (self.door, self.line, self.alarm_group):
            on, off = (
                ("arm_door", "disarm_door")
                if record == self.door
                else ("arm", "disarm")
            )
            with self.subTest(record=record._name):
                self._sends(getattr(record.with_user(self.alarmist), on), "0b0100")
                self._sends(getattr(record.with_user(self.alarmist), off), "0b0000")

    def test_the_siren_is_sounded_only_with_the_right(self):
        for user in (self.guard, self.officer, self.manager, self.doorman):
            for record in (self.door, self.line, self.lobby):
                for name in ("siren_on", "siren_off"):
                    with self.subTest(user=user.login, record=record._name, call=name):
                        self._refuses(getattr(record.with_user(user), name), ARM_DISARM)
        for record in (self.door, self.line, self.lobby):
            with self.subTest(record=record._name):
                self._sends(record.with_user(self.alarmist).siren_on, "0a0100")
                self._sends(record.with_user(self.alarmist).siren_off, "0a0000")

    def test_the_siren_is_not_sounded_by_writing_its_state(self):
        """An officer may write on a controller; the siren asks for its right."""
        sounding = self._person("siren", "officer", ARM_DISARM)
        for user in (self.officer, self.manager):
            with self.subTest(user=user.login):
                self._refuses(
                    lambda u=user: self.lobby.with_user(u).write({"siren_state": True}),
                    ARM_DISARM,
                )
        self._sends(
            lambda: self.lobby.with_user(sounding).write({"siren_state": True}),
            "0a0100",
        )
        self.assertTrue(self.lobby.siren_state)

    # Emergency

    def test_a_reported_siren_is_noted_without_the_right(self):
        """Noting what the controller says sends nothing back to it."""
        controller = self.lobby.with_user(self.manager).with_context(no_output=True)
        self._sends(lambda: controller.write({"siren_state": True}))
        self.assertTrue(self.lobby.siren_state)

    def test_the_emergency_is_switched_only_with_the_right(self):
        for user in (
            self.guard,
            self.officer,
            self.manager,
            self.doorman,
            self.alarmist,
        ):
            group = self.emergency_group.with_user(user)
            for call in (group.emergency_on, group.emergency_off):
                with self.subTest(user=user.login, call=call.__name__):
                    self._refuses(call, EMERGENCY)
            with self.subTest(user=user.login, call="write"):
                self._refuses(
                    lambda g=group: g.write({"state": "emergency"}), EMERGENCY
                )
        self.assertEqual(self.emergency_group.state, "normal")

    def test_a_running_emergency_is_not_ended_without_the_right(self):
        self.emergency_group.emergency_on()
        self._refuses(
            lambda: self.emergency_group.with_user(self.guard).write(
                {"state": "normal"}
            ),
            EMERGENCY,
        )
        self.assertEqual(self.emergency_group.state, "emergency")

    def test_who_has_the_right_switches_the_emergency_on_and_off(self):
        group = self.emergency_group.with_user(self.fireman)
        self._sends(group.emergency_on, "630100", "630100")
        self.assertEqual(self.emergency_group.state, "emergency")
        self._sends(group.emergency_off, "630000", "630000")
        self.assertEqual(self.emergency_group.state, "normal")

    def test_the_emergency_of_one_controller_is_not_switched_by_writing_it(self):
        for user in (self.officer, self.manager):
            with self.subTest(user=user.login):
                self._refuses(
                    lambda u=user: self.lobby.with_user(u).write(
                        {"emergency_state": "soft"}
                    ),
                    EMERGENCY,
                )
        chief = self._person("chief", "officer", EMERGENCY)
        self._sends(
            lambda: self.lobby.with_user(chief).write({"emergency_state": "soft"}),
            "630100",
        )

    def test_a_manager_still_makes_an_emergency_group(self):
        """Setting up a group is not switching it: no right to switch is asked."""
        made = (
            self.env["hr.rfid.ctrl.emergency.group"]
            .with_user(self.manager)
            .create({"name": "Second floor", "state": "normal"})
        )
        self.assertEqual(made.state, "normal")

    # The commands themselves, written straight in the queue

    def _queued(self, user, cmd, data=False, **values):
        """A command made by the person, not by a button."""
        return (
            self.env["hr.rfid.command"]
            .with_user(user)
            .create(
                {
                    "webstack_id": self.lobby.webstack_id.id,
                    "controller_id": self.lobby.id,
                    "cmd": cmd,
                    "cmd_data": data,
                    **values,
                }
            )
        )

    def _commanding(self):
        """What moves something at the site, and the right it needs."""
        long_delays = "0" * 7 + "10"
        return (
            ("11", "DB", "010103", {}, OPEN_CLOSE),
            ("11", "DB", "140100", {}, OPEN_CLOSE),
            ("11", "DB", "zz", {}, OPEN_CLOSE),
            ("11", "DB", False, {}, OPEN_CLOSE),
            ("30", "DB", "1F01000000000001", {}, OPEN_CLOSE),
            ("30", "DB", "630100", {}, EMERGENCY),
            ("31", "DB", "6301" + "00" * 12, {}, EMERGENCY),
            ("11", "DB", "0a0100", {}, ARM_DISARM),
            ("11", "DB", "0B0000", {}, ARM_DISARM),
            ("11", "DB", "630100", {}, EMERGENCY),
            # Only the first two characters of a command go out: this is DB.
            ("11", "DB2", "010103", {}, OPEN_CLOSE),
            ("11", "DB2", "0a0100", {}, ARM_DISARM),
            ("11", "DB2", "630100", {}, EMERGENCY),
            ("16", "DB2", "40000064", {}, OPEN_CLOSE),
            ("10", "D9", "1B" + "00" * 8, {}, ARM_DISARM),
            ("14", "D9", "1c" + "00" * 8, {}, ARM_DISARM),
            ("10", "D9", "00" + "00" * 8, {}, ARM_DISARM),
            ("14", "F9", "1B", {"alarm_delays_asked": long_delays}, ARM_DISARM),
        )

    def test_a_command_is_not_written_into_the_queue_without_its_right(self):
        """A manager may write in the queue, and opens no door that way."""
        others = {
            right: self._person(
                f"queue_{number}",
                "manager",
                *({OPEN_CLOSE, ARM_DISARM, EMERGENCY} - {right}),
            )
            for number, right in enumerate((OPEN_CLOSE, ARM_DISARM, EMERGENCY))
        }
        for hw_version, cmd, data, values, right in self._commanding():
            self.lobby.hw_version = hw_version
            for user in (self.manager, others[right]):
                with self.subTest(hw=hw_version, cmd=cmd, data=data, user=user.login):
                    self._refuses(
                        lambda u=user, c=cmd, d=data, v=values: self._queued(
                            u, c, d, **v
                        ),
                        right,
                    )

    def test_who_has_the_right_writes_the_command_in_the_queue(self):
        chiefs = {
            right: self._person(f"chief_{number}", "manager", right)
            for number, right in enumerate((OPEN_CLOSE, ARM_DISARM, EMERGENCY))
        }
        for hw_version, cmd, data, values, right in self._commanding():
            if not data or data == "zz":
                continue
            self.lobby.hw_version = hw_version
            with self.subTest(hw=hw_version, cmd=cmd, data=data):
                made = self._queued(chiefs[right], cmd, data, **values)
                self.assertEqual((made.cmd, made.cmd_data), (cmd, data))
                made.sudo().unlink()

    def test_the_other_commands_need_no_right_to_command(self):
        """Reading and setting a controller up stay the work of a manager."""
        for hw_version, cmd, data, values in (
            ("11", "D7", "00000000000000", {}),
            ("11", "F0", False, {}),
            ("11", "B3", False, {}),
            ("11", "B0", "01", {}),
            # How the alarm lines are set up; none is switched on or off by it.
            ("11", "B0", "00010100", {}),
            ("11", "B0", False, {}),
            ("11", "D9", "1B" + "00" * 8, {}),
            ("10", "D9", "03" + "00" * 8, {}),
            ("10", "D9", False, {}),
            ("10", "F9", "1B", {"alarm_delays_asked": "00000010"}),
            ("11", "D5", "01", {}),
        ):
            self.lobby.hw_version = hw_version
            with self.subTest(hw=hw_version, cmd=cmd, data=data):
                made = self._queued(self.manager, cmd, data, **values)
                self.assertEqual(made.cmd, cmd)
                made.with_user(self.manager).write({"status": "Wait"})
                made.sudo().unlink()

    def test_outputs_without_an_alarm_are_doors(self):
        """Output 10 sounds a siren only where there are alarm lines, and with
        one line it is output 4."""
        self.line.unlink()
        for lines, output, right in (
            (0, "0a", OPEN_CLOSE),
            (0, "04", OPEN_CLOSE),
            (1, "04", ARM_DISARM),
            (1, "0a", OPEN_CLOSE),
        ):
            self.lobby.alarm_lines = lines
            self.lobby.alarm_line_ids.unlink()
            with self.subTest(lines=lines, output=output):
                self._refuses(
                    lambda o=output: self._queued(self.manager, "DB", o + "0100"),
                    right,
                )

    def test_a_default_of_the_screen_brings_no_command(self):
        self._refuses(
            lambda: self.env["hr.rfid.command"]
            .with_user(self.manager)
            .with_context(default_cmd_data="0a0100")
            .create(
                {
                    "webstack_id": self.lobby.webstack_id.id,
                    "controller_id": self.lobby.id,
                    "cmd": "DB",
                }
            ),
            ARM_DISARM,
        )

    def _old(self, cmd, data):
        return (
            self.env["hr.rfid.command"]
            .sudo()
            .create(
                {
                    "webstack_id": self.lobby.webstack_id.id,
                    "controller_id": self.lobby.id,
                    "cmd": cmd,
                    "cmd_data": data,
                    "status": "Failure",
                }
            )
        )

    def test_an_old_command_is_not_sent_again_without_its_right(self):
        """Neither with the button nor by putting it back in the queue."""
        for cmd, data, right in (
            ("DB", "010100", OPEN_CLOSE),
            ("DB", "0a0100", ARM_DISARM),
            ("DB", "630100", EMERGENCY),
            ("DB2", "010100", OPEN_CLOSE),
            ("DB2", "0a0100", ARM_DISARM),
        ):
            old = self._old(cmd, data).with_user(self.manager)
            with self.subTest(cmd=cmd, data=data):
                self._refuses(old.resend_action, right)
                self._refuses(lambda o=old: o.write({"status": "Wait"}), right)
                self.assertEqual(old.status, "Failure")

    def test_the_delays_of_an_alarm_line_are_sent_again_without_the_right(self):
        """The row goes with the state the lines have now. One that was to
        switch them, and the whole table, are asked for the right."""
        hotel = self._controller("Hotel", 60)
        hotel.hw_version = "10"
        for data, asked, refused in (
            ("1B" + "00" * 6 + "0510", "00000510", False),
            ("1B" + "10000000" + "00000510", "1" + "00000510", True),
            ("00" + "00" * 8, False, True),
        ):
            values = {
                "webstack_id": hotel.webstack_id.id,
                "controller_id": hotel.id,
                "status": "Failure",
            }
            commands = self.env["hr.rfid.command"].sudo()
            if asked:
                commands.create(
                    {
                        **values,
                        "cmd": "F9",
                        "cmd_data": "1B",
                        "alarm_delays_asked": asked,
                    }
                )
            old = commands.create({**values, "cmd": "D9", "cmd_data": data}).with_user(
                self.manager
            )
            with self.subTest(data=data, asked=asked):
                if refused:
                    self._refuses(old.resend_action, ARM_DISARM)
                else:
                    old.with_context(rfid_only_queue=True).resend_action()
                    self.assertTrue(
                        commands.search(
                            [
                                ("id", ">", old.id),
                                ("cmd", "=", "F9"),
                                ("alarm_delays_asked", "=", asked),
                            ]
                        )
                    )
                self._refuses(lambda o=old: o.write({"status": "Wait"}), ARM_DISARM)

    def test_the_set_up_of_the_alarm_lines_is_sent_again_by_a_manager(self):
        """It says how the lines are read; it switches none of them."""
        old = self._old("B0", "00010100").with_user(self.manager)
        old.resend_action()
        self.assertEqual(old.status, "Wait")

    # A command of a person with data that is no data

    def _says_what_to_write(self, call):
        with self.assertRaises(ValidationError) as caught, self.cr.savepoint():
            call()
        self.assertIn("digits 0-9 and the letters A-F", str(caught.exception))

    def test_a_command_with_unreadable_data_says_so(self):
        opener = self._person("typist", "manager", OPEN_CLOSE)
        self.lobby.hw_version = "10"
        for cmd, data in (
            ("DB", "zz"),
            ("DB", "0x0100"),
            ("D9", "zz" + "00" * 8),
            ("D9", "+0" + "00" * 8),
            ("D3", "01 00"),
        ):
            with self.subTest(cmd=cmd, data=data):
                self._says_what_to_write(
                    lambda c=cmd, d=data: self._queued(opener, c, d)
                )
        old = self._old("D3", "0100")
        self._says_what_to_write(
            lambda: old.with_user(opener).write({"cmd_data": "door"})
        )

    def test_a_command_with_unreadable_data_can_be_put_right(self):
        """What is there from before does not stop its own correction."""
        old = self._old("D9", "zz" + "00" * 8).with_user(self.manager)
        old.write({"cmd_data": "03" + "00" * 8})
        self.assertEqual(old.cmd_data, "03" + "00" * 8)

    def test_what_the_system_queues_is_not_read_over(self):
        self.lobby.hw_version = "10"
        command = self._old("D9", "zz")
        self.assertEqual(command.cmd_data, "zz")
        command.write({"status": "Success"})
        self.assertEqual(command.status, "Success", "the answer is noted on it")

    # Setting a controller up

    def test_the_cards_of_a_controller_are_erased_only_by_who_may_change_it(self):
        """ "Reload cards" empties the controller first. Neither a viewer nor a
        company that shares the module may do it."""
        module = self.lobby.webstack_id
        module.shared_company_ids = [Command.set(self.company_b.ids)]
        neighbour = self._person("neighbour", "manager", company=self.company_b)
        for user in (self.guard, neighbour):
            with self.subTest(user=user.login):
                before = self._commands()
                self.env.invalidate_all()
                controller = self.lobby.with_user(user)
                self.assertEqual(controller.name, "Lobby controller")
                with self.assertRaises(AccessError), self.cr.savepoint():
                    try:
                        controller.button_reload_cards()
                    except AccessError:
                        self.assertEqual(self._commands(), before)
                        raise
        before = self._commands()
        self.lobby.with_user(self.officer).button_reload_cards()
        self.assertEqual(
            (self._commands() - before)
            .filtered(lambda command: command.cmd == "DC")
            .mapped("cmd_data"),
            ["0303"],
            "the cards, and not the events it has not reported yet",
        )

    def test_the_erasing_of_the_cards_is_offered_to_who_may_do_it(self):
        ours = self.env.ref("hr_rfid.action_reload_cards")
        view = self.env.ref("hr_rfid.hr_rfid_controller_view_kanban")
        for user, offered in ((self.guard, False), (self.officer, True)):
            with self.subTest(user=user.login):
                shown = (
                    self.env["ir.actions.actions"]
                    .with_user(user)
                    .get_bindings("hr.rfid.ctrl")
                    .get("action", [])
                )
                self.assertEqual(ours.id in [action["id"] for action in shown], offered)
                arch = self.lobby.with_user(user).get_view(view.id, "kanban")["arch"]
                self.assertEqual("button_reload_cards" in arch, offered)

    def test_the_hours_of_another_company_are_not_changed(self):
        """The window writes them as the superuser."""
        neighbour = self._person("hours", "manager", company=self.company_b)
        schedule = self.env["hr.rfid.time.schedule"].search(
            [("company_id", "=", self.company_a.id)], limit=1
        )
        hours = schedule.ts_data
        window = (
            self.env["hr.rfid.ctrl.ts.week.wiz"]
            .with_user(neighbour)
            .create({"ts_id": schedule.id, "interval_ids": []})
        )
        with self.assertRaises(AccessError), self.cr.savepoint():
            try:
                window.save_ts()
            except AccessError:
                self.assertEqual(schedule.ts_data, hours)
                raise
        window = window.with_user(self.manager).create(
            {"ts_id": schedule.id, "interval_ids": []}
        )
        window.save_ts()

    def _hotel_table(self, user, lines):
        """The IO table of a hotel controller, saved with these alarm lines on."""
        window = self.env["hr.rfid.ctrl.io.table.wiz"].with_context(
            active_ids=self.lobby.ids, active_id=self.lobby.id
        )
        window = window.with_user(user)
        values = window.default_get(list(window._fields))
        window = window.create(values)
        window.io_row_ids.filtered(lambda row: row.event_number == "27").out8 = lines
        return window

    def test_alarm_lines_are_not_switched_by_the_io_table_without_the_right(self):
        """In a hotel controller Out8 of "On Delay" says which lines are on."""
        self.lobby.write(
            {
                "hw_version": "14",
                "io_table_lines": 28,
                "io_table": "0" * 15
                + "3"
                + ("0" * 15 + "3") * 25
                + "0502000000000003"
                + "0100010000000003",
            }
        )
        self._refuses(self._hotel_table(self.manager, 15).save_table, ARM_DISARM)
        before = self._commands()
        table = self._hotel_table(self.manager, 5)
        table.io_row_ids.filtered(lambda row: row.event_number == "3").out1 = 9
        table.save_table()
        self.assertTrue(self._commands() - before, "the rest of the table is saved")
        before = self._commands()
        keeper = self._person("keeper", "manager", ARM_DISARM)
        self._hotel_table(keeper, 15).save_table()
        asked = (self._commands() - before).mapped("alarm_delays_asked")
        self.assertTrue([delays for delays in asked if len(delays or "") > 8])

    def test_one_door_among_many_commands_stops_them_all(self):
        both = self._old("D3", "0100") | self._old("DB", "010100")
        self._refuses(both.with_user(self.manager).resend_action, OPEN_CLOSE)
        self.assertEqual(set(both.mapped("status")), {"Failure"})

    def test_a_command_is_not_turned_into_another(self):
        harmless = self._old("F0", False)
        self._refuses(
            lambda: harmless.with_user(self.manager).write(
                {"cmd": "DB", "cmd_data": "010100", "status": "Wait"}
            ),
            OPEN_CLOSE,
        )
        self.assertEqual(harmless.cmd, "F0")
        opening = self._old("DB", "010100")
        self._refuses(
            lambda: opening.with_user(self.manager).write(
                {"cmd": "F0", "cmd_data": False}
            ),
            OPEN_CLOSE,
        )

    def test_who_has_the_right_sends_an_old_command_again(self):
        opener = self._person("opener", "manager", OPEN_CLOSE)
        for data in ("010103", "010000"):
            with self.subTest(data=data):
                old = self._old("DB", data)
                old.with_user(opener).resend_action()
                self.assertEqual(old.status, "Wait")
                old.unlink()

    def test_the_system_is_not_asked_for_a_right(self):
        """Thousands of commands go out with one change of an access group."""
        with patch.object(
            type(self.env["hr.rfid.command"]),
            "_right_it_needs",
            side_effect=AssertionError("asked"),
        ):
            command = self._old("DB", "010100")
            command.write({"status": "Success"})
        self.assertEqual(command.status, "Success")

    def test_a_manager_sends_the_settings_again(self):
        old = self._old("D3", "0100")
        old.with_user(self.manager).resend_action()
        self.assertEqual(old.status, "Wait")

    def test_nothing_is_sent_to_a_module_past_the_queue(self):
        """The method that hands a command straight to a module is for the
        programs of the system."""
        with self.assertRaises(AccessError):
            get_public_method(self.lobby.webstack_id, "direct_execute")

    def test_a_command_goes_to_the_module_of_its_controller(self):
        """Not to a module of another company that has the same number."""
        opener = self._person("opener_b", "manager", OPEN_CLOSE, company=self.company_b)
        own = self.env["hr.rfid.webstack"].create(
            {
                "name": "Module of B",
                "serial": "935585",
                "company_id": self.company_b.id,
                "tz": "Europe/Sofia",
            }
        )
        with self.assertRaises(AccessError), self.cr.savepoint():
            self._queued(opener, "DB", "010100", webstack_id=own.id)

    # Hotel buttons

    def test_the_hotel_buttons_are_switched_only_with_the_right(self):
        hotel = self._person("hotel", "officer", OPEN_CLOSE)
        for field, output in (("hb_dnd", "14"), ("hb_clean", "15")):
            for user in (self.officer, self.manager):
                with self.subTest(user=user.login, field=field):
                    self._refuses(
                        lambda u=user, f=field: self.door.with_user(u).write({f: True}),
                        OPEN_CLOSE,
                    )
            with self.subTest(user=hotel.login, field=field):
                self._sends(
                    lambda f=field: self.door.with_user(hotel).write({f: True}),
                    output + "0100",
                )

    # What the screens offer

    def test_a_viewer_opens_the_log_of_a_sensor(self):
        sensor = self.env["hr.rfid.ctrl.th"].create(
            {
                "name": "Cold room",
                "controller_id": self.lobby.id,
                "sensor_number": 1,
                "internal_number": "1",
            }
        )
        action = sensor.with_user(self.guard).button_log()
        self.assertEqual(action["res_model"], "hr.rfid.ctrl.th.log")
        self.assertEqual(action["domain"], [("th_id", "=", sensor.id)])

    def test_the_screens_offer_each_command_to_who_may_send_it(self):
        """No button or menu item that would only be refused, in any view."""
        everyone = self._person("all", "officer", OPEN_CLOSE, ARM_DISARM, EMERGENCY)
        commands = {
            "hr.rfid.door": {
                "open_door",
                "close_door",
                "arm_door",
                "disarm_door",
                "siren_on",
                "siren_off",
                "hr_rfid.hr_rfid_door_open_close_wiz_action",
            },
            "hr.rfid.ctrl": {"siren_on", "siren_off"},
            "hr.rfid.ctrl.alarm": {"arm", "disarm"},
            "hr.rfid.ctrl.alarm.group": {"arm", "disarm"},
            "hr.rfid.ctrl.emergency.group": {"emergency_on", "emergency_off"},
        }
        for model, names in commands.items():
            views = self.env["ir.ui.view"].search(
                [("model", "=", model), ("mode", "=", "primary")]
            )
            seen = set()
            for view in views:
                for user in (self.officer, everyone):
                    arch = (
                        self.env[model]
                        .with_user(user)
                        .get_view(view.id, view.type)["arch"]
                    )
                    offered = {
                        node.get("name")
                        for node in etree.fromstring(arch).iter("button", "a")
                    } & names
                    with self.subTest(view=view.name, user=user.login):
                        if user == self.officer:
                            self.assertFalse(offered)
                        else:
                            seen |= offered
            with self.subTest(model=model):
                self.assertEqual(seen, names, "a button is gone, or not where it was")

    # Another company

    def test_nobody_commands_the_hardware_of_another_company(self):
        stranger = self._person(
            "stranger",
            "viewer",
            OPEN_CLOSE,
            ARM_DISARM,
            EMERGENCY,
            company=self.company_b,
        )
        for record, names in (
            (
                self.door,
                (
                    "open_door",
                    "close_door",
                    "arm_door",
                    "disarm_door",
                    "siren_on",
                    "siren_off",
                ),
            ),
            (self.line, ("arm", "disarm", "siren_on", "siren_off")),
            (self.lobby, ("siren_on", "siren_off")),
            (self.alarm_group, ("arm", "disarm")),
            (self.emergency_group, ("emergency_on", "emergency_off")),
        ):
            for name in names:
                with self.subTest(record=record._name, call=name):
                    before = self._commands()
                    self.env.invalidate_all()
                    # Read already by someone else, as in a long transaction.
                    record.mapped("display_name")
                    with self.assertRaises(AccessError), self.cr.savepoint():
                        try:
                            getattr(record.with_user(stranger), name)()
                        except AccessError:
                            self.assertEqual(self._commands(), before)
                            raise

    def test_the_window_opens_no_door_of_another_company(self):
        stranger = self._person(
            "stranger_window", "viewer", OPEN_CLOSE, company=self.company_b
        )
        window = (
            self.env["hr.rfid.door.open.close.wiz"]
            .sudo()
            .create({"doors": [Command.set(self.door.ids)], "time": 5})
        )
        window.create_uid = stranger
        before = self._commands()
        for name in ("open_doors", "close_doors"):
            self.env.flush_all()
            self.env.invalidate_all()
            with (
                self.subTest(call=name),
                self.assertRaises(AccessError),
                self.cr.savepoint(),
            ):
                try:
                    getattr(window.with_user(stranger), name)()
                except AccessError:
                    self.assertEqual(self._commands(), before)
                    raise


@tagged(
    "standard",
    "post_install",
    "-at_install",
    "rfid",
    "rfid_security",
    "rfid_command_right",
)
class TestTheHardwareNeedsNoRight(SharedModuleCase, HttpCase):
    """What the controller reports goes the way of every report of a module:
    nobody is logged in there."""

    _registry_readonly_enabled = False

    def test_an_emergency_button_switches_the_whole_group(self):
        self._add_iCon50()
        annex = self.env["hr.rfid.ctrl"].create(
            {
                "name": "Annex controller",
                "ctrl_id": 72,
                "hw_version": "11",
                "inputs": 14,
                "webstack_id": self.test_webstack_10_3_id.id,
            }
        )
        group = self.env["hr.rfid.ctrl.emergency.group"].create(
            {"name": "Fire", "controller_ids": [Command.set((self.c_50 | annex).ids)]}
        )
        for reader, state, data in ((1, "soft", "630100"), (0, "off", "630000")):
            with self.subTest(state=state):
                asked = [
                    ("controller_id", "=", annex.id),
                    ("cmd", "=", "DB"),
                    ("cmd_data", "=", data),
                ]
                self.assertFalse(self.env["hr.rfid.command"].search(asked))
                self._make_event(
                    self.c_50, card="0000000000", reader=reader, event_code=19
                )
                self.env.invalidate_all()
                self.assertEqual(annex.emergency_state, state)
                self.assertTrue(self.env["hr.rfid.command"].search(asked))
        self.assertEqual(group.state, "normal")
