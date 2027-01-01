"""What a person reads on the screen after a card, and what does not come out.

What people need:

- a refused card says why, in words; anything Odoo has no words for sends the
  person to the reception;
- a person somebody left a note for reads the note at their next passage, and a
  note that did not stand on the screen waits for the one after it;
- where attendance is counted, the employee reads that it was, and when, or why
  it was not;
- one passage brings one message; a screen nobody has set up brings none.

Every card here comes through the address the module itself reports to.
"""

import unittest
from datetime import timedelta
from unittest.mock import patch

from freezegun import freeze_time

from odoo import Command, fields
from odoo.tests.common import tagged

from odoo.addons.hr_rfid.tests.test_a_screen_next_to_a_door import (
    GRANTED,
    GRANTED_OTHER_WAY,
    REFUSED,
    UNKNOWN_CARD,
    ScreenCase,
    said,
)

RECEPTION = "Please ask at the reception"
PARCEL = "You have a parcel at the reception"
DENIED, OUTSIDE_HOURS, PASSED_TWICE = 4, 5, 6


class AnsweredCase(ScreenCase):
    """The screens of hr_rfid with the real composer instead of a small one."""

    def compose(self, composer):
        """The message is composed by this module."""

    def setUp(self):
        super().setUp()
        self.Note = self.env["hr.rfid.screen.note"]
        self.screen = self.a_screen()

    def switch_on(self, *kinds, **more):
        self.screen.write({**{f"say_{kind}": True for kind in kinds}, **more})

    def note(self, text=PARCEL, person=None, **values):
        person = person or self.employee
        who = "employee_id" if person._name == "hr.employee" else "contact_id"
        return self.Note.create({who: person.id, "text": text, **values})

    def shown_for(self, *args, **changes):
        """The message a card brings, as the module gets it; empty when none.
        A failure would bring none either, and is only logged: not here."""
        with self.assertNoLogs(
            "odoo.addons.hr_rfid.models.hr_rfid_webstack_screen", "WARNING"
        ):
            return self.report(self.raw(*args, **changes)).get("say", {})

    def text_for(self, *args, **changes):
        return self.shown_for(*args, **changes).get("text")

    def tell(self, say, state="shown"):
        """The module says what became of the message."""
        type(self).place += 1
        self.new._screen_take_said(said(say["mid"], n=self.place, st=state))
        self.env.invalidate_all()


@tagged("post_install", "-at_install", "rfid", "rfid_conversation", "rfid_screen")
class TestARefusedCardSaysWhy(AnsweredCase):
    def setUp(self):
        super().setUp()
        self.switch_on("refusal")

    def test_each_refusal_in_its_words(self):
        for event_n, words in (
            (DENIED, RECEPTION),
            (OUTSIDE_HOURS, "Outside the allowed hours"),
            (PASSED_TWICE, "You are already inside"),
        ):
            with self.subTest(event_n=event_n):
                say = self.shown_for(event_n)
                self.assertEqual(say["text"], words)
                self.assertEqual(say["show_s"], self.screen.show_s)
        self.assertEqual(set(self.messages().mapped("about")), {"refusal"})

    def test_who_goes_out_twice_is_not_told_to_be_inside(self):
        self.screen.reader_ids = self.new_out
        self.assertEqual(
            self.text_for(PASSED_TWICE + 4, reader=2), "You are already outside"
        )

    def test_while_the_other_door_is_open(self):
        with patch.object(
            type(self.new_ctrl), "_refuses_for_an_open_door", lambda _ctrl: True
        ):
            self.assertEqual(self.text_for(PASSED_TWICE), "Wait for the other door")

    def test_a_zone_that_was_not_armed_sends_to_the_reception(self):
        self.assertEqual(self.text_for(33), RECEPTION)

    def test_a_card_nobody_knows(self):
        for event_n in (DENIED, OUTSIDE_HOURS, PASSED_TWICE, 32, 33, 64):
            with self.subTest(event_n=event_n):
                self.assertEqual(self.text_for(event_n, card=UNKNOWN_CARD), RECEPTION)

    def test_an_unknown_card_the_door_opened_for_was_not_refused(self):
        self.assertIsNone(self.text_for(GRANTED, card=UNKNOWN_CARD))

    def test_an_unknown_card_taken_out_of_a_hotel_reader_was_not_refused(self):
        """Number 9 is a refusal at the second reader of a door controller, and
        a card taken out at a hotel one."""
        self.screen.reader_ids = self.new_in | self.new_out
        outside_hours_at_the_second = OUTSIDE_HOURS + 4
        self.assertEqual(
            self.text_for(outside_hours_at_the_second, card=UNKNOWN_CARD, reader=2),
            RECEPTION,
        )
        self.new_ctrl.hotel_readers = 1
        self.assertIsNone(self.text_for(37, card=UNKNOWN_CARD, dt="0001"))
        self.assertEqual(self.text_for(36, card=UNKNOWN_CARD, dt="0000"), RECEPTION)
        # One the reader took, and the button beside it.
        self.assertIsNone(self.text_for(36, card=UNKNOWN_CARD, dt="0001"))
        self.assertIsNone(self.text_for(38, card=UNKNOWN_CARD, dt="0001"))

    def test_an_accepted_card_is_not_refused(self):
        self.assertIsNone(self.text_for(GRANTED))

    def test_nothing_when_refusals_are_not_switched_on(self):
        self.screen.write({"say_refusal": False, "say_note": True})
        self.note()
        self.assertEqual(self.shown_for(DENIED), {})
        self.assertEqual(self.text_for(GRANTED), PARCEL)


@tagged("post_install", "-at_install", "rfid", "rfid_conversation", "rfid_screen")
class TestANoteWaitsForThePerson(AnsweredCase):
    def setUp(self):
        super().setUp()
        self.switch_on("refusal", "note")

    def test_it_comes_out_at_the_next_passage_and_never_again(self):
        note = self.note()
        self.assertEqual(note.state, "waiting")
        say = self.shown_for()
        self.assertEqual(say["text"], PARCEL)
        self.assertEqual(note.state, "waiting", "it is not known yet to have stood")
        before = fields.Datetime.now()
        self.tell(say)
        self.assertEqual(note.state, "shown")
        self.assertGreaterEqual(note.shown_at, before)
        self.assertEqual(note.shown_screen_id, self.screen)
        self.assertIsNone(self.text_for(ago=10))

    def test_one_that_did_not_stand_on_the_screen_waits_for_the_next_passage(self):
        """Replaced by the message for the next person, late, no answer, ..."""
        note = self.note()
        for ago, state in ((25, "replaced"), (18, "late"), (11, "no_screen")):
            with self.subTest(state=state):
                say = self.shown_for(ago=ago)
                self.assertEqual(say["text"], PARCEL)
                self.tell(say, state)
                self.assertEqual(note.state, "waiting")
                self.assertFalse(note.shown_at)
        self.assertEqual(self.text_for(ago=4), PARCEL)

    def test_the_first_showing_is_the_one_that_is_kept(self):
        """Two passages before the module answered for the first message."""
        note = self.note()
        first, second = self.shown_for(ago=20), self.shown_for(ago=10)
        self.assertEqual((first["text"], second["text"]), (PARCEL, PARCEL))
        with freeze_time("2026-01-05 08:00:00"):
            self.tell(first)
        self.tell(second)
        self.assertEqual(str(note.shown_at), "2026-01-05 08:00:00")

    def test_one_note_at_a_passage_the_oldest_first(self):
        self.note("First")
        self.note("Second")
        say = self.shown_for(ago=10)
        self.assertEqual(say["text"], "First")
        self.tell(say)
        self.assertEqual(self.text_for(), "Second")

    def test_one_too_long_for_this_screen_does_not_hold_back_the_next(self):
        self.screen.text_max = 40
        long = self.note("\u0416" * 30)
        short = self.note()
        self.tell(self.shown_for(ago=20))
        self.assertEqual((short.state, long.state), ("shown", "waiting"))
        self.assertIsNone(self.text_for(ago=10))
        self.screen.text_max = 60
        self.assertEqual(self.text_for(), long.text)

    def test_one_changed_on_its_way_comes_out_as_it_is_now(self):
        """What stood on the screen was the old text."""
        note = self.note()
        old = self.shown_for(ago=10)
        note.text = "Your parcel is in the office"
        self.tell(old)
        self.assertEqual(note.state, "waiting")
        self.tell(self.shown_for())
        self.assertEqual(note.state, "shown")

    def test_one_given_to_another_person_on_its_way_waits_for_them(self):
        note = self.note()
        old = self.shown_for(ago=10)
        note.employee_id = self.env["hr.employee"].create({"name": "Another"})
        self.tell(old)
        self.assertEqual(note.state, "waiting")

    def test_one_saved_again_without_a_change_is_shown_as_it_was(self):
        note = self.note()
        say = self.shown_for()
        note.write({"text": note.text, "employee_id": self.employee.id})
        self.tell(say)
        self.assertEqual(note.state, "shown")

    def test_the_same_over_the_real_time_connection(self):
        note = self.note()
        self.go_live()
        (say,) = self.batch(self.raw())
        self.assertEqual(say["text"], PARCEL)
        self.send("said", said=said(say["mid"]))
        self.assertEqual(note.state, "shown")

    def test_a_refused_card_reads_the_refusal_and_the_note_waits(self):
        self.note()
        self.assertEqual(self.text_for(DENIED), RECEPTION)
        self.assertEqual(self.text_for(GRANTED), PARCEL)

    def test_a_card_that_took_nobody_through_leaves_the_note(self):
        """The turnstile accepted the card and its arms did not turn."""
        note = self.note()
        self.new_ctrl.write({"hw_version": "9", "turnstile_reports_passage": True})
        self.assertIsNone(self.text_for(GRANTED))
        self.assertEqual(self.passages(), 1)
        self.assertEqual(note.state, "waiting")

    def test_only_the_person_it_is_for_reads_it(self):
        self.note(person=self.env["hr.employee"].create({"name": "Somebody Else"}))
        self.assertIsNone(self.text_for())

    def test_a_contact_reads_theirs(self):
        self.env["res.lang"]._activate_lang("bg_BG")
        visitor = self.env["res.partner"].create({"name": "Visitor", "lang": "bg_BG"})
        self.card.write({"employee_id": False, "contact_id": visitor.id})
        self.note("Not theirs", self.env["res.partner"].create({"name": "Another"}))
        self.note(person=visitor)
        say = self.shown_for()
        self.assertEqual((say["text"], say["lang"]), (PARCEL, "bg"))

    def test_past_its_time_it_does_not_come_out(self):
        now = fields.Datetime.now().replace(microsecond=0)
        note = self.note(valid_until=now)
        with freeze_time(now - timedelta(seconds=1)):
            self.assertEqual(note.state, "waiting")
        note.invalidate_recordset()
        with freeze_time(now):
            self.assertEqual(note.state, "expired")
        self.assertIsNone(self.text_for())

    def test_it_does_not_come_out_later_than_it_is_good_for(self):
        """The message may wait for the screen; the note is over sooner."""
        now = fields.Datetime.now().replace(microsecond=0)
        note = self.note()
        for left, ago, until in ((5, 0, 5), (31, 0, 30), (15, 10, 15), (25, 20, 10)):
            with self.subTest(left=left, ago=ago), freeze_time(now):
                self.UserEvent.search([("card_id", "=", self.card.id)]).unlink()
                note.valid_until = now + timedelta(seconds=left)
                self.assertEqual(self.text_for(ago=ago), PARCEL)
                self.assertEqual(
                    self.messages()[-1].until, now + timedelta(seconds=until)
                )

    def test_a_switched_off_screen_leaves_it_for_another(self):
        self.note()
        self.screen.say_note = False
        self.assertIsNone(self.text_for(ago=10))
        self.screen.say_note = True
        self.assertEqual(self.text_for(), PARCEL)

    def test_the_text_does_not_stay_in_the_log(self):
        self.note()
        self.tell(self.shown_for())
        message = self.messages()
        self.assertEqual((message.about, message.state), ("note", "shown"))
        kept = message.read()[0]
        self.assertNotIn(PARCEL, str(kept))

    def test_a_note_of_another_company_does_not_come_out_here(self):
        """A contact of no company passes at the doors of two; each leaves its
        own notes, and the screen of one does not show those of the other."""
        other = self.env["res.company"].create({"name": "Another Company"})
        visitor = self.env["res.partner"].create(
            {"name": "Visitor", "company_id": False}
        )
        self.card.write({"employee_id": False, "contact_id": visitor.id})
        theirs = self.Note.with_company(other).create(
            {"contact_id": visitor.id, "text": PARCEL}
        )
        self.assertEqual(theirs.company_id, other)
        self.assertIsNone(self.text_for(ago=20))
        self.new.shared_company_ids = other
        self.assertEqual(self.text_for(ago=10), PARCEL)


@tagged("post_install", "-at_install", "rfid", "rfid_conversation", "rfid_screen")
class TestTheEmployeeReadsWhatWasRecorded(AnsweredCase):
    """Only where attendance is counted by the passages."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        if "in_or_out" not in cls.env["hr.rfid.event.user"]._fields:
            raise unittest.SkipTest(
                "attendance is not counted by passages on this database"
            )
        cls.employee.tz = "Europe/Sofia"
        cls.zone = cls.env["hr.rfid.zone"].create(
            {
                "name": "Building",
                "attendance": True,
                "door_ids": [Command.link(cls.new_door.id)],
            }
        )

    def setUp(self):
        super().setUp()
        self.screen.reader_ids = self.new_in | self.new_out
        self.switch_on("refusal", "note", "attendance")

    def test_the_entry_and_the_exit_with_the_time_where_the_person_works(self):
        with freeze_time("2026-12-21 06:02:10"):
            self.assertEqual(self.text_for(), "Entry recorded 08:02")
        with freeze_time("2026-12-21 15:31:00"):
            self.assertEqual(self.text_for(GRANTED_OTHER_WAY), "Exit recorded 17:31")
        stay = self.env["hr.attendance"].search(
            [("employee_id", "=", self.employee.id)]
        )
        self.assertEqual(str(stay.check_in), "2026-12-21 06:02:10")
        self.assertEqual(str(stay.check_out), "2026-12-21 15:31:00")
        self.assertEqual(set(self.messages().mapped("about")), {"attendance"})

    def test_why_it_was_not_recorded(self):
        self.assertEqual(
            self.text_for(GRANTED_OTHER_WAY, ago=28),
            "Not recorded: there is no entry before this exit",
        )
        self.shown_for(ago=20)
        self.assertEqual(self.text_for(ago=10), "Not recorded: you are already inside")

    def test_who_is_not_followed_here_is_told_so(self):
        self.zone.permitted_department_ids = self.env["hr.department"].create(
            {"name": "Other"}
        )
        self.assertEqual(
            self.text_for(), "Not recorded: your attendance is not counted at this door"
        )

    def test_a_reason_without_words_of_its_own(self):
        """Another module may add one."""
        with patch.object(
            type(self.UserEvent),
            "_attendance_fact",
            lambda _event: {"recorded": False, "why_not": "something_new"},
        ):
            self.assertEqual(self.text_for(), "Not recorded")

    def test_each_reason_has_its_words(self):
        """What is written here for a reason nobody gives any more is not read."""
        reasons = self.UserEvent._fields["no_attendance_reason"].get_values(self.env)
        event = self.UserEvent.create(
            {
                "employee_id": self.employee.id,
                "card_id": self.card.id,
                "door_id": self.new_door.id,
                "reader_id": self.new_in.id,
                "event_time": fields.Datetime.now(),
                "event_action": "1",
            }
        )
        for reason in reasons:
            event._rewrite_no_attendance(reason)
            words = self.new._screen_say_after_event(self.screen, event)["text"]
            self.assertTrue(words.startswith("Not recorded: "), reason)

    def test_a_door_that_counts_no_attendance_says_nothing(self):
        self.zone.attendance = False
        self.assertIsNone(self.text_for())

    def test_the_note_goes_before_the_attendance_which_is_recorded_all_the_same(self):
        self.note()
        self.assertEqual(self.text_for(ago=10), PARCEL)
        self.assertTrue(
            self.env["hr.attendance"].search([("employee_id", "=", self.employee.id)])
        )

    def test_a_refused_card_reads_the_refusal_when_everything_is_on(self):
        self.note()
        self.assertEqual(self.text_for(DENIED), RECEPTION)
        self.assertIsNone(self.text_for(GRANTED, card=UNKNOWN_CARD))

    def test_the_page_says_when_no_door_of_the_screen_counts(self):
        self.assertFalse(self.screen.why_silent)
        self.zone.attendance = False
        self.screen.invalidate_recordset()
        self.assertFalse(self.screen.why_silent, "the other messages come out")
        self.screen.write({"say_refusal": False, "say_note": False})
        self.assertIn("none of its doors counts attendance", self.screen.why_silent)
        self.zone.attendance = True
        self.screen.invalidate_recordset()
        self.assertFalse(self.screen.why_silent)

    def test_the_words_are_in_the_language_of_the_employee(self):
        self.env["res.lang"]._activate_lang("bg_BG")
        self.employee.lang = "bg_BG"
        asked = []
        attendance_after = type(self.screen)._attendance_after

        def note_language(screen, event):
            asked.append(screen.env.lang)
            return attendance_after(screen, event)

        with patch.object(type(self.screen), "_attendance_after", note_language):
            self.shown_for()
        self.assertEqual(asked, ["bg_BG"])

    def test_nothing_when_it_is_not_switched_on(self):
        self.screen.say_attendance = False
        self.assertIsNone(self.text_for())

    def test_nothing_is_offered_without_the_module_that_counts(self):
        with patch.object(type(self.UserEvent), "_attendance_fact", None):
            self.env.invalidate_all()
            self.assertFalse(self.screen.offers_attendance)
            self.assertIsNone(self.text_for())
        self.env.invalidate_all()
        self.assertTrue(self.screen.offers_attendance)


@tagged("post_install", "-at_install", "rfid", "rfid_conversation", "rfid_screen")
class TestWhatTheScreenIsSetToSay(AnsweredCase):
    def test_a_new_screen_says_nothing_and_its_page_says_so(self):
        self.note()
        self.screen.reader_ids = False
        for kind in ("refusal", "note", "attendance"):
            self.assertFalse(self.screen[f"say_{kind}"])
        self.assertIn("no reader is chosen", self.screen.why_silent)
        self.switch_on("refusal", "note")
        self.assertIsNone(self.text_for(DENIED))
        self.assertIsNone(self.text_for(GRANTED))
        self.assertIn("no reader is chosen", self.screen.why_silent)
        self.screen.reader_ids = self.new_in
        self.assertFalse(self.screen.why_silent)
        self.assertEqual(self.text_for(GRANTED, ago=10), PARCEL)

    def test_a_screen_with_a_reader_and_no_message_switched_on_says_so(self):
        self.note()
        self.assertIsNone(self.text_for(DENIED))
        self.assertIsNone(self.text_for(GRANTED))
        self.assertIn("no message is switched on", self.screen.why_silent)
        for kind in ("refusal", "note"):
            self.screen[f"say_{kind}"] = True
            self.assertFalse(self.screen.why_silent)
            self.screen[f"say_{kind}"] = False
        self.screen.say_attendance = True
        self.assertTrue(self.screen.why_silent, "no door here counts attendance")

    def test_a_screen_the_module_no_longer_has(self):
        self.switch_on("note")
        self.beat()
        self.assertIn("does not report this screen", self.screen.why_silent)

    def test_the_modules_are_told_that_odoo_talks_to_screens(self):
        told = self.beat(
            screens=[{"n": 1, "text": 220, "abc": ["latin"]}], json_rpc=True
        ).told
        self.assertEqual(told["screens"], 1)

    def test_with_two_doors_each_message_names_its_door(self):
        second_door = self.new_door.with_context(no_hardware_commands=True).copy(
            {"name": "Warehouse", "number": 2, "reader_ids": False}
        )
        self.new_out.door_ids = second_door
        self.switch_on("refusal", "note")
        self.assertFalse(self.screen.several_doors)
        self.assertEqual(self.text_for(DENIED), RECEPTION)
        self.screen.reader_ids = self.new_in | self.new_out
        self.assertTrue(self.screen.several_doors)
        self.assertEqual(self.text_for(DENIED, ago=10), f"New Door: {RECEPTION}")
        self.assertEqual(
            self.text_for(DENIED + 4, reader=2, ago=10), f"Warehouse: {RECEPTION}"
        )
        self.note()
        self.assertEqual(self.text_for(GRANTED), f"New Door: {PARCEL}")
        self.assertEqual(
            self.text_for(DENIED, card=UNKNOWN_CARD), f"New Door: {RECEPTION}"
        )
        # Too long: the name is made shorter, then left out; the text is whole.
        self.screen.text_max = len(f"New...: {RECEPTION}")
        self.assertEqual(self.text_for(DENIED, ago=20), f"New...: {RECEPTION}")
        self.screen.text_max = len(RECEPTION)
        self.assertEqual(self.text_for(DENIED, ago=28), RECEPTION)

    def test_two_readers_of_one_door_are_one_door(self):
        self.switch_on("refusal")
        self.screen.reader_ids = self.new_in | self.new_out
        self.assertFalse(self.screen.several_doors)
        self.assertEqual(self.text_for(DENIED), RECEPTION)

    def test_a_card_at_a_reader_that_was_not_chosen(self):
        self.switch_on("refusal")
        self.assertIsNone(self.text_for(DENIED + 4, reader=2))

    def test_for_how_long_it_stands(self):
        self.switch_on("refusal", show_s=3)
        self.assertEqual(self.shown_for(DENIED)["show_s"], 3)

    def test_the_language_of_the_person_or_of_the_company(self):
        self.switch_on("refusal")
        self.env["res.lang"]._activate_lang("bg_BG")
        self.env["res.lang"]._activate_lang("de_DE")
        self.assertEqual(self.shown_for(DENIED, ago=28)["lang"], "en")
        self.employee.user_id = self.env["res.users"].create(
            {"name": "Somebody", "login": "somebody_with_a_badge", "lang": "de_DE"}
        )
        self.assertEqual(self.shown_for(DENIED, ago=21)["lang"], "de")
        self.employee.lang = "bg_BG"
        self.assertEqual(self.shown_for(DENIED, ago=14)["lang"], "bg")
        self.assertEqual(self.shown_for(DENIED, card=UNKNOWN_CARD)["lang"], "en")
        self.new.company_id.partner_id.lang = "de_DE"
        self.assertEqual(self.shown_for(OUTSIDE_HOURS, card=UNKNOWN_CARD)["lang"], "de")

    def test_the_words_are_in_that_language(self):
        self.switch_on("refusal")
        self.env["res.lang"]._activate_lang("bg_BG")
        self.employee.lang = "bg_BG"
        asked = []
        refusal_after = type(self.screen)._refusal_after

        def note_language(screen, event):
            asked.append(screen.env.lang)
            return refusal_after(screen, event)

        with patch.object(type(self.screen), "_refusal_after", note_language):
            self.shown_for(REFUSED)
        self.assertEqual(asked, ["bg_BG"])
