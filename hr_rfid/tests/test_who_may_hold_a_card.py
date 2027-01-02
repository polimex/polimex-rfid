# Copyright 2027 Polimex Holding Ltd.
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
from odoo.tests import Form, TransactionCase, new_test_user, tagged


@tagged("post_install", "-at_install", "rfid_card_holder")
class TestWhoMayHoldACard(TransactionCase):
    """Odoo 20 calls every contact with a VAT number a company, and a person
    who works for themselves has one too: they still come through the door."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.officer = new_test_user(
            cls.env, "holder_officer", "hr_rfid.hr_rfid_group_officer,base.group_user"
        )
        cls.freelancer = cls.env["res.partner"].create(
            {
                "name": "Self-employed Electrician",
                "vat": "BE0477472701",
                "email": "electrician@example.com",
            }
        )

    def test_a_self_employed_person_gets_a_card(self):
        self.assertTrue(self.freelancer.is_company)
        domain = self.env["hr.rfid.card"]._fields["contact_id"].domain
        self.assertFalse(domain, "a contact with a VAT number cannot be chosen")
        form = Form(self.env["hr.rfid.card"].with_user(self.officer))
        form.contact_id = self.freelancer
        form.number = "0717300031"

        self.assertEqual(form.save().contact_id, self.freelancer)

    def test_a_self_employed_person_is_told_of_what_happens(self):
        zone = self.env["hr.rfid.zone"].create({"name": "Workshop"})
        rule = Form(
            self.env["hr.rfid.notification"].with_context(default_zone_id=zone.id)
        )
        rule.user_event = "1"
        rule.notification_type = "email"
        rule.notify_partner_ids.add(self.freelancer)

        self.assertFalse(
            self.env["hr.rfid.notification"]._fields["notify_partner_ids"].domain
        )
        self.assertEqual(rule.save().notify_partner_ids, self.freelancer)

    def test_the_page_with_the_cards_is_on_their_form(self):
        form = Form(self.freelancer.with_user(self.officer), "base.view_partner_form")

        # A field is not seen when the page around it is not.
        self.assertFalse(form._get_modifier("hr_rfid_card_ids", "invisible"))
