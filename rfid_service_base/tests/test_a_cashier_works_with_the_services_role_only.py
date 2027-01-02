# Copyright 2026 Polimex Holding Ltd.
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
"""The person at the till has the role "User" of the services and nothing else.

Every button of the sale screen works for them: a sale to a customer who is
new, one more period, the printed card, the e-mail, the cancellation. The list
of all cards stays closed to them.
"""

from odoo import Command
from odoo.exceptions import AccessError
from odoo.tests.common import new_test_user, tagged

from .test_a_card_with_no_end_buys_a_service import _AtTheTill


@tagged("post_install", "-at_install", "rfid_service_lifecycle", "rfid_service_cashier")
class TestACashierWorksWithTheServicesRoleOnly(_AtTheTill):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.cashier = new_test_user(
            cls.env,
            login="only_a_cashier",
            groups="base.group_user,rfid_service_base.group_card_user",
        )

    def _wizard(self, **values):
        return (
            self.env["rfid.service.sale.wiz"]
            .with_user(self.cashier)
            .create(
                {"service_id": self.service.id, "card_number": "5544332211", **values}
            )
        )

    def _the_sale(self):
        sale = self._sold_at_the_till()
        self.env.invalidate_all()
        return sale.with_user(self.cashier)

    def test_sells_to_a_customer_who_is_new(self):
        self._wizard(mobile="0700 10 300", email="new@example.com").write_card()

        card = self.env["hr.rfid.card"].search([("number", "=", "5544332211")])
        self.assertEqual(card.contact_id.phone, "0700 10 300")
        self.assertTrue(card.door_rel_ids)

    def test_sells_to_a_known_customer_with_a_new_phone(self):
        self._wizard(
            partner_id=self.customer.id, mobile="0700 10 400", email="other@example.com"
        ).write_card()

        self.assertEqual(self.customer.phone, "0700 10 400")

    def test_the_email_of_somebody_with_a_login_is_not_changed(self):
        """NEGATIVE: the new password of that login would go to the new address."""
        manager = new_test_user(
            self.env, login="pool_manager", email="manager@example.com"
        )

        with self.assertRaises(AccessError):
            self._wizard(
                partner_id=manager.partner_id.id, email="cashier@example.com"
            ).write_card()

    def test_who_works_for_themselves_gets_a_new_phone(self):
        """A customer with a VAT number, and with no people of their own."""
        own_boss = self.env["res.partner"].create(
            {"name": "Own Boss", "vat": "BE0477472701", "phone": "+32 470 11 11 11"}
        )

        self._wizard(partner_id=own_boss.id, mobile="+32 470 22 22 22").write_card()

        self.assertEqual(own_boss.phone, "+32 470 22 22 22")

    def test_who_works_for_themselves_is_a_customer(self):
        """A VAT number alone does not make a person a company."""
        own_boss, firm = self.env["res.partner"].create(
            [
                {"name": "Own Boss", "vat": "BE0477472701"},
                {"name": "A Firm", "child_ids": [Command.create({"name": "Its Man"})]},
            ]
        )

        customers = self.env["res.partner"].search(
            self.env["rfid.service.sale.wiz"]._fields["partner_id"].domain
        )

        self.assertIn(own_boss, customers)
        self.assertIn(firm.child_ids, customers)
        self.assertNotIn(firm, customers)

    def test_a_firm_is_not_changed_from_the_till(self):
        """NEGATIVE: it has people of its own, with a tax number or without."""
        for vat in (False, "BE0477472701"):
            firm = self.env["res.partner"].create(
                {
                    "name": "A Firm",
                    "vat": vat,
                    "email": "office@example.com",
                    "child_ids": [Command.create({"name": "Its Man"})],
                }
            )
            with self.subTest(vat=vat), self.assertRaises(AccessError):
                self._wizard(
                    partner_id=firm.id, email="cashier@example.com"
                ).write_card()

    def test_a_longer_number_is_cut_to_ten_digits(self):
        self.assertEqual(
            self._wizard(card_number="554433221199").card_number, "5544332211"
        )

    def test_prints_and_emails_from_the_till(self):
        action = self._wizard(
            mobile="0700 10 300", email="new@example.com"
        ).print_card()
        self.assertEqual(action["type"], "ir.actions.report")

        action = self._wizard(
            card_number="5544332212", mobile="0700 10 301", email="next@example.com"
        ).email_card()
        self.assertEqual(action["res_model"], "mail.compose.message")

    def test_prints_the_card_of_a_sale(self):
        self.card.card_type = self.env.ref("hr_rfid.hr_rfid_card_type_barcode")
        sale = self._the_sale()
        action = sale.print_card()

        html, _kind = (
            self.env["ir.actions.report"]
            .with_user(self.cashier)
            ._render_qweb_html(action["report_name"], sale.partner_id.ids)
        )

        self.assertIn("A Regular", html.decode())

    def test_emails_the_card_of_a_sale(self):
        self.assertTrue(self._the_sale().email_card())

    def test_extends_a_sale(self):
        action = self._the_sale().extend_service()

        self.assertEqual(action["context"]["default_card_number"], self.card.number)

    def test_cancels_a_sale(self):
        sale = self._the_sale()
        sale.cancel_sale()

        self.assertEqual(sale.state, "canceled")
        self.assertFalse(self.card.door_rel_ids)

    def test_reads_the_whole_form_of_a_sale(self):
        sale = self._the_sale()
        view = sale.get_view(
            self.env.ref("rfid_service_base.hr_rfid_service_sale_form").id, "form"
        )
        names = view["models"]["rfid.service.sale"]

        self.assertTrue(sale.web_read({name: {} for name in names}))

    def test_the_list_of_cards_stays_closed(self):
        """NEGATIVE: the cards of the employees are none of the cashier's business."""
        with self.assertRaises(AccessError):
            self.env["hr.rfid.card"].with_user(self.cashier).search([])
