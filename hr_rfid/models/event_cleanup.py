# Copyright 2026 Polimex Holding Ltd.
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
"""Old events are deleted, by the number of days each company keeps them.

Straight in the database, a thousand at a time: there are millions of them
and the ORM would take hours. What hangs on a deleted event - its files, its
messages, followers and activities - is only named by the event's number, so
the database does not take it along; it is removed here, as core's unlink
does it (mail.thread, mail.activity.mixin).
"""

import logging

from odoo.tools import SQL

from ..controllers.polimex import RUN_AGAIN_ERRORS
from .event_attachments import unlink_attachments_of, unlink_left_behind

_logger = logging.getLogger(__name__)

#: How many events are deleted at a time, and how many times for one company
#: in one run; the clean-up is called again while there are more.
EVENTS_PER_BATCH = 1000
BATCHES_PER_COMPANY = 20

#: What is written about a record, and the field that names its model there.
CORRESPONDENCE = (
    ("mail.message", "model"),
    ("mail.scheduled.message", "model"),
    ("mail.followers", "res_model"),
    ("mail.activity", "res_model"),
)


def delete_old_events(events, old_events):
    """Delete the events older than their company keeps them.

    The error of one company is logged and does not stop the others.

    :param events: any recordset of the model of the events
    :param old_events: function of a company and a moment that gives the
        ``SQL`` selecting ``e.id`` of the events of that company before it
    :return: (how many went, whether there may be more) - what an
             ``@api.autovacuum`` method returns
    """
    return by_company(
        events.env["res.company"]._all_that_keep_events(),
        lambda company: _delete_of_company(events, company, old_events),
        f"{events._name} records",
    )


def by_company(companies, delete_of_company, what):
    """Clean up one company after another.

    The error of one is logged and does not stop the others.

    :param companies: iterable of res.company; one of them may be empty
    :param delete_of_company: function of a company that deletes what is old
        and gives (how many went, whether there may be more)
    :param what: what is deleted, for the log
    :return: the same two for all of them
    """
    deleted, more = 0, False
    for company in companies:
        try:
            of_company, more_of_company = delete_of_company(company)
        except Exception:  # pylint: disable=broad-except
            _logger.exception(
                "The old %s of company %s could not be deleted.", what, company.id
            )
            company.env.cr.rollback()
            continue
        deleted += of_company
        more = more or more_of_company
    return deleted, more


def _delete_of_company(events, company, old_events):
    cutoff = company._events_cutoff()
    if not cutoff:
        return 0, False
    env = events.env
    deleted, more = 0, False
    try:
        for _batch in range(BATCHES_PER_COMPANY):
            env.cr.execute(
                SQL(
                    "DELETE FROM %s WHERE id IN (%s ORDER BY e.id LIMIT %s) RETURNING id",
                    SQL.identifier(events._table),
                    old_events(company, cutoff),
                    EVENTS_PER_BATCH,
                )
            )
            ids = [row[0] for row in env.cr.fetchall()]
            unlink_attachments_of(env, events._name, ids)
            unlink_correspondence_of(env, events._name, ids)
            # Every batch is saved, as core's clean-ups do.
            env["ir.cron"]._commit_progress()
            deleted += len(ids)
            more = len(ids) == EVENTS_PER_BATCH
            if not more:
                break
    finally:
        # Also when a later part fails: those before it are saved and gone.
        if deleted:
            _logger.info(
                "Deleted %d %s record(s) of company %s from before %s.",
                deleted,
                events._name,
                company.id,
                cutoff,
            )
    return deleted, more


def unlink_correspondence_of(env, model_name, record_ids):
    """Remove the messages, followers and activities of deleted records.

    One that cannot be removed does not hold the events back: it is logged and
    left to the nightly sweep (unlink_orphan_correspondence).
    """
    if not record_ids:
        return
    try:
        with env.cr.savepoint():
            for name, model_field in CORRESPONDENCE:
                env[name].sudo().with_context(active_test=False).search(
                    [(model_field, "=", model_name), ("res_id", "in", record_ids)]
                ).unlink()
    except RUN_AGAIN_ERRORS:
        raise
    except Exception:  # pylint: disable=broad-except
        _logger.exception(
            "The messages of %d deleted %s record(s) could not be removed; "
            "the nightly sweep will try again.",
            len(record_ids),
            model_name,
        )


def unlink_orphan_correspondence(records):
    """Remove what is written about records of this model that no longer exist.

    For what the clean-ups of before left behind: a message for every event.
    The parameters and the answer are those of ``unlink_left_behind``.
    """
    return unlink_left_behind(records, CORRESPONDENCE)
