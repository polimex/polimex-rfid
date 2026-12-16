# Copyright 2026 Polimex Holding Ltd.
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
"""An administrator creates a new company, and its address is its own.

Core creates the address of a new company without a company; the new
company's warehouse and other records refuse an address that belongs to
another company. A contact a person creates still belongs to the company it
is created in.
"""

from odoo.tests.common import TransactionCase, tagged


@tagged("post_install", "-at_install", "rfid")
class TestANewCompanyCanBeCreated(TransactionCase):
    def test_the_address_of_a_new_company_belongs_to_no_other_company(self):
        company = self.env["res.company"].create({"name": "Second Company (test)"})
        self.assertIn(company.partner_id.company_id, (self.env["res.company"], company))

    def test_a_new_contact_belongs_to_the_company_it_is_created_in(self):
        partner = self.env["res.partner"].create({"name": "Visitor (test)"})
        self.assertEqual(partner.company_id, self.env.company)
