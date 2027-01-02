"""A transferred iCON115 whose firmware misreads schedules is named.

The rights come as they are in the other system, with no refusal, and the
controller described itself before it had any groups here.
"""

from odoo.tests.common import TransactionCase, tagged

from odoo.addons.hr_rfid.tests.common import read_english

from ..models.importers.access_importer import DoorRelFinisher
from .test_company_scope import _FakeSource


@tagged("post_install", "-at_install", "rfid_odoo_import", "rfid_card_schedule")
class TestMisreadSchedulesAreSaidAfterTheTransfer(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        read_english(cls.env)

    def _said_after_the_transfer(self, number, sw_version, schedule_number):
        # The event is written in the language of the company.
        self.env["res.lang"]._activate_lang("en_US")
        self.env.company.partner_id.lang = "en_US"
        module = self.env["hr.rfid.webstack"].create(
            {
                "name": "Schedules",
                "serial": f"77710{number}",
                "key": "9999",
                "hw_version": "100.1",
                "version": "1.44",
                "active": True,
                "tz": "Europe/Sofia",
                "company_id": self.env.company.id,
            }
        )
        ctrl = self.env["hr.rfid.ctrl"].create(
            {
                "name": "Controller",
                "ctrl_id": number,
                "serial_number": f"888{number}",
                "webstack_id": module.id,
                "hw_version": "11",
                "sw_version": sw_version,
            }
        )
        door = self.env["hr.rfid.door"].create(
            {"name": "Door", "number": 1, "controller_id": ctrl.id}
        )
        group = self.env["hr.rfid.access.group"].create({"name": "Night people"})
        schedule = self.env["hr.rfid.time.schedule"].search(
            [
                ("number", "=", schedule_number),
                ("company_id", "=", self.env.company.id),
            ]
        )
        self.env["hr.rfid.access.group.door.rel"].with_context(
            no_hardware_commands=True
        ).create(
            {
                "access_group_id": group.id,
                "door_id": door.id,
                "time_schedule_id": schedule.id,
            }
        )
        source = _FakeSource(
            self.env,
            {901: self.env.company.id},
            {"import_access": True},
            {"hr.rfid.ctrl": [{"id": 500 + number}]},
        )
        source._set_target_id("hr.rfid.ctrl", 500 + number, ctrl.id)
        DoorRelFinisher(source).run(None)
        return (
            self.env["hr.rfid.event.system"]
            .search(
                [
                    ("controller_id", "=", ctrl.id),
                    ("error_description", "like", "reads the time schedule"),
                ]
            )
            .mapped("error_description")
        )

    def test_the_group_is_named(self):
        self.env["hr.rfid.time.schedule"].sudo().set_company_ts()
        [said] = self._said_after_the_transfer(1, "744", 5)
        self.assertIn("Night people", said)

    def test_nothing_is_said_where_the_hours_are_kept(self):
        """NEGATIVE: another firmware, and a schedule this one reads right."""
        self.env["hr.rfid.time.schedule"].sudo().set_company_ts()
        self.assertFalse(self._said_after_the_transfer(2, "747", 5))
        self.assertFalse(self._said_after_the_transfer(3, "744", 3))
