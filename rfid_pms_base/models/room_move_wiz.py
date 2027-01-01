from odoo import fields, models


class RoomMoveWiz(models.TransientModel):
    _name = 'rfid_pms_base.room_move_wiz'
    _description = 'Move customers from one room to another'

    def _get_room_id(self):
        return self.env['rfid_pms_base.room'].browse(self.env.context.get("active_id", []))

    def _get_free_room_domain(self):
        # Free: no guest is in, and none is booked.
        rooms = self.env['rfid_pms_base.room'].search([('id', '!=', self._get_room_id().id)])
        return [('id', 'in', rooms.filtered(lambda room: not room._stays_not_over()).ids)]

    room_from_id = fields.Many2one(
        comodel_name='rfid_pms_base.room',
        default=_get_room_id,
        help="Source room the reservation is currently registered against. Read-only — set automatically from the room you clicked Move on.",
    )
    room_to_id = fields.Many2one(
        comodel_name='rfid_pms_base.room',
        domain=_get_free_room_domain,
        required=True,
        help="Destination room. Only rooms with no active reservation are offered. After confirmation, the guest cards stay valid but now open the destination room's door.",
    )

    def move_customers(self):
        # Only the reservation the room shows: the next guests keep their room.
        stays = self.room_from_id._current_stays().sudo(False)
        stays.access_group_id = self.room_to_id.access_group_id

