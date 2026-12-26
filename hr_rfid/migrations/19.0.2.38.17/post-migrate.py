# Copyright 2026 Polimex Holding Ltd.
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
"""The tables of the demo controllers begin with their first row.

The demo data kept the line breaks around them, so every row was read 17
characters early: a lock of 3 seconds was shown as 48 or 80. The demo records
are not loaded again, so the ones already there are corrected here. A table a
controller has sent has no blanks and stays as it is.
"""


def migrate(cr, version):
    if not version:
        return
    cr.execute(
        r"""
        UPDATE hr_rfid_ctrl
           SET io_table = regexp_replace(io_table, '\s+', '', 'g')
         WHERE io_table ~ '\s'
        """
    )
