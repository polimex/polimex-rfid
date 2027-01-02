# Copyright 2027 Polimex Holding Ltd.
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
"""A module or a controller that says more than Odoo keeps is still heard.

A newer firmware may report a longer version or number. Odoo keeps the part it
has room for, and the next report finds the same module again.
"""

from odoo.tests.common import TransactionCase, tagged

from odoo.addons.hr_rfid.models.cut_char import CutChar


@tagged("post_install", "-at_install", "rfid", "rfid_longer_value")
class TestALongerValueIsCut(TransactionCase):
    def test_every_such_field_keeps_what_it_has_room_for(self):
        fields_that_cut = [
            (model, field)
            for model in self.env.values()
            for field in model._fields.values()
            if isinstance(field, CutChar)
        ]
        self.assertGreaterEqual(len(fields_that_cut), 10)

        for model, field in fields_that_cut:
            with self.subTest(field=str(field)):
                self.assertTrue(field.size, "nothing says where to cut")
                if field.compute and not field.inverse:
                    continue
                record = model.new({field.name: "1" * (field.size + 4)})
                self.assertEqual(record[field.name], "1" * field.size)

    def test_a_module_is_found_by_the_longer_number_it_says(self):
        module = self.env["hr.rfid.webstack"].create(
            {
                "name": "Says a longer number",
                "serial": "98765432",
                "version": "1.50.1234",
                "key": "A1B2",
                "active": True,
            }
        )
        self.env.flush_all()
        self.env.invalidate_all()

        self.assertEqual((module.serial, module.version), ("987654", "1.50.1"))
        self.assertEqual(
            self.env["hr.rfid.webstack"].search([("serial", "=", "98765432")]), module
        )
