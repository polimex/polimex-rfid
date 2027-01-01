# Copyright 2026 Polimex Holding Ltd.
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
"""With the fire panel on, every door of the controller opens.

The default table of an iCON130 with two doors opened outputs 1 and 2, while its
doors are on 1 and 3: the second one stayed closed.
"""

import importlib.util

from odoo.exceptions import AccessError
from odoo.modules import Manifest
from odoo.tests.common import HttpCase, new_test_user, tagged

from odoo.addons.hr_rfid.controllers import polimex

from .hardware import one_door

CARD_OPENS = (3, 7, 11, 15)
DURESS, EMERGENCY = 1, 19
OPEN_FOR_GOOD = 0x63
OLD_ROWS = {
    2: {DURESS: "0000000000000303", EMERGENCY: "0000000000006363"},
    3: {DURESS: "0000000000030303", EMERGENCY: "0000000000636363"},
}


def outputs(table, number):
    """{output: value} of a row; its last byte is output 1."""
    cells = bytes.fromhex(table[(number - 1) * 16 : number * 16])
    return {8 - i: value for i, value in enumerate(cells) if value}


def with_rows(table, rows):
    for number, row in rows.items():
        table = table[: (number - 1) * 16] + row + table[number * 16 :]
    return table


@tagged("post_install", "-at_install", "rfid", "rfid_io_table")
class TestEveryDoorOpensInAnEmergency(HttpCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.door, _reader_in, _reader_out = one_door(cls.env, "Escape", 4712, 9)
        cls.ctrl = cls.door.controller_id
        # The system events are in the language of the company.
        cls.ctrl.webstack_id.company_id.partner_id.lang = "en_US"

    def _an_old_one(self, mode, hw_version="17", rows=None):
        table = with_rows(
            polimex.get_default_io_table(17, mode), {**OLD_ROWS[mode], **(rows or {})}
        )
        self.ctrl.write(
            {
                "hw_version": hw_version,
                "mode": mode,
                "io_table": table,
                "io_table_lines": len(table) // 16,
            }
        )
        return table

    def _written(self):
        return (
            self.env["hr.rfid.command"]
            .search(
                [("controller_id", "=", self.ctrl.id), ("cmd", "=", "D9")], order="id"
            )
            .mapped("cmd_data")
        )

    def _controller_answers(self, cmd, data="", error=0):
        """To the oldest command of this kind it was sent."""
        command = self.env["hr.rfid.command"].search(
            [
                ("controller_id", "=", self.ctrl.id),
                ("cmd", "=", cmd),
                ("status", "in", ("Wait", "Process")),
            ],
            order="id",
            limit=1,
        )
        self.assertTrue(command)
        command.status = "Process"
        self.ctrl.webstack_id.parse_response(
            {
                "convertor": int(self.ctrl.webstack_id.serial),
                "key": self.ctrl.webstack_id.key,
                "response": {
                    "id": self.ctrl.ctrl_id,
                    "c": cmd,
                    "d": data,
                    "e": error,
                },
            }
        )
        return command

    def _warning(self):
        """What the form of the controller says."""
        self.ctrl.invalidate_recordset(
            ["leaves_a_door_closed", "door_correction_waits"]
        )
        if not self.ctrl.leaves_a_door_closed:
            return False
        return "sent" if self.ctrl.door_correction_waits else "to correct"

    def _told(self):
        return self.env["hr.rfid.event.system"].search(
            [
                ("controller_id", "=", self.ctrl.id),
                ("error_description", "ilike", "stays closed"),
            ]
        )

    def test_the_doors_a_card_opens_open_in_an_emergency(self):
        for hw_version, doors_by_mode in (
            (10, {2: {1, 3}, 3: {1, 3, 4}, 4: {1, 2, 3, 4}}),
            (17, {2: {1, 3}, 3: {1, 3, 4}, 4: {1, 2, 3, 4}}),
        ):
            for mode, doors in doors_by_mode.items():
                with self.subTest(hw_version=hw_version, mode=mode):
                    table = polimex.get_default_io_table(hw_version, mode)
                    self.assertEqual(
                        {out for row in CARD_OPENS for out in outputs(table, row)},
                        doors,
                    )
                    opened = {
                        out
                        for out, value in outputs(table, EMERGENCY).items()
                        if value == OPEN_FOR_GOOD
                    }
                    self.assertEqual(opened, doors)

    def test_an_old_table_is_corrected_and_what_the_client_set_stays(self):
        """Row 3 opens for 7 seconds at this client."""
        for mode, right in (
            (2, {DURESS: "0000000000030003", EMERGENCY: "0000000000630063"}),
            (3, {DURESS: "0000000003030003", EMERGENCY: "0000000063630063"}),
        ):
            with self.subTest(mode=mode):
                self.env["hr.rfid.command"].search([]).unlink()
                table = self._an_old_one(mode, rows={3: "0000000000000007"})
                self.assertTrue(self.ctrl.leaves_a_door_closed)

                self.ctrl.action_open_every_door_in_emergency()

                self.assertEqual(
                    self._written(), ["01" + right[DURESS], "13" + right[EMERGENCY]]
                )
                self.assertEqual(self._warning(), "sent")
                self._controller_answers("D9")
                self.assertEqual(self._warning(), "sent", "one row is confirmed")
                self._controller_answers("D9")
                self.assertFalse(self._warning())
                self.assertEqual(self.ctrl.io_table, with_rows(table, right))

    def test_the_warning_stays_when_the_controller_refuses(self):
        self._an_old_one(2)
        self.ctrl.action_open_every_door_in_emergency()
        self._controller_answers("D9")
        refused = self._controller_answers("D9", error=4)
        self.assertEqual(refused.status, "Failure")
        self.assertEqual(self._warning(), "to correct")
        self.assertEqual(len(self._told()), 1)
        # Pressed again: only what is still wrong.
        self.env["hr.rfid.command"].search([]).unlink()
        self.ctrl.action_open_every_door_in_emergency()
        self.assertEqual(self._written(), ["130000000000630063"])

    def test_the_warning_stays_when_no_answer_comes(self):
        """Also when the table was read while the rows were on their way."""
        table = self._an_old_one(2)
        self.ctrl.read_io_table_cmd()
        self.ctrl.action_open_every_door_in_emergency()
        self._controller_answers("F9", table)
        self.assertEqual(self._warning(), "sent")
        self.env["hr.rfid.command"].search(
            [("controller_id", "=", self.ctrl.id), ("cmd", "=", "D9")]
        )._close_unanswered()
        self.assertEqual(self._warning(), "to correct")
        self.assertEqual(self.ctrl.io_table, table)
        # "Resend" on the commands, and this time it answers.
        self.env["hr.rfid.command"].search(
            [("controller_id", "=", self.ctrl.id), ("cmd", "=", "D9")]
        ).write({"status": "Wait"})
        self.assertEqual(self._warning(), "sent")
        self._controller_answers("D9")
        self._controller_answers("D9")
        self.assertFalse(self._warning())

    def test_the_table_saved_while_the_correction_waits(self):
        """One command with the whole table takes the place of the two rows."""
        table = self._an_old_one(2)
        self.ctrl.action_open_every_door_in_emergency()
        shown = self.ctrl._io_table_with_delays_asked()
        self.assertEqual(shown, polimex.get_default_io_table(17, 2))
        saved = with_rows(shown, {3: "0000000000000007"})

        self.ctrl.change_io_table(saved)

        self.assertEqual(self._written(), ["00" + saved])
        self.assertEqual(self._warning(), "sent")
        self._controller_answers("D9", error=4)
        self.assertEqual(self._warning(), "to correct")
        self.assertEqual(self.ctrl.io_table, with_rows(table, {3: "0000000000000007"}))
        self.ctrl.change_io_table(saved)
        self._controller_answers("D9")
        self.assertFalse(self._warning())
        self.assertEqual(self.ctrl.io_table, saved)

    def test_a_door_is_added_and_the_table_for_it_is_refused(self):
        """What it holds for two doors leaves the third one closed."""
        for row in (OLD_ROWS[2][EMERGENCY], "0000000000630063"):
            with self.subTest(row=row):
                self.env["hr.rfid.command"].search([]).unlink()
                self._told().unlink()
                self._an_old_one(2, rows={EMERGENCY: row})
                self.ctrl.mode = 3
                self.ctrl.change_io_table(polimex.get_default_io_table(17, 3))
                self.assertEqual(self._warning(), "sent")
                self._controller_answers("D9", error=4)
                self.assertEqual(self._warning(), "to correct")
                self.assertEqual(len(self._told()), 1)

    def test_a_door_less_leaves_none_closed(self):
        table = polimex.get_default_io_table(17, 3)
        self.ctrl.write({"hw_version": "17", "mode": 2, "io_table": table})
        self.assertFalse(self._warning())

    def test_a_table_nobody_has_read_is_read_after_it_is_written(self):
        table = self._an_old_one(2)
        self.ctrl.io_table = False
        self.ctrl.change_io_table(polimex.get_default_io_table(17, 2))
        self._controller_answers("D9", error=4)
        self._controller_answers("F9", table)
        self.assertEqual(self._warning(), "to correct")

    def test_a_correction_dropped_from_the_queue_is_not_taken_for_done(self):
        self._an_old_one(2)
        self.ctrl.action_open_every_door_in_emergency()
        self.env["hr.rfid.command"].search(
            [("controller_id", "=", self.ctrl.id), ("cmd", "=", "D9")]
        ).unlink()
        self.assertEqual(self._warning(), "to correct")

    def test_a_good_controller_that_refuses_a_row_stays_good(self):
        """Behind a module 10.3 every row of the table is a command of its own."""
        table = polimex.get_default_io_table(17, 2)
        self.ctrl.write({"hw_version": "17", "mode": 2, "io_table": table})
        for number in (DURESS, EMERGENCY):
            self.ctrl.write_io_table_cmd(
                f"{number:02X}" + polimex.io_table_row(table, number)
            )
        self.assertFalse(self._warning())
        self._controller_answers("D9", error=4)
        self._controller_answers("D9", error=4)
        self.assertFalse(self._warning())
        self.assertFalse(self._told())
        self.assertEqual(self.ctrl.io_table, table)

    def test_a_row_set_back_before_it_was_sent(self):
        table = polimex.get_default_io_table(17, 2)
        self.ctrl.write({"hw_version": "17", "mode": 2, "io_table": table})
        own = "0000000000000063"
        self.ctrl.change_io_table(own, EMERGENCY)
        self.ctrl.change_io_table(polimex.io_table_row(table, EMERGENCY), EMERGENCY)
        self.assertEqual(
            self._written(), ["13" + polimex.io_table_row(table, EMERGENCY)]
        )

    def test_who_may_not_correct_it_reads_whom_to_ask(self):
        for group, corrects in (("officer", False), ("manager", True)):
            with self.subTest(group=group):
                user = new_test_user(
                    self.env, f"escape_reads_{group}", f"hr_rfid.hr_rfid_group_{group}"
                )
                form = self.env["hr.rfid.ctrl"].with_user(user).get_view(None, "form")
                self.assertEqual(
                    "action_open_every_door_in_emergency" in form["arch"], corrects
                )
                self.assertEqual(
                    "Ask the manager of the access control" in form["arch"],
                    not corrects,
                )

    def test_a_row_somebody_changed_is_theirs(self):
        self._an_old_one(
            2, rows={DURESS: "0000000000000000", EMERGENCY: "0000000000000063"}
        )
        self.assertFalse(self.ctrl.leaves_a_door_closed)
        self.ctrl.action_open_every_door_in_emergency()
        self.assertFalse(self._written())

    def test_other_controllers_and_an_unread_table_say_nothing(self):
        self._an_old_one(2, hw_version="10")
        self.assertFalse(self.ctrl.leaves_a_door_closed)
        self.ctrl.write({"hw_version": "17", "io_table": False})
        self.assertFalse(self.ctrl.leaves_a_door_closed)
        # Four doors: the same row was put there by a person.
        self.ctrl.write(
            {
                "mode": 4,
                "io_table": with_rows(polimex.get_default_io_table(17, 4), OLD_ROWS[2]),
            }
        )
        self.assertFalse(self.ctrl.leaves_a_door_closed)

    def test_only_who_may_change_the_table_corrects_it(self):
        self._an_old_one(2)
        officer = new_test_user(
            self.env, "escape_officer", "hr_rfid.hr_rfid_group_officer"
        )
        with self.assertRaises(AccessError):
            self.ctrl.with_user(officer).action_open_every_door_in_emergency()
        self.assertFalse(self._written())

    def test_the_upgrade_says_it_and_sends_nothing(self):
        path = f"{Manifest.for_addon('hr_rfid').path}/migrations/19.0.2.38.22/post-migrate.py"
        spec = importlib.util.spec_from_file_location("post_migrate_38_22", path)
        script = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(script)
        script.migrate(self.env.cr, "19.0.2.38.21")
        self.assertFalse(self._told())
        self._an_old_one(2)
        self.env.flush_all()
        script.migrate(self.env.cr, "19.0.2.38.21")
        self.assertEqual(len(self._told()), 1)
        self.assertFalse(self._written())

    def test_the_company_reads_the_event_in_its_language(self):
        self.env["res.lang"]._activate_lang("bg_BG")
        self.ctrl.webstack_id.company_id.partner_id.lang = "bg_BG"
        self._an_old_one(2)
        self.ctrl._tell_a_door_stays_closed()
        event = self.env["hr.rfid.event.system"].search(
            [("controller_id", "=", self.ctrl.id)], order="id desc", limit=1
        )
        self.assertIn("остава затворена", event.error_description)

    def test_the_manager_reads_the_warning_and_corrects_the_table(self):
        self._an_old_one(3)
        new_test_user(
            self.env, "escape_manager", "hr_rfid.hr_rfid_group_manager", lang="en_US"
        )
        self.start_tour(
            f"/odoo/action-hr_rfid.hr_rfid_ctrl_action/{self.ctrl.id}",
            "hr_rfid_every_door_opens_tour",
            login="escape_manager",
        )
        self.assertEqual(self._written(), ["010000000003030003", "130000000063630063"])
