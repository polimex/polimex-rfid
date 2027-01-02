"""A user account arrives without a password and without administrator rights.

What is promised:

- nobody can sign in with any password to an account the transfer made, until
  somebody here sets one - one phrase shared by every account is an open door
  to people who never had a password over there;
- nobody becomes an administrator here because they were one over there, also
  not through a group that gives those rights along the way;
- the summary says both, and still says it after a second run;
- a portal user over there is a portal user here, never an internal one;
- a group without a match here is named with the people who miss it, and the
  rights of a user who was already here are not changed - only counted.
"""

import xmlrpc.client
from unittest.mock import patch

from odoo.exceptions import AccessDenied
from odoo.tests.common import tagged

from .common import TransferCase
from .test_second_run_changes_nothing import _StubbedSource

EMPLOYEE, USER = 100, 300
SYSTEM, SETTINGS, OFFICER, BUNDLE, UNKNOWN, PORTAL = 1, 2, 3, 4, 5, 6
BY_HAND, INTERNAL = 7, 8


@tagged("post_install", "-at_install", "rfid_odoo_import", "rfid_import_users")
class TestUsersComeWithoutAKey(TransferCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.bundle = cls.env["res.groups"].create(
            {
                "name": "Everything bundle",
                "implied_ids": [(4, cls.env.ref("base.group_erp_manager").id)],
            }
        )
        cls.env["ir.model.data"].create(
            {
                "module": "rfid_import_test",
                "name": "group_bundle",
                "model": "res.groups",
                "res_id": cls.bundle.id,
            }
        )

    def _group(self, source_id, xml_id):
        module, name = xml_id.split(".")
        return {
            "id": 9000 + source_id,
            "module": module,
            "name": name,
            "model": "res.groups",
            "res_id": source_id,
        }

    def _data(self, *groups, active=True):
        return {
            "hr.employee": [
                self.person(EMPLOYEE, "With a user", user_id=[USER, "with.user"])
            ],
            "res.users": [
                self.user(
                    USER,
                    "with.user@example.com",
                    groups_id=list(groups),
                    active=active,
                )
            ],
            "res.partner": [],
            "ir.model.data": [
                self._group(SYSTEM, "base.group_system"),
                self._group(SETTINGS, "base.group_erp_manager"),
                self._group(OFFICER, "hr.group_hr_user"),
                self._group(BUNDLE, "rfid_import_test.group_bundle"),
                self._group(UNKNOWN, "not_installed_here.group_of_theirs"),
                self._group(PORTAL, "base.group_portal"),
                self._group(INTERNAL, "base.group_user"),
            ],
            "res.groups": [
                {"id": UNKNOWN, "name": "Group of a missing app"},
                {"id": BY_HAND, "name": "Made by hand there"},
            ],
        }

    def _run(self, data):
        return self.transfer(data, import_users=True, import_user_groups=True)

    def _assert_no_password_opens(self, user):
        self.env.cr.execute("SELECT password FROM res_users WHERE id = %s", [user.id])
        self.assertFalse(self.env.cr.fetchone()[0], "a password is stored")
        for phrase in ("ChangeMe123!", "admin", user.login, " ", ""):
            with self.subTest(phrase=phrase), self.assertRaises(AccessDenied):
                user.with_user(user)._check_credentials(
                    {"login": user.login, "password": phrase, "type": "password"},
                    {"interactive": True},
                )

    # ── the password ──────────────────────────────────────────

    def test_no_password_opens_a_brought_account(self):
        lines = self._run(self._data())

        user = self.here("res.users", USER)
        self.assertTrue(user.active)
        self.assertEqual(self.here("hr.employee", EMPLOYEE).user_id, user)
        self._assert_no_password_opens(user)
        self.assertIn("1 user(s) have no password", lines["res.users"]["error"])
        self.assertEqual(lines["res.users"]["status"], "done")

    def test_nor_after_a_second_run(self):
        self._run(self._data())
        lines = self._run(self._data())

        self._assert_no_password_opens(self.here("res.users", USER))
        self.assertIn("1 user(s) have no password", lines["res.users"]["error"])

    def test_no_letter_is_sent(self):
        """The person has an address, so an invitation could go out."""
        data = self._data()
        data["res.partner"] = [
            {
                "id": 700,
                "name": "With a user",
                "email": "with.user@example.com",
                "company_id": self.there,
                "active": True,
                "parent_id": False,
            }
        ]
        data["res.users"][0]["partner_id"] = [700, "With a user"]
        Users = type(self.env["res.users"])
        with patch.object(Users, "_action_reset_password", autospec=True) as invite:
            self.transfer(
                data,
                import_users=True,
                import_user_groups=True,
                import_all_partners=True,
            )
            invite.assert_not_called()
            user = self.here("res.users", USER)
            self.assertEqual(user.email, "with.user@example.com")
            # The same user made without the transfer does get a letter.
            self.env["res.users"].create(
                {"name": "By hand", "login": "hand", "email": "hand@example.com"}
            )
            invite.assert_called()

    def test_a_password_set_here_stays_and_is_not_mentioned(self):
        self._run(self._data())
        user = self.here("res.users", USER)
        user.password = "chosen by its owner 1"

        lines = self._run(self._data())

        user.with_user(user)._check_credentials(
            {
                "login": user.login,
                "password": "chosen by its owner 1",
                "type": "password",
            },
            {"interactive": True},
        )
        self.assertEqual(lines["res.users"]["error"], "")

    # ── the rights ────────────────────────────────────────────

    def _assert_no_admin(self, user):
        held = user.all_group_ids
        self.assertNotIn(self.env.ref("base.group_system"), held)
        self.assertNotIn(self.env.ref("base.group_erp_manager"), held)

    def test_an_administrator_over_there_is_not_one_here(self):
        for source_group in (SYSTEM, SETTINGS, BUNDLE):
            with self.subTest(group=source_group):
                data = self._data(source_group, OFFICER)
                data["res.users"][0].update(
                    id=USER + source_group, login="admin%s@example.com" % source_group
                )
                data["hr.employee"][0].update(
                    id=EMPLOYEE + source_group, user_id=[USER + source_group, "x"]
                )
                lines = self._run(data)

                user = self.here("res.users", USER + source_group)
                self.assertTrue(user)
                self._assert_no_admin(user)
                self.assertIn(self.env.ref("hr.group_hr_user"), user.group_ids)
                self.assertIn(
                    "1 user(s) had administrator", lines["res.users"]["error"]
                )

    def test_a_second_run_still_names_them_and_gives_nothing(self):
        self._run(self._data(SYSTEM, OFFICER))
        lines = self._run(self._data(SYSTEM, OFFICER))

        self._assert_no_admin(self.here("res.users", USER))
        self.assertIn("1 user(s) had administrator", lines["res.users"]["error"])

    def test_an_ordinary_user_keeps_their_groups_and_nothing_is_said(self):
        """NEGATIVE: only the administrator rights stay behind."""
        lines = self._run(self._data(OFFICER, INTERNAL))

        user = self.here("res.users", USER)
        self.assertIn(self.env.ref("hr.group_hr_user"), user.group_ids)
        self.assertNotIn("administrator rights", lines["res.users"]["error"])
        self.assertNotIn("group(s)", lines["res.users"]["error"])
        self.assertEqual(lines["res.users"]["status"], "done")

    def test_the_groups_of_a_user_of_odoo_19_arrive(self):
        """From Odoo 19 the field is called group_ids."""
        data = self._data(OFFICER, SYSTEM)
        for user in data["res.users"]:
            user["group_ids"] = user.pop("groups_id")

        line = self._run(data)["res.users"]

        user = self.here("res.users", USER)
        self.assertIn(self.env.ref("hr.group_hr_user"), user.group_ids)
        self._assert_no_admin(user)
        self.assertIn("1 user(s) had administrator", line["error"])

    def test_groups_without_a_match_are_named_with_their_people(self):
        """One of an app that is not here, one made by hand over there."""
        for _run in range(2):
            line = self._run(self._data(OFFICER, UNKNOWN, BY_HAND))["res.users"]

            self.assertIn(
                self.env.ref("hr.group_hr_user"), self.here("res.users", USER).group_ids
            )
            self.assertIn("2 group(s)", line["error"])
            self.assertIn("Group of a missing app", line["error"])
            self.assertIn("Made by hand there", line["error"])
            self.assertIn("with.user@example.com", line["error"])
            self.assertEqual(line["status"], "partial")

    def test_only_the_people_of_a_missing_group_are_named(self):
        data = self._data(UNKNOWN)
        data["hr.employee"].append(
            self.person(EMPLOYEE + 1, "Other", user_id=[USER + 1, "other"])
        )
        data["res.users"].append(
            self.user(USER + 1, "all.found@example.com", groups_id=[OFFICER])
        )
        line = self._run(data)["res.users"]

        self.assertIn("with.user@example.com", line["error"])
        self.assertNotIn("all.found@example.com", line["error"])

    def _refusing(self, *refused):
        read = _StubbedSource._search_read

        def answer(source, model, *args, **kwargs):
            if model in refused:
                raise xmlrpc.client.Fault(4, "nicht erlaubt")
            return read(source, model, *args, **kwargs)

        return patch.object(_StubbedSource, "_search_read", answer)

    def test_groups_that_cannot_be_read_keep_nobody_away(self):
        with self._refusing("ir.model.data"):
            line = self._run(self._data(OFFICER))["res.users"]

        user = self.here("res.users", USER)
        self.assertTrue(user)
        self.assertEqual(self.here("hr.employee", EMPLOYEE).user_id, user)
        self.assertNotIn(self.env.ref("hr.group_hr_user"), user.group_ids)
        self.assertIn("groups of the users could not be read", line["error"])
        self.assertEqual(line["status"], "partial")

    def test_names_of_groups_that_cannot_be_read_are_numbers(self):
        with self._refusing("res.groups"):
            line = self._run(self._data(BY_HAND))["res.users"]

        self.assertTrue(self.here("res.users", USER))
        self.assertIn("№%s" % BY_HAND, line["error"])

    def test_users_that_cannot_be_read_keep_no_people_away(self):
        with self._refusing("res.users"):
            lines = self._run(self._data(OFFICER))

        self.assertTrue(self.here("hr.employee", EMPLOYEE))
        self.assertEqual(lines["import users"]["status"], "error")

    def test_the_groups_of_a_user_already_here_are_not_changed(self):
        self.transfer(self._data(OFFICER), import_users=True)
        user = self.here("res.users", USER)
        user.group_ids = self.env.ref("base.group_user")
        held = user.group_ids

        line = self._run(self._data(OFFICER))["res.users"]

        self.assertEqual(user.group_ids, held)
        self.assertIn(
            "1 user(s) who were here already have other rights", line["error"]
        )
        self.assertIn("with.user@example.com", line["error"])

    # ── the kind of user ──────────────────────────────────────

    def _portal(self, *groups):
        data = self._data(PORTAL, *groups)
        data["res.users"][0]["share"] = True
        return data

    def test_a_portal_user_stays_a_portal_user(self):
        """With the groups ticked and without."""
        for groups_too in (False, True):
            with self.subTest(import_user_groups=groups_too):
                data = self._portal()
                data["res.users"][0].update(
                    id=USER + groups_too, login="portal%s@example.com" % groups_too
                )
                data["hr.employee"][0].update(
                    id=EMPLOYEE + groups_too, user_id=[USER + groups_too, "x"]
                )
                line = self.transfer(
                    data, import_users=True, import_user_groups=groups_too
                )["res.users"]

                user = self.here("res.users", USER + groups_too)
                self.assertTrue(user, line["error"])
                self.assertTrue(user.share)
                self.assertEqual(user.group_ids, self.env.ref("base.group_portal"))
                self.assertEqual(
                    self.here("hr.employee", EMPLOYEE + groups_too).user_id, user
                )
                self.assertEqual(line["status"], "done")

    def test_a_portal_user_gets_no_group_of_the_internal_ones(self):
        """Such a group would refuse the whole user; it is named instead."""
        line = self._run(self._portal(OFFICER))["res.users"]

        user = self.here("res.users", USER)
        self.assertTrue(user.share)
        self.assertIn("1 group(s)", line["error"])

    def test_an_internal_user_stays_internal(self):
        self.transfer(self._data(), import_users=True)
        self.assertFalse(self.here("res.users", USER).share)

    def test_a_portal_user_an_older_transfer_made_internal_is_named(self):
        """Said also with the groups unticked: it is more than they had."""
        self.transfer(self._data(), import_users=True)

        line = self.transfer(self._portal(), import_users=True)["res.users"]

        self.assertFalse(self.here("res.users", USER).share)
        self.assertIn(
            "1 user(s) who were here already have other rights", line["error"]
        )

    def test_groups_are_not_mentioned_when_they_were_not_asked_for(self):
        """NEGATIVE: with the groups left unticked nothing was expected."""
        lines = self.transfer(self._data(SYSTEM), import_users=True)

        self._assert_no_admin(self.here("res.users", USER))
        self.assertNotIn("administrator rights", lines["res.users"]["error"])
