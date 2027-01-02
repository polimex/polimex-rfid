"""Everybody lands in the company they work for, with access from its first day
to its last, and whoever runs the import reads what it did and whom it left.

The Andromeda database is answered for at its driver, so the windows are filled
in and opened as the operator does it.
"""

import sqlite3
from datetime import datetime
from unittest.mock import MagicMock, patch

import fdb

from odoo.exceptions import AccessError
from odoo.tests import Form, HttpCase, TransactionCase, new_test_user, tagged
from odoo.tools import mute_logger

from odoo.addons.hr_rfid.tests.common import read_english

START, END = datetime(2027, 3, 1, 8, 0), datetime(2027, 9, 1, 18, 0)
GATE = 7

#: u_id, u_code, u_name, u_fname, u_sname, u_lname, d_id, d_name, c_id, c_name
ANNA = (71, "0071", "anna", "Anna", None, "Old", None, None, 1, "Red Ltd")
BORIS = (72, "0072", "boris", "Boris", None, "Old", None, None, 2, "Blue Ltd")
VERA = (73, "0073", "vera", "Vera", None, "Old", 5, "Shop", 1, "Red Ltd")
NOBODYS = (74, "0074", "nora", "Nora", None, "Old", None, None, None, None)


class OldAndromeda:
    """What the Andromeda database holds."""

    def __init__(self, case, people):
        self.people = list(people)
        self.tags = {}
        self.access = {}
        patcher = patch.object(fdb, "connect", self._connect)
        patcher.start()
        case.addCleanup(patcher.stop)

    def _connect(self, **_login):
        connection = MagicMock()
        cursor = connection.cursor.return_value
        cursor.fetchall.side_effect = lambda: self._answer(
            *cursor.execute.call_args.args
        )
        return connection

    def _answer(self, sql, params=()):
        sql = " ".join(sql.split())
        # The person is asked for at the end of the query or as its value.
        last = params[0] if params else sql.replace("=", " ").split()[-1]
        if "count(*)" in sql:
            return [(len(self.people),)]
        if "from ACCESS_GROUPS" in sql:
            return [(GATE, "Old gate")]
        if "from COMPANY" in sql:
            return [(1, "Red Ltd"), (2, "Blue Ltd")]
        if "from USERS_TAGDATA" in sql:
            return self._cards(sql, params)
        if "from AG_USERS" in sql:
            return self.access.get(int(last), [])
        if "from CTRLS_DOORS" in sql:
            return [("Old door",)]
        return self.people

    def _cards(self, sql, params):
        """The query is really run: which cards come is decided in it."""
        base = sqlite3.connect(":memory:")
        base.execute(
            "create table USERS_TAGDATA (users_u_id, tag_id, tag_active, tag_number)"
        )
        base.executemany(
            "insert into USERS_TAGDATA values (?, ?, ?, ?)",
            [(person, *tag) for person, tags in self.tags.items() for tag in tags],
        )
        found = base.execute(sql, params).fetchall()
        base.close()
        return found


class OldAndromedaCase:
    def _the_old_system(self, *people):
        self.old = OldAndromeda(self, people)

    def _window(self, **values):
        """The second window, opened from the first one."""
        first = self.env["hr.rfid.andromeda.welcome.wiz"].create(
            {"db_password": "typed", **values}
        )
        action = first.do_check_connection()
        wizard = Form(self.env[action["res_model"]].with_context(**action["context"]))
        return wizard.save()

    def _here(self, person, model="hr.employee"):
        return self.env["hr.rfid.andromeda.import.wiz"]._find_imported(
            model, "u_%s" % person[0]
        )


@tagged("post_install", "-at_install", "andromeda_import")
class TestWhoComesAndWhatIsSaid(OldAndromedaCase, TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env = cls.env(context=dict(cls.env.context, lang="en_US"))
        cls.office = cls.env["hr.department"].create({"name": "Office"})

    def _said(self, action):
        self.assertEqual(action["tag"], "display_notification")
        self.assertEqual(
            action["params"]["next"]["res_model"], "hr.rfid.andromeda.import.wiz"
        )
        return action["params"]["message"]

    def test_people_without_a_department_stay_with_their_own_company(self):
        self._the_old_system(ANNA, BORIS, VERA)
        self._window().do_import()

        anna, boris, vera = (self._here(p) for p in (ANNA, BORIS, VERA))
        self.assertEqual(anna.department_id.name, "Red Ltd")
        self.assertEqual(boris.department_id.name, "Blue Ltd")
        self.assertEqual(vera.department_id.name, "Red Ltd/Shop")

        # The next run finds the same ones.
        carl = (75, "0075", "carl", "Carl", None, "Old", None, None, 1, "Red Ltd")
        self.old.people.append(carl)
        self._window().do_import()
        self.assertEqual(self._here(carl).department_id, anna.department_id)

    def test_a_contact_of_no_company_goes_to_the_chosen_one(self):
        self._the_old_system(
            (76, "0076", "dora", "Dora", None, "Old", 9, "Guests", None, None)
        )
        chosen = self.env["res.partner"].create({"name": "Chosen", "is_company": True})
        window = self._window(default_import_as="contact")
        window.default_company = chosen

        window.do_import()

        contact = self._here(self.old.people[0], "res.partner")
        self.assertEqual(contact.parent_id, chosen)

    def test_access_begins_and_ends_when_it_did_there(self):
        self._the_old_system(ANNA, BORIS)
        for person in (ANNA, BORIS):
            self.old.access[person[0]] = [(person[0], GATE, START, END, 1)]
        for kind, field, person in (
            ("employee", "hr.employee", ANNA),
            ("contact", "res.partner", BORIS),
        ):
            with self.subTest(kind=kind):
                self.old.people = [person]
                self._window(default_import_as=kind).do_import()
                access = self._here(person, field).hr_rfid_access_group_ids.filtered(
                    lambda rel: rel.access_group_id.name == "Old gate"
                )
                self.assertEqual((access.activate_on, access.expiration), (START, END))
                self.assertFalse(access.state, "it has not begun yet")

    def test_the_second_window_opens_filled_in(self):
        self._the_old_system(ANNA)
        for kind in ("employee", "contact"):
            with self.subTest(kind=kind):
                window = self._window(default_import_as=kind)
                self.assertTrue(window.default_department)
                self.assertTrue(window.default_company)
                self.assertEqual(window.import_as, kind)
                self.assertEqual(window.users_ids.mapped("import_as"), [kind])

    def test_a_department_of_the_current_company_is_proposed(self):
        self._the_old_system(ANNA)
        other = self.env["res.company"].create({"name": "Other Company"})
        self.env.user.company_ids |= other
        ours = self.env["hr.department"].create(
            {"name": "ZZ last by name", "company_id": other.id}
        )
        self.env = self.env(
            context=dict(self.env.context, allowed_company_ids=other.ids)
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
        self._the_old_system(NOBODYS, ANNA)
        for person in (NOBODYS, ANNA):
            self.old.access[person[0]] = [(person[0], GATE, None, END, 1)]
        self.old.tags[NOBODYS[0]] = [(740, 1, "7400000074")]
        self._without_departments_and_companies()

        window = self._window()
        self.assertFalse(window.default_department)
        said = self._said(window.do_import())

        nora, anna = self._here(NOBODYS), self._here(ANNA)
        self.assertEqual(nora.hr_rfid_card_ids.number, "7400000074")
        self.assertFalse(nora.hr_rfid_access_group_ids)
        self.assertTrue(anna.hr_rfid_access_group_ids)
        self.assertIn("2 people imported", said)
        self.assertIn("1 people have no department and came without access", said)

        # A department is chosen and they are imported again.
        self.old.people = [NOBODYS]
        window = self._window(offer_imported=True)
        window.default_department = self.office
        said = self._said(window.do_import())
        self.assertEqual(nora.department_id, self.office)
        self.assertIn(
            "Old gate", nora.hr_rfid_access_group_ids.access_group_id.mapped("name")
        )
        self.assertNotIn("no department", said)

    def test_who_is_here_already_is_counted_and_offered_only_when_asked(self):
        self._the_old_system(ANNA, BORIS)
        window = self._window()
        self.assertEqual(window.already_here_count, 0)
        window.users_ids[0].do_import = True
        self._said(window.with_context(selected=1).do_import())

        window = self._window()
        self.assertEqual(window.users_ids.mapped("u_id"), [BORIS[0]])
        self.assertEqual(window.already_here_count, 1)

        window = self._window(offer_imported=True)
        self.assertEqual(window.users_ids.mapped("u_id"), [ANNA[0], BORIS[0]])
        self.assertEqual(window.users_ids.mapped("already_here"), [True, False])
        self.assertEqual(window.already_here_count, 0, "nobody is left out")

    def test_who_is_imported_again_gets_only_what_is_missing(self):
        self._the_old_system(ANNA)
        self.old.tags[ANNA[0]] = [(710, 1, "7100000071")]
        self._window().do_import()
        anna = self._here(ANNA)
        anna.name = "Anna Married"
        anna.department_id = self.office

        self.old.tags[ANNA[0]].append((711, 1, "7110000071"))
        self.old.access[ANNA[0]] = [(ANNA[0], GATE, START, END, 1)]
        # What they are here is not chosen again.
        window = self._window(offer_imported=True, default_import_as="contact")
        said = self._said(window.do_import())

        self.assertFalse(self._here(ANNA, "res.partner"))
        self.assertEqual((anna.name, anna.department_id), ("Anna Married", self.office))
        self.assertEqual(
            set(anna.hr_rfid_card_ids.mapped("number")), {"7100000071", "7110000071"}
        )
        self.assertIn(
            "Old gate", anna.hr_rfid_access_group_ids.access_group_id.mapped("name")
        )
        self.assertIn("0 people imported", said)
        self.assertIn("1 people were already here", said)

    def test_a_contact_imported_again_stays_only_a_contact(self):
        self._the_old_system(BORIS)
        self._window(default_import_as="contact").do_import()
        self.old.tags[BORIS[0]] = [(720, 1, "7200000072")]
        self.old.access[BORIS[0]] = [(BORIS[0], GATE, START, END, 1)]

        said = self._said(
            self._window(offer_imported=True, default_import_as="employee").do_import()
        )

        boris = self._here(BORIS, "res.partner")
        self.assertEqual(boris.parent_id.name, "Blue Ltd")
        self.assertNotIn("left out", said)
        self.assertFalse(self._here(BORIS))
        self.assertEqual(boris.hr_rfid_card_ids.number, "7200000072")
        self.assertEqual(
            boris.hr_rfid_access_group_ids.access_group_id.name, "Old gate"
        )
        self.assertIn("1 people were already here", said)

    def test_whoever_has_a_department_here_brings_no_other(self):
        self._the_old_system(ANNA)
        window = self._window()
        window.write(
            {"force_default_department": True, "default_department": self.office.id}
        )
        window.do_import()
        theirs = [("name", "=", "Red Ltd")]
        before = self.env["hr.department"].search_count(theirs)

        self._window(offer_imported=True).do_import()

        self.assertEqual(self._here(ANNA).department_id, self.office)
        self.assertEqual(self.env["hr.department"].search_count(theirs), before)

        # Taken out of it here, she goes to the one she has there.
        self._here(ANNA).department_id = False
        self._window(offer_imported=True).do_import()
        self.assertEqual(self._here(ANNA).department_id.name, "Red Ltd")

    def _a_card(self, number, holder, **values):
        return self.env["hr.rfid.card"].create(
            dict({"number": number, "employee_id": holder.id}, **values)
        )

    def test_a_card_whose_number_is_here_does_not_stop_the_others(self):
        """Some cards were already given out by hand in Odoo."""
        self._the_old_system(ANNA, BORIS)
        self._window().do_import()
        anna, boris = self._here(ANNA), self._here(BORIS)
        olga = self.env["hr.employee"].create({"name": "Olga"})
        hers = self._a_card("7100000071", olga)
        self._a_card("7110000071", olga, active=False)
        self._a_card("7140000071", anna, active=False)
        own = self._a_card("0000000712", anna)
        self.old.tags[ANNA[0]] = [
            (710, 1, "7100000071"),
            (711, 1, "7110000071"),
            (712, 1, "712"),
            (713, 1, "7130000071"),
            (714, 1, "7140000071"),
            (715, 1, "71500000071"),
            # Off, with a number that works: here for herself, below for another.
            (716, 0, "7160000071"),
            (719, 0, "7200000072"),
            (717, 1, "7160000071"),
            (718, 1, None),
        ]
        self.old.tags[BORIS[0]] = [(720, 1, "7200000072")]

        with mute_logger("odoo.sql_db"):
            said = self._said(self._window(offer_imported=True).do_import())

        self.assertEqual(
            set(anna.hr_rfid_card_ids.filtered("active").mapped("number")),
            {"0000000712", "7130000071", "7160000071"},
        )
        self.assertEqual(boris.hr_rfid_card_ids.number, "7200000072")
        self.assertEqual((hers.employee_id, hers.active), (olga, True))
        self.assertEqual(
            self.env["hr.rfid.andromeda.import.wiz"]._find_imported(
                "hr.rfid.card", "tag_712"
            ),
            own,
        )
        self.assertIn("5 cards were left out", said)
        self.assertIn("? (cannot be saved with this number)", said)
        for number in ("7100000071", "7110000071", "7140000071"):
            self.assertIn("%s (given to somebody else or archived here)" % number, said)
        self.assertIn("71500000071 (Card number must be exactly 10 digits)", said)
        self.assertIn("restore or delete them in Odoo", said)
        self.assertNotIn("7130000071", said)
        self.assertNotIn("Olga", said)
        self.assertNotIn(" more", said)

        # The number is freed, and only that card is added.
        hers.unlink()
        with mute_logger("odoo.sql_db"):
            said = self._said(self._window(offer_imported=True).do_import())
        self.assertIn("7100000071", anna.hr_rfid_card_ids.mapped("number"))
        self.assertIn("4 cards were left out", said)

    def test_a_card_brought_before_and_archived_since_is_named(self):
        self._the_old_system(ANNA)
        self.old.tags[ANNA[0]] = [(710, 1, "7100000071"), (711, 1, "7110000071")]
        self._window().do_import()
        archived, lent = self._here(ANNA).hr_rfid_card_ids.sorted("number")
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
            sorted(self._here(ANNA).hr_rfid_card_ids.mapped("number")),
            ["7100000071", "7110000071"],
        )

        # In a company that is not selected.
        elsewhere = self.env["res.company"].create({"name": "Elsewhere"})
        moved = self._here(ANNA).hr_rfid_card_ids.sorted("number")[0]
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

        # Off there too: nothing is missing.
        self.old.tags[ANNA[0]] = [(710, 0, "7100000071"), (711, 0, "7110000071")]
        said = self._said(self._window(offer_imported=True).do_import())
        self.assertNotIn("left out", said)

    def test_a_number_is_looked_for_where_the_cards_come(self):
        """In the company chosen on the screen. The same number in another one
        is another card."""
        self._the_old_system(ANNA)
        olga = self.env["hr.employee"].create({"name": "Olga"})
        self._a_card("7110000071", olga)
        self.old.tags[ANNA[0]] = [(710, 1, "7100000071"), (711, 1, "7110000071")]
        other = self.env["res.company"].create({"name": "Other Company"})
        self.env.user.company_ids |= other
        chosen = [other.id, self.env.company.id]
        self.env = self.env(context=dict(self.env.context, allowed_company_ids=chosen))
        theirs = self.env["hr.employee"].create({"name": "Theirs"})
        self._a_card("7100000071", theirs)

        said = self._said(self._window().do_import())

        self.assertIn("1 cards were left out: 7100000071", said)
        card = self._here(ANNA).hr_rfid_card_ids
        self.assertEqual((card.number, card.company_id), ("7110000071", other))

    def test_whoever_may_not_give_cards_is_refused(self):
        """It is not said of every card that it was left out."""
        self._the_old_system(ANNA)
        self.old.tags[ANNA[0]] = [(710, 1, "7100000071")]
        # The import is given to them, the cards are not.
        for model in ("welcome.wiz", "import.wiz", "import.users"):
            self.env["ir.model.access"].create(
                {
                    "name": model,
                    "model_id": self.env["ir.model"]._get_id(
                        "hr.rfid.andromeda.%s" % model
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
        self._the_old_system(ANNA)
        olga = self.env["hr.employee"].create({"name": "Olga"})
        numbers = ["71000000%02d" % number for number in range(11)]
        for number in numbers:
            self._a_card(number, olga)
        self.old.tags[ANNA[0]] = [
            (700 + at, 1, number) for at, number in enumerate(numbers)
        ]

        said = self._said(self._window().do_import())

        self.assertIn("11 cards were left out", said)
        self.assertIn(numbers[9], said)
        self.assertNotIn(numbers[10], said)
        self.assertIn("and 1 more", said)

    def test_access_whose_group_is_not_here_is_said(self):
        self._the_old_system(ANNA, BORIS, VERA)
        for person in (ANNA, BORIS):
            self.old.access[person[0]] = [(person[0], GATE, START, END, 1)]

        said = self._said(self._window(import_access_groups=False).do_import())

        self.assertFalse(self._here(ANNA).hr_rfid_access_group_ids)
        self.assertIn("2 people came without some of their access", said)
        self.assertIn("Import the access groups", said)
        self.assertIn('with "List people already imported" ticked', said)

        # Exactly what the message says to do.
        said = self._said(self._window(offer_imported=True).do_import())
        self.assertIn(
            "Old gate",
            self._here(ANNA).hr_rfid_access_group_ids.access_group_id.mapped("name"),
        )
        self.assertNotIn("without some of their access", said)

    def test_a_group_of_a_company_not_selected_is_not_given(self):
        self._the_old_system(ANNA, BORIS)
        for person in (ANNA, BORIS):
            self.old.access[person[0]] = [(person[0], GATE, START, END, 1)]
        self.old.people = [ANNA]
        self._window().do_import()
        gate = self.env["hr.rfid.access.group"].search([("name", "=", "Old gate")])
        self.assertTrue(gate)
        gate.employee_ids.unlink()
        gate.department_ids = False
        gate.company_id = self.env["res.company"].create({"name": "Elsewhere"})
        self.old.people = [BORIS]
        self.env = self.env(
            user=new_test_user(
                self.env,
                "imports_people",
                groups="base.group_system,hr.group_hr_manager,hr_rfid.hr_rfid_group_manager",
            )
        )

        said = self._said(self._window(import_access_groups=False).do_import())

        self.assertTrue(self._here(BORIS))
        self.assertNotIn(
            gate.id,
            self._here(BORIS).sudo().hr_rfid_access_group_ids.access_group_id.ids,
        )
        self.assertIn("1 people came without some of their access", said)
        self.assertIn("select their company", said)

    def test_who_has_left_here_is_not_offered_again(self):
        self._the_old_system(ANNA)
        self._window().do_import()
        self._here(ANNA).active = False

        window = self._window(offer_imported=True)

        self.assertFalse(window.users_ids)
        self.assertEqual((window.already_here_count, window.not_offered_count), (0, 1))

    def test_the_tick_boxes_of_the_first_window_are_followed(self):
        self._the_old_system(ANNA)
        said = self._said(self._window(import_users=False).do_import())
        self.assertFalse(self._here(ANNA))
        self.assertIn("1 access groups imported", said)
        self.assertNotIn("people", said)

        said = self._said(self._window(import_access_groups=False).do_import())
        self.assertIn("1 people imported", said)
        self.assertNotIn("access groups", said)

        # Nothing new the second time.
        said = self._said(self._window().do_import())
        self.assertIn("0 access groups imported", said)


@tagged("post_install", "-at_install", "andromeda_import")
class TestTheOperatorReadsWhatWasDone(OldAndromedaCase, HttpCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        read_english(cls.env)

    def _bring_them(self):
        self.env["hr.department"].create({"name": "Office"})
        self._the_old_system(ANNA)
        self._window().do_import()
        self.old.people.append(BORIS)
        self.start_tour(
            "/odoo/action-hr_rfid_andromeda_import.andromeda_welcome_wizard_action",
            "andromeda_import_says_what_it_did_tour",
            login="admin",
        )
        self.assertTrue(self._here(BORIS))

    def _bring_what_is_new_for_them(self):
        self._the_old_system(ANNA)
        self._window().do_import()
        self.old.tags[ANNA[0]] = [(710, 1, "7100000071")]
        self.old.access[ANNA[0]] = [(ANNA[0], GATE, START, END, 1)]
        self.start_tour(
            "/odoo/action-hr_rfid_andromeda_import.andromeda_welcome_wizard_action",
            "andromeda_import_again_tour",
            login="admin",
        )
        anna = self._here(ANNA)
        self.assertEqual(anna.hr_rfid_card_ids.number, "7100000071")
        self.assertIn(
            "Old gate", anna.hr_rfid_access_group_ids.access_group_id.mapped("name")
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
