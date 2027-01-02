# Copyright 2026 Polimex Holding Ltd.
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
"""The access token of the old cloud is typed by who imports, and stays there.

The import is for the administrators of the access control, and the token does
not travel to the browser with the next window, nor to the log.
"""

import json
import traceback
from unittest.mock import Mock, patch

import requests

from odoo.exceptions import AccessError, UserError
from odoo.tests import Form, HttpCase, TransactionCase, new_test_user, tagged

from odoo.addons.hr_rfid.tests.common import read_english
from odoo.addons.hr_rfid_old_cloud_import.models import welcome_wizard

TOKEN = "typed-by-hand-88"  # pragma: allowlist secret
MODELS = (
    "hr.rfid.old.cloud.welcome.wiz",
    "hr.rfid.old.cloud.import.wiz",
    "hr.rfid.old.cloud.import.users",
)
PERSON = {
    "id": 80,
    "hcode": "0080",
    "fname": "An",
    "mname": "Old",
    "lname": "User",
    "department_id": 8,
    "departments": [{"name": "Old gate", "customer_id": 9}],
    "access_groups": [],
    "tags": [],
}


class OldCloud:
    """Answers as the old cloud does and keeps the tokens it was asked with."""

    def __init__(self, case):
        self.tokens = []
        self.addresses = []
        # The name in the module only: the browser of the tour is asked for its
        # own address through the same library.
        patcher = patch.object(
            welcome_wizard, "requests", Mock(get=self._answer, head=self._answer)
        )
        patcher.start()
        case.addCleanup(patcher.stop)

    def _answer(self, url, headers=None, **_kwargs):
        self.addresses.append(url)
        self.tokens.append(headers["polimex-token"])
        answer = requests.Response()
        answer.status_code = 200
        answer._content = json.dumps(
            {"data": [PERSON] if "holders" in url else []}
        ).encode()
        return answer


@tagged("post_install", "-at_install", "rfid_old_cloud_import")
class TestWhoMayImportFromTheOldCloud(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env["hr.department"].create({"name": "Old people"})
        cls.manager = new_test_user(
            cls.env,
            login="cloud_manager",
            groups="hr_rfid.hr_rfid_group_manager,hr.group_hr_manager",
        )
        cls.officer = new_test_user(
            cls.env, login="cloud_officer", groups="hr_rfid.hr_rfid_group_officer"
        )

    def _window(self):
        return (
            self.env["hr.rfid.old.cloud.welcome.wiz"]
            .with_user(self.manager)
            .create({"url_token": TOKEN})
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

    def test_the_token_is_used_and_does_not_go_to_the_next_window(self):
        cloud = OldCloud(self)
        with self.assertLogs("odoo.addons.hr_rfid_old_cloud_import", "DEBUG") as log:
            action = self._window().do_check_connection()
            opened = Form(
                self.env[action["res_model"]]
                .with_user(self.manager)
                .with_context(**action["context"])
            ).save()
            again = opened.do_import()
        self.assertGreater(
            len(cloud.tokens), 2, "the check, the people and the access groups"
        )
        self.assertEqual(set(cloud.tokens), {TOKEN})
        for sent in (action, again, opened.read()):
            self.assertNotIn(TOKEN, json.dumps(sent, default=str))
        self.assertNotIn(TOKEN, "\n".join(log.output))

    def _says_what_to_check(self, call):
        """One line in the log for who supports the system, words for who
        imports, and the token in neither."""
        with (
            self.assertLogs("odoo.addons.hr_rfid_old_cloud_import", "DEBUG") as log,
            self.assertRaises(UserError) as caught,
        ):
            call()
        self.assertEqual(len(log.records), 1, log.output)
        said = str(caught.exception)
        self.assertIn("Check the chosen cloud and the access token", said)
        for text in (
            said,
            log.output[0],
            "".join(traceback.format_exception(caught.exception)),
        ):
            self.assertNotIn(TOKEN, text)
        return said, log.output[0]

    def _next_window(self):
        OldCloud(self)
        action = self._window().do_check_connection()
        return (
            self.env[action["res_model"]]
            .with_user(self.manager)
            .with_context(**action["context"])
        )

    def test_a_cloud_that_does_not_answer_says_what_to_check(self):
        """In words, not the answer of the program, on both windows."""
        wizard = self._next_window()
        refused = requests.Response()
        refused.status_code = 401
        refused.reason = "Unauthorized"
        no_data = requests.Response()
        no_data.status_code = 200
        no_data._content = b"<html>under repair</html>"
        for what, answer, logged in (
            ("no connection", requests.ConnectionError("no route to host"), "no route"),
            ("too slow", requests.Timeout("read timed out"), "timed out"),
            ("refused", refused, "401"),
            ("not data", no_data, "Expecting value"),
            ("echo", requests.ConnectionError(f"sent {TOKEN}"), "sent ***"),
        ):
            answers = Mock(side_effect=[answer])
            with patch.object(
                welcome_wizard, "requests", Mock(get=answers, head=answers)
            ):
                for name, call in (
                    ("check", self._window().do_check_connection),
                    ("import", lambda: wizard.default_get(["users_ids"])),
                ):
                    answers.side_effect = [answer]
                    with self.subTest(what=what, window=name):
                        said, log = self._says_what_to_check(call)
                        self.assertIn(logged, log)
                        self.assertNotIn(logged, said)

    def test_a_token_pasted_with_more_than_the_token_is_not_repeated(self):
        """The library that asks the cloud quotes what it cannot send."""
        for token in (f"{TOKEN}\nsecond", f" {TOKEN}", f"'{TOKEN}\\\r\n"):
            window = self._window()
            window.url_token = token
            # Refused before anything goes out on the network.
            with (
                self.subTest(token=token),
                patch.object(
                    requests.Session, "send", side_effect=AssertionError("sent")
                ),
            ):
                self._says_what_to_check(window.do_check_connection)

    def test_the_token_of_one_administrator_is_not_read_by_another(self):
        window = self._window()
        other = new_test_user(
            self.env, login="cloud_other", groups="hr_rfid.hr_rfid_group_manager"
        )
        self.assertEqual(window.with_user(self.manager).url_token, TOKEN)
        self.env.invalidate_all()
        with self.assertRaises(AccessError):
            window.with_user(other).read(["url_token"])

    def test_the_windows_of_one_administrator_are_not_touched_by_another(self):
        """The people of the old system, listed for one import, stay in it."""
        other = new_test_user(
            self.env, login="cloud_rows", groups="hr_rfid.hr_rfid_group_manager"
        )
        OldCloud(self)
        action = self._window().do_check_connection()
        wizard = Form(
            self.env[action["res_model"]]
            .with_user(self.manager)
            .with_context(**action["context"])
        ).save()
        self.assertEqual(len(wizard.users_ids), 1)
        for record in (wizard, wizard.users_ids):
            for operation in ("read", "write", "unlink"):
                with self.subTest(model=record._name, operation=operation):
                    self.assertTrue(record.has_access(operation))
                    self.assertFalse(record.with_user(other).has_access(operation))

    def test_an_import_leaves_the_list_of_another_import(self):
        """Two are open at once: also by the same person, in two windows."""
        OldCloud(self)
        action = self._window().do_check_connection()
        wizards = (
            self.env[action["res_model"]]
            .with_user(self.manager)
            .with_context(**action["context"])
        )
        first, second = Form(wizards).save(), Form(wizards).save()
        (first | second).users_ids.do_import = True
        first.do_import()
        self.assertFalse(first.users_ids)
        self.assertEqual(len(second.users_ids), 1)

    def test_the_chosen_cloud_is_the_one_asked(self):
        """The token of one cloud is not sent to the other."""
        for chosen, host in (
            ("pc", "https://api.polimex.online/"),
            ("ss", "https://schoolsafety.online/"),
        ):
            cloud = OldCloud(self)
            window = self._window()
            window.url_domain = chosen
            window.do_check_connection()
            with self.subTest(chosen=chosen):
                self.assertTrue(cloud.addresses)
                for address in cloud.addresses:
                    self.assertTrue(address.startswith(host), address)

    def test_a_window_left_open_too_long_says_what_to_do(self):
        """The typed token is cleaned with the first window, after an hour."""
        OldCloud(self)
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
        self.assertIn("enter the access token again", str(caught.exception))


@tagged("post_install", "-at_install", "rfid_old_cloud_import")
class TestTheCloudImportTour(HttpCase):
    _registry_readonly_enabled = False

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        read_english(cls.env)

    def test_an_administrator_imports_the_old_people_tour(self):
        """Process: type the access token, see the people of the old cloud,
        bring them in."""
        cloud = OldCloud(self)
        self.env["hr.department"].create({"name": "Old people"})
        self.env["res.partner"].create({"name": "Old company"})
        self.env["res.lang"]._activate_lang("en_US")
        new_test_user(
            self.env,
            login="cloud_tour",
            lang="en_US",
            groups="hr_rfid.hr_rfid_group_manager,hr.group_hr_manager",
        )
        self.start_tour(
            "/odoo/action-hr_rfid_old_cloud_import.old_cloud_welcome_wizard_action?debug=1",
            "old_cloud_import_tour",
            login="cloud_tour",
        )
        self.assertEqual(set(cloud.tokens), {TOKEN})
        self.assertTrue(
            self.env["hr.employee"].search([("identification_id", "=", "0080")])
        )
