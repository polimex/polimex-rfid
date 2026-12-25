"""A department manager that a transfer sets moves nobody."""

from odoo import models


class HrDepartment(models.Model):
    _inherit = "hr.department"

    def _update_employee_manager(self, manager_id):
        """Not during a transfer: it brings each person's own manager.

        Odoo hands a new department manager to everybody in the department who
        has none. A person without a manager in the other system would get one
        here that nobody chose.
        """
        if self.env.context.get("rfid_import_keep_managers"):
            return None
        return super()._update_employee_manager(manager_id)
