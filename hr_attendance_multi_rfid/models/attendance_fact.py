from odoo import models


class HrRfidUserEvent(models.Model):
    # Apart from the event itself: this is what other modules may ask about it.
    # pylint: disable-next=consider-merging-classes-inherited
    _inherit = "hr.rfid.event.user"

    def _attendance_fact(self):
        """What this passage did to the attendance, for a module that tells the
        person (hr_rfid_screen asks for this method by its name).

        :return: None when the door counts no attendance or nobody of ours
            passed; else a dict: ``recorded`` is ``'in'``, ``'out'`` or False,
            ``why_not`` a value of ``no_attendance_reason`` or False
        """
        self.ensure_one()
        if not self.employee_id or not self.door_id._that_count_attendance():
            return None
        recorded = self.in_or_out in ("in", "out") and self.in_or_out
        if not recorded and not self.no_attendance_reason:
            # Refused, or not a passage at all.
            return None
        return {"recorded": recorded, "why_not": self.no_attendance_reason}


class HrRfidDoor(models.Model):
    # pylint: disable-next=consider-merging-classes-inherited
    _inherit = "hr.rfid.door"

    def _that_count_attendance(self):
        """Those of the doors whose passages are attendance."""
        return self.filtered(lambda door: door.zone_ids.filtered("attendance"))
