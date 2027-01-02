# Copyright 2026 Polimex Holding Ltd.
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
"""Whoever looks for refusals finds the refusals, and all of them.

- the filter "Status: Denied" of the user events used to show everything that
  is not "Card Granted": also a zone armed, a card taken out, a hotel button;
- the colour of the list and the badge of the form mean the same by "refused"
  as the filter does. The dashboard is held to it in its own module.
"""

import ast

from lxml import etree

from odoo import fields
from odoo.tests.common import TransactionCase, new_test_user, tagged

from odoo.addons.hr_rfid.models.hr_rfid_event_user import action_selection

from .hardware import one_door


@tagged("post_install", "-at_install", "rfid", "rfid_refusals")
class TestARefusalIsARefusal(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        door, reader, _out = one_door(cls.env, "Refusals", 8471, 7)
        cls.events = cls.env["hr.rfid.event.user"].create(
            [
                {
                    "ctrl_addr": 7,
                    "door_id": door.id,
                    "reader_id": reader.id,
                    "event_time": fields.Datetime.now(),
                    "event_action": action,
                }
                for action, _label in action_selection
            ]
        )
        cls.refused = cls.events.filtered(
            lambda event: "Denied" in dict(action_selection)[event.event_action]
        )
        cls.officer = new_test_user(
            cls.env, "refusals_officer", "hr_rfid.hr_rfid_group_officer", lang="en_US"
        )

    def _view(self, view_type):
        model = self.env["hr.rfid.event.user"].with_user(self.officer)
        return etree.fromstring(model.get_view(view_type=view_type)["arch"])

    def _found(self, name):
        filters = self._view("search").xpath(f"//filter[@name='{name}']")
        self.assertEqual(len(filters), 1, "One filter by this name")
        domain = ast.literal_eval(filters[0].get("domain"))
        return self.events.search([("id", "in", self.events.ids), *domain])

    def test_the_filter_denied_finds_the_refusals_only(self):
        self.assertEqual(len(self.refused), 7)
        self.assertEqual(self._found("filter_denied"), self.refused)

    def test_the_digest_counts_what_is_refused_and_what_is_let_in(self):
        """The events are put on two days nothing else happened on. One refusal
        is of a card nobody has, one passage of a contact of no company: they
        count too, and only in the company of the door."""
        let_in = self.events.filtered(
            lambda event: event.event_action in ("1", "6", "7", "9", "10", "11", "12")
        )
        known = self.events - self.refused[0]
        known.contact_id = self.env["res.partner"].create(
            {"name": "Refused", "company_id": self.env.company.id}
        )
        let_in[0].contact_id = self.env["res.partner"].create(
            {"name": "Nobody's guest", "company_id": False}
        )
        self.env.flush_all()
        for events, day in (
            (self.refused, "2001-02-03"),
            (self.events - self.refused, "2001-02-04"),
        ):
            self.env.cr.execute(
                "UPDATE hr_rfid_event_user SET create_date = %s WHERE id IN %s",
                [day, tuple(events.ids)],
            )
        self.env.invalidate_all()
        elsewhere = self.env["res.company"].create({"name": "Refusals elsewhere"})
        digest = self.env["digest.digest"].create({"name": "Refusals"})
        ours = self.env.company
        for start, end, company, expected in (
            ("2001-02-03", "2001-02-04", ours, (len(self.refused), 0)),
            ("2001-02-04", "2001-02-05", ours, (0, len(let_in))),
            ("2001-02-03", "2001-02-04", elsewhere, (0, 0)),
            ("2001-02-04", "2001-02-05", elsewhere, (0, 0)),
        ):
            digest.company_id = company
            counted = digest.with_user(self.officer).with_context(
                start_datetime=fields.Datetime.to_datetime(start),
                end_datetime=fields.Datetime.to_datetime(end),
            )
            digest.invalidate_recordset()
            with self.subTest(day=start, company=company.name):
                counted = counted.sudo(False)
                self.assertEqual(
                    (
                        counted.kpi_hr_rfid_denied_value,
                        counted.kpi_hr_rfid_granted_value,
                    ),
                    expected,
                )

    def test_every_number_of_the_digest_opens_its_list(self):
        digest = self.env["digest.digest"].create({"name": "All of ours"})
        menu = self.env.ref("hr_rfid.hr_rfid_root_menu")
        kpis = {
            f"kpi_hr_rfid_{kind}": "hr_rfid.hr_rfid_event_user_action"
            for kind in ("denied", "granted", "system", "command")
        }
        kpis["kpi_hr_rfid_card"] = "hr_rfid.hr_rfid_card_action"
        digest.write(dict.fromkeys(kpis, True))

        shown = {
            kpi["kpi_name"]: kpi["kpi_action"]
            for kpi in digest._compute_kpis(self.env.company, self.officer)
        }

        for name, action in kpis.items():
            self.assertEqual(shown[name], f"{action}?menu_id={menu.id}")
            self.env.ref(action)

    def test_the_company_of_an_event(self):
        """Of the person; else the one that owns the door."""
        ours, theirs = (
            self.env.company,
            self.env["res.company"].create({"name": "Refusals Theirs"}),
        )
        guest, nobodys = self.env["res.partner"].create(
            [
                {"name": "Their Guest", "company_id": theirs.id},
                {"name": "Nobody's Guest", "company_id": False},
            ]
        )
        of_theirs, of_nobody, unknown = events = self.events[:3]
        of_theirs.contact_id = guest
        of_nobody.contact_id = nobodys
        own = [("id", "in", events.ids)]
        self.assertEqual(events.mapped("company_id"), theirs | ours)
        self.assertEqual(unknown.company_id, ours)
        for value, found in (
            (("=", ours.id), of_nobody | unknown),
            (("in", theirs.ids), of_theirs),
            (("!=", ours.id), of_theirs),
            (("!=", False), events),
            (("=", False), events.browse()),
            # What the filter of a dashboard and the search box ask with.
            (("child_of", theirs.ids), of_theirs),
            (("ilike", "Refusals Theirs"), of_theirs),
            (("not ilike", "Refusals Theirs"), of_nobody | unknown),
        ):
            with self.subTest(value=value):
                self.assertEqual(
                    self.events.search([*own, ("company_id", *value)]), found
                )

    def test_the_filter_granted_is_as_it_was(self):
        self.assertEqual(self._found("filter_granted").mapped("event_action"), ["1"])

    def test_what_is_no_refusal_can_be_looked_for_too(self):
        own = [("id", "in", self.events.ids)]
        self.assertEqual(
            self.events.search([*own, ("is_denied", "=", False)]),
            self.events - self.refused,
        )
        self.assertEqual(self.events.filtered("is_denied"), self.refused)

    def test_the_list_and_the_form_mark_every_refusal(self):
        self.assertEqual(self._view("list").get("decoration-danger"), "is_denied")
        badge = self._view("form").xpath("//field[@name='event_action']")[0]
        self.assertEqual(badge.get("decoration-warning"), "is_denied")


@tagged("post_install", "-at_install", "rfid", "rfid_refusals")
class TestTheHintsAreTrue(TransactionCase):
    def test_the_lists_of_a_zone_say_whom_it_follows(self):
        """They refuse nobody at the door: they only leave a person out."""
        door = one_door(self.env, "Followed", 8472, 8)[0]
        follows, other = self.env["hr.department"].create(
            [{"name": "Followed Office"}, {"name": "Other Office"}]
        )
        zone = self.env["hr.rfid.zone"].create(
            {
                "name": "Followed Zone",
                "door_ids": [(4, door.id)],
                "permitted_department_ids": [(4, follows.id)],
            }
        )
        inside, passes = self.env["hr.employee"].create(
            [
                {"name": "Followed Person", "department_id": follows.id},
                {"name": "Other Person", "department_id": other.id},
            ]
        )
        no_event = self.env["hr.rfid.event.user"]
        zone.person_entered(inside, no_event)
        zone.person_entered(passes, no_event)
        self.assertEqual(zone.employee_ids, inside)

        arch = (
            self.env["hr.rfid.zone"]
            .with_context(lang="en_US")
            .get_view(view_type="form")["arch"]
        )
        self.assertNotIn("rejects", arch)
        self.assertIn("The zone follows only", arch)
        for name in ("permitted_department_ids", "permitted_employee_category_ids"):
            self.assertNotIn("Restrict", self.env["hr.rfid.zone"]._fields[name].help)
