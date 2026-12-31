from odoo import models, fields, api, _
import logging

from .event_snapshots import SNAPSHOT_MAX_SIZE, delete_old_snapshots

_logger = logging.getLogger(__name__)

class HrRfidEventUser(models.Model):
    _name = 'hr.rfid.event.user'
    _inherit = 'hr.rfid.event.user'

    camera_id = fields.Many2one(
        comodel_name='cctv.camera',
        string='Camera',
        ondelete='cascade',
        index=True,
        help="Camera to use"
    )
    license_plate = fields.Char(
        string='License Plate',
        help="The license plate recognized by the camera"
    )
    snapshot = fields.Image(
        string='Snapshot',
        max_width=SNAPSHOT_MAX_SIZE,
        max_height=SNAPSHOT_MAX_SIZE,
        help="The picture the camera sent with this event. It is deleted after the days set in "
             "Camera picture life time of the company; the event stays."
    )
    anpr_confidence = fields.Integer(
        string='Confidence Level',
        help="The confidence level of the event"
    )

    @api.autovacuum
    def _gc_event_snapshots(self):
        """Delete the pictures of passages older than their company keeps them."""
        # The model is named: the vending events inherit this method, and
        # their table is another.
        return delete_old_snapshots(self.env['hr.rfid.event.user'], 'event_time')
