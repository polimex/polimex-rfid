from odoo import api, fields, models

# Mapping from the Odoo list_category to the numeric listType value the camera
# API expects. Matches the Hikvision ISAPI standard: 0 = whitelist (allow),
# 1 = blacklist (deny). Only these two buckets are supported by the hardware.
LIST_TYPE_MAP = {
    'whitelist': '0',
    'blacklist': '1',
}
#: Context key: ids of cards whose cameras are told by the caller, once, when
#: everything the change of the card brings with it is done.
CARDS_TOLD_BY_THE_CALLER = 'camera_cards_told_by_the_caller'


class CctvCameraRfidRel(models.Model):
    _name = 'cctv.camera.rfid.rel'
    _description = 'CCTV Camera - RFID Card Relation'

    camera_id = fields.Many2one(
        comodel_name='cctv.camera', string='Camera', required=True, ondelete='cascade', index=True,
        help="Camera to which this card relation belongs")
    card_id = fields.Many2one(
        comodel_name='hr.rfid.card', string='RFID Card', required=True, ondelete='cascade',
        domain=lambda self: [('card_type', '=', self.env.ref('hr_rfid.hr_rfid_card_type_8').id)],
        help="Linked license plate or other vehicle identifier")
    list_category = fields.Selection([
        ('whitelist', 'Whitelist'),
        ('blacklist', 'Blacklist'),
    ], string='List Category', required=True, default='whitelist',
       help="The type of list this relation represents")

    def _hv_get_request_data(self):
        # This method is used to generate the request data for the Hikvision camera.
        # It should be overridden in subclasses if needed.
        self.ensure_one()
        rec = self
        if rec.camera_id and rec.camera_id.brand == 'hikvision' and rec.card_id.card_type == self.env.ref(
                'hr_rfid.hr_rfid_card_type_8'):
            plate_number = rec.card_id.number or ''
            if plate_number:
                # listType the camera expects: '0' whitelist, '1' blacklist.
                list_type = LIST_TYPE_MAP.get(rec.list_category, '0')
                # Използваме новите опционални полета:
                other_card_ids = rec.card_id.get_owner().hr_rfid_card_ids.filtered(
                    lambda c: c.card_type != self.env.ref('hr_rfid.hr_rfid_card_type_8'))
                card_no = other_card_ids[0].number if other_card_ids else ''
                # Изграждаме request_data като редове с формат param=value
                lines = [
                    "plateNum=" + plate_number,
                    "listType=" + str(list_type),
                ]
                if card_no:
                    lines.append("cardNo=" + card_no)
                start, end = rec.card_id.activate_on, rec.card_id.deactivate_on
                if end:
                    # Without a start the card works since it was made. Every
                    # camera takes a term with two real ends; what each makes
                    # of an end alone is not known.
                    start = start or rec.card_id.create_date.replace(microsecond=0)
                    lines.append("startTime=" + start.isoformat() + "Z")
                    lines.append("endTime=" + end.isoformat() + "Z")
                elif start and start > fields.Datetime.now():
                    lines.append("startTime=" + start.isoformat() + "Z")
                return "\n".join(lines)

    # What the cameras are told --------------------------------------------

    def _to_be_told(self):
        """The rows whose cameras hear of a change here and now."""
        if self.env.context.get('no_hardware_commands'):
            # Migration writes the picture as it already is on the camera - it
            # must not talk to the device. Same convention as hr_rfid
            # (hr_rfid_door.py:840): without it, moving a few hundred plates
            # fires a few hundred HTTP requests at cameras that are guarding a
            # live site.
            return self.browse()
        later = self.env.context.get(CARDS_TOLD_BY_THE_CALLER, ())
        return self.filtered(lambda rel: rel.card_id.id not in later)

    def _numbers_by_camera(self):
        """{camera: [plate number]} of the rows a camera can be told of."""
        plate = self.env.ref("hr_rfid.hr_rfid_card_type_8")
        rows = self.sudo().filtered(
            lambda rel: rel.camera_id.brand == "hikvision"
            and rel.card_id.card_type == plate
            and rel.card_id.number
        )
        return {
            camera: list(dict.fromkeys(rels.mapped("card_id.number")))
            for camera, rels in rows.grouped("camera_id").items()
        }

    def _told_so_far(self, without=None):
        """What the cameras of these rows were told of their plates.

        :param without: rows to be left out, those only being made now
        :return: {camera: {plate number: request data or None}}
        """
        told = {}
        for camera, numbers in self._numbers_by_camera().items():
            hold = camera._plates_to_hold(numbers, without=without, also_over=True)
            told[camera] = {number: hold.get(number) for number in numbers}
        return told

    @api.model
    def _tell_the_cameras(self, told, rows):
        """Tell each camera, once for each plate, what is different now.

        :param told: what `_told_so_far` returned before the change
        :param rows: the rows after the change
        """
        numbers_now = rows._numbers_by_camera()
        commands = []
        for camera in dict.fromkeys([*told, *numbers_now]):
            before = told.get(camera, {})
            numbers = dict.fromkeys([*before, *numbers_now.get(camera, ())])
            hold = camera._plates_to_hold(numbers)
            for number in numbers:
                old, new = before.get(number), hold.get(number)
                if new and new != old:
                    # Some cameras refuse a plate they hold already.
                    data = new + "\nreplace=1" if old else new
                    commands.append((camera, "add_plate", data))
                elif old and not new:
                    commands.append((camera, "remove_plate", "plateNum=%s" % number))
        # sudo: who may change a card or a list need not write commands.
        self.env["cctv.camera.command"].sudo().create(
            [
                {
                    "camera_id": camera.id,
                    "command_type": command_type,
                    "request_data": data,
                }
                for camera, command_type, data in commands
            ]
        )

    @api.model_create_multi
    def create(self, vals_list):
        records = super().create(vals_list)
        rows = records._to_be_told()
        self._tell_the_cameras(rows._told_so_far(without=rows), rows)
        return records

    def write(self, vals):
        rows = self._to_be_told()
        told = rows._told_so_far()
        res = super().write(vals)
        self._tell_the_cameras(told, rows)
        return res

    def unlink(self):
        # A camera may hold a plate Odoo no longer counts on (a stopped card);
        # taking its row away takes it off in any case.
        told = {
            camera: {number: data or "unknown" for number, data in plates.items()}
            for camera, plates in self._to_be_told()._told_so_far().items()
        }
        res = super().unlink()
        self._tell_the_cameras(told, self.browse())
        return res
