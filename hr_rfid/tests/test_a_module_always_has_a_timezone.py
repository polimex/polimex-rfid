# Copyright 2027 Polimex Holding Ltd.
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
"""A module always has a timezone: the clocks of its controllers are set by it
and the time of every event is read by it. Whoever registers it without saying
one gets the timezone of the person, or of the company."""

import psycopg2

from odoo.modules.migration import load_script
from odoo.tests.common import TransactionCase, tagged
from odoo.tools import mute_logger


@tagged("post_install", "-at_install", "rfid", "rfid_webstack")
class TestAModuleAlwaysHasATimezone(TransactionCase):
    def _module(self, **values):
        return (
            self.env["hr.rfid.webstack"]
            .with_context(tz=values.pop("of_the_person", False))
            .create({"name": "Gate", "serial": "702027", **values})
        )

    def test_the_timezone_of_the_person_who_adds_it(self):
        self.env.company.partner_id.tz = "Europe/Sofia"
        self.assertEqual(self._module(of_the_person="Europe/Rome").tz, "Europe/Rome")

    def test_the_timezone_of_the_company_when_nobody_says_one(self):
        self.env.company.partner_id.tz = "Europe/Sofia"
        self.assertEqual(self._module().tz, "Europe/Sofia")

    def test_gmt_when_the_company_has_none_either(self):
        self.env.company.partner_id.tz = False
        self.assertEqual(self._module().tz, "GMT")

    def test_the_timezone_is_of_the_company_of_the_module(self):
        self.env.company.partner_id.tz = "Europe/Rome"
        other = self.env["res.company"].create({"name": "Other (timezone)"})
        other.partner_id.tz = "Europe/Sofia"
        self.assertEqual(self._module(company_id=other.id).tz, "Europe/Sofia")
        self.assertEqual(
            self._module(serial="702029", company_id=other.id, tz=False).tz,
            "Europe/Sofia",
        )

    def test_it_cannot_be_taken_away(self):
        module = self._module()
        with (
            self.assertRaises(psycopg2.errors.NotNullViolation),
            mute_logger("odoo.sql_db"),
        ):
            module.tz = False
            module.flush_recordset()

    def test_a_module_from_before_keeps_the_time_it_shows(self):
        module = self._module(tz="Europe/Sofia")
        empty = self._module(serial="702028")
        moment = empty.create_date
        self.env.flush_all()
        self.env.cr.execute(
            "ALTER TABLE hr_rfid_webstack ALTER COLUMN tz DROP NOT NULL"
        )
        self.env.cr.execute(
            "UPDATE hr_rfid_webstack SET tz = NULL WHERE id = %s", [empty.id]
        )
        self.env.invalidate_all()
        before = empty._clock_at(moment)
        script = load_script(
            "hr_rfid/migrations/20.0.2.38.46/pre-migrate.py", "hr_rfid_pre_migration"
        )
        with self.assertLogs("hr_rfid_pre_migration", "WARNING") as said:
            script.migrate(self.env.cr, "20.0.2.38.45")
        self.assertIn(f"{empty.name} (702028)", said.output[0])
        self.assertNotIn(module.serial, said.output[0])
        self.env.invalidate_all()
        self.assertEqual(empty.tz, "GMT")
        self.assertEqual(empty._clock_at(moment), before)
        self.assertEqual(module.tz, "Europe/Sofia")
