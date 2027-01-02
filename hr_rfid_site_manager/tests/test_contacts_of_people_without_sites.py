# Part of Polimex Modules. See LICENSE file for full copyright and licensing details.
"""A new contact takes the sites of whoever adds it.

Most people who add contacts do not work with sites and may not read them.
"""

from odoo.tests.common import TransactionCase, new_test_user, tagged


@tagged("post_install", "-at_install", "rfid_site_manager")
class TestContactsOfPeopleWithoutSites(TransactionCase):
    def test_whoever_keeps_contacts_adds_one(self):
        keeper = new_test_user(
            self.env,
            login="keeps_contacts",
            groups="base.group_user,base.group_partner_manager",
        )
        contact = self.env["res.partner"].with_user(keeper).create({"name": "Visitor"})
        self.assertFalse(contact.sudo().site_ids)

    def test_the_guard_passes_on_the_own_sites(self):
        site = self.env["hr.rfid.site"].create({"name": "North Gate"})
        guard = new_test_user(
            self.env,
            login="guards_the_gate",
            groups="base.group_user,base.group_partner_manager,"
            "hr_rfid_site_manager.group_guard",
        )
        guard.partner_id.site_ids = site
        contact = self.env["res.partner"].with_user(guard).create({"name": "Visitor"})
        self.assertEqual(contact.site_ids, site)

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
