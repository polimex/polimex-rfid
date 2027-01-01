from odoo import exceptions, models

# Each right carries the buttons it shows; what they call asks for the same one.
RIGHT_OPEN_CLOSE = "hr_rfid.hr_rfid_view_door_open_close"
RIGHT_ARM_DISARM = "hr_rfid.hr_rfid_view_door_arm_disarm"
RIGHT_EMERGENCY = "hr_rfid.hr_rfid_view_emergency_on_off"


class CommandRightMixin(models.AbstractModel):
    """For the objects a person commands: doors, alarm lines, emergencies."""

    _name = "hr.rfid.command.right.mixin"
    _description = "Right to command doors, alarm lines and emergencies"

    def _check_command_right(self, right):
        """Refuse a person without the right, or one who may not see these records.

        The command itself is written as the superuser, so this is asked before
        it. What the hardware reports and what the system does by itself run as
        the superuser and pass.

        :param right: one of the RIGHT_ groups of this file
        """
        if self.env.su:
            return
        if not self.env.user.has_group(right):
            raise exceptions.AccessError(
                self.env._(
                    "Your user may not send this command. Ask an administrator to "
                    'tick "%(right)s" in your user.',
                    right=self.env.ref(right).sudo().name,
                )
            )
        self.check_access("read")
