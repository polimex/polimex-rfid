from odoo import api, fields, models

# Somebody who can stand at a door with a card of their own: an address is not,
# a company is not, and an employee has the notes on their own form. A VAT number
# says nothing: whoever works for themselves has one too.
A_NOTE_CAN_BE_LEFT = [
    ("type", "=", "contact"),
    ("child_ids", "not any", [("type", "=", "contact")]),
    ("employee", "=", False),
]


class ResPartner(models.Model):
    _inherit = "res.partner"

    screen_note_offered = fields.Boolean(
        string="Can Be Left a Note",
        compute="_compute_screen_note_offered",
        help="Whether a note for the screen next to a door can be left for this contact: a "
        "person who is not an employee. Not for a company with people of its own, whose notes "
        "are left for each of them. Computed from the contact, its people and its employee.",
    )

    @api.depends("type", "child_ids.type", "employee")
    def _compute_screen_note_offered(self):
        people = self.filtered_domain(A_NOTE_CAN_BE_LEFT)
        for partner in self:
            partner.screen_note_offered = partner in people
