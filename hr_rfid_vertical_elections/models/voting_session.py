from odoo import fields, models, api
from odoo.exceptions import ValidationError

import logging
_logger = logging.getLogger(__name__)


class VotingSession(models.Model):
    _name = 'voting.session'
    _description = 'Voting Session'
    # The AI connector may find voting sessions by their name.
    _mcp_search_by_name = True
    _inherit = ['mail.thread', 'mail.activity.mixin']

    name = fields.Char(
        string='Name of the voting Session',
        required=True,
        help="Public title of the session shown on the kiosk header and in audit reports (e.g. '2026 Annual General Meeting').",
    )
    description = fields.Text(
        help="Optional notes about the session. Printed in the report with the result, not shown on the screen in the hall.",
    )
    company_id = fields.Many2one(
        comodel_name="res.company",
        string="Company",
        default=lambda self: self.env.company,
        help="Company that owns the session. Sessions are isolated per company; users only see sessions of their allowed companies.",
    )
    planned_date = fields.Date(
        string='Planned Vote Date',
        required=True,
        default=fields.Date.context_today,
        copy=False,
        tracking=True,
        help="Calendar date the session is planned for. Used by filters and the calendar view; the actual start/end timestamps below are filled in when the session opens.",
    )
    start_datetime = fields.Datetime(
        copy=False,
        tracking=True,
        help="Timestamp the session was actually opened. Set automatically when an admin clicks Open Session.",
    )
    end_datetime = fields.Datetime(
        copy=False,
        tracking=True,
        help="Timestamp the session was closed. Set automatically when an admin clicks Close Session.",
    )
    state = fields.Selection(
        [
            ('draft', 'Draft'),
            ('open', 'Open'),
            ('closed', 'Closed'),
            ('revoted', 're-Voted'),
        ],
        default='draft', required=True, copy=False, tracking=True,
        help="Lifecycle of the session — Draft: not yet open, voters cannot cast ballots. Open: kiosk is accepting votes. Closed: results frozen. Re-Voted: this session was superseded by a new one (the kiosk shows the new one instead).",
    )
    new_session_id = fields.Many2one(
        comodel_name='voting.session',
        string='New Session',
        readonly=True,
        copy=False,
        help="If this session was re-voted, this is the replacement session that carries the new ballots. Set automatically by the Re-Vote button.",
    )
    old_session_id = fields.Many2one(
        comodel_name='voting.session',
        string='Old Session',
        readonly=True,
        copy=False,
        help="If this session is itself a re-vote, this links back to the original session whose results were superseded.",
    )
    participant_group_id = fields.Many2one(
        comodel_name='voting.participants',
        string='Participant Group',
        required=True,
        help="The participants list defining who can vote in this session. The same group can be reused across multiple sessions.",
    )
    item_ids = fields.Many2many(
        comodel_name='voting.item',
        string='Voting Items',
        required=True,
        help="What is voted for in this session. The votes are counted for the first one of the list; for another question create another session.",
    )
    display_id = fields.Many2one(
        comodel_name='voting.display',
        string='Display',
        required=True,
        help="The kiosk display that hosts this session. Only one session at a time may be Open for a given display — the framework enforces this on save.",
    )
    voting_time = fields.Integer(
        string='Voting Time',
        help='Time in seconds for voting',
        default=30,
    )
    vote_results_time = fields.Integer(
        string='Vote Results Time',
        help='Time in seconds for showing the vote results',
        default=60,
    )

    vote_ids = fields.One2many(
        comodel_name='voting.vote',
        inverse_name='voting_session_id',
        string='Votes',
        help="The votes cast in this session: who voted, for what and how. The voting is not secret.",
    )
    vote_yes = fields.Integer(
        string='Yes',
        compute='_compute_votes',
        help="Live count of Yes ballots in this session.",
    )
    vote_no = fields.Integer(
        string='No',
        compute='_compute_votes',
        help="Live count of No ballots in this session.",
    )
    vote_abstain = fields.Integer(
        string='Abstain',
        compute='_compute_votes',
        help="Live count of Abstain ballots in this session.",
    )
    vote_total = fields.Integer(
        string='All Votes',
        compute='_compute_votes',
        help="Total number of ballots cast in this session (Yes + No + Abstain).",
    )
    final_vote = fields.Selection(
        [
            ('yes', 'Yes'),
            ('no', 'No'),
            ('no_vote', 'No votes cast'),
        ],
        default='no_vote', copy=False, compute='_compute_votes',
        help="Aggregate outcome computed from the running tally. Yes if Yes > No; No otherwise; No votes cast if nobody voted.",
    )

    def action_vote_result_send(self):
        """ Opens a wizard to compose an email, with relevant mail template loaded by default """
        self.ensure_one()
        lang = self.env.context.get('lang')
        mail_template = self.env.ref('hr_rfid_vertical_elections.mail_template_send_vote_result', raise_if_not_found=True)
        if mail_template and mail_template.lang:
            lang = mail_template._render_lang(self.ids)[self.id]
        ctx = {
            'default_model': 'sale.order',
            'default_res_ids': self.ids,
            'default_template_id': mail_template.id if mail_template else None,
            'default_composition_mode': 'comment',
            'mark_so_as_sent': True,
            'default_email_layout_xmlid': 'mail.mail_notification_layout_with_responsible_signature',
            'proforma': self.env.context.get('proforma', False),
            'force_email': True,
            'model_description': self.with_context(lang=lang).type_name,
        }
        return {
            'type': 'ir.actions.act_window',
            'view_mode': 'form',
            'res_model': 'mail.compose.message',
            'views': [(False, 'form')],
            'view_id': False,
            'target': 'new',
            'context': ctx,
        }

    @api.constrains('state', 'display_id')
    def _check_display_state(self):
        for session in self:
            if session.state == 'open':
                open_sessions = self.search([
                    ('display_id', '=', session.display_id.id),
                    ('state', '=', 'open'),
                    ('id', '!=', session.id)
                ])
                if open_sessions:
                    raise ValidationError(self.env._('Only one session can be open for a given display at a time.'))

    @api.depends('vote_ids')
    def _compute_votes(self):
        for session in self:
            session.vote_yes = len(session.vote_ids.filtered(lambda vote: vote.vote == 'yes'))
            session.vote_no = len(session.vote_ids.filtered(lambda vote: vote.vote == 'no'))
            session.vote_abstain = len(session.vote_ids.filtered(lambda vote: vote.vote == 'abstain'))
            session.vote_total = len(session.vote_ids)
            if session.vote_total == 0:
                session.final_vote = 'no_vote'
            else:
                session.final_vote = 'yes' if session.vote_yes > session.vote_no else 'no'
            if session.state in ['open', 'closed']:
                session.display_id._notify_display_view("voting", session)

    def open_votes_action(self):
        return {
            'type': 'ir.actions.act_window',
            'name': 'Votes',
            'res_model': 'voting.vote',
            'view_mode': 'list,form',
            'domain': [('voting_session_id', '=', self.id)],
            'context': {'default_voting_session_id': self.id},
        }

    def button_open_voting_session(self):
        self.write({
            'state': 'open',
            'start_datetime': fields.Datetime.now()
        })

    def button_close_voting_session(self):
        self.write({
            'state': 'closed',
            'end_datetime': fields.Datetime.now()
        })

    def notify_voting_session_state(self):
        for session in self:
            session.display_id._notify_display_view("change_state", sessions=[session])

    def button_re_voting_session(self):
        revoute_id = self.copy(default={'state': 'draft', 'old_session_id': self.id})
        self.write({
            'state': 'revoted',
            'new_session_id': revoute_id.id,
        })
        return {
            'type': 'ir.actions.act_window',
            'res_model': self._name,
            'view_mode': 'form',
            'res_id': revoute_id.id,
            'target': 'current',
        }

    def write(self, vals):
        # Log vals in _logger.info
        if 'state' in vals and vals['state'] == 'draft':
            vals['start_datetime'] = False
            vals['end_datetime'] = False
        if vals.get('state') == 'closed':
            # One nobody voted in can be held again; the others keep their outcome.
            nobody_voted = self.filtered(lambda session: not session.vote_ids)
            if nobody_voted and nobody_voted != self:
                return nobody_voted.write(dict(vals)) and (self - nobody_voted).write(dict(vals))
            if nobody_voted:
                vals['state'] = 'draft'
        shown_on = self.display_id
        result = super(VotingSession, self).write(vals)
        for display in shown_on - self.display_id:
            # Moved to another screen: this one must not go on with it.
            display._notify_display_view("reload")
        reload_fields = {'final_vote', 'vote_yes', 'vote_no', 'vote_total', 'vote_abstain'}
        if 'state' in vals:
            for session in self:
                session.notify_voting_session_state()
        elif not reload_fields.intersection(vals):
            for session in self:
                session.display_id._notify_display_view("reload")
        return result

    def unlink(self):
        shown_on = self.display_id
        result = super().unlink()
        for display in shown_on:
            display._notify_display_view("reload")
        return result

    @api.model_create_multi
    def create(self, vals_list):
        sessions = super().create(vals_list)
        for session in sessions:
            session.display_id._notify_display_view("reload")
        return sessions