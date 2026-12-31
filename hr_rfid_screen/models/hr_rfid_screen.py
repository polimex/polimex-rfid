from odoo import api, fields, models
from odoo.exceptions import ValidationError
from odoo.tools import get_lang

from odoo.addons.hr_rfid.models.hr_rfid_screen import SHOW_MAX_S, SHOW_MIN_S

#: The longest text a screen takes in Cyrillic (110 letters) is read in this
#: time: 12 letters a second (contract with the module, SCREEN_FROM_ODOO).
SHOW_DEFAULT_S = 10
PASSAGE = "1"
OUTSIDE_HOURS, PASSED_TWICE, OTHER_DOOR_OPEN = "3", "4", "16"
READER_OUT = "1"
#: The events in which a controller refuses a card nobody here knows: wrong card,
#: outside the hours or passed twice at each of its four readers, a zone not armed
#: or not disarmed, and a controller that asks Odoo. Any other says nothing.
UNKNOWN_CARD_REFUSED = tuple("4 5 6 8 9 10 12 13 14 16 17 18 32 33 64".split())
#: A card taken out of a hotel reader; at a door controller it is a refusal.
HOTEL_CARD_TAKEN_OUT = "9"


class HrRfidScreen(models.Model):
    _inherit = "hr.rfid.screen"

    say_refusal = fields.Boolean(
        string="Why a Card Was Refused",
        help="Whoever is refused at the readers of this screen reads why: outside the allowed "
        "hours, already inside, another door is open. In any other case the screen sends "
        "them to the reception.",
    )
    say_note = fields.Boolean(
        string="Notes for a Person",
        help="A note written for an employee or a contact comes out here when their card is "
        "accepted. Everybody at the door can read it.",
    )
    say_attendance = fields.Boolean(
        string="Attendance Recorded",
        help="The employee reads that the entry or the exit was recorded, and when, or why it "
        "was not. Only at doors that count attendance.",
    )
    show_s = fields.Integer(
        string="Seconds on the Screen",
        default=SHOW_DEFAULT_S,
        required=True,
        help="For how many seconds a message stands on the screen, 3 to 60. The next message "
        "may take its place sooner.",
    )
    offers_attendance = fields.Boolean(
        compute="_compute_offers_attendance",
        help="Attendance is counted by the passages on this system, so the screen can say what "
        "was recorded. Computed from the installed applications.",
    )
    several_doors = fields.Boolean(
        compute="_compute_several_doors",
        help="The chosen readers are at more than one door, so each message begins with the "
        "name of its door. Computed from the chosen readers.",
    )
    why_silent = fields.Char(
        string="Why Nothing Is Sent",
        compute="_compute_why_silent",
        help="What is missing for Odoo to send messages to this screen. Empty when nothing is "
        "missing. Computed from the settings of the screen.",
    )

    def _compute_offers_attendance(self):
        # Asked for by its name, and with no empty answer of our own: the module
        # that counts attendance is not one of ours to depend on, and it may be
        # loaded before this one or after it.
        fact = getattr(self.env["hr.rfid.event.user"], "_attendance_fact", None)
        self.offers_attendance = bool(fact)

    @api.depends("reader_ids.door_ids")
    def _compute_several_doors(self):
        for screen in self:
            screen.several_doors = len(screen.reader_ids.door_ids) > 1

    @api.depends(
        "reader_ids",
        "announced",
        "say_refusal",
        "say_note",
        "say_attendance",
        "offers_attendance",
    )
    @api.depends_context("lang")
    def _compute_why_silent(self):
        for screen in self:
            screen.why_silent = screen._what_is_missing()

    def _what_is_missing(self):
        self.ensure_one()
        if not self.reader_ids:
            return self.env._(
                "Nothing is sent to this screen: no reader is chosen. Choose the readers it "
                "stands next to, then the messages it shows."
            )
        attendance = self.say_attendance and self.offers_attendance
        if not (self.say_refusal or self.say_note or attendance):
            return self.env._(
                "Nothing is sent to this screen: no message is switched on. Switch on at least "
                "one below."
            )
        if (
            attendance
            and not (self.say_refusal or self.say_note)
            and not self.reader_ids.door_ids._that_count_attendance()
        ):
            return self.env._(
                "Nothing is sent to this screen: none of its doors counts attendance. Choose "
                "a reader of a door that does, or switch on another message."
            )
        if not self.announced:
            return self.env._(
                "Nothing is sent to this screen: the module does not report this screen now. "
                "Check whether it is connected to the module."
            )
        return False

    @api.constrains("show_s")
    def _check_show_s(self):
        for screen in self:
            if not SHOW_MIN_S <= screen.show_s <= SHOW_MAX_S:
                raise ValidationError(
                    self.env._(
                        "A message can stand on the screen from %(least)s to %(most)s seconds. "
                        "Change the seconds.",
                        least=SHOW_MIN_S,
                        most=SHOW_MAX_S,
                    )
                )

    # ------------------------------------------------------------------
    # What is said after a card
    # ------------------------------------------------------------------
    def _say_after(self, event):
        """The one message this event brings: a refusal, else a note for the
        person, else what was recorded as attendance.

        :param event: one ``hr.rfid.event.user``, or one ``hr.rfid.event.system``
            about a card nobody here knows
        :return: the arguments of ``_say``, or None
        """
        self.ensure_one()
        screen = self._in_the_language_for(event)
        about, note = "refusal", self.env["hr.rfid.screen.note"].sudo()
        text = screen._refusal_after(event)
        if text and not self.say_refusal:
            return None
        if not text and event._name == "hr.rfid.event.user":
            if self.say_note and event.event_action == PASSAGE:
                note = note._next_for(event, self)
            if note:
                about, text = "note", note.text
            elif self.say_attendance:
                about, text = "attendance", screen._attendance_after(event)
        if not text:
            return None
        return {
            "kind": about,
            "text": screen._with_the_door(text, event.door_id),
            "show_s": self.show_s,
            "lang": screen.env.lang,
            "until": note.valid_until
            and min(note.valid_until, self._good_until(event.event_time)),
            "values": {"about": about, "note_id": note.id},
        }

    def _in_the_language_for(self, event):
        """This screen in the language of the person, else in the one of the
        company of the module."""
        person = self.env["res.partner"]
        if event._name == "hr.rfid.event.user":
            person = event.employee_id or event.contact_id
        lang = person.lang or (person._name == "hr.employee" and person.user_id.lang)
        company = self.webstack_id.company_id or self.env.company
        code = get_lang(self.env, lang or company.partner_id.lang).code
        return self.with_context(lang=code)

    def _refusal_after(self, event):
        """Why the card was refused, or False when it was not."""
        ask = self.env._("Please ask at the reception")
        if event._name == "hr.rfid.event.system":
            taken_out = (
                event.event_action == HOTEL_CARD_TAKEN_OUT
                and event.controller_id._is_hotel_ctrl()
            )
            refused = event.event_action in UNKNOWN_CARD_REFUSED
            return ask if refused and not taken_out else False
        if not event.is_denied:
            return False
        if event.event_action == OUTSIDE_HOURS:
            return self.env._("Outside the allowed hours")
        if event.event_action == OTHER_DOOR_OPEN:
            return self.env._("Wait for the other door")
        if event.event_action == PASSED_TWICE:
            if event.reader_id.reader_type == READER_OUT:
                return self.env._("You are already outside")
            return self.env._("You are already inside")
        return ask

    def _attendance_after(self, event):
        """What was recorded for the employee, or False at a door that counts no
        attendance. See ``_attendance_fact`` of hr_attendance_multi_rfid."""
        fact = self.offers_attendance and event._attendance_fact()
        if not fact:
            return False
        if fact["recorded"]:
            employee = event.employee_id.with_context(tz=event.employee_id._local_tz())
            moment = fields.Datetime.context_timestamp(employee, event.event_time)
            clock = moment.strftime("%H:%M")
            if fact["recorded"] == "in":
                return self.env._("Entry recorded %(time)s", time=clock)
            return self.env._("Exit recorded %(time)s", time=clock)
        return {
            "already_inside": self.env._("Not recorded: you are already inside"),
            "nothing_to_close": self.env._(
                "Not recorded: there is no entry before this exit"
            ),
            "not_tracked_here": self.env._(
                "Not recorded: your attendance is not counted at this door"
            ),
            "manual_record": self.env._(
                "Not recorded: this time is already entered by hand"
            ),
            "superseded": self.env._(
                "Not recorded: your later entry was recorded instead"
            ),
            "direction_unknown": self.env._(
                "Not recorded: it is not clear whether this is an entry or an exit"
            ),
        }.get(fact["why_not"], self.env._("Not recorded"))

    def _with_the_door(self, text, door):
        """The text with the name of the door in front, when the screen serves
        several. The name gives way when both are too long."""
        if not (self.several_doors and door):
            return text
        return self._text_that_fits(
            lambda name: f"{name}: {text}" if name else text, door.name
        )

    def _has_room_for(self, text):
        """Whether the screen can show the text whole: it is never cut."""
        self.ensure_one()
        return len(text.encode()) <= self.text_max

    def _shows_notes_of(self, company):
        """Whether the module of this screen works for the company: the one it
        belongs to or one it is shared with. It knows only their cards."""
        self.ensure_one()
        return company in self.webstack_id._companies_served()


class HrRfidScreenMessage(models.Model):
    _inherit = "hr.rfid.screen.message"

    about = fields.Selection(
        [
            ("refusal", "Refused Card"),
            ("note", "Note for a Person"),
            ("attendance", "Attendance"),
        ],
        readonly=True,
        help="What the message was about: why a card was refused, a note somebody wrote for the "
        "person, or what was recorded as attendance.",
    )
    note_id = fields.Many2one(
        "hr.rfid.screen.note",
        string="Personal Note",
        readonly=True,
        index="btree_not_null",
        ondelete="set null",
        groups="hr_rfid.hr_rfid_group_officer",
        help="The note this message carried to the screen. The note is marked as shown when the "
        "module says that the message was.",
    )

    def _on_ended(self):
        result = super()._on_ended()
        if self.state == "shown":
            # sudo: the module reports it, on behalf of nobody.
            self.sudo().note_id._stood_on(self.screen_id)
        return result
