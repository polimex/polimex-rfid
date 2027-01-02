"""The screens and the notes, worked with on the screen of Odoo.

Three people: the manager sets a new screen up, the officer leaves a note on an
employee and on a contact, the guard looks at what was shown. Each on a computer
and on a phone.
"""

from odoo import Command, fields
from odoo.tests.common import new_test_user, tagged

from .test_a_card_is_answered_on_the_screen import PARCEL, AnsweredCase


@tagged("post_install", "-at_install", "rfid", "rfid_tour", "rfid_screen")
class TestTheScreensOnAComputer(AnsweredCase):
    _registry_readonly_enabled = False

    def setUp(self):
        super().setUp()
        self.env["hr.rfid.screen"].search([]).write({"say_note": False})
        self.screen.write({"name": "FRONT SCREEN", "reader_ids": False})

    def walk(self, group, tour, path, more=""):
        new_test_user(
            self.env,
            "screen_person",
            f"base.group_user,hr_rfid.hr_rfid_group_{group}{more}",
            lang="en_US",
            tz="Europe/Sofia",
        )
        self.start_tour(path, tour, login="screen_person")

    def test_the_manager_sets_a_new_screen_up(self):
        second_door = self.new_door.with_context(no_hardware_commands=True).copy(
            {"name": "Warehouse", "number": 2, "reader_ids": False}
        )
        self.new_out.door_ids = second_door
        self.screen.late_by = 95
        self.walk(
            "manager",
            "hr_rfid_screen_is_set_up_tour",
            "/odoo/action-hr_rfid_screen.hr_rfid_screen_action",
        )
        self.assertEqual(self.screen.reader_ids, self.new_in | self.new_out)
        self.assertTrue(self.screen.say_refusal)
        self.assertTrue(self.screen.say_note)
        self.assertEqual(self.screen.show_s, 8)

    def test_the_officer_leaves_a_note_for_an_employee_who_reads_it(self):
        self.screen.reader_ids = self.new_in
        self.switch_on("note")
        self.walk(
            "officer",
            "hr_rfid_screen_note_for_an_employee_tour",
            f"/odoo/employees/{self.employee.id}",
        )
        note = self.Note.search([("employee_id", "=", self.employee.id)])
        self.assertEqual(note.text, PARCEL)
        self.assertEqual(self.text_for(), PARCEL)

    def test_the_officer_leaves_a_note_for_a_contact(self):
        # Works for themselves: a VAT number does not make them a company.
        visitor = self.env["res.partner"].create(
            {"name": "Visiting Person", "vat": "BE0477472701"}
        )
        self.walk(
            "officer",
            "hr_rfid_screen_note_for_a_contact_tour",
            f"/odoo/contacts/{visitor.id}",
            more=",base.group_partner_manager",
        )
        note = self.Note.search([("contact_id", "=", visitor.id)])
        self.assertEqual(note.text, "Your badge is ready")

    def test_the_manager_has_the_attendance_said(self):
        if not self.screen.offers_attendance:
            self.skipTest("attendance is not counted by passages on this database")
        self.env["hr.rfid.zone"].create(
            {
                "name": "Building",
                "attendance": True,
                "door_ids": [Command.link(self.new_door.id)],
            }
        )
        self.screen.reader_ids = self.new_in
        self.walk(
            "manager",
            "hr_rfid_screen_says_the_attendance_tour",
            f"/odoo/action-hr_rfid_screen.hr_rfid_screen_action/{self.screen.id}",
        )
        self.assertRegex(self.text_for(), r"^Entry recorded \d\d:\d\d$")

    def test_the_officer_keeps_the_notes_in_their_list(self):
        self.note("It waits")
        self.note("It was read", shown_at=fields.Datetime.now())
        self.walk(
            "officer",
            "hr_rfid_screen_notes_are_kept_tour",
            "/odoo/action-hr_rfid_screen.hr_rfid_screen_note_action",
        )
        written = self.Note.search([], limit=1)
        self.assertEqual(written.employee_id, self.employee)
        self.assertEqual(written.text, "Come to the office at noon")

    def test_the_guard_looks_at_what_was_shown(self):
        self.screen.reader_ids = self.new_in
        self.switch_on("note", "refusal")
        self.note()
        self.tell(self.shown_for())
        self.tell(self.shown_for(4), "replaced")
        self.walk(
            "viewer",
            "hr_rfid_screen_log_is_read_by_a_guard_tour",
            "/odoo/action-hr_rfid_screen.hr_rfid_screen_message_action",
        )


@tagged("post_install", "-at_install", "rfid", "rfid_tour", "rfid_screen")
class TestTheScreensOnAPhone(TestTheScreensOnAComputer):
    allow_inherited_tests_method = True
    browser_size = "375x667"
    touch_enabled = True
