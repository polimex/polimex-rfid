from odoo import api, fields, models
from odoo.fields import Domain

from .res_partner import A_NOTE_CAN_BE_LEFT


class HrRfidScreenNote(models.Model):
    _name = "hr.rfid.screen.note"
    _description = "Note for a Person on the Screen Next to a Door"
    _order = "id desc"

    employee_id = fields.Many2one(
        "hr.employee",
        index="btree_not_null",
        ondelete="cascade",
        help="The employee the note is for. It comes out when their card is accepted.",
    )
    contact_id = fields.Many2one(
        "res.partner",
        domain=A_NOTE_CAN_BE_LEFT,
        index="btree_not_null",
        ondelete="cascade",
        help="The contact the note is for, when it is not for an employee. It comes out when "
        "their card is accepted.",
    )
    company_id = fields.Many2one(
        "res.company",
        compute="_compute_company_id",
        store=True,
        precompute=True,
        required=True,
        index=True,
        help="The company of the person. For a contact of no company, the one of whoever wrote "
        "the note.",
    )
    text = fields.Char(
        required=True,
        help="What the person reads on the screen at the next passage, exactly as it is written "
        "here. Everybody at the door can read it.",
    )
    valid_until = fields.Datetime(
        help="After this moment the note does not come out any more. Empty: it waits until it "
        "is shown.",
    )
    shown_at = fields.Datetime(
        readonly=True,
        copy=False,
        help="When Odoo learned that the note stood on a screen long enough to be read.",
    )
    shown_screen_id = fields.Many2one(
        "hr.rfid.screen",
        string="Shown On",
        readonly=True,
        copy=False,
        ondelete="set null",
        help="The screen the note was shown on.",
    )
    state = fields.Selection(
        [
            ("waiting", "Waiting"),
            ("shown", "Shown"),
            ("expired", "Expired"),
        ],
        compute="_compute_state",
        search="_search_state",
        help="Waiting: it comes out at the next passage of the person. Shown: it stood on a "
        "screen. Expired: its time passed before it was shown. Computed from when it was shown "
        "and until when it is good.",
    )
    why_waiting = fields.Char(
        string="What Keeps It From the Screen",
        compute="_compute_why_waiting",
        help="Why the note would not come out as it is now. Empty when nothing is in the way. "
        "Computed from the screens that show personal notes and the cards of the person.",
    )

    _one_person = models.Constraint(
        "CHECK (num_nonnulls(employee_id, contact_id) = 1)",
        "Choose who the note is for: one employee or one contact.",
    )

    @api.depends("employee_id.company_id", "contact_id")
    def _compute_company_id(self):
        for note in self:
            person = note.employee_id or note.contact_id
            note.company_id = person.company_id or self.env.company

    @api.depends("employee_id.name", "contact_id.name")
    def _compute_display_name(self):
        """The person, never the text: the name stands where others read it."""
        for note in self:
            # sudo: the writer still sees their note after the person has moved to
            # a department they do not see. Only the name, as Odoo shows it.
            note.display_name = (note.employee_id or note.contact_id).sudo().name

    @api.depends("shown_at", "valid_until")
    def _compute_state(self):
        now = fields.Datetime.now()
        for note in self:
            if note.shown_at:
                note.state = "shown"
            elif note.valid_until and note.valid_until <= now:
                note.state = "expired"
            else:
                note.state = "waiting"

    @api.model
    def _search_state(self, operator, value):
        if operator != "in":
            return NotImplemented
        now = fields.Datetime.now()
        not_shown = Domain("shown_at", "=", False)
        by_state = {
            "shown": Domain("shown_at", "!=", False),
            "expired": not_shown & Domain("valid_until", "<=", now),
            "waiting": not_shown
            & (Domain("valid_until", "=", False) | Domain("valid_until", ">", now)),
        }
        return Domain.OR(by_state[state] for state in value if state in by_state)

    @api.depends("text", "company_id", "state", "employee_id", "contact_id")
    @api.depends_context("lang")
    def _compute_why_waiting(self):
        for note in self:
            note.why_waiting = (
                note.state == "waiting" and note._why_it_would_not_come_out()
            )

    def _why_it_would_not_come_out(self):
        self.ensure_one()
        # sudo: the module may belong to a company that shares it with this one,
        # whose screens are not seen here. Nothing about them is told.
        screens = (
            self.env["hr.rfid.screen"]
            .sudo()
            .search(
                [
                    ("announced", "=", True),
                    ("say_note", "=", True),
                    ("reader_ids", "!=", False),
                ]
            )
            .filtered(lambda screen: screen._shows_notes_of(self.company_id))
        )
        if not screens:
            return self.env._(
                "No screen shows personal notes now, so this one waits. A manager turns them "
                "on in Hardware Manager, Screens."
            )
        # sudo: whoever writes notes may not see the cards of everybody.
        person = (self.employee_id or self.contact_id).sudo()
        if person and not person.hr_rfid_card_ids.filtered("active"):
            return self.env._(
                "This person has no active card, so the note waits until they get one."
            )
        text = self.text or ""
        fits = text.encode()[: min(screens.mapped("text_max"))].decode(errors="ignore")
        if len(fits) == len(text):
            return False
        return self.env._(
            "The note is too long for a screen and will not come out there. Make it shorter by "
            "%(count)s characters.",
            count=len(text) - len(fits),
        )

    @api.model
    def _next_for(self, event, screen):
        """The oldest note that waits for the person of this passage. One that is
        too long for this screen does not hold back those after it."""
        person = (
            Domain("employee_id", "=", event.employee_id.id)
            if event.employee_id
            else Domain("contact_id", "=", event.contact_id.id)
        )
        waiting = self.search(person & Domain("state", "=", "waiting"), order="id")
        return waiting.filtered(
            lambda note: screen._shows_notes_of(note.company_id)
            and screen._has_room_for(note.text)
        )[:1]

    def write(self, vals):
        said = {"text", "employee_id", "contact_id"} & set(vals)
        if said:
            # What is on its way to a screen is the old text, or is read by the
            # old person. sudo: the messages are nobody's to write.
            changed = self.filtered(
                lambda note: any(
                    note._fields[name].convert_to_write(note[name], note)
                    != (vals[name] or False)
                    for name in said
                )
            )
            self.env["hr.rfid.screen.message"].sudo().search(
                [("note_id", "in", changed.ids), ("ended_at", "=", False)]
            ).note_id = False
        return super().write(vals)

    def _stood_on(self, screen):
        """The module said that the note was shown. The first time is the one
        that counts: the person may have passed again before the answer came."""
        self.filtered(lambda note: not note.shown_at).write(
            {"shown_at": fields.Datetime.now(), "shown_screen_id": screen.id}
        )
