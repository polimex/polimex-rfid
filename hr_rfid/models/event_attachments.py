"""The files of events that are cleaned up go with them.

Old events are deleted straight in the database, a thousand at a time: there
are millions of them and the ORM would take hours. But a deletion in the
database knows nothing of the files attached to a record - the snapshot a
camera took of a passage is one (polimex_ip_cam) - so they stayed, pointing
at events that no longer existed, and nothing ever freed their place on the
disk. A site with number-plate cameras filled its disk that way.

Both halves are here: what the clean-up of events calls for the events it
has just deleted, and the sweep that finds the files left behind by clean-ups
of before.
"""

import logging

from psycopg2 import sql

from odoo.service.model import PG_CONCURRENCY_EXCEPTIONS_TO_RETRY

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
    except PG_CONCURRENCY_EXCEPTIONS_TO_RETRY:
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

    For the ones left behind before the clean-up took its files along. In
    batches: a site may have tens of thousands. Each batch starts where the
    one before it ended, so the files of living records are passed once.

    :param records: any recordset of the model (its name and table are used)
    :return: (how many went, whether there may be more) - what an
             ``@api.autovacuum`` method returns
    """
    env = records.env
    query = sql.SQL("""
        SELECT a.id
          FROM ir_attachment a
         WHERE a.res_model = %s
           AND a.id > %s
           AND a.res_id IS NOT NULL
           AND a.res_id != 0
           AND NOT EXISTS (SELECT 1 FROM {table} t WHERE t.id = a.res_id)
         ORDER BY a.id
         LIMIT %s
    """).format(table=sql.Identifier(records._table))
    removed, last_id, more = 0, 0, False
    for _batch in range(ORPHAN_BATCHES_PER_SWEEP):
        env.cr.execute(query, (records._name, last_id, ORPHANS_PER_BATCH))
        ids = [row[0] for row in env.cr.fetchall()]
        if not ids:
            more = False
            break
        env["ir.attachment"].sudo().browse(ids).unlink()
        removed += len(ids)
        last_id = ids[-1]
        more = len(ids) == ORPHANS_PER_BATCH
        if not more:
            break
    if removed:
        _logger.info(
            "Removed %d file(s) left behind by deleted %s records.",
            removed,
            records._name,
        )
    return removed, more
