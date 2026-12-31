# Copyright 2026 Polimex Holding Ltd.
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
"""What a person sees after Odoo called a module with a command itself."""

from unittest.mock import patch

from odoo import fields
from odoo.tests.common import HttpCase, TransactionCase, new_test_user, tagged
from odoo.tools import mute_logger

from ..controllers import polimex
from ..models.hr_rfid_webstack import LoginRefused

WEBSTACK = "odoo.addons.hr_rfid.models.hr_rfid_webstack"


@tagged("post_install", "-at_install", "rfid", "rfid_commands")
class TestWhatADirectCommandLeaves(TransactionCase):
    def setUp(self):
        super().setUp()
        self.module = self.env["hr.rfid.webstack"].create(
            {
                "name": "Gate",
                "serial": "470411",
                "tz": "UTC",
                "active": True,
                "behind_nat": False,
                "last_ip": "192.0.2.7",
            }
        )
        self.controller = self.env["hr.rfid.ctrl"].create(
            {
                "name": "Gate",
                "ctrl_id": 1,
                "webstack_id": self.module.id,
                "hw_version": "12",
            }
        )
        self.door = self.env["hr.rfid.door"].create(
            {"name": "Gate", "number": 1, "controller_id": self.controller.id}
        )

    def _answers(self, answer):
        Module = type(self.env["hr.rfid.webstack"])
        return patch.object(Module, "_execute_direct_cmd", return_value=answer)

    def _press(self, button):
        told = getattr(self.door.with_context(lang="en_US"), button)()["params"]
        links = told.get("links", [])
        self.assertEqual(told["message"].count("%s"), len(links))
        return told["type"], told["title"], links

    def _command(self):
        return self.env["hr.rfid.command"].search(
            [("controller_id", "=", self.controller.id), ("cmd", "=", "DB")],
            order="id desc",
            limit=1,
        )

    def test_a_door_behind_nat_is_opened_and_closed_by_a_command(self):
        self.module.behind_nat = True
        for button in ("open_door", "close_door"):
            with self.subTest(button=button):
                kind, _title, links = self._press(button)
                self.assertEqual(kind, "warning")
                self.assertEqual(self._command().status, "Wait")
                self.assertEqual(links[0]["label"], self._command().name)
                self.assertIn(str(self._command().id), links[0]["url"])

    def test_only_a_door_that_moved_is_a_success(self):
        done = {"response": {"id": 1, "c": "DB", "e": 0, "d": "000103"}}
        failed = {"response": {"id": 1, "c": "DB", "e": 3, "d": ""}}
        damaged = {"response": {"id": 1, "c": "DB", "e": 22, "d": ""}}
        for button in ("open_door", "close_door"):
            for answer, kind, title in (
                (done, "success", "command success"),
                (failed, "warning", "did not move"),
                (damaged, "warning", "did not confirm"),
                (None, "warning", "did not confirm"),
            ):
                with self.subTest(button=button, answer=answer):
                    self._command().unlink()
                    with self._answers(answer):
                        told, said, _links = self._press(button)
                    self.assertEqual(told, kind)
                    self.assertIn(title, said)

    def _second_door(self, **module):
        """The door of another module."""
        values = {
            "name": "Yard",
            "serial": "470412",
            "tz": "UTC",
            "active": True,
            "behind_nat": False,
            "last_ip": "192.0.2.8",
        }
        module = self.env["hr.rfid.webstack"].create({**values, **module})
        controller = self.env["hr.rfid.ctrl"].create(
            {"name": "Yard", "ctrl_id": 1, "webstack_id": module.id, "hw_version": "12"}
        )
        return self.env["hr.rfid.door"].create(
            {"name": "Yard", "number": 1, "controller_id": controller.id}
        )

    def _only_the_gate_answers(self):
        """The controller of every other module fails."""

        def answer(module, _cmd, *_args):
            return {
                "response": {
                    "id": 1,
                    "c": "DB",
                    "e": 0 if module == self.module else 3,
                    "d": "090199",
                }
            }

        Module = type(self.env["hr.rfid.webstack"])
        return patch.object(
            Module, "_execute_direct_cmd", autospec=True, side_effect=answer
        )

    def test_the_door_of_a_module_that_is_not_active_never_moves(self):
        self.module.active = False
        for behind_nat in (True, False):
            self.module.behind_nat = behind_nat
            with self.subTest(behind_nat=behind_nat):
                told = self.door.with_context(lang="en_US").open_door()["params"]
                self.assertEqual(
                    (told["type"], told["title"]), ("warning", "The door did not move")
                )
                self.assertIn("Activate the module", told["message"])

    def test_the_menu_of_the_form_tells_it_too(self):
        failed = {"response": {"id": 1, "c": "DB", "e": 3, "d": ""}}
        for action in ("action_open_door", "action_close_door"):
            with self.subTest(action=action), self._answers(failed):
                told = (
                    self.env.ref(f"hr_rfid.{action}")
                    .with_context(
                        lang="en_US",
                        active_model="hr.rfid.door",
                        active_id=self.door.id,
                        active_ids=self.door.ids,
                    )
                    .run()
                )
                self.assertEqual(told["params"]["title"], "The door did not move")

    def test_of_several_doors_those_that_did_not_do_it_are_named(self):
        yard = self._second_door()
        for button in ("open_doors", "close_doors"):
            for doors, kind in ((self.door, "success"), (self.door | yard, "warning")):
                with (
                    self.subTest(button=button, doors=doors),
                    self._only_the_gate_answers(),
                ):
                    wizard = (
                        self.env["hr.rfid.door.open.close.wiz"]
                        .with_context(lang="en_US")
                        .create({"doors": [(6, 0, doors.ids)], "time": 3})
                    )
                    told = getattr(wizard, button)()["params"]
                    self.assertEqual(told["type"], kind)
                    if kind == "warning":
                        self.assertEqual(
                            told["message"],
                            "Yard: The controller did not carry out the command.",
                        )

    def test_of_the_alarm_lines_those_that_did_not_do_it_are_named(self):
        """Those of a group under the chosen one too."""
        yard = self._second_door()
        Group = self.env["hr.rfid.ctrl.alarm.group"]
        Line = self.env["hr.rfid.ctrl.alarm"]

        def line(door):
            return Line.create(
                {
                    "name": door.name,
                    "line_number": 1,
                    "control_output": 9,
                    "controller_id": door.controller_id.id,
                }
            )

        lines = line(self.door), line(yard)
        whole = Group.create(
            {"name": "House", "alarm_line_ids": [(6, 0, lines[0].ids)]}
        )
        for button in ("arm", "disarm"):
            with self.subTest(button=button), self._only_the_gate_answers():
                told = getattr(whole.with_context(lang="en_US"), button)()["params"]
                self.assertEqual(told["type"], "success")
        Group.create(
            {
                "name": "Yard",
                "parent_id": whole.id,
                "alarm_line_ids": [(6, 0, lines[1].ids)],
            }
        )
        for button in ("arm", "disarm"):
            with self.subTest(button=button), self._only_the_gate_answers():
                told = getattr(whole.with_context(lang="en_US"), button)()["params"]
                self.assertEqual(told["type"], "warning")
                self.assertEqual(
                    told["message"],
                    "Yard: The controller did not carry out the command.",
                )

    def test_a_silent_controller_is_named(self):
        """The module answered, the controller behind it did not."""
        silent = {"response": {"id": 1, "c": "DB", "e": 20, "d": ""}}
        with self._answers(silent):
            told = self.door.with_context(lang="en_US").open_door()["params"]
        self.assertEqual(
            (told["type"], told["title"]), ("warning", "The door did not confirm")
        )
        self.assertIn("does not answer the module", told["message"])
        self.assertNotIn(self._command().status, ("Success", "Failure"))

    def test_what_the_controller_did_is_not_known_after_no_good_answer(self):
        for error in (22, 30, 31):
            answer = {"response": {"id": 1, "c": "DB", "e": error, "d": ""}}
            with self.subTest(error=error), self._answers(answer):
                told, title, _links = self._press("open_door")
                self.assertEqual((told, title), ("warning", "The door did not confirm"))

    def test_the_command_of_a_module_that_is_not_active_is_closed(self):
        """The door does not move on the day the module is activated."""
        self.module.active = False
        for behind_nat in (True, False):
            self.module.behind_nat = behind_nat
            for button in ("open_door", "close_door", "siren_on", "siren_off"):
                with self.subTest(behind_nat=behind_nat, button=button):
                    self._command().unlink()
                    getattr(self.door, button)()
                    self.assertEqual(self._command().status, "Failure")
                    self.assertEqual(
                        self._command().error, polimex.ERROR_MODULE_NOT_ACTIVE
                    )

    def test_no_off_waits_for_an_inactive_module(self):
        """Some controllers are told "off" before "on": the door would lock then."""
        self.controller.hw_version = "17"
        self.module.write({"active": False, "behind_nat": True})
        self.door.controller_id._switch_for_a_person(1, 1, 0)
        commands = self.env["hr.rfid.command"].search(
            [("controller_id", "=", self.controller.id), ("cmd", "=", "DB")]
        )
        self.assertTrue(commands)
        self.assertEqual(set(commands.mapped("status")), {"Failure"})

    def test_the_siren_switch_of_the_form_waits_for_no_inactive_module(self):
        self.module.active = False
        self.controller.siren_state = True
        self.assertEqual(self._command().status, "Failure")
        self.assertFalse(self.controller.siren_state)

    def test_a_siren_switched_twice_leaves_the_other_outputs(self):
        self.controller.output_states = 1
        with self._answers({"response": {"id": 1, "c": "DB", "e": 0, "d": "0a0099"}}):
            self.assertEqual(self.door.siren_off()["params"]["type"], "success")
            self.assertEqual(self.controller.output_states, 1)
            self.door.siren_on()
            self.assertTrue(self.controller.siren_state)
            self.door.siren_off()
        self.assertFalse(self.controller.siren_state)
        self.assertEqual(self.controller.output_states, 1)

    def test_the_siren_says_what_was_done_and_what_waits(self):
        done = {"response": {"id": 1, "c": "DB", "e": 0, "d": "0a0199"}}
        door = self.door.with_context(lang="en_US")
        with self._answers(done):
            self.assertIn("turned On", door.siren_on()["params"]["message"])
            self.assertIn("turned Off", door.siren_off()["params"]["message"])
        with self._answers(None):
            told = door.siren_on()["params"]["message"]
        self.assertIn("did not confirm the command", told)
        self.module.behind_nat = True
        told = door.siren_on()["params"]["message"]
        self.assertEqual(
            told, "Gate: The command waits for the module to get in touch."
        )
        nothing = self.env["hr.rfid.ctrl"].with_context(lang="en_US")
        told = nothing._command_the_sirens(1)["params"]
        self.assertEqual(
            (told["type"], told["title"]), ("warning", "Nothing was switched")
        )

    def test_the_siren_of_one_alarm_line_is_on_output_4(self):
        for lines, output in ((1, "04"), (2, "0A"), (0, "0A")):
            with self.subTest(lines=lines):
                self.controller.alarm_lines = lines
                self._command().unlink()
                self.module.behind_nat = True
                self.door.siren_on()
                self.assertEqual(self._command().cmd_data[:2].upper(), output)

    def test_a_siren_heard_of_is_not_commanded(self):
        """The controller said it itself: only the picture changes."""
        self.controller.with_context(no_output=True).siren_state = True
        self.assertTrue(self.controller.siren_state)
        self.assertFalse(self._command())

    def test_an_output_that_is_not_kept_changes_no_other(self):
        self.controller.output_states = 5
        for output in (0, 32, 99):
            self.controller._update_output_state(output, 1)
        self.assertEqual(self.controller.output_states, 5)

    def test_a_door_behind_nat_is_said_to_wait(self):
        self.module.behind_nat = True
        told = self.door.with_context(lang="en_US").open_door()["params"]
        self.assertIn("behind NAT", told["message"])
        self.assertNotIn("did not confirm", told["title"])

    def test_the_lamps_of_a_room_change_only_when_they_were_told(self):
        refused = {"response": {"id": 1, "c": "DB", "e": 3, "d": ""}}
        done = {"response": {"id": 1, "c": "DB", "e": 0, "d": "140199"}}
        Controller = type(self.controller)
        for lamp in ("hb_dnd", "hb_clean"):
            for answer, shown in ((refused, False), (done, True)):
                with (
                    self.subTest(lamp=lamp, shown=shown),
                    patch.object(Controller, "_has_hotel_buttons", return_value=True),
                    self._answers(answer),
                ):
                    self.door[lamp] = True
                    self.assertEqual(self.door[lamp], shown)

    def test_a_group_is_in_emergency_only_when_the_doors_were_told(self):
        group = self.env["hr.rfid.ctrl.emergency.group"].create({"name": "Floor 1"})
        self.assertEqual(group.emergency_on()["params"]["type"], "warning")
        self.controller.write({"emergency_group_id": group.id, "inputs": 3})
        refused = {"response": {"id": 1, "c": "DB", "e": 3, "d": ""}}
        carried_out = {"response": {"id": 1, "c": "DB", "e": 0, "d": "630100"}}
        for answer, kind, state in (
            (refused, "warning", "normal"),
            (carried_out, "success", "emergency"),
        ):
            with self.subTest(answer=answer), self._answers(answer):
                told = group.with_context(lang="en_US").emergency_on()["params"]
                self.assertEqual(told["type"], kind)
                self.assertEqual(group.state, state)
        self.module.active = False
        told = group.with_context(lang="en_US").emergency_off()["params"]
        self.assertIn("Gate: The module is not active in Odoo", told["message"])
        self.assertEqual(
            (group.state, self._command().status), ("emergency", "Failure")
        )

    def test_an_emergency_nobody_confirmed_is_no_success_the_second_time(self):
        group = self.env["hr.rfid.ctrl.emergency.group"].create({"name": "Floor 1"})
        self.controller.write({"emergency_group_id": group.id, "inputs": 3})
        silent = {"response": {"id": 1, "c": "DB", "e": 20, "d": ""}}
        with self._answers(silent):
            for _press in range(2):
                told = group.with_context(lang="en_US").emergency_on()["params"]
                self.assertEqual(told["type"], "warning")
                self.assertIn("Gate: ", told["message"])
                self.assertEqual(group.state, "emergency", "the doors may be open")
        self.assertIn("turn on Emergency Mode", group.message_ids[0].body)
        self.assertIn("Gate: ", group.message_ids[0].body)

    def test_an_emergency_of_the_controller_is_not_ended_from_here(self):
        group = self.env["hr.rfid.ctrl.emergency.group"].create({"name": "Floor 1"})
        self.controller.write(
            {"emergency_group_id": group.id, "inputs": 3, "input_states": 4}
        )
        told = group.with_context(lang="en_US").emergency_off()["params"]
        self.assertEqual((told["type"], group.state), ("warning", "emergency"))
        self.assertIn("It ends there: Gate.", told["message"])
        self.assertFalse(self._command())

    def test_what_went_wrong_in_sending_is_in_the_log(self):
        Module = type(self.env["hr.rfid.webstack"])
        with patch.object(
            Module, "_execute_direct_cmd", side_effect=ValueError("broken")
        ):
            with self.assertLogs(
                "odoo.addons.hr_rfid.models.hr_rfid_ctrl", "ERROR"
            ) as log:
                told, _title, _links = self._press("open_door")
        self.assertEqual(told, "warning")
        self.assertIn("broken", "".join(log.output))

    def test_the_siren_is_on_only_when_the_controller_did_it(self):
        line = self.env["hr.rfid.ctrl.alarm"].create(
            {
                "name": "Hall",
                "line_number": 1,
                "control_output": 9,
                "controller_id": self.controller.id,
            }
        )
        answers = [
            ({"response": {"id": 1, "c": "DB", "e": error, "d": "0a0199"}}, kind)
            for error, kind in ((0, "success"), (3, "warning"), (22, "warning"))
        ]
        for pressed_on in (self.door, line):
            for answer, kind in answers:
                self.controller._update_output_state(
                    self.controller._siren_output(), False
                )
                with (
                    self.subTest(pressed_on=pressed_on, answer=answer),
                    self._answers(answer),
                ):
                    told = pressed_on.with_context(lang="en_US").siren_on()["params"]
                    self.assertEqual(told["type"], kind)
                    self.assertEqual(
                        self.controller.siren_state, answer["response"]["e"] != 3
                    )
        with self._answers(answers[1][0]):
            told = self.door.with_context(lang="en_US").siren_off()["params"]
        self.assertEqual(
            told["message"], "Gate: The controller did not carry out the command."
        )
        self.assertTrue(self.controller.siren_state)

    def test_a_group_reaches_the_lines_of_all_levels(self):
        Group = self.env["hr.rfid.ctrl.alarm.group"]
        house = Group.create({"name": "House"})
        floor = Group.create({"name": "Floor", "parent_id": house.id})
        room = Group.create({"name": "Room", "parent_id": floor.id})
        for button in ("arm", "disarm"):
            with self.subTest(button=button):
                told = getattr(house.with_context(lang="en_US"), button)()["params"]
                self.assertEqual(
                    (told["type"], told["title"]), ("warning", "Nothing was switched")
                )
        line = self.env["hr.rfid.ctrl.alarm"].create(
            {
                "name": "Hall",
                "line_number": 1,
                "control_output": 9,
                "controller_id": self.controller.id,
                "alarm_group_id": room.id,
            }
        )
        with self._answers({"response": {"id": 1, "c": "DB", "e": 3, "d": ""}}):
            told = house.with_context(lang="en_US").arm()["params"]
        self.assertIn(line.name + ": ", told["message"])

    def test_a_guard_who_reads_no_commands_is_told_without_a_link(self):
        guard = new_test_user(
            self.env,
            "door_guard",
            groups="base.group_user,hr_rfid.hr_rfid_group_viewer,hr_rfid.hr_rfid_view_door_open_close",
            context={"no_reset_password": True},
        )
        self.module.behind_nat = True
        for button in ("open_door", "close_door"):
            with self.subTest(button=button):
                told = getattr(self.door.with_user(guard), button)()["params"]
                self.assertEqual(told["type"], "warning")
                self.assertFalse(told.get("links"))
                self.assertNotIn("%s", told["message"])

    @mute_logger(WEBSTACK)
    def test_what_the_database_asks_for_again_is_not_swallowed(self):
        """The transaction is broken by then: Odoo starts the request again."""
        Module = type(self.env["hr.rfid.webstack"])
        again = polimex.RUN_AGAIN_ERRORS[0]
        for method in ("_ask_the_module", "_execute_direct_cmd"):
            with (
                self.subTest(method=method),
                patch.object(Module, method, side_effect=again()),
            ):
                with self.assertRaises(again):
                    self.door.open_door()

    @mute_logger(WEBSTACK)
    def test_a_module_that_goes_on_refusing_is_one_row(self):
        """Some controllers are asked for their state every 5 minutes."""
        Module = type(self.env["hr.rfid.webstack"])
        rows = self.env["hr.rfid.event.system"].search(
            [("webstack_id", "=", self.module.id)]
        )
        self.assertFalse(rows)
        refused = LoginRefused('Write the password in "Module Password"')
        start = fields.Datetime.to_datetime("2026-11-09 12:00:00")
        for minute in (0, 6, 12):
            moment = fields.Datetime.add(start, minutes=minute)
            with (
                patch.object(Module, "_ask_the_module", side_effect=refused),
                patch.object(fields.Datetime, "now", return_value=moment),
            ):
                self.module._execute_direct_cmd({"cmd": {"id": 1, "c": "B3"}})
        rows = rows.search([("webstack_id", "=", self.module.id)])
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows.occurrences, 3)
        self.assertEqual((rows.event_action, rows.timestamp), ("99", start))
        self.assertIn("Module Password", rows.error_description)
        # After a quiet hour it is a new refusal.
        with (
            patch.object(Module, "_ask_the_module", side_effect=refused),
            patch.object(
                fields.Datetime, "now", return_value=fields.Datetime.add(start, hours=2)
            ),
        ):
            self.module._execute_direct_cmd({"cmd": {"id": 1, "c": "B3"}})
        self.assertEqual(len(rows.search([("webstack_id", "=", self.module.id)])), 2)


@tagged("post_install", "-at_install", "rfid", "rfid_commands")
class TestADoorIsOpenedOnTheScreen(HttpCase):
    def test_the_guard_opens_a_door_and_the_link_leads_to_its_command(self):
        new_test_user(
            self.env,
            "door_officer",
            groups="base.group_user,hr_rfid.hr_rfid_group_officer,hr_rfid.hr_rfid_view_door_open_close",
            context={"no_reset_password": True},
        )
        module = self.env["hr.rfid.webstack"].create(
            {
                "name": "Tour Gate",
                "serial": "470413",
                "tz": "UTC",
                "active": True,
                "behind_nat": True,
            }
        )
        controller = self.env["hr.rfid.ctrl"].create(
            {
                "name": "Tour Gate",
                "ctrl_id": 1,
                "webstack_id": module.id,
                "hw_version": "12",
            }
        )
        door = self.env["hr.rfid.door"].create(
            {"name": "Tour Gate", "number": 1, "controller_id": controller.id}
        )
        self.start_tour(
            f"/web#action={self.env.ref('hr_rfid.hr_rfid_door_action').id}",
            "hr_rfid_a_door_is_opened_tour",
            login="door_officer",
        )
        command = self.env["hr.rfid.command"].search(
            [("controller_id", "=", controller.id), ("cmd", "=", "DB")]
        )
        self.assertEqual((len(command), command.status), (1, "Wait"))
        link = door._links_to(command)
        self.start_tour(
            door.balloon_warning("", "", links=link)["params"]["links"][0]["url"],
            "hr_rfid_the_command_of_a_door_tour",
            login="door_officer",
        )
