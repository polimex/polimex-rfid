"""Accounts an earlier version of the transfer made with one password for all.

That phrase opened every one of them to whoever knew a login. A later transfer
closes the ones where it is still in place and names them; a password chosen
here is not touched, and the account itself stays. An account that got
administrator rights that way is named - taking them is for a person to decide.
"""

from unittest.mock import patch

from odoo.exceptions import AccessDenied
from odoo.tests.common import tagged

from .common import TransferCase

LINE = "res.users (brought earlier)"
OLD_PHRASE = "ChangeMe123!"


@tagged("post_install", "-at_install", "rfid_odoo_import", "rfid_import_old_accounts")
class TestAccountsOfEarlierTransfers(TransferCase):
    def setUp(self):
        super().setUp()
        self._transfer()
        self.first, self.second = (
            self.here("res.users", source_id) for source_id in (300, 301)
        )

    def _transfer(self, **options):
        data = {
            "hr.employee": [
                self.person(100, "First", user_id=[300, "f"]),
                self.person(101, "Second", user_id=[301, "s"]),
            ],
            "res.users": [
                self.user(300, "first.old@example.com"),
                self.user(301, "second.old@example.com"),
            ],
            "res.partner": [],
            "ir.model.data": [],
        }
        return self.transfer(data, **dict({"import_users": True}, **options))

    def _opens(self, user, phrase):
        try:
            user.with_user(user)._check_credentials(
                {"login": user.login, "password": phrase, "type": "password"},
                {"interactive": True},
            )
        except AccessDenied:
            return False
        return True

    def test_the_old_common_password_opens_nothing_any_more(self):
        """Also when "Create users" is left unticked this time."""
        for options in ({}, {"import_users": False}):
            with self.subTest(options=options):
                self.first.password = OLD_PHRASE
                self.assertTrue(self._opens(self.first, OLD_PHRASE))

                line = self._transfer(**options)[LINE]

                self.assertFalse(self._opens(self.first, OLD_PHRASE))
                self.assertTrue(self.first.active)
                self.assertIn("first.old@example.com", line["error"])
                self.assertNotIn("second.old@example.com", line["error"])
                self.assertIn("invitation", line["error"])
                self.assertNotIn(LINE, self._transfer(**options), "said once is enough")

    def test_an_archived_account_is_closed_too(self):
        self.first.password = OLD_PHRASE
        self.env["hr.employee"].search(
            [("user_id", "=", self.first.id)]
        ).user_id = False
        self.first.active = False

        self._transfer()

        self.first.active = True
        self.assertFalse(self._opens(self.first, OLD_PHRASE))

    def test_a_password_chosen_here_stays(self):
        self.first.password = "chosen by its owner 1"

        self.assertNotIn(LINE, self._transfer())
        self.assertTrue(self._opens(self.first, "chosen by its owner 1"))

    def test_an_account_the_transfer_did_not_bring_is_not_looked_at(self):
        """NEGATIVE: it only closes doors the transfer itself opened."""
        own = self.env["res.users"].create(
            {"name": "Own", "login": "own@example.com", "password": OLD_PHRASE}
        )
        self.assertNotIn(LINE, self._transfer())
        self.assertTrue(self._opens(own, OLD_PHRASE))

    def test_an_administrator_brought_earlier_is_named_and_keeps_the_rights(self):
        for xml_id in ("base.group_system", "base.group_erp_manager"):
            with self.subTest(group=xml_id):
                group = self.env.ref(xml_id)
                self.first.group_ids = [(4, group.id)]

                line = self._transfer()[LINE]

                self.assertIn("1 account(s) brought", line["error"])
                self.assertIn("administrator rights here", line["error"])
                self.assertIn("first.old@example.com", line["error"])
                self.assertNotIn("second.old@example.com", line["error"])
                self.assertIn(group, self.first.all_group_ids)
                self.first.group_ids = [(3, group.id)]

    def _passes_over_the_accounts(self, **options):
        Users = type(self.env["res.users"])
        with patch.object(
            Users, "_crypt_context", autospec=True, side_effect=Users._crypt_context
        ) as asked:
            self._transfer(import_users=False, **options)
        return asked.call_count

    def test_the_slow_check_stops_when_a_pass_is_over_and_ends(self):
        """One account a pass, one more pass to see there are no others."""
        (self.first | self.second).password = "chosen by its owner 1"

        self.assertEqual(self._passes_over_the_accounts(), 1)
        self.assertEqual(self._passes_over_the_accounts(one_by_one=True), 3)

    def test_many_accounts_are_closed_over_several_passes_and_all_named(self):
        """Checking one password is slow on purpose; a pass is short."""
        (self.first | self.second).password = OLD_PHRASE

        line = self._transfer(one_by_one=True)[LINE]

        self.assertFalse(self._opens(self.first, OLD_PHRASE))
        self.assertFalse(self._opens(self.second, OLD_PHRASE))
        self.assertIn("2 account(s)", line["error"])
        self.assertIn("first.old@example.com", line["error"])
        self.assertIn("second.old@example.com", line["error"])
