"""Everybody lands in the company they work for, and whoever runs the import
reads what it did and whom it left. Somebody in no department there comes too.

The cloud is answered for at the network, so the windows are filled in and
opened as the operator does it.
"""

from datetime import datetime
from unittest.mock import MagicMock, patch

import requests

from odoo.exceptions import AccessError
from odoo.tests import Form, HttpCase, TransactionCase, new_test_user, tagged
from odoo.tools import mute_logger

from odoo.addons.hr_rfid.tests.common import read_english

GATE = 7


def person(source_id, name, customer=None, department=None, department_name=None):
    """A person as the cloud describes them."""
    return {
        "id": source_id,
        "hcode": "%04d" % source_id,
        "fname": name,
        "mname": None,
        "lname": "Old",
        "department_id": department,
        "departments": [{"name": department_name, "customer_id": customer}]
        if customer or department_name
        else [],
        "tags": [],
        "access_groups": [],
    }


def with_access(who):
    pivot = {"start": "2027-03-01 08:00:00", "end": "2027-09-01 18:00:00"}
    who["access_groups"] = [{"id": GATE, "name": "Old gate", "pivot": pivot}]
    return who


class OldCloudCase:
    def _the_old_system(self, *people):
        self.people = list(people)

        ask = requests.get

        def answer(url, **kwargs):
            if "/v1/" not in url:
                # The browser of the tour is asked the same way.
                return ask(url, **kwargs)
            response = MagicMock(status_code=200, content=b"{}")
            response.json.return_value = {
                "data": [{"id": GATE, "name": "Old gate"}]
                if "/v1/access_groups" in url
                else self.people
            }
            return response

        for method in ("get", "head"):
            patcher = patch.object(requests, method, answer)
            patcher.start()
            self.addCleanup(patcher.stop)

    def _window(self, **values):
        """The second window, opened from the first one."""
        first = self.env["hr.rfid.old.cloud.welcome.wiz"].create(
            dict({"url_token": "TEST_TOKEN_PLACEHOLDER"}, **values)
        )
        action = first.do_check_connection()
        wizard = Form(self.env[action["res_model"]].with_context(**action["context"]))
        return wizard.save()

    def _here(self, source_id, model="hr.employee"):
        return self.env["hr.rfid.old.cloud.import.wiz"]._find_imported(
            model, "u_%s" % source_id
        )


@tagged("post_install", "-at_install", "rfid_old_cloud_import")
class TestWhoComesAndWhatIsSaid(OldCloudCase, TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env = cls.env(context=dict(cls.env.context, lang="en_US"))
        cls.office = cls.env["hr.department"].create({"name": "Office"})

    def _said(self, action):
        self.assertEqual(action["tag"], "display_notification")
        self.assertEqual(
            action["params"]["next"]["res_model"], "hr.rfid.old.cloud.import.wiz"
        )
        return action["params"]["message"]

    def test_people_without_a_department_stay_with_their_own_company(self):
        self._the_old_system(
            person(81, "Anna", customer=1),
            person(82, "Boris", customer=2),
            person(83, "Vera", customer=1, department=5, department_name="Shop"),
        )
        self._window().do_import()

        self.assertEqual(
            [self._here(who).department_id.name for who in (81, 82, 83)],
            ["Customer 1", "Customer 2", "Customer 1/Shop"],
        )
        self.people.append(person(84, "Carl", customer=1))
        self._window().do_import()
        self.assertEqual(self._here(84).department_id, self._here(81).department_id)

    def test_a_contact_of_no_company_goes_to_the_chosen_one(self):
        self._the_old_system(person(85, "Dora", department=9, department_name="Guests"))
        chosen = self.env["res.partner"].create({"name": "Chosen", "is_company": True})
        window = self._window(default_import_as="contact")
        window.default_company = chosen

        window.do_import()

        self.assertEqual(self._here(85, "res.partner").parent_id, chosen)

    def test_the_second_window_keeps_what_was_chosen_in_the_first(self):
        self._the_old_system(person(81, "Anna", customer=1))
        for kind in ("employee", "contact"):
            with self.subTest(kind=kind):
                window = self._window(default_import_as=kind)
                self.assertEqual(window.import_as, kind)
                self.assertEqual(window.users_ids.mapped("import_as"), [kind])

    def test_a_department_of_the_current_company_is_proposed(self):
        self._the_old_system(person(81, "Anna", customer=1))
        other = self.env["res.company"].create({"name": "Other Company"})
        self.env.user.company_ids |= other
        ours = self.env["hr.department"].create(
            {"name": "ZZ last by name", "company_id": other.id}
        )
        self.env = self.env(
            context=dict(
                self.env.context, allowed_company_ids=[other.id, self.env.company.id]
            )
        )
        self.assertEqual(self._window().default_department, ours)

    def _without_departments_and_companies(self):
        """As in a new database: nothing there to propose."""
        for model in ("hr.department", "res.partner"):
            search = type(self.env[model]).search

            def nothing(records, domain, *args, _search=search, **kwargs):
                return _search(records, [("id", "=", 0)], *args, **kwargs)

            patcher = patch.object(type(self.env[model]), "search", nothing)
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_the_import_opens_where_there_is_no_department_yet(self):
        nora = with_access(person(86, "Nora"))
        nora["tags"] = [{"id": 860, "number": "8600000086"}]
        self._the_old_system(nora, with_access(person(81, "Anna", customer=1)))
        self._without_departments_and_companies()

        window = self._window()
        self.assertFalse(window.default_department)
        said = self._said(window.do_import())

        here = self._here(86)
        self.assertEqual(here.hr_rfid_card_ids.number, "8600000086")
        self.assertFalse(here.hr_rfid_access_group_ids)
        self.assertTrue(self._here(81).hr_rfid_access_group_ids)
        self.assertIn("2 people imported", said)
        self.assertIn("1 people have no department and came without access", said)

        # A department is chosen and they are imported again.
        self.people = [nora]
        window = self._window(offer_imported=True)
        window.default_department = self.office
        said = self._said(window.do_import())
        self.assertEqual(here.department_id, self.office)
        self.assertIn(
            "Old gate", here.hr_rfid_access_group_ids.access_group_id.mapped("name")
        )
        self.assertNotIn("no department", said)

    def test_who_is_here_already_is_counted_and_offered_only_when_asked(self):
        self._the_old_system(
            person(81, "Anna", customer=1), person(82, "Boris", customer=2)
        )
        window = self._window()
        self.assertEqual(window.already_here_count, 0)
        window.users_ids[0].do_import = True
        window.with_context(selected=1).do_import()

        window = self._window()
        self.assertEqual(window.users_ids.mapped("u_id"), [82])
        self.assertEqual(window.already_here_count, 1)

        window = self._window(offer_imported=True)
        self.assertEqual(window.users_ids.mapped("u_id"), [81, 82])
        self.assertEqual(window.users_ids.mapped("already_here"), [True, False])
        self.assertEqual(window.already_here_count, 0, "nobody is left out")

    def test_who_is_imported_again_gets_only_what_is_missing(self):
        anna = person(81, "Anna", customer=1)
        anna["tags"] = [{"id": 810, "number": "8100000081"}]
        self._the_old_system(anna)
        self._window().do_import()
        here = self._here(81)
        here.name = "Anna Married"
        here.department_id = self.office

        anna["tags"].append({"id": 811, "number": "8110000081"})
        with_access(anna)
        # What they are here is not chosen again.
        window = self._window(offer_imported=True, default_import_as="contact")
        said = self._said(window.do_import())

        self.assertFalse(self._here(81, "res.partner"))
        self.assertEqual((here.name, here.department_id), ("Anna Married", self.office))
        self.assertEqual(
            set(here.hr_rfid_card_ids.mapped("number")), {"8100000081", "8110000081"}
        )
        self.assertIn(
            "Old gate", here.hr_rfid_access_group_ids.access_group_id.mapped("name")
        )
        self.assertIn("0 people imported", said)
        self.assertIn("1 people were already here", said)

    def test_access_begins_and_ends_when_it_did_there(self):
        for kind, model, who in (
            ("employee", "hr.employee", person(81, "Anna", customer=1)),
            ("contact", "res.partner", person(82, "Boris", customer=2)),
        ):
            with self.subTest(kind=kind):
                self._the_old_system(with_access(who))
                self._window(default_import_as=kind).do_import()
                access = self._here(who["id"], model).hr_rfid_access_group_ids.filtered(
                    lambda rel: rel.access_group_id.name == "Old gate"
                )
                self.assertEqual(
                    (access.activate_on, access.expiration),
                    (datetime(2027, 3, 1, 8, 0), datetime(2027, 9, 1, 18, 0)),
                )
                self.assertFalse(access.state, "it has not begun yet")

    def test_a_contact_imported_again_stays_only_a_contact(self):
        boris = person(82, "Boris", customer=2)
        self._the_old_system(boris)
        self._window(default_import_as="contact").do_import()
        with_access(boris)["tags"] = [{"id": 820, "number": "8200000082"}]

        said = self._said(
            self._window(offer_imported=True, default_import_as="employee").do_import()
        )

        here = self._here(82, "res.partner")
        self.assertEqual(here.parent_id.name, "Customer 2")
        self.assertNotIn("left out", said)
        self.assertFalse(self._here(82))
        self.assertEqual(here.hr_rfid_card_ids.number, "8200000082")
        self.assertEqual(here.hr_rfid_access_group_ids.access_group_id.name, "Old gate")
        self.assertIn("1 people were already here", said)

    def test_whoever_has_a_department_here_brings_no_other(self):
        self._the_old_system(person(81, "Anna", customer=1))
        window = self._window()
        window.write(
            {"force_default_department": True, "default_department": self.office.id}
        )
        window.do_import()
        theirs = [("name", "=", "Customer 1")]
        before = self.env["hr.department"].search_count(theirs)

        self._window(offer_imported=True).do_import()

        self.assertEqual(self._here(81).department_id, self.office)
        self.assertEqual(self.env["hr.department"].search_count(theirs), before)

        # Taken out of it here, she goes to the one she has there.
        self._here(81).department_id = False
        self._window(offer_imported=True).do_import()
        self.assertEqual(self._here(81).department_id.name, "Customer 1")

    def _a_card(self, number, holder, **values):
        return self.env["hr.rfid.card"].create(
            dict({"number": number, "employee_id": holder.id}, **values)
        )

    def test_a_card_whose_number_is_here_does_not_stop_the_others(self):
        """Some cards were already given out by hand in Odoo."""
        anna, boris = person(81, "Anna", customer=1), person(82, "Boris", customer=2)
        self._the_old_system(anna, boris)
        self._window().do_import()
        here = self._here(81)
        olga = self.env["hr.employee"].create({"name": "Olga"})
        hers = self._a_card("8100000081", olga)
        self._a_card("8110000081", olga, active=False)
        self._a_card("8140000081", here, active=False)
        own = self._a_card("0000000812", here)
        anna["tags"] = [
            {"id": 810, "number": "8100000081"},
            {"id": 811, "number": "8110000081"},
            {"id": 812, "number": "812"},
            {"id": 813, "number": "8130000081"},
            {"id": 814, "number": "8140000081"},
            {"id": 815, "number": "81500000081"},
            {"id": 816, "number": "8130000081"},
            {"id": 817, "number": None},
        ]
        boris["tags"] = [{"id": 820, "number": "8200000082"}]

        with mute_logger("odoo.sql_db"):
            said = self._said(self._window(offer_imported=True).do_import())

        self.assertEqual(
            set(here.hr_rfid_card_ids.filtered("active").mapped("number")),
            {"0000000812", "8130000081"},
        )
        self.assertEqual(self._here(82).hr_rfid_card_ids.number, "8200000082")
        self.assertEqual((hers.employee_id, hers.active), (olga, True))
        self.assertEqual(
            self.env["hr.rfid.old.cloud.import.wiz"]._find_imported(
                "hr.rfid.card", "tag_812"
            ),
            own,
        )
        self.assertIn("5 cards were left out", said)
        self.assertIn("? (cannot be saved with this number)", said)
        for number in ("8100000081", "8110000081", "8140000081"):
            self.assertIn("%s (given to somebody else or archived here)" % number, said)
        self.assertIn("81500000081 (Card number must be exactly 10 digits)", said)
        self.assertIn("restore or delete them in Odoo", said)
        self.assertNotIn("8130000081", said)
        self.assertNotIn("Olga", said)
        self.assertNotIn(" more", said)

        # The number is freed, and only that card is added.
        hers.unlink()
        with mute_logger("odoo.sql_db"):
            said = self._said(self._window(offer_imported=True).do_import())
        self.assertIn("8100000081", here.hr_rfid_card_ids.mapped("number"))
        self.assertIn("4 cards were left out", said)

    def test_a_card_brought_before_and_archived_since_is_named(self):
        anna = person(81, "Anna", customer=1)
        anna["tags"] = [
            {"id": 810, "number": "8100000081"},
            {"id": 811, "number": "8110000081"},
        ]
        self._the_old_system(anna)
        self._window().do_import()
        archived, lent = self._here(81).hr_rfid_card_ids.sorted("number")
        archived.active = False
        lent.employee_id = self.env["hr.employee"].create({"name": "Olga"})

        said = self._said(self._window(offer_imported=True).do_import())

        self.assertIn("2 cards were left out", said)
        for card in archived, lent:
            self.assertIn(
                "%s (given to somebody else or archived here)" % card.number, said
            )
        self.assertFalse(archived.active)
        self.assertEqual(lent.employee_id.name, "Olga")

        # Exactly what the message says to do.
        archived.active = True
        lent.unlink()
        said = self._said(self._window(offer_imported=True).do_import())
        self.assertNotIn("left out", said)
        self.assertEqual(
            sorted(self._here(81).hr_rfid_card_ids.mapped("number")),
            ["8100000081", "8110000081"],
        )

        # In a company that is not selected.
        elsewhere = self.env["res.company"].create({"name": "Elsewhere"})
        moved = self._here(81).hr_rfid_card_ids.sorted("number")[0]
        moved.sudo().write(
            {
                "employee_id": self.env["hr.employee"]
                .create({"name": "Olga There", "company_id": elsewhere.id})
                .id,
                "company_id": elsewhere.id,
            }
        )
        self.env = self.env(
            user=new_test_user(
                self.env,
                "imports_cards",
                groups="base.group_system,hr.group_hr_manager,hr_rfid.hr_rfid_group_manager",
            )
        )
        self.assertFalse(moved.with_env(self.env).has_access("read"))
        said = self._said(self._window(offer_imported=True).do_import())
        self.assertIn("1 cards were left out", said)
        self.assertIn("in a company that is not selected", said)

    def test_a_number_is_looked_for_where_the_cards_come(self):
        """In the company chosen on the screen. The same number in another one
        is another card."""
        anna = person(81, "Anna", customer=1)
        anna["tags"] = [
            {"id": 810, "number": "8100000081"},
            {"id": 811, "number": "8110000081"},
        ]
        self._the_old_system(anna)
        olga = self.env["hr.employee"].create({"name": "Olga"})
        self._a_card("8110000081", olga)
        other = self.env["res.company"].create({"name": "Other Company"})
        self.env.user.company_ids |= other
        chosen = [other.id, self.env.company.id]
        self.env = self.env(context=dict(self.env.context, allowed_company_ids=chosen))
        theirs = self.env["hr.employee"].create({"name": "Theirs"})
        self._a_card("8100000081", theirs)

        said = self._said(self._window().do_import())

        self.assertIn("1 cards were left out: 8100000081", said)
        card = self._here(81).hr_rfid_card_ids
        self.assertEqual((card.number, card.company_id), ("8110000081", other))

    def test_whoever_may_not_give_cards_is_refused(self):
        """It is not said of every card that it was left out."""
        anna = person(81, "Anna", customer=1)
        anna["tags"] = [{"id": 810, "number": "8100000081"}]
        self._the_old_system(anna)
        # The import is given to them, the cards are not.
        for model in ("welcome.wiz", "import.wiz", "import.users"):
            self.env["ir.model.access"].create(
                {
                    "name": model,
                    "model_id": self.env["ir.model"]._get_id(
                        "hr.rfid.old.cloud.%s" % model
                    ),
                    "group_id": self.env.ref("base.group_system").id,
                    "perm_read": True,
                    "perm_write": True,
                    "perm_create": True,
                    "perm_unlink": True,
                }
            )
        self.env = self.env(
            user=new_test_user(
                self.env,
                "imports_people",
                groups="base.group_system,hr.group_hr_manager",
            )
        )

        with self.assertRaises(AccessError) as refused:
            self._window(import_access_groups=False).do_import()

        self.assertIn("hr.rfid.card", str(refused.exception))

    def test_a_long_list_of_cards_is_cut(self):
        olga = self.env["hr.employee"].create({"name": "Olga"})
        numbers = ["81000000%02d" % number for number in range(11)]
        for number in numbers:
            self._a_card(number, olga)
        anna = person(81, "Anna", customer=1)
        anna["tags"] = [
            {"id": 800 + at, "number": number} for at, number in enumerate(numbers)
        ]
        self._the_old_system(anna)

        said = self._said(self._window().do_import())

        self.assertIn("11 cards were left out", said)
        self.assertIn(numbers[9], said)
        self.assertNotIn(numbers[10], said)
        self.assertIn("and 1 more", said)

    def test_access_whose_group_is_not_here_is_said(self):
        self._the_old_system(
            with_access(person(81, "Anna", customer=1)),
            with_access(person(82, "Boris", customer=2)),
            person(83, "Vera", customer=1),
        )

        said = self._said(self._window(import_access_groups=False).do_import())

        self.assertFalse(self._here(81).hr_rfid_access_group_ids)
        self.assertIn("2 people came without some of their access", said)
        self.assertIn("Import the access groups", said)
        self.assertIn('with "List people already imported" ticked', said)

        # Exactly what the message says to do.
        said = self._said(self._window(offer_imported=True).do_import())
        self.assertIn(
            "Old gate",
            self._here(81).hr_rfid_access_group_ids.access_group_id.mapped("name"),
        )
        self.assertNotIn("without some of their access", said)

    def test_a_group_of_a_company_not_selected_is_not_given(self):
        self._the_old_system(with_access(person(81, "Anna", customer=1)))
        self._window().do_import()
        gate = self.env["hr.rfid.access.group"].search([("name", "=", "Old gate")])
        self.assertTrue(gate)
        gate.employee_ids.unlink()
        gate.department_ids = False
        gate.company_id = self.env["res.company"].create({"name": "Elsewhere"})
        self._the_old_system(with_access(person(82, "Boris", customer=1)))
        self.env = self.env(
            user=new_test_user(
                self.env,
                "imports_people",
                groups="base.group_system,hr.group_hr_manager,hr_rfid.hr_rfid_group_manager",
            )
        )

        said = self._said(self._window(import_access_groups=False).do_import())

        self.assertTrue(self._here(82))
        self.assertNotIn(
            gate.id, self._here(82).sudo().hr_rfid_access_group_ids.access_group_id.ids
        )
        self.assertIn("1 people came without some of their access", said)
        self.assertIn("select their company", said)

    def test_who_has_left_here_is_not_offered_again(self):
        self._the_old_system(person(81, "Anna", customer=1))
        self._window().do_import()
        self._here(81).active = False

        window = self._window(offer_imported=True)

        self.assertFalse(window.users_ids)
        self.assertEqual((window.already_here_count, window.not_offered_count), (0, 1))

    def test_the_tick_boxes_of_the_first_window_are_followed(self):
        self._the_old_system(person(81, "Anna", customer=1))
        said = self._said(self._window(import_users=False).do_import())
        self.assertFalse(self._here(81))
        self.assertIn("1 access groups imported", said)
        self.assertNotIn("people", said)

        said = self._said(self._window(import_access_groups=False).do_import())
        self.assertIn("1 people imported", said)
        self.assertNotIn("access groups", said)

        # Nothing new the second time.
        said = self._said(self._window().do_import())
        self.assertIn("0 access groups imported", said)


@tagged("post_install", "-at_install", "rfid_old_cloud_import")
class TestTheOperatorReadsWhatWasDone(OldCloudCase, HttpCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        read_english(cls.env)

    def _bring_them(self):
        self.env["hr.department"].create({"name": "Office"})
        self._the_old_system(person(81, "Anna", customer=1))
        self._window().do_import()
        self.people.append(person(82, "Boris", customer=2))
        self.start_tour(
            "/odoo/action-hr_rfid_old_cloud_import.old_cloud_welcome_wizard_action",
            "old_cloud_import_says_what_it_did_tour",
            login="admin",
        )
        self.assertTrue(self._here(82))

    def _bring_what_is_new_for_them(self):
        anna = person(81, "Anna", customer=1)
        self._the_old_system(anna)
        self._window().do_import()
        with_access(anna)["tags"] = [{"id": 810, "number": "8100000081"}]
        self.start_tour(
            "/odoo/action-hr_rfid_old_cloud_import.old_cloud_welcome_wizard_action",
            "old_cloud_import_again_tour",
            login="admin",
        )
        here = self._here(81)
        self.assertEqual(here.hr_rfid_card_ids.number, "8100000081")
        self.assertIn(
            "Old gate", here.hr_rfid_access_group_ids.access_group_id.mapped("name")
        )

    def test_what_is_new_for_somebody_already_here_is_added(self):
        self._bring_what_is_new_for_them()

    def test_what_is_new_for_somebody_already_here_is_added_on_a_phone(self):
        self.browser_size = "375x667"
        self.touch_enabled = True
        self._bring_what_is_new_for_them()

    def test_the_result_is_shown(self):
        self._bring_them()

    def test_the_result_is_shown_on_a_phone(self):
        self.browser_size = "375x667"
        self.touch_enabled = True
        self._bring_them()
