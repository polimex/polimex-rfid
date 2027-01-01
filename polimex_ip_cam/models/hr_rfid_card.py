from odoo import models, fields, api

from .cctv_camera_rfid_rel import CARDS_TOLD_BY_THE_CALLER


class HrRfidCard(models.Model):
    _name = 'hr.rfid.card'
    _inherit = 'hr.rfid.card'

    # New One2many field to store camera relations for this card
    camera_rel_ids = fields.One2many(
        'cctv.camera.rfid.rel',
        'card_id',
        string='Camera Relations',
        help="List of cameras in which this card is included"
    )
    # Computed field that counts the number of camera relations
    camera_count = fields.Integer(
        string='Camera Count',
        compute='_compute_camera_count',
        store=True,
        help="Number of ANPR cameras this card (license plate) is registered with. Drives the Cameras smart button on the card form.",
    )

    @api.depends('camera_rel_ids')
    def _compute_camera_count(self):
        for card in self:
            card.camera_count = len(card.camera_rel_ids)

    def _camera_rows(self):
        # sudo: who may change a card need not see the cameras.
        return self.env['cctv.camera.rfid.rel'].sudo().search([('card_id', 'in', self.ids)])

    def write(self, vals):
        """A new term or number, a card that stops or comes back: each camera
        is told once, of what is different when all of it is done."""
        plate = self.env.ref('hr_rfid.hr_rfid_card_type_8')
        if 'card_type' not in vals and plate not in self.card_type:
            return super().write(vals)
        told = self._camera_rows()._to_be_told()._told_so_far()
        later = {*self.env.context.get(CARDS_TOLD_BY_THE_CALLER, ()), *self.ids}
        cards = self.with_context(**{CARDS_TOLD_BY_THE_CALLER: tuple(later)})
        res = super(HrRfidCard, cards).write(vals)
        rows = self._camera_rows()._to_be_told()
        rows._tell_the_cameras(told, rows)
        return res

    def unlink(self):
        # Before the database takes the rows away without a word.
        self._camera_rows().unlink()
        return super().unlink()
