# Copyright 2026 Polimex Holding Ltd..
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
"""Two real controllers may carry the same serial number.

A controller's serial number has four characters. In a database shared by
many sites, two controllers of one type with one serial are a matter of time,
and the first case was inside one site: two iCON130 with serial 542 on two
modules of one building (the owner, 30.11.2026: "the need is real").

The system used to hold the serial unique in the whole database, so the
second of the two could not exist. The rule is now per module: nothing finds
a controller by its serial - reports and commands go by the module and the
controller's address on its line.

One caution is kept. A controller that turns up by itself on a module, with
the type and serial of one on another module of the same company, is nearly
always that same controller - its module was replaced. Setting it up as new
would erase its cards, so it is still not taken in by itself; the module's
log says how the controllers of a replaced module are moved.
"""

from psycopg2 import errors as pg_errors

from odoo.tests.common import HttpCase, tagged
from odoo.tools import mute_logger

from odoo.addons.hr_rfid.tests.controller import RFIDController

#: An iCON130 describing itself (type 17), with serial number 0542: the type
#: in two bytes, the serial in four, then the rest of the description.
F0_ICON130_542 = (
    "0107" + "00050402" + "0703090000090000080401050208000401050807000008010900"
)


# After install, like every test here that creates a company: run at install
# on a database where a module of the set that gives the company a required
# field is already installed, the registry does not have that module yet and
# the new company is refused (NOT NULL), whatever the test is about.
@tagged(
    "standard",
    "post_install",
    "-at_install",
    "rfid",
    "rfid_hardware",
    "rfid_one_serial",
)
class TestTwoControllersWithOneSerial(RFIDController, HttpCase):
    _registry_readonly_enabled = False

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.first_module = cls.test_webstack_10_3_id
        cls.second_module = cls.env["hr.rfid.webstack"].create(
            {
                "name": "Second module of the building",
                "serial": "240681",
                "key": "0000",
                "company_id": cls.test_company_id,
                "available": "a",
                "tz": "Europe/Sofia",
                "active": True,
            }
        )

    def _known(self, module, address, serial="542", hw_version="17", name=None):
        """A controller already described, as it stands in the database."""
        return (
            self.env["hr.rfid.ctrl"]
            .with_context(no_hardware_commands=True)
            .create(
                {
                    "name": name or "iCON130 %s on %s" % (serial, module.name),
                    "ctrl_id": address,
                    "serial_number": serial,
                    "hw_version": hw_version,
                    "webstack_id": module.id,
                }
            )
        )

    def _describes_itself(self, module, address, ctrl=None):
        """A controller on the module's line answers what it is."""
        ctrl = ctrl or self.env["hr.rfid.ctrl"].create(
            {"name": "New on the line", "ctrl_id": address, "webstack_id": module.id}
        )
        ctrl.read_controller_information_cmd()
        asked = self._hearbeat(module)
        self.assertEqual(asked, {"cmd": {"id": address, "c": "F0", "d": ""}})
        self._send_cmd_response(
            asked, F0_ICON130_542, module=module.serial, key=module.key
        )
        return ctrl

    def _erasing_commands(self, module):
        """Commands that erase a controller's memory (cards, events)."""
        return self.env["hr.rfid.command"].search_count(
            [("webstack_id", "=", module.id), ("cmd", "=", "DC")]
        )

    def _log_of(self, module):
        return " ".join(
            self.env["hr.rfid.event.system"]
            .sudo()
            .search([("webstack_id", "=", module.id), ("controller_id", "=", False)])
            .mapped(lambda event: event.error_description or "")
        )

    def test_the_two_stand_side_by_side(self):
        first = self._known(self.first_module, 31)
        second = self._known(self.second_module, 33)

        self.assertEqual(
            (first.serial_number, first.hw_version),
            (second.serial_number, second.hw_version),
        )

    def test_both_answer_for_themselves_once_they_are_on_record(self):
        """The two of one site, brought in with their serial numbers (a
        transfer, a survey of the hardware): each describes itself on its own
        module, both stay, and neither is reset."""
        first = self._known(self.first_module, 31)
        second = self._known(self.second_module, 33)

        self._describes_itself(self.second_module, 33, ctrl=second)

        self.assertTrue(first.exists() and second.exists())
        self.assertFalse(self._erasing_commands(self.second_module))
        self.assertNotIn("was not added", self._log_of(self.second_module))

    def test_a_controller_of_a_replaced_module_is_not_set_up_as_new(self):
        """It turns up by itself on another module of the same company.
        Setting it up would erase the cards in it, so it is not taken in, and
        the log says where it is on record and how it is moved."""
        self._known(self.first_module, 31, name="The one on ET3")

        turned_up = self._describes_itself(self.second_module, 33)

        self.assertFalse(turned_up.exists())
        self.assertFalse(self._erasing_commands(self.second_module))
        said = self._log_of(self.second_module)
        # Names, not words: the text is in the language of the database.
        self.assertIn("The one on ET3", said)
        self.assertIn(self.first_module.name, said)

    def test_the_inputs_of_a_working_controller_do_not_go_to_another(self):
        """A controller of another module is wired in its place: written with
        the inputs of the old one, its doors could stay open."""
        self._known(self.first_module, 31)
        working = self._known(self.second_module, 33, serial="700")
        working.with_context(from_controller=True).write(
            {"inputs": 5, "inputs_known": True, "outputs_known": True}
        )
        working.input_mask_ids._generate_input_masks(working, 0x1F)
        working.with_context(rfid_only_queue=True).write_input_masks_cmd()
        self.env["hr.rfid.command"].search(
            [("webstack_id", "=", self.second_module.id), ("cmd", "=", "DD")]
        ).status = "Failure"
        working.with_context(rfid_only_queue=True).read_controller_information_cmd()
        asked = self._hearbeat(self.second_module)
        self.assertEqual(asked["cmd"]["c"], "F0")
        working.input_mask_ids[1].with_context(rfid_only_queue=True).i_mask = False

        self._send_cmd_response(
            asked,
            F0_ICON130_542,
            module=self.second_module.serial,
            key=self.second_module.key,
        )

        self.assertEqual(working.serial_number, "700")
        self.assertFalse(working.inputs_known)
        self.assertTrue(working.input_mask_ids[1].waits_to_be_sent)
        self.assertFalse(
            self.env["hr.rfid.command"].search(
                [
                    ("controller_id", "=", working.id),
                    ("cmd", "=", "DD"),
                    ("status", "in", ("Wait", "Process")),
                ]
            )
        )

        # A reading already on its way, and the job that asks again.
        working.with_context(rfid_only_queue=True).read_input_masks_cmd()
        self.env["hr.rfid.command"].with_context(rfid_only_queue=True)._sync_clocks()
        answers = {"F0": F0_ICON130_542, "FB": "7f7f"}
        asked = []
        command = self._hearbeat(self.second_module)
        while command and "cmd" in command and len(asked) < 8:
            asked.append(command["cmd"]["c"])
            # The reply to an answer brings the next command.
            command = self._send_cmd_response(
                command,
                answers.get(asked[-1], ""),
                module=self.second_module.serial,
                key=self.second_module.key,
            )
        self.assertIn("FB", asked)
        self.assertIn("F0", asked)
        self.assertNotIn("DD", asked)
        self.assertFalse(working.inputs_known)

        # The right one is back: it is asked, and what was changed goes to it.
        self.env["hr.rfid.command"].search(
            [("webstack_id", "=", self.second_module.id)]
        ).write({"status": "Success"})
        working.with_context(rfid_only_queue=True).write_input_masks_cmd()
        command = self._hearbeat(self.second_module)
        self.assertEqual(command["cmd"]["c"], "F0")
        self._send_cmd_response(
            command,
            F0_ICON130_542.replace("00050402", "00070000"),
            module=self.second_module.serial,
            key=self.second_module.key,
        )
        self.assertFalse(working.another_one_answers)
        self.assertEqual(working.serial_number, "700")
        self.assertFalse(self._erasing_commands(self.second_module))
        self.assertTrue(
            self.env["hr.rfid.command"].search_count(
                [
                    ("controller_id", "=", working.id),
                    ("cmd", "=", "FB"),
                    ("status", "=", "Wait"),
                ]
            )
        )

    def test_a_controller_with_the_serial_of_another_company_is_taken_in(self):
        """What another company has is no reason to refuse - and is never
        named in this company's log."""
        other = self.env["res.company"].create({"name": "Another tenant"})
        theirs = self.env["hr.rfid.webstack"].create(
            {
                "name": "Their module",
                "serial": "240999",
                "key": "0000",
                "company_id": other.id,
                "active": True,
            }
        )
        self._known(theirs, 31, name="Their secret controller")

        second = self._describes_itself(self.second_module, 33)

        self.assertTrue(second.exists(), "it was refused for another company's serial")
        second.invalidate_recordset()
        self.assertEqual((second.serial_number, second.hw_version), ("542", "17"))
        self.assertTrue(second.door_ids, "it was not set up as a controller")
        self.assertNotIn("secret", self._log_of(self.second_module))

    def test_one_module_cannot_have_the_same_controller_twice(self):
        """NEGATIVE: on one line, one type and one serial are one controller."""
        self._known(self.first_module, 31)

        with mute_logger("odoo.sql_db"), self.assertRaises(pg_errors.UniqueViolation):
            self._known(self.first_module, 32)
            self.env.flush_all()

    def test_a_controller_described_again_is_the_same_controller(self):
        """NEGATIVE: reading a controller's description again says nothing
        about a twin and makes no second record."""
        ctrl = self._describes_itself(self.second_module, 33)
        before = self._log_of(self.second_module)
        # Its set-up has been carried out; nothing else waits for the module.
        self.env["hr.rfid.command"].search(
            [("webstack_id", "=", self.second_module.id)]
        ).write({"status": "Success"})

        ctrl.read_controller_information_cmd()
        asked = self._hearbeat(self.second_module)
        self._send_cmd_response(
            asked,
            F0_ICON130_542,
            module=self.second_module.serial,
            key=self.second_module.key,
        )

        self.assertEqual(self._log_of(self.second_module), before)
        self.assertEqual(
            self.env["hr.rfid.ctrl"].search_count(
                [("webstack_id", "=", self.second_module.id)]
            ),
            1,
        )
