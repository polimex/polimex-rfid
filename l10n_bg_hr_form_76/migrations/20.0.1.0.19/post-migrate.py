# Polimex Holding Ltd. - https://polimex.co
"""Where the letters of Odoo 19 are not in the database, the module's own types
get theirs from its data.

The data is loaded once and never again (noupdate), and a type that came over
without its letter reads "NA". Only the letter, the legal grounds and the note of
such a type are filled in; the types of the company are named in the log, because
nobody but HR knows their letters.
"""

import logging

from lxml import etree

from odoo import SUPERUSER_ID, api
from odoo.tools import file_open
from odoo.tools.sql import column_exists, table_exists

_logger = logging.getLogger(__name__)

COLUMNS = ("form76_code", "form76_law_reason", "form76_description")


def migrate(cr, version):
    if (
        table_exists(cr, "hr_leave_type")
        and column_exists(cr, "hr_leave_type", "openupgrade_type_id")
        and column_exists(cr, "hr_leave_type", "form76_code")
    ):
        return
    env = api.Environment(cr, SUPERUSER_ID, {})
    with file_open("l10n_bg_hr_form_76/data/hr_leave_type.xml", "rb") as data:
        records = etree.parse(data).iterfind(".//record")
        for record in records:
            leave_type = env.ref(
                f"l10n_bg_hr_form_76.{record.get('id')}", raise_if_not_found=False
            )
            if leave_type and (leave_type.form76_code or "NA") == "NA":
                leave_type.write(
                    {
                        field.get("name"): field.text
                        for field in record.iterfind("field")
                        if field.get("name") in COLUMNS
                    }
                )
    without = env["hr.work.entry.type"].search(
        [("form76_code", "in", ("NA", False)), ("count_as", "=", "absence")]
    )
    if without:
        _logger.warning(
            "The Form 76 letters of Odoo 19 are not in the database. Time types %s "
            "have none: fill them in, or their days count in no column of the sheet",
            without.ids,
        )
