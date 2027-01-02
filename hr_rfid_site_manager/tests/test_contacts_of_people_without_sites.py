# Copyright 2027 Polimex Holding Ltd.
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
"""Most people who keep contacts do not work with sites and may not read them."""

from odoo.tests.common import TransactionCase, new_test_user, tagged


@tagged("post_install", "-at_install", "rfid_site_manager")
class TestContactsOfPeopleWithoutSites(TransactionCase):
    def test_whoever_keeps_contacts_duplicates_one(self):
        site = self.env["hr.rfid.site"].create({"name": "South Gate"})
        visitor = self.env["res.partner"].create(
            {
                "name": "Visitor",
                "phone": "+359888000000",
                "site_ids": [(6, 0, site.ids)],
            }
        )
        for login, more, sites in (
            ("copies_contacts", "", site.browse()),
            ("copies_with_sites", ",hr_rfid_site_manager.group_guard", site),
        ):
            with self.subTest(login):
                user = new_test_user(
                    self.env,
                    login=login,
                    groups="base.group_user,base.group_partner_manager" + more,
                )
                self.env.flush_all()
                self.env.invalidate_all()
                made = visitor.with_user(user).copy().sudo()
                self.assertEqual(made.phone, visitor.phone)
                self.assertEqual(made.site_ids, sites)
