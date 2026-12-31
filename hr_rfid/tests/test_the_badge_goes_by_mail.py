# Copyright 2026 Polimex Holding Ltd.
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
from odoo.tests.common import Form, TransactionCase, tagged


@tagged("post_install", "-at_install", "rfid", "rfid_card")
class TestTheBadgeGoesByMail(TransactionCase):
    def test_the_message_is_written_on_the_contact_and_for_them(self):
        contact = self.env["res.partner"].create(
            {"name": "A Visitor", "email": "visitor@example.com"}
        )
        window = contact.action_send_badge_email()
        with Form(
            self.env[window["res_model"]].with_context(**window["context"])
        ) as form:
            form.subject = "The badge"
            form.body = "<p>Show it at the gate</p>"
        message = form.save()
        self.assertEqual((message.model, message.res_id), ("res.partner", contact.id))
        self.assertEqual(message.partner_ids, contact)
        message._action_send_mail()
        self.assertIn("The badge", contact.message_ids.mapped("subject"))
