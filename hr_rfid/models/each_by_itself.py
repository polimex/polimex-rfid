# Copyright 2026 Polimex Holding Ltd.
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
"""What the clock changes, one record at a time.

The check of every minute switches cards and accesses on and off by their
dates, and moves the access of those whose department changed. A card that cannot be switched must cost that card alone: with all of
them in one go, one refused card kept the ended access of everybody else
working.
"""

import logging

from odoo.exceptions import UserError
from odoo.tools.mail import html2plaintext, plaintext2html

from ..controllers.polimex import RUN_AGAIN_ERRORS

_logger = logging.getLogger(__name__)


def _start_or_end_refused(record, name, refusal):
    return record.env._(
        "The start or the end of %(name)s has come, but it was refused: "
        "%(reason)s\nIt is tried again every minute.",
        name=name,
        reason=refusal,
    )


def _last_saved(record):
    return record.write_date


def each_by_itself(
    records, due, change, told_on, wording=_start_or_end_refused, since=_last_saved
):
    """Call ``change`` with every record that is due, each by itself.

    The one that fails is logged, the others go on, and the next run finds it
    again. In the scheduled run each record is saved at once, as core's crons
    do (account.move._autopost_draft_entries); hence the second look whether it
    is still due - somebody may have changed it since.

    :param records: what may have to be changed
    :param due: function that leaves of a recordset what is to be changed now
    :param change: function called with one record
    :param told_on: function that gives, for a record, the document in whose
        history a refusal is written and the name of what was refused
    :param wording: function that gives the text of a refusal, for the record
        in the language of its company, the name and the reason
    :param since: function that gives the moment after which the same refusal
        of the record is not told again
    """
    env = records.env
    from_cron = bool(env.context.get("cron_id"))
    for record in due(records):
        document = name = None
        try:
            with env.cr.savepoint():
                if not record.try_lock_for_update():
                    # Somebody is changing it at the moment, or has deleted it.
                    continue
                document, name = told_on(record)
                # The refusal is read by the people of the company, not by the
                # user the scheduled action runs as.
                company = document.company_id or env.company
                record = record.with_context(lang=company.partner_id.lang)
                document, name = told_on(record)
                for one in due(record):
                    change(one)
        except RUN_AGAIN_ERRORS as error:
            _logger.warning(
                "%s is being changed by somebody else (%s); what is due for it is "
                "applied at the next check.",
                record,
                type(error).__name__,
            )
            continue
        except UserError as refusal:
            _logger.warning(
                "What is due for %s was refused, it is tried again at the next "
                "check: %s",
                record,
                refusal,
            )
            if document:
                _tell_once(record, document, name, refusal, wording, since)
        except Exception:  # pylint: disable=broad-except
            _logger.exception(
                "What is due for %s could not be applied; it is tried again at "
                "the next check.",
                record,
            )
            continue
        if from_cron:
            env["ir.cron"]._commit_progress(1)


def _tell_once(record, document, name, refusal, wording, since):
    """Write the refusal in the history of the document, unless it is there.

    The check comes every minute. The same refusal is told again only after
    what was refused has changed: somebody tried to put it right.
    """
    try:
        with record.env.cr.savepoint():
            _write_down(document, wording(record, name, refusal), since(record))
    except Exception:  # pylint: disable=broad-except
        _logger.exception(
            "The refusal of %s could not be written in the history of %s.",
            record,
            document,
        )


def _write_down(document, text, since):
    body = plaintext2html(text)
    told = document.env["mail.message"].search(
        [
            ("model", "=", document._name),
            ("res_id", "=", document.id),
            ("create_date", ">=", since),
        ]
    )
    if html2plaintext(body) not in [html2plaintext(note.body or "") for note in told]:
        document._message_log(body=body)
