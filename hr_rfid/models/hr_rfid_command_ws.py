# -*- coding: utf-8 -*-
"""Real-time delivery of ``hr.rfid.command`` over the websocket channel.

The command QUEUE stays exactly what it is today (Wait/Process + retries,
delivered in the HTTP response whenever the module polls) - the bus is a
TRANSPORT, never the persistent copy (ODOO_BUS_ARCHITECTURE.md §3.2).
This file only adds the low-latency path:

- a command created while its module is real-time online is published
  immediately (seconds instead of the next poll);
- a re-publish cron covers lost bus messages for connected modules;
- everything else (offline modules, disabled channel, legacy firmware)
  keeps flowing through ``check_for_unsent_cmd`` untouched.
"""
import logging
from contextlib import contextmanager
from datetime import timedelta

from odoo import api, fields, models
from ..controllers.polimex import (
    CMD_ANSWER_TIMEOUT_S, CMD_MAX_RETRIES, RUN_AGAIN_ERRORS,
)

_logger = logging.getLogger(__name__)

# How long a published command may stay unanswered before the cron
# re-publishes it (ARCHITECTURE §10.1 proposal), and how often. One patience
# and one limit for both deliveries: they are the classic path's own numbers
# (controllers/polimex.py), under the names this channel knows them by.
WS_CMD_REPUBLISH_TIMEOUT_S = CMD_ANSWER_TIMEOUT_S
WS_CMD_MAX_RETRIES = CMD_MAX_RETRIES


class HrRfidCommandWs(models.Model):
    _inherit = 'hr.rfid.command'

    @api.model_create_multi
    def create(self, vals_list):
        commands = super().create(vals_list)
        if self.env.context.get('ws_no_publish'):
            # the event-batch path carries the spawned command INLINE in the
            # ev_ack (SPEC §6.3) - a parallel publish would only duplicate it
            return commands
        # One-command-in-flight (owner rule): something goes out at once ONLY
        # when nothing is outstanding on the module (the device stages at most
        # 4 commands, e=24 NO_QUADRANT on overflow, INTEROP 2026-07-13), and it
        # is the OLDEST that waits, not the one just made: an earlier "give"
        # must not follow the "take away" asked after it. Best-effort: a
        # command that could not be published stays Wait for the classic
        # delivery (F6).
        for webstack in commands.filtered(lambda c: c.status == 'Wait').webstack_id:
            webstack._ws_publish_next_command()
        return commands

    @contextmanager
    def _or_at_the_next_minute(self, webstack):
        """What is done for one module, given up when the module itself writes
        the same rows meanwhile: the others do not wait for it."""
        try:
            with self.env.cr.savepoint():
                yield
        except RUN_AGAIN_ERRORS:
            _logger.info('The queue of module %s waits for the next minute.', webstack.serial)

    @api.model
    def _ws_republish_cron(self):
        """Re-publish commands stuck in Process on real-time-online modules.

        Covers a lost ``hr_rfid.cmd`` bus message or a device that dropped
        between the publish and its response. Shares the retries counter and
        the 5-attempt limit with the HTTP retry path; a module that fell
        back to HTTP is skipped here (its next poll retries via
        ``check_for_unsent_cmd`` as always).
        """
        # The scheduler's minute is also when a door opened from the screen
        # that never went out is given up, whichever way its module talks.
        self._close_past_their_moment()
        cutoff = fields.Datetime.now() - timedelta(seconds=WS_CMD_REPUBLISH_TIMEOUT_S)
        commands = self.sudo().search([
            ('status', '=', 'Process'),
            ('write_date', '<', cutoff),
            ('webstack_id.ws_enabled', '=', True),
        ])
        for command in commands:
            webstack = command.webstack_id
            if not webstack.ws_online:
                continue
            if not command._may_be_sent_again():
                # Permanent delivery failure - persist it AND surface it to
                # the operator (a silently dying command is invisible until
                # someone opens the command list): the reason goes on the
                # command and, unless it was routine upkeep, into the
                # controller's log (_close_unanswered).
                _logger.warning(
                    'Real-time delivery of command %s (%s) to module %s '
                    'gave up after %d attempts; marked Failure.',
                    command.id, command.cmd, webstack.serial, command.retries)
                with self._or_at_the_next_minute(webstack):
                    command._close_unanswered()
                    # The slot is free again. Without this the commands queued
                    # behind it would wait for an answer that is never coming -
                    # only an answer, a new command or a reconnect starts the
                    # next one.
                    webstack._ws_publish_next_command()
                continue
            # Count the attempt OUTSIDE the publish savepoint so a command that
            # keeps failing still climbs toward the give-up limit (otherwise a
            # poison command rolls back its own retries and starves the whole
            # cron forever - F5). The publish + its status flip are atomic per
            # command; one failure never aborts the others.
            to_be_sent = False
            with self._or_at_the_next_minute(webstack):
                command.retries += 1
                to_be_sent = not command._gives_way_to_an_emergency()
                if not to_be_sent:
                    webstack._ws_publish_next_command()
            if not to_be_sent:
                continue
            try:
                with self.env.cr.savepoint():
                    if not webstack._ws_publish_command(command):
                        # Nothing went out: that is not an attempt.
                        command.retries -= 1
            except Exception:
                _logger.warning(
                    'WS: re-publish of command %s (%s) did not go through for '
                    'module %s (attempt %d); will retry next cron.',
                    command.id, command.cmd, webstack.serial, command.retries,
                    exc_info=True)
        # The queue of a module whose line was taken has rested long enough:
        # nothing else would start it again, no answer is on its way.
        for webstack in self.env['hr.rfid.webstack'].sudo().search([
            ('ws_enabled', '=', True),
            ('line_taken_until', '<=', fields.Datetime.now()),
        ]):
            with self._or_at_the_next_minute(webstack):
                webstack._ws_publish_next_command()
        # Last: noted before it, a command would not be taken for a stuck one
        # above, and would be handed over again a minute later.
        self._tell_of_emergencies_that_wait()
