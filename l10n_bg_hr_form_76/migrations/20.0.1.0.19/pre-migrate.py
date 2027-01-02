# Polimex Holding Ltd. - https://polimex.co
"""The access ids of Odoo 19 are freed and the Form 76 letters come over.

``ir.model.access`` and ``ir.rule`` are one model since Odoo 20, ``ir.access``,
and ``security/ir.access.csv`` keeps their external ids. An id that still points
to the old model stops the update ("found record of different model").

Time off types and work entry types are one model too, ``hr.work.entry.type``.
Its upgrade moves the columns of core; the letter, the legal grounds and the note
are this module's, so each type takes them here from its row of Odoo 19. Without
them every day of leave would print "NA" and count in no column of the sheet.
They are copied before the older steps of this module, which put the letters
right, run after the module is loaded.
"""

import logging

from odoo.tools.sql import column_exists, table_exists

from odoo.addons.polimex_ws.migration_utils import free_old_rights

_logger = logging.getLogger(__name__)

COLUMNS = ("form76_code", "form76_law_reason", "form76_description")


def migrate(cr, version):
    free_old_rights(cr, "l10n_bg_hr_form_76")
    # A type that became no time type is made anew.
    cr.execute(
        "DELETE FROM ir_model_data WHERE module = 'l10n_bg_hr_form_76' AND model = 'hr.leave.type'"
    )
    if not (
        table_exists(cr, "hr_leave_type")
        and column_exists(cr, "hr_leave_type", "openupgrade_type_id")
        and all(column_exists(cr, "hr_leave_type", name) for name in COLUMNS)
    ):
        return
    cr.execute(
        """
        ALTER TABLE hr_work_entry_type
              ADD COLUMN IF NOT EXISTS form76_code varchar,
              ADD COLUMN IF NOT EXISTS form76_law_reason varchar,
              ADD COLUMN IF NOT EXISTS form76_description text
        """
    )
    # Several old types may have become one: the first that has a letter counts.
    cr.execute(
        """
        UPDATE hr_work_entry_type AS type
           SET form76_code = old.form76_code,
               form76_law_reason = old.form76_law_reason,
               form76_description = old.form76_description
          FROM (SELECT DISTINCT ON (openupgrade_type_id) *
                  FROM hr_leave_type
                 WHERE openupgrade_type_id IS NOT NULL
              ORDER BY openupgrade_type_id, COALESCE(form76_code, 'NA') = 'NA', id
               ) AS old
         WHERE old.openupgrade_type_id = type.id
        """
    )
    _logger.info("%s time types took their Form 76 letter of Odoo 19", cr.rowcount)
