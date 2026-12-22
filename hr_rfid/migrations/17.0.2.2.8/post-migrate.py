# Part of Polimex Modules. See LICENSE file for full copyright and licensing details.
"""The cards of people already archived come back with them, as until now: which
of them were stopped by hand before that is not known."""


def migrate(cr, version):
    if not version:
        return
    cr.execute(
        """
        UPDATE hr_rfid_card AS card
           SET stopped_by = 'owner'
         WHERE card.active IS NOT TRUE
           AND (EXISTS (SELECT 1 FROM hr_employee AS employee
                         WHERE employee.id = card.employee_id AND employee.active IS NOT TRUE)
             OR EXISTS (SELECT 1 FROM res_partner AS contact
                         WHERE contact.id = card.contact_id AND contact.active IS NOT TRUE))
        """
    )
