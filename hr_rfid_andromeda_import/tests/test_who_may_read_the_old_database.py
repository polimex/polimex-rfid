# Copyright 2026 Polimex Holding Ltd.
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
"""The login of the Andromeda database is typed by who imports, and stays there.

- the import is for the administrators of the access control;
- nothing sent from outside is run as a query in the old database;
- the user name and the password are asked in the window, none is written in
  the module, and the password does not travel to the browser or to the log.
"""

import json
from unittest.mock import MagicMock, patch

import fdb
import psycopg2

from odoo.exceptions import AccessError, UserError
from odoo.models import get_public_method
from odoo.tests import HttpCase, TransactionCase, new_test_user, tagged
from odoo.tools import mute_logger

from odoo.addons.hr_rfid.tests.common import read_english

PASSWORD = "typed-by-hand-77"  # pragma: allowlist secret
MODELS = (
    "hr.rfid.andromeda.welcome.wiz",
    "hr.rfid.andromeda.import.wiz",
    "hr.rfid.andromeda.import.users",
)


class OldDatabase:
    """Answers as the Andromeda database does and keeps what it was asked."""

    def __init__(self, case):
        self.logins = []
        self.asked = []
        self.connections = []
        self.fails = None
        patcher = patch.object(fdb, "connect", self._connect)
        patcher.start()
        case.addCleanup(patcher.stop)

    def _connect(self, **login):
        self.logins.append(login)
        connection = MagicMock()
        self.connections.append(connection)
        cursor = connection.cursor.return_value
        cursor.execute.side_effect = lambda *asked: self.asked.append(asked)
        cursor.fetchall.side_effect = self._answer
        return connection

    def _answer(self):
        if self.fails:
            # pylint: disable=translation-required
            raise self.fails
        sql = " ".join(self.asked[-1][0].split())
        if "count(*)" in sql:
            return [(1,)]
        if "from ACCESS_GROUPS" in sql:
            return [(7, "Old gate")]
        if "from CTRLS_DOORS" in sql:
            return [("Old door",)]
        if "from USERS " in sql:
            return [
                (70, "0070", "An Old User", "An", "Old", "User", None, None, None, None)
            ]
        return []


@tagged("post_install", "-at_install", "andromeda_import")
class TestWhoMayReadTheOldDatabase(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env["hr.department"].create({"name": "Old people"})
        cls.manager = new_test_user(
            cls.env,
            login="andro_manager",
            groups="hr_rfid.hr_rfid_group_manager,hr.group_hr_manager",
        )
        cls.officer = new_test_user(
            cls.env, login="andro_officer", groups="hr_rfid.hr_rfid_group_officer"
        )

    def _window(self, user=None, **values):
        return (
            self.env["hr.rfid.andromeda.welcome.wiz"]
            .with_user(user or self.manager)
            .create(
                {
                    "ip_address": "192.0.2.7",
                    "database_path": "old.fdb",
                    "db_user": "reader",
                    "db_password": PASSWORD,
                    **values,
                }
            )
        )

    def test_only_an_administrator_of_the_access_control_imports(self):
        for model in MODELS:
            with self.subTest(model=model):
                self.assertTrue(
                    self.env[model].with_user(self.manager).has_access("create")
                )
                self.assertFalse(
                    self.env[model].with_user(self.officer).has_access("create")
                )
                self.assertFalse(
                    self.env[model].with_user(self.officer).has_access("read")
                )

    def test_no_query_is_accepted_from_outside(self):
        model = self.env["hr.rfid.andromeda.import.wiz"].with_user(self.manager)
        with self.assertRaises(AttributeError):
            get_public_method(model, "do_fb_sql_context")
        with self.assertRaises(AccessError):
            get_public_method(model, "_do_fb_sql_context")

    def test_the_old_database_is_opened_with_what_was_typed(self):
        source = OldDatabase(self)
        action = self._window().do_check_connection()
        self.env[action["res_model"]].with_user(self.manager).with_context(
            **action["context"]
        ).create({})
        self.assertGreater(len(source.logins), 1)
        for login in source.logins:
            self.assertEqual(
                (login["host"], login["database"], login["user"], login["password"]),
                ("192.0.2.7", "old.fdb", "reader", PASSWORD),
            )

    def test_the_password_is_asked_and_never_proposed(self):
        proposed = self.env["hr.rfid.andromeda.welcome.wiz"].default_get(
            ["db_user", "db_password"]
        )
        self.assertEqual(proposed.get("db_user"), "sysdba")
        self.assertFalse(proposed.get("db_password"))

    def test_the_window_is_not_kept_without_a_password(self):
        with (
            self.assertRaises(psycopg2.errors.NotNullViolation) as refused,
            mute_logger("odoo.sql_db"),
        ):
            self._window(db_password=False)
        self.assertEqual(refused.exception.diag.column_name, "db_password")

    def test_the_password_does_not_go_to_the_next_window(self):
        OldDatabase(self)
        with self.assertLogs("odoo.addons.hr_rfid_andromeda_import", "DEBUG") as log:
            action = self._window().do_check_connection()
            wizard = (
                self.env[action["res_model"]]
                .with_user(self.manager)
                .with_context(**action["context"])
            )
            opened = wizard.create({})
            again = opened.do_import()
        for sent in (action, again, opened.read()):
            self.assertNotIn(PASSWORD, json.dumps(sent, default=str))
        self.assertNotIn(PASSWORD, "\n".join(log.output))

    def test_the_password_of_one_administrator_is_not_read_by_another(self):
        window = self._window()
        other = new_test_user(
            self.env, login="andro_other", groups="hr_rfid.hr_rfid_group_manager"
        )
        self.assertEqual(window.with_user(self.manager).db_password, PASSWORD)
        self.env.invalidate_all()
        with self.assertRaises(AccessError):
            window.with_user(other).read(["db_password"])

    def test_what_the_browser_sends_back_is_not_part_of_a_query(self):
        """The list of the groups comes back through the browser."""
        source = OldDatabase(self)
        action = self._window().do_check_connection()
        defs = dict(
            action["context"]["defs"], ag_dict=json.dumps([["7;or;1=1", "Old gate"]])
        )
        wizard = (
            self.env[action["res_model"]]
            .with_user(self.manager)
            .with_context(defs=defs)
            .create({})
        )
        wizard.import_ags()
        self.assertTrue(any("7;or;1=1" in str(asked[1:]) for asked in source.asked))
        self.assertFalse(any("7;or;1=1" in asked[0] for asked in source.asked))

    def test_the_windows_of_one_administrator_are_not_touched_by_another(self):
        """The people of the old system, listed for one import, stay in it."""
        other = new_test_user(
            self.env, login="andro_rows", groups="hr_rfid.hr_rfid_group_manager"
        )
        OldDatabase(self)
        action = self._window().do_check_connection()
        wizard = (
            self.env[action["res_model"]]
            .with_user(self.manager)
            .with_context(**action["context"])
            .create({})
        )
        self.assertEqual(len(wizard.users_ids), 1)
        for record in (wizard, wizard.users_ids):
            for operation in ("read", "write", "unlink"):
                with self.subTest(model=record._name, operation=operation):
                    self.assertTrue(record.has_access(operation))
                    self.assertFalse(record.with_user(other).has_access(operation))

    def test_an_import_leaves_the_list_of_another_import(self):
        """Two are open at once: also by the same person, in two windows."""
        OldDatabase(self)
        action = self._window().do_check_connection()
        wizards = (
            self.env[action["res_model"]]
            .with_user(self.manager)
            .with_context(**action["context"])
        )
        first, second = wizards.create({}), wizards.create({})
        (first | second).users_ids.do_import = True
        first.do_import()
        self.assertFalse(first.users_ids)
        self.assertEqual(len(second.users_ids), 1)

    def test_a_database_that_does_not_open_says_what_to_check(self):
        """In words, not the answer of the database driver, on both windows."""
        OldDatabase(self)
        window = self._window()
        action = window.do_check_connection()
        wizard = (
            self.env[action["res_model"]]
            .with_user(self.manager)
            .with_context(**action["context"])
        )
        refused = fdb.DatabaseError("isc_dsql: login failed", -902, 335544472)
        for name, call in (
            ("check", window.do_check_connection),
            ("import", lambda: wizard.default_get(["users_ids"])),
        ):
            with (
                self.subTest(window=name),
                patch.object(fdb, "connect", side_effect=refused),
                self.assertLogs(
                    "odoo.addons.hr_rfid_andromeda_import", "WARNING"
                ) as log,
                self.assertRaises(UserError) as caught,
            ):
                call()
            said = str(caught.exception)
            self.assertIn("Check the IP address", said)
            self.assertNotIn("isc_dsql", said)
            self.assertIn("isc_dsql", "\n".join(log.output))

    def test_the_old_database_is_not_left_open(self):
        """Each try would keep one more connection of the old server busy."""
        source = OldDatabase(self)
        window = self._window()
        action = window.do_check_connection()
        wizard = (
            self.env[action["res_model"]]
            .with_user(self.manager)
            .with_context(**action["context"])
        )
        wizard.default_get(["users_ids"])
        for connection in source.connections:
            connection.close.assert_called_once()
        source.fails = fdb.DatabaseError("a table is missing", -204, 335544569)
        for name, call in (
            ("check", window.do_check_connection),
            ("import", lambda: wizard.default_get(["users_ids"])),
        ):
            with (
                self.subTest(window=name),
                self.assertLogs("odoo.addons.hr_rfid_andromeda_import", "WARNING"),
                self.assertRaises(UserError),
            ):
                call()
            with self.subTest(window=name, closed=True):
                source.connections[-1].close.assert_called_once()

    def test_a_window_left_open_too_long_says_what_to_do(self):
        """The typed login is cleaned with the first window, after an hour."""
        OldDatabase(self)
        window = self._window()
        action = window.do_check_connection()
        window.sudo().unlink()
        wizard = (
            self.env[action["res_model"]]
            .with_user(self.manager)
            .with_context(**action["context"])
        )
        with self.assertRaises(UserError) as caught:
            wizard.default_get(["users_ids"])
        self.assertIn("enter the password again", str(caught.exception))


@tagged("post_install", "-at_install", "andromeda_import")
class TestTheImportTour(HttpCase):
    _registry_readonly_enabled = False

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        read_english(cls.env)

    def test_an_administrator_imports_the_old_people_tour(self):
        """Process: type the login, see the people of the old system, bring
        them in."""
        source = OldDatabase(self)
        self.env["hr.department"].create({"name": "Old people"})
        self.env["res.partner"].create({"name": "Old company"})
        self.env["res.lang"]._activate_lang("en_US")
        new_test_user(
            self.env,
            login="andro_tour",
            lang="en_US",
            groups="hr_rfid.hr_rfid_group_manager,hr.group_hr_manager",
        )
        self.start_tour(
            "/odoo/action-hr_rfid_andromeda_import.andromeda_welcome_wizard_action?debug=1",
            "andromeda_import_tour",
            login="andro_tour",
        )
        self.assertEqual({login["password"] for login in source.logins}, {PASSWORD})
        self.assertTrue(
            self.env["hr.employee"].search([("identification_id", "=", "0070")])
        )
