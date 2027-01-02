# -*- coding: utf-8 -*-
from odoo import fields, models


class ResCompany(models.Model):
    _inherit = 'res.company'

    # What happens to a stay the system had to settle itself. WHEN that
    # happens is core's own question - Settings -> Attendances -> Automatic
    # Check Out, with its tolerance, measured against the person's own
    # schedule - and it is asked in exactly one place now. This is the second
    # half of the same setting: what the company then credits the person.
    forgotten_badge_policy = fields.Selection(
        selection=[
            ('credit_schedule', 'Credit the scheduled day'),
            ('penalty', 'Credit the scheduled day, minus a penalty'),
            ('ignore', 'Count nothing for that day'),
        ],
        string="Forgotten Badge",
        default='credit_schedule',
        required=True,
        help="What to record when somebody forgets to badge out and the "
             "system has to settle the stay for them:\n\n"
             "• Credit the scheduled day: they are credited the hours their "
             "working schedule says for that day, or the Hours for a "
             "Forgotten Badge set on that schedule - never past the end of "
             "the schedule: somebody who came in late is credited to its "
             "end, not a full day counted from the hour they came.\n"
             "• Credit the scheduled day, minus a penalty: the same, less the "
             "hours set below - for companies that treat a forgotten badge as "
             "time off site.\n"
             "• Count nothing for that day: no working time at all. The stay "
             "is marked as a forgotten badge, and somebody has to enter the "
             "real hours by hand - which is the point: the person has to say "
             "why they forgot.",
    )
    forgotten_badge_penalty_hours = fields.Float(
        string="Penalty",
        default=2.0,
        help="Hours taken off the scheduled day when a badge is forgotten. "
             "Used only with the penalty option above. A day shorter than the "
             "penalty is credited nothing rather than a negative number.",
    )

    def _closes_by_tolerance(self):
        """Whether a stay here is forgotten once it outlasts the person's day.

        The other way core knows, a fixed hour at which whoever is still in is
        checked out, asks nothing about the day of the person.
        """
        self.ensure_one()
        return self.auto_check_out and self.auto_check_out_mode == 'tolerance'
