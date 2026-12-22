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
            _logger.info('Voting event detected')
            open_vote_session_ids = self.env['voting.session'].search([('state', '=', 'open')])
            _logger.info('Open voting sessions: %s', open_vote_session_ids)
            open_vote_session_for_this_door = open_vote_session_ids.filtered(lambda session, door=event.door_id: door in session.participant_group_id.terminal_ids)
            _logger.info('Open voting sessions for this door: %s', open_vote_session_for_this_door)
            if open_vote_session_for_this_door and event.contact_id in open_vote_session_for_this_door.participant_group_id.participant_ids:
                workcode_id = event.workcode_id
                _logger.info('Workcode: %s', workcode_id)
                if event.event_time >= open_vote_session_for_this_door[0].start_datetime and workcode_id.user_action in ['yes', 'no', 'abstain']:
                    vote = self.env['voting.vote'].create({
                        'voting_item_id': open_vote_session_for_this_door[0].item_ids.ids[0],
                        'voting_session_id': open_vote_session_for_this_door[0].id,
                        'voter_id': event.contact_id.id,
                        'vote': workcode_id.user_action,
                        'vote_event_id': event.id,
                    })
                    _logger.info('Vote created: %s', vote)
        return events

    def re_vote_event(self):
        self.ensure_one()
        open_vote_session_ids = self.env['voting.session'].search([('state', '=', 'open')])
        open_vote_session_for_this_door = open_vote_session_ids.filtered(lambda session: self.door_id in session.participant_group_id.terminal_ids)
        if open_vote_session_for_this_door and self.contact_id in open_vote_session_for_this_door.participant_group_id.participant_ids:
            workcode_id = self.workcode_id
            if workcode_id.user_action in ['yes', 'no', 'abstain']:
                vote = self.env['voting.vote'].create({
                    'voting_item_id': open_vote_session_for_this_door[0].item_ids.ids[0],
                    'voting_session_id': open_vote_session_for_this_door[0].id,
                    'voter_id': self.contact_id.id,
                    'vote': workcode_id.user_action,
                    'vote_event_id': self.id,
                })