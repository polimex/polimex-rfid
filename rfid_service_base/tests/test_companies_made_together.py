# Part of Polimex Modules. See LICENSE file for full copyright and licensing details.
from odoo.tests.common import TransactionCase, tagged


@tagged("post_install", "-at_install", "rfid_service")
class TestCompaniesMadeTogether(TransactionCase):
    def test_each_gets_the_numbering_of_its_reservations(self):
        numbering = self.env.ref("rfid_service_base.seq_base_service_reservation")
        companies = self.env["res.company"].create(
            [{"name": "Two At Once A"}, {"name": "Two At Once B"}]
        )
        made = self.env["ir.sequence"].search(
            [("company_id", "in", companies.ids), ("code", "=", numbering.code)]
        )
        self.assertEqual(made.company_id, companies)
        self.assertEqual(len(made), 2)
