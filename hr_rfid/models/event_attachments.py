"""The files of events that are cleaned up go with them.

Old events are deleted straight in the database, a thousand at a time: there
are millions of them and the ORM would take hours. But a deletion in the
database knows nothing of the files attached to a record - the snapshot a
camera took of a passage is one (polimex_ip_cam) - so they stayed, pointing
at events that no longer existed, and nothing ever freed their place on the
disk. A site with number-plate cameras filled its disk that way.

Both halves are here: what the clean-up of events calls for the events it
has just deleted, and the sweep that finds the files left behind by clean-ups
of before. The same sweep (unlink_left_behind) takes the messages, followers
and activities of deleted events, for event_cleanup.
"""

import logging

from odoo.tools import SQL

from ..controllers.polimex import RUN_AGAIN_ERRORS

_logger = logging.getLogger(__name__)

#: How many left-behind files are removed at a time, and how many times in
#: one sweep; the sweep is called again while there are more.
ORPHANS_PER_BATCH = 1000
ORPHAN_BATCHES_PER_SWEEP = 20


def unlink_attachments_of(env, model_name, record_ids):
    """Remove the files attached to records that were deleted in the database.

    Through the ORM, so that the files themselves are marked and core's own
    clean-up takes them off the disk (ir.attachment.unlink, _gc_file_store).

    A file that cannot be removed does not hold the events back: it is logged
    and left to the sweep below.

    :param record_ids: ids of the deleted records of ``model_name``
    :return: how many attachments went
    """
    if not record_ids:
        return 0
    # res_field in the domain: without it the search leaves out the files of
    # fields (a snapshot), which are the ones this is about.
    attachments = (
        env["ir.attachment"]
        .sudo()
        .search(
            [
                ("res_model", "=", model_name),
                ("res_id", "in", list(record_ids)),
                "|",
                ("res_field", "=", False),
                ("res_field", "!=", False),
            ]
        )
    )
    try:
        with env.cr.savepoint():
            attachments.unlink()
    except RUN_AGAIN_ERRORS:
        raise
    except Exception:  # pylint: disable=broad-except
        _logger.exception(
            "The files of %d deleted %s record(s) could not be removed; "
            "the nightly sweep will try again.",
            len(record_ids),
            model_name,
        )
        return 0
    return len(attachments)


def unlink_orphan_attachments(records):
    """Remove files attached to records of this model that no longer exist.

    For the ones left behind before the clean-up took its files along. The
    parameters and the answer are those of :func:`unlink_left_behind`.
    """
    return unlink_left_behind(records, (("ir.attachment", "res_model"),))


def unlink_left_behind(records, kinds):
    """Remove what belongs to records of this model that no longer exist.

    In batches, each saved at once as core's clean-ups do: a site may have
    tens of thousands. Each batch starts where the one before it ended, so
    what belongs to living records is passed once, and what cannot be removed
    is passed as well.

    :param records: any recordset of the model (its name and table are used)
    :param kinds: pairs of a model and its field that names the model of the
        record it belongs to; the number of the record is in its ``res_id``
    :return: (how many went, whether there may be more) - what an
             ``@api.autovacuum`` method returns
    """
    removed, more = 0, False
    for name, model_field in kinds:
        of_kind, more_of_kind = _unlink_left_behind_of_kind(records, name, model_field)
        removed += of_kind
        more = more or more_of_kind
    return removed, more


def _unlink_left_behind_of_kind(records, name, model_field):
    env = records.env
    LeftBehind = env[name].sudo()

    def left_behind_after(last_id):
        env.cr.execute(
            SQL(
                """
                SELECT l.id
                  FROM %s l
                 WHERE l.%s = %s
                   AND l.id > %s
                   AND l.res_id != 0
                   AND NOT EXISTS (SELECT 1 FROM %s t WHERE t.id = l.res_id)
                 ORDER BY l.id
                 LIMIT %s
                """,
                SQL.identifier(LeftBehind._table),
                SQL.identifier(model_field),
                records._name,
                last_id,
                SQL.identifier(records._table),
                ORPHANS_PER_BATCH,
            )
        )
        return [row[0] for row in env.cr.fetchall()]

    return unlink_in_batches(
        LeftBehind,
        left_behind_after,
        ORPHANS_PER_BATCH,
        ORPHAN_BATCHES_PER_SWEEP,
        f"{LeftBehind._description} left behind by deleted {records._name} records",
    )


def unlink_in_batches(records, ids_after, per_batch, batches, what):
    """Remove many records through the ORM, a part at a time, each part saved.

    What cannot be removed does not hold the others back: it is passed over
    and named in the log at the end. What went is in the log also when a later
    part fails: the parts before it are saved and gone.

    :param records: any recordset of their model, with the rights to use
    :param ids_after: function of an id that gives the next ``per_batch`` ids
        after it, in order
    :param batches: how many parts at most in one call
    :param what: what they are, for the log
    :return: (how many went, whether there may be more). Called again it
             begins from the start: with nothing removed it would only meet
             the same ones, so then there are no more.
    """
    removed, last_id, more, refused = 0, 0, False, []
    try:
        for _batch in range(batches):
            ids = ids_after(last_id)
            if ids:
                gone = _unlink_what_can_go(records.browse(ids), refused)
                records.env["ir.cron"]._commit_progress()
                removed += gone
                last_id = ids[-1]
            more = len(ids) == per_batch
            if not more:
                break
    finally:
        if removed:
            _logger.info("Removed %d %s.", removed, what)
        if refused:
            _logger.error("%d %s could not be removed: %s", len(refused), what, refused)
    return removed, bool(more and removed)


def _unlink_what_can_go(records, refused):
    """Remove these records; when that fails, one half and then the other,
    until what cannot go is alone. It stays; why is logged for the first one,
    so that one cause for all of them does not fill the log.

    :param refused: list the ids of those that stay are added to
    :return: how many went
    """
    try:
        with records.env.cr.savepoint():
            records.unlink()
    except RUN_AGAIN_ERRORS:
        raise
    except Exception:  # pylint: disable=broad-except
        if len(records) == 1:
            if not refused:
                _logger.exception("%s could not be removed.", records)
            refused.append(records.id)
            return 0
        half = len(records) // 2
        return _unlink_what_can_go(records[:half], refused) + _unlink_what_can_go(
            records[half:], refused
        )
    return len(records)
