from odoo import fields, models, api

import logging
_logger = logging.getLogger(__name__)

class HrRfidUserEvent(models.Model):
    _name = 'hr.rfid.event.user'
    _inherit = 'hr.rfid.event.user'

    @api.model_create_multi
    def create(self, vals_list):
        events = super().create(vals_list)
        # The controllers report as the system. A passage added by hand is a vote
        # only when the person who adds it may vote for others.
        if not self.env['voting.vote'].has_access('create'):
            return events
        for event in events.filtered(lambda event: event.event_action == '1'):
            event._cast_vote()
        return events

    def _cast_vote(self, before_the_opening=False):
        """The vote this passage stands for, if it stands for one.

        A passage that is no vote is no fault: it must be recorded like any
        other, so nothing here may refuse it.

        :param before_the_opening: count one made before the session was opened
        """
        self.ensure_one()
        votes = self.env['voting.vote']
        answer = self.workcode_id.user_action
        if answer not in ('yes', 'no', 'abstain'):
            return votes
        # sudo: who the employee is as a contact, for a card given to the employee.
        voter = self.contact_id or self.employee_id.sudo().work_contact_id
        asked = self.env['voting.session'].search([('start_datetime', '!=', False)]).filtered(
            lambda session: self.door_id in session.participant_group_id.terminal_ids
            and voter in session.participant_group_id.participant_ids
        ).sorted('start_datetime', reverse=True)
        nothing_to_vote_for = asked.filtered(lambda session: session.state == 'open' and not session.item_ids)
        if nothing_to_vote_for:
            _logger.warning('Voting sessions %s have nothing to vote for and take no votes.', nothing_to_vote_for.ids)
        asked -= nothing_to_vote_for
        # Two votings at one terminal: the vote is for the one opened last before
        # it. It never moves to the other, that would answer another question,
        # also when it is reported after that one was closed.
        session = asked.filtered(
            lambda session: session.start_datetime <= self.event_time
            and (session.state == 'open' or session.end_datetime and self.event_time <= session.end_datetime))[:1]
        if not session and before_the_opening:
            session = asked.filtered(lambda session: session.state == 'open')[:1]
        if session.state != 'open':
            _logger.info('Event %s is no vote: no session was open for this person at this terminal, or it is '
                         'closed already.', self.id)
            return votes
        if voter in session.vote_ids.voter_id:
            _logger.info('Event %s is a second vote in session %s, the first one stands.', self.id, session.id)
            return votes
        return votes.create({
            'voting_item_id': session.item_ids[0].id,
            'voting_session_id': session.id,
            'voter_id': voter.id,
            'vote': answer,
            'vote_event_id': self.id,
        })

    def re_vote_event(self):
        """Count a passage that was recorded before it could be a vote."""
        self.ensure_one()
        return self._cast_vote(before_the_opening=True)
