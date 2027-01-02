"""Who sets the screens, who writes the notes and who only looks.

The manager sets the screens, the officer writes notes, the guard sees what was
shown and never what was written. Another company sees nothing of it.
"""

from datetime import timedelta
from unittest.mock import patch

from psycopg2 import errors as pg_errors

from odoo import Command, fields
from odoo.exceptions import AccessError, ValidationError
from odoo.tests import Form, new_test_user, tagged
from odoo.tools import mute_logger

from .test_a_card_is_answered_on_the_screen import PARCEL, AnsweredCase


@tagged("post_install", "-at_install", "rfid", "rfid_screen")
class TestWhoWritesAndWhoReads(AnsweredCase):
    def user(self, group, company=None, more=""):
        company = company or self.env.company
        return new_test_user(
            self.env,
            f"notes_{group}_{company.id}{len(more)}",
            f"base.group_user,hr_rfid.hr_rfid_group_{group}{more}",
            lang="en_US",
            company_id=company.id,
            company_ids=[Command.set(company.ids)],
        )

    def test_the_manager_chooses_what_a_screen_shows(self):
        manager, officer = self.user("manager"), self.user("officer")
        with Form(self.screen.with_user(manager)) as form:
            form.say_refusal = True
            form.show_s = 7
        self.assertTrue(self.screen.say_refusal)
        self.assertEqual(self.screen.show_s, 7)
        with self.assertRaises(AccessError):
            self.screen.with_user(officer).say_note = True

    def test_the_messages_can_be_chosen_only_after_a_reader(self):
        screen = self.screen.with_user(self.user("manager"))
        screen.reader_ids = False
        with Form(screen) as form:
            self.assertIn("no reader is chosen", form.why_silent)
            with self.assertRaisesRegex(AssertionError, "say_refusal"):
                form.say_refusal = True
            form.reader_ids.add(self.new_in)
            self.assertIn("no message is switched on", form.why_silent)
            form.say_refusal = True
            self.assertFalse(form.why_silent)

    def test_the_seconds_have_limits(self):
        for seconds, refused in ((2, True), (3, False), (60, False), (61, True)):
            with self.subTest(seconds=seconds):
                if refused:
                    with self.assertRaises(ValidationError) as caught:
                        self.screen.show_s = seconds
                    self.assertIn("from 3 to 60 seconds", str(caught.exception))
                else:
                    self.screen.show_s = seconds

    def test_the_officer_writes_changes_and_deletes_a_note(self):
        officer = self.user("officer")
        action = self.env.ref("hr_rfid_screen.hr_rfid_screen_note_action_write")
        Note = self.Note.with_user(officer).with_context(
            default_employee_id=self.employee.id
        )
        with Form(Note, view=action.view_id) as form:
            form.text = PARCEL
        note = form.record
        self.assertEqual(note.employee_id, self.employee)
        self.assertEqual(note.display_name, self.employee.name)
        note.text = "Something else"
        note.unlink()

    def test_the_guard_sees_what_was_shown_and_not_the_note(self):
        self.switch_on("note")
        note = self.note()
        self.shown_for()
        message = self.messages()
        guard = self.user("viewer")
        action = self.env.ref("hr_rfid_screen.hr_rfid_screen_message_action")
        self.assertEqual(action.view_mode, "list,kanban", "a form has every field")
        for kind in ("list", "kanban"):
            view = message.with_user(guard).get_view(view_type=kind)
            seen = message.with_user(guard).web_read(
                {
                    name: {}
                    for name in self.env[message._name]._fields
                    if name in view["models"][message._name]
                }
            )
            self.assertEqual(seen[0]["about"], "note")
            self.assertNotIn(PARCEL, str(seen))
            self.assertNotIn(self.employee.name, str(seen))
        for name in ("text", "note_id"):
            with self.assertRaises(AccessError):
                message.with_user(guard).read([name])
        with self.assertRaises(AccessError):
            note.with_user(guard).read(["text"])
        with self.assertRaises(AccessError):
            self.Note.with_user(guard).search([])

    def test_each_finds_the_menus_of_their_work_and_no_other(self):
        menus = {
            name: self.env.ref(f"hr_rfid_screen.hr_rfid_screen{name}_menu").id
            for name in ("", "_note", "_message")
        }
        for group, seen in (
            ("viewer", {"_message"}),
            ("officer", {"_message", "_note"}),
            ("manager", {"_message", "_note", ""}),
        ):
            visible = self.env["ir.ui.menu"].with_user(self.user(group))
            visible = visible._visible_menu_ids()
            self.assertEqual(
                {name for name, menu in menus.items() if menu in visible}, seen, group
            )

    def test_only_who_may_write_a_note_has_the_button(self):
        action = self.env.ref("hr_rfid_screen.hr_rfid_screen_note_action_write")
        for user, sees in (
            (self.user("officer", more=",base.group_partner_manager"), True),
            (self.user("viewer", more=",hr.group_hr_user"), False),
        ):
            for person, xmlid in (
                (self.employee, "hr.view_employee_form"),
                (self.env["res.partner"], "base.view_partner_form"),
            ):
                view = self.env.ref(xmlid).id
                arch = person.with_user(user).get_view(view, "form")["arch"]
                self.assertEqual(f'name="{action.id}"' in arch, sees)

    def test_another_company_sees_no_notes(self):
        note = self.note()
        other = self.env["res.company"].create({"name": "Another Company"})
        theirs = self.user("officer", other)
        self.assertFalse(self.Note.with_user(theirs).search([("id", "=", note.id)]))
        with self.assertRaises(AccessError):
            note.with_user(theirs).read(["text"])
        with self.assertRaises(AccessError):
            note.with_user(theirs).text = "Mine"

    def test_a_note_belongs_to_the_company_of_the_person(self):
        """Whichever company the writer happens to work in now."""
        other = self.env["res.company"].create({"name": "Another Company"})
        person = self.env["hr.employee"].create(
            {"name": "Theirs", "company_id": other.id}
        )
        self.assertEqual(self.note(person=person).company_id, other)
        self.assertEqual(self.note().company_id, self.employee.company_id)

    def test_who_sees_only_their_department_sees_only_its_notes(self):
        note = self.note()
        officer = self.user("officer", more=",hr_rfid.hr_rfid_view_own_department")
        own = self.env["hr.department"].create({"name": "Own"})
        self.env["hr.employee"].create(
            {"name": "Officer", "user_id": officer.id, "department_id": own.id}
        )
        mine = self.Note.with_user(officer)
        self.assertFalse(mine.search([("id", "=", note.id)]))
        self.employee.department_id = own
        self.assertTrue(mine.search([("id", "=", note.id)]))

    def test_who_sees_only_their_department_may_leave_a_note_for_anybody(self):
        """They read, change and take back what they wrote themselves."""
        officer = self.user("officer", more=",hr_rfid.hr_rfid_view_own_department")
        visitor = self.env["res.partner"].create({"name": "Visitor"})
        theirs = self.note(person=visitor)
        action = self.env.ref("hr_rfid_screen.hr_rfid_screen_note_action_write")
        Note = self.Note.with_user(officer)
        for who in (
            {"default_contact_id": visitor.id},
            {"default_employee_id": self.employee.id},
        ):
            with self.subTest(who=who):
                with Form(Note.with_context(**who), view=action.view_id) as form:
                    form.text = PARCEL
                form.record.text = "Something else"
                self.assertEqual(Note.search([]), form.record)
                form.record.unlink()
        self.assertTrue(theirs.exists())

    def test_the_writer_still_sees_a_note_after_the_person_has_moved(self):
        """With both rights that keep an officer to their department."""
        officer = self.user(
            "officer",
            more=",hr_rfid.hr_rfid_view_own_department,hr_rfid.hr_view_own_department",
        )
        own, other = self.env["hr.department"].create(
            [{"name": "Own"}, {"name": "Other"}]
        )
        self.env["hr.employee"].create(
            {"name": "Officer", "user_id": officer.id, "department_id": own.id}
        )
        self.employee.department_id = own
        note = self.Note.with_user(officer).create(
            {"employee_id": self.employee.id, "text": PARCEL}
        )
        self.employee.department_id = other
        self.env.invalidate_all()
        with self.assertRaises(AccessError):
            self.employee.with_user(officer).read(["name"])
        self.assertEqual(
            note.web_read({"display_name": {}, "text": {}, "why_waiting": {}})[0][
                "display_name"
            ],
            self.employee.name,
        )

    def test_a_new_note_says_nothing_of_cards_before_the_person_is_chosen(self):
        self.switch_on("note")
        self.card.active = False
        with Form(self.Note.with_user(self.user("officer"))) as form:
            self.assertFalse(form.why_waiting)
            form.employee_id = self.employee
            self.assertIn("no active card", form.why_waiting)
            form.text = PARCEL

    def test_attendance_is_offered_only_where_it_is_counted(self):
        screen = self.screen.with_user(self.user("manager"))
        counted = screen.offers_attendance
        if counted:
            with Form(screen) as form:
                form.say_attendance = True
            self.assertTrue(screen.say_attendance)
        with (
            patch.object(
                type(self.env["hr.rfid.event.user"]),
                "_attendance_fact",
                None,
                create=not counted,
            ),
        ):
            self.env.invalidate_all()
            with (
                Form(screen) as form,
                self.assertRaisesRegex(AssertionError, "say_attendance"),
            ):
                form.say_attendance = False

    def test_a_contact_who_works_for_themselves_can_be_chosen(self):
        """A VAT number does not make them a company; people of its own do."""
        own_boss, firm = self.env["res.partner"].create(
            [
                {"name": "Own Boss", "vat": "BE0477472701"},
                {"name": "A Firm", "child_ids": [Command.create({"name": "Its Man"})]},
            ]
        )
        domain = self.env["hr.rfid.screen.note"]._fields["contact_id"].domain

        offered = self.env["res.partner"].search(domain)

        self.assertIn(own_boss, offered)
        self.assertIn(firm.child_ids, offered)
        self.assertNotIn(firm, offered)
        self.assertTrue(own_boss.screen_note_offered)
        self.assertTrue(firm.child_ids.screen_note_offered)
        self.assertFalse(firm.screen_note_offered, "the button is not on a firm")

    def test_a_note_is_for_one_person(self):
        visitor = self.env["res.partner"].create({"name": "Visitor"})
        for who in ({}, {"employee_id": self.employee.id, "contact_id": visitor.id}):
            with (
                self.subTest(who=who),
                mute_logger("odoo.sql_db"),
                self.assertRaises(pg_errors.CheckViolation),
                self.env.cr.savepoint(),
            ):
                self.Note.create({"text": PARCEL, **who})

    def test_the_list_finds_the_notes_by_what_became_of_them(self):
        now = fields.Datetime.now().replace(microsecond=0)
        notes = {
            "waiting": self.note() | self.note(valid_until=now + timedelta(hours=1)),
            "expired": self.note(valid_until=now - timedelta(hours=1)),
            "shown": self.note(valid_until=now - timedelta(hours=1), shown_at=now)
            | self.note(shown_at=now),
        }
        ours = [("employee_id", "=", self.employee.id)]
        for state, expected in notes.items():
            self.assertEqual(set(expected.mapped("state")), {state})
            self.assertEqual(
                self.Note.search([*ours, ("state", "=", state)]),
                expected.sorted("id", reverse=True),
            )
            self.assertEqual(
                self.Note.search_count([*ours, ("state", "!=", state)]),
                5 - len(expected),
            )

        self.assertFalse(self.Note.search([*ours, ("state", "=", False)]))

    def test_the_writer_is_told_what_keeps_the_note_from_the_screen(self):
        officer = self.user("officer")
        note = self.note().with_user(officer)
        self.env["hr.rfid.screen"].search([]).say_note = False

        def why():
            self.env.invalidate_all()
            return note.why_waiting or ""

        self.assertIn("No screen shows personal notes", why())
        self.switch_on("note")
        self.assertEqual(why(), "")
        for change, back in (
            ({"reader_ids": [Command.clear()]}, {"reader_ids": self.new_in.ids}),
            ({"active": False}, {"active": True}),
            ({"announced": False}, {"announced": True}),
        ):
            with self.subTest(change=change):
                self.screen.write(change)
                self.assertIn("No screen shows personal notes", why())
                self.screen.write(back)
                self.assertEqual(why(), "")
        self.card.active = False
        self.assertIn("no active card", why())
        self.card.active = True
        # The longest text is counted in bytes; a Cyrillic letter takes two.
        self.screen.text_max = 20
        note.text = "\u0416" * 10
        self.assertEqual(why(), "")
        note.text = "\u0416" * 12
        self.assertIn("by 2 characters", why())
        note.sudo().shown_at = fields.Datetime.now()
        self.assertEqual(why(), "")

    def test_a_shared_screen_counts_for_the_company_it_is_shared_with(self):
        """Their officer does not see the screen, and the note comes out there."""
        self.env["hr.rfid.screen"].search([]).say_note = False
        self.switch_on("note")
        other = self.env["res.company"].create({"name": "Another Company"})
        person = self.env["hr.employee"].create(
            {"name": "Theirs", "company_id": other.id}
        )
        note = self.note(person=person).with_user(self.user("officer", other))
        self.assertIn("No screen shows personal notes", note.why_waiting)
        self.new.shared_company_ids = other
        note.invalidate_recordset()
        self.assertIn("no active card", note.why_waiting)
