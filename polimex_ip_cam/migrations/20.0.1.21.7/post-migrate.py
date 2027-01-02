import logging

_logger = logging.getLogger(__name__)


def migrate(cr, version):
    """A camera that was duplicated kept the readers and the serial numbers of
    the first one beside its own: the passages of one could be written on the
    readers of the other, or refused because two cameras had one number."""
    if not version:
        return
    cr.execute(
        """
        UPDATE cctv_camera made
           SET connection_status = 'unknown',
               serial_number = NULLIF(made.serial_number, first.serial_number),
               sub_serial_number = NULLIF(
                   made.sub_serial_number, first.sub_serial_number
               )
          FROM cctv_camera_hr_rfid_reader_rel kept
          JOIN hr_rfid_reader other ON other.id = kept.hr_rfid_reader_id
          JOIN cctv_camera first ON first.id = other.camera_id
         WHERE kept.cctv_camera_id = made.id
           AND first.id != made.id
           AND first.active
           AND (first.serial_number = made.serial_number
                 OR first.sub_serial_number = made.sub_serial_number)
           AND EXISTS (  -- a camera never loses the only readers it has
               SELECT 1
                 FROM cctv_camera_hr_rfid_reader_rel own_rel
                 JOIN hr_rfid_reader own ON own.id = own_rel.hr_rfid_reader_id
                WHERE own_rel.cctv_camera_id = kept.cctv_camera_id
                  AND own.camera_id = kept.cctv_camera_id
           )
     RETURNING made.id, first.id
        """
    )
    for made, first in cr.fetchall():
        _logger.info(
            "Camera %s was duplicated from camera %s and had its serial number: "
            "cleared, the connection check reads its own",
            made,
            first,
        )
    # A reader of a deleted camera has neither a camera nor a controller.
    cr.execute(
        """
        DELETE FROM cctv_camera_hr_rfid_reader_rel kept
              USING hr_rfid_reader other
              WHERE other.id = kept.hr_rfid_reader_id
                AND other.camera_id IS DISTINCT FROM kept.cctv_camera_id
                AND (other.camera_id IS NOT NULL OR other.controller_id IS NULL)
                AND EXISTS (  -- a camera never loses the only readers it has
                    SELECT 1
                      FROM cctv_camera_hr_rfid_reader_rel own_rel
                      JOIN hr_rfid_reader own ON own.id = own_rel.hr_rfid_reader_id
                     WHERE own_rel.cctv_camera_id = kept.cctv_camera_id
                       AND own.camera_id = kept.cctv_camera_id
                )
          RETURNING kept.cctv_camera_id, kept.hr_rfid_reader_id
        """
    )
    for camera, reader in cr.fetchall():
        _logger.info("Camera %s let go of reader %s of another camera", camera, reader)
