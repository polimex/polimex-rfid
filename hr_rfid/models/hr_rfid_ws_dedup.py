# -*- coding: utf-8 -*-
"""Exactly-once guard for hardware events, over the websocket and over HTTP.

An event is claimed before it is handled, whichever way it came (hr.rfid.webstack
``_a_report_already_handled`` and ``_ws_on_event_batch``): one that arrives both
ways at the same moment is handled once.

The controller EEPROM FIFO delivers at-least-once: a lost ``ev_ack`` makes
the device re-send the same event (it is still at the BOS position). This
table remembers what was already processed so the re-send is acknowledged
WITHOUT creating a duplicate event record (ODOO_BUS_ARCHITECTURE.md §3.1).

The natural key includes the controller timestamp because ``bos`` is an
index in a circular buffer and gets reused after a wrap.

What a module says about itself (its own inputs and outputs) is claimed here too,
by the numbers it gives its messages (``_message_key``).
"""
from datetime import timedelta

import psycopg2

from odoo import api, fields, models
from odoo.tools import mute_logger

# Keep claims long enough to cover any realistic re-send window; the
# controller re-sends within seconds, days only accumulate on a dead link.
WS_DEDUP_RETENTION_DAYS = 7
# ev_sig of the claims written before ev_sig existed. A claim lives for
# seconds of use (a repeat comes within a minute), so they are not matched.
NO_SIGNATURE = '-'
# What fits in ev_ts: "MM.DD.YY HH:MM:SS" and the like.
EV_TS_SIZE = 20
GC_UNLINK_LIMIT = 1000


class HrRfidWsDedup(models.Model):
    _name = 'hr.rfid.ws.dedup'
    _description = 'Real-time Event Deduplication'
    _log_access = False  # hot-path table: one insert per hw event

    webstack_id = fields.Many2one(
        'hr.rfid.webstack', required=True, index=True, ondelete='cascade',
        help='The module that sent the event.')
    ctrl_id_num = fields.Integer(
        required=True,
        help='Number of the controller in the module (1 - 255) whose event this is; 0 for what the '
             'module says about itself.')
    bos = fields.Integer(
        required=True,
        help='Place of the event in the memory of the controller. The memory is '
             'reused in a circle, so the place alone does not tell events apart.')
    ev_ts = fields.Char(size=EV_TS_SIZE, required=True,
                        help='Controller date+time string of the event; for what the module says about '
                             'itself, the number of its start.')
    ev_sig = fields.Char(
        required=True, default=NO_SIGNATURE,
        help='What the event is: its code, reader, card and extra data. Two '
             'passages in the same second take the same place in the memory '
             'of the controller when the first is read and erased before the '
             'second comes; this tells them apart. "-" for a claim kept '
             'without it. For what the module says about itself: the kind of '
             'the message and its number.')
    create_date = fields.Datetime(default=fields.Datetime.now)

    _ws_dedup_key_uniq = models.Constraint(
        'UNIQUE(webstack_id, ctrl_id_num, bos, ev_ts, ev_sig)',
        'Duplicate real-time event claim.'
    )

    @api.model
    def _event_sig(self, event):
        """What the event is, beyond its place and moment (see ``ev_sig``)."""
        return '%s|%s|%s|%s' % (
            event.get('event_n'), event.get('reader'),
            event.get('card') or '', event.get('dt') or '')

    @api.model
    def _claim_key(self, event):
        """What tells one hardware report from its repeat: ``(bos, ev_ts, ev_sig)``.

        The place of the event in the controller's memory, the controller's
        own date and time of it, and what the event is. A report sent again
        carries all three unchanged. The place and the moment alone are not
        enough: once an event is erased the next one takes the same place,
        and two passages in one second would be one.

        None for a report that cannot be keyed - values the table cannot
        hold: such a report is handled every time, as it was before it could
        be told from its repeat.
        """
        try:
            bos, ev_ts = self._event_key(event)
            ev_sig = self._event_sig(event)
        except (AttributeError, TypeError, ValueError, OverflowError):
            return None
        if (len(ev_ts) > EV_TS_SIZE
                or '\x00' in ev_ts or '\x00' in ev_sig):
            return None
        return bos, ev_ts, ev_sig

    @api.model
    def _event_key(self, event):
        """The place of the event in the controller's memory and the
        controller's own date and time of it: ``(bos, ev_ts)``.

        Part of what tells a report from its repeat (``_claim_key``); the
        place alone is reused once the memory wraps or is emptied.
        """
        return (
            int(event.get('bos') or 0),
            '%s %s' % (event.get('date') or '', event.get('time') or ''),
        )

    @api.model
    def _message_key(self, kind, boot, number):
        """The key of a message the module sends about itself, not about one of
        its controllers: ``(ctrl_id_num, bos, ev_ts, ev_sig)``.

        The module numbers its messages of one kind from each start, and names
        the start by a number of its own. Controller 0 is none, so the key never
        meets one of a controller's event. The numbers are 32 bits without a sign
        and do not fit in the integer columns.
        """
        return 0, 0, str(boot), '%s|%s' % (kind, number)

    @api.model
    def _seen(self, webstack, ctrl_id_num, bos, ev_ts, ev_sig):
        """True when this event key was already processed."""
        return bool(self.sudo().search_count([
            ('webstack_id', '=', webstack.id),
            ('ctrl_id_num', '=', ctrl_id_num),
            ('bos', '=', bos),
            ('ev_ts', '=', ev_ts or ''),
            ('ev_sig', '=', ev_sig),
        ], limit=1))

    @api.model
    def _is_handled_or_claim(self, webstack, ctrl_id_num, bos, ev_ts, ev_sig):
        """True when the event was already taken; otherwise it is claimed for the
        caller, who handles it now.

        Seen first: the usual repeat is answered without a refused INSERT. Two
        at the same moment do not see each other, and the database lets only one
        of them claim the event.
        """
        key = (webstack, ctrl_id_num, bos, ev_ts, ev_sig)
        return self._seen(*key) or not self._claim(*key)

    @api.model
    def _claim(self, webstack, ctrl_id_num, bos, ev_ts, ev_sig):
        """Take an event to be processed; False when somebody already has it.

        Taken before the processing. While another transaction holds the same
        event this waits for it to end: committed, the event is done; rolled
        back, it is ours. A claim on an event that was not accepted (a
        non-200 status, the controller keeps it) is given back with
        ``_release``, so that its re-send gets processed.

        Runs in a savepoint so the unique-constraint violation of a racing
        re-send never poisons the surrounding transaction.

        Only an ``IntegrityError`` (the expected duplicate-key race) is
        swallowed as "already claimed". Any OTHER database error must
        propagate: False means "somebody has it", so the module would be told
        "accepted", would erase the event, and nobody would have recorded it.
        """
        try:
            # The refused INSERT is the expected end of a race, handled here;
            # the database logger would still print it as a failed query.
            with mute_logger('odoo.sql_db'), self.env.cr.savepoint():
                self.sudo().create({
                    'webstack_id': webstack.id,
                    'ctrl_id_num': ctrl_id_num,
                    'bos': bos,
                    'ev_ts': ev_ts or '',
                    'ev_sig': ev_sig,
                })
            return True
        except psycopg2.IntegrityError:
            return False

    @api.model
    def _release(self, webstack, ctrl_id_num, bos, ev_ts, ev_sig):
        """Give up a claim taken BEFORE the event was processed.

        For a caller that claims first, so that two reports of the same event
        arriving together cannot both be processed, and then finds the event
        was not accepted after all: its repeat must be processed.
        """
        self.sudo().search([
            ('webstack_id', '=', webstack.id),
            ('ctrl_id_num', '=', ctrl_id_num),
            ('bos', '=', bos),
            ('ev_ts', '=', ev_ts or ''),
            ('ev_sig', '=', ev_sig),
        ]).unlink()

    @api.autovacuum
    def _gc_ws_dedup(self):
        cutoff = fields.Datetime.now() - timedelta(days=WS_DEDUP_RETENTION_DAYS)
        records = self.sudo().search(
            [('create_date', '<', cutoff)], limit=GC_UNLINK_LIMIT)
        records.unlink()
        return len(records), len(records) == GC_UNLINK_LIMIT
