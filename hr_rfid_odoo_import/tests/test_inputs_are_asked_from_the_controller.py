"""A transferred controller is asked how its inputs are set.

An older Odoo read inputs 8 and up wrong. Written back from such a copy, they
turn the emergency input over and the doors stay open.
"""

from odoo.tests.common import TransactionCase, tagged

from ..models.importers.core_importer import IoTableImporter
from .test_company_scope import _FakeSource


@tagged("post_install", "-at_install", "rfid_odoo_import", "rfid_inputs")
class TestInputsAreAskedFromTheController(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        module = cls.env["hr.rfid.webstack"].create(
            {
                "name": "Inputs",
                "serial": "777002",
                "key": "9999",
                "hw_version": "100.1",
                "version": "1.44",
                "active": True,
                "tz": "Europe/Sofia",
                "company_id": cls.env.company.id,
            }
        )
        cls.ctrl = cls.env["hr.rfid.ctrl"].create(
            {
                "name": "Controller",
                "ctrl_id": 3,
                "serial_number": "7771",
                "webstack_id": module.id,
                "hw_version": "10",
                "sw_version": "750",
                "inputs": 14,
                "io_table": "00",
            }
        )

    def _asked_after_the_transfer(self, in_an_earlier_pass=False):
        source = _FakeSource(
            self.env,
            {901: self.env.company.id},
            {"import_hardware": True},
            {"hr.rfid.ctrl": [{"id": 55}]},
        )
        if in_an_earlier_pass:
            source.link_existing("hr.rfid.ctrl", 55, self.ctrl.id)
            source.id_map.clear()
        else:
            source._set_target_id("hr.rfid.ctrl", 55, self.ctrl.id)
        commands = self.env["hr.rfid.command"]
        of_it = [("controller_id", "=", self.ctrl.id)]
        commands.search(of_it).unlink()

        self.results = IoTableImporter(source).run(None)

        self.asked = commands.search(of_it).mapped("cmd")
        return self.asked.count("FB")

    def test_it_is_asked_also_when_its_table_is_known(self):
        self.assertEqual(self._asked_after_the_transfer(), 1)

    def test_one_that_never_said_what_it_is_is_asked_only_that(self):
        """An older Odoo refused what a controller without readers says."""
        silent = self.ctrl.with_context(from_controller=True)
        for values in (
            {"serial_number": False, "hw_version": False},
            {"serial_number": "7771", "hw_version": "18", "readers": 0},
        ):
            with self.subTest(values):
                silent.write({"io_table": False, **values})
                self._asked_after_the_transfer()
                self.assertEqual(self.asked, ["F0"])
                self.assertIn("what they are", self.results[0]["error"])
                self.assertNotIn("table", self.results[0]["error"])

    def test_one_of_these_types_that_has_readers_is_asked_as_any_other(self):
        self.ctrl.with_context(from_controller=True).write(
            {"io_table": False, "hw_version": "18", "readers": 2}
        )
        self.assertEqual(self._asked_after_the_transfer(), 1)
        self.assertNotIn("F0", self.asked)

    def test_one_with_doors_is_not_nameless(self):
        self.ctrl.with_context(from_controller=True).write(
            {"io_table": False, "serial_number": False, "hw_version": False}
        )
        self.env["hr.rfid.door"].with_context(no_hardware_commands=True).create(
            {"name": "Door", "number": 1, "controller_id": self.ctrl.id}
        )
        self.assertEqual(self._asked_after_the_transfer(), 1)
        self.assertNotIn("F0", self.asked)

    def test_one_that_has_said_here_it_has_no_doors_is_left_alone(self):
        self.ctrl.with_context(from_controller=True).write(
            {"io_table": False, "not_managed": True}
        )
        self._asked_after_the_transfer()
        self.assertFalse(self.asked)
        self.assertFalse(self.results[0]["error"])

    def test_one_that_has_answered_here_is_left_alone(self):
        self.ctrl.with_context(from_controller=True).inputs_known = True

        self.assertEqual(self._asked_after_the_transfer(), 0)

    def test_one_brought_in_an_earlier_pass_is_asked_as_well(self):
        """A large company comes over in several passes, and this step is in
        the last one: what the earlier ones brought is not in its memory."""
        self.ctrl.with_context(from_controller=True).io_table = False

        self.assertEqual(self._asked_after_the_transfer(in_an_earlier_pass=True), 1)
        self.assertEqual(self.results[0]["source_count"], 1)
