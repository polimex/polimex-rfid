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

    def _asked_after_the_transfer(self):
        source = _FakeSource(
            self.env, {901: self.env.company.id}, {"import_hardware": True}, {}
        )
        source._set_target_id("hr.rfid.ctrl", 55, self.ctrl.id)
        commands = self.env["hr.rfid.command"]
        asked = [("controller_id", "=", self.ctrl.id), ("cmd", "=", "FB")]
        commands.search(asked).unlink()

        IoTableImporter(source).run(None)

        return commands.search_count(asked)

    def test_it_is_asked_also_when_its_table_is_known(self):
        self.assertEqual(self._asked_after_the_transfer(), 1)

    def test_one_that_has_answered_here_is_left_alone(self):
        self.ctrl.with_context(from_controller=True).inputs_known = True

        self.assertEqual(self._asked_after_the_transfer(), 0)
