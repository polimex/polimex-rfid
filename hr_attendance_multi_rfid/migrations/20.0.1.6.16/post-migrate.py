"""The attendance of Odoo 19 keeps the hours it had.

Odoo 20 asks two things of an attendance that Odoo 19 did not keep on it: a
state, and the unpaid break inside it. Odoo 19 paid every closed attendance and
took the break of the schedule out of it by itself, so each is validated and its
break is what Odoo 19 left out of its worked hours.

Only rows nobody has settled yet are touched: hr_work_entry_attendance does the
same for the databases that have it, whichever of the two comes first.
"""

import logging

from odoo import SUPERUSER_ID, api
from odoo.tools import SQL
from odoo.tools.sql import column_exists

_logger = logging.getLogger(__name__)


def migrate(cr, version):
    if not version:
        return
    of_19 = SQL("state = 'draft' AND break_duration IS NULL")
    if column_exists(cr, "hr_attendance", "expected_hours"):
        # Gone in Odoo 20: whoever has a value there was made before it.
        of_19 = SQL(
            "%s AND (expected_hours IS NOT NULL"
            " OR (check_out IS NOT NULL AND worked_hours IS NULL))",
            of_19,
        )
    # Whoever settled the states first could not tell these from a day without a
    # break: OpenUpgrade leaves them validated, with a break of zero.
    cr.execute(
        """
        SELECT id FROM hr_attendance
         WHERE check_out IS NOT NULL AND worked_hours IS NULL
           AND state IN ('draft', 'validated')
        """
    )
    never_figured = [row[0] for row in cr.fetchall()]
    cr.execute(
        SQL(
            """
            UPDATE hr_attendance
               SET state = 'validated',
                   break_duration = GREATEST(
                       EXTRACT(EPOCH FROM check_out - check_in) / 3600 - worked_hours, 0)
             WHERE check_out IS NOT NULL AND worked_hours IS NOT NULL AND %s
            """,
            of_19,
        )
    )
    _logger.info("%s closed attendances keep the hours they had", cr.rowcount)
    cr.execute(
        SQL(
            """
            UPDATE hr_attendance
               SET state = 'validated'
             WHERE check_out IS NULL
               AND employee_id IN (
                    SELECT employee.id
                      FROM hr_employee employee
                      JOIN res_company company ON company.id = employee.company_id
                     WHERE company.attendance_validation = 'no_validation')
               AND %s
            """,
            of_19,
        )
    )
    settle_never_figured(cr, never_figured)


def settle_never_figured(cr, attendance_ids):
    """Attendance a transfer wrote past Odoo 19, with no worked hours at all:
    the break is the one of the person's schedule, as for a new attendance."""
    if not attendance_ids:
        return
    env = api.Environment(cr, SUPERUSER_ID, {"tracking_disable": True})
    attendances = env["hr.attendance"].browse(attendance_ids)
    attendances.invalidate_recordset()
    for attendance in attendances:
        attendance.with_context(skip_time_rules=True).write(
            {
                "state": "validated",
                "break_duration": attendance.employee_id._break_hours_between(
                    attendance.check_in, attendance.check_out
                ),
            }
        )
    # A day with no break changes nothing above, and its hours are missing still.
    env.add_to_compute(attendances._fields["worked_hours"], attendances)
    env.flush_all()
    _logger.warning(
        "%s attendances had no worked hours. They were counted from the check-in "
        "to the check-out, without the break of the working schedule.",
        len(attendances),
    )
