# Copyright 2026 Polimex Holding Ltd.
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
"""The pictures of camera events: how large they are kept, and for how long.

A camera sends a picture of every car. They take nearly all the place the
events need, and nobody looks at one a month later, while the event itself is
asked for much longer. So a picture is made smaller when it comes, and is
deleted before its event.
"""

import base64
import logging

from odoo.tools import SQL
from odoo.tools.image import ImageProcess, image_process

from odoo.addons.hr_rfid.models.event_attachments import unlink_in_batches
from odoo.addons.hr_rfid.models.event_cleanup import by_company

_logger = logging.getLogger(__name__)

#: The long side of a picture that is kept, in pixels.
SNAPSHOT_MAX_SIZE = 1280

#: How many pictures are deleted at a time, and how many times for one company
#: in one run; the clean-up is called again while there are more.
SNAPSHOTS_PER_BATCH = 1000
BATCHES_PER_COMPANY = 20

#: The field of the company with the days its pictures are kept.
LIFETIME_FIELD = "event_snapshot_lifetime"

#: The quality of a picture made smaller: that of core for large pictures
#: (ir.attachment, _postprocess_contents), with the same default.
QUALITY_PARAMETER = "base.image_autoresize_quality"
QUALITY_DEFAULT = 80


def snapshot_to_keep(camera, picture, plate, moment):
    """The picture a camera sent, as it is to be written on its event.

    Made smaller here and not only by the field: the field writes what it made
    smaller with a quality of 95, which takes more place than the larger
    picture did.

    :param picture: the picture in base64; False when none was sent
    :param plate: the plate of the passage, for the log
    :param moment: the time of the passage, for the log
    :return: the picture in base64; False when there is none, or when the field
             would refuse it, and the passage with it
    """
    if picture is False:
        return False
    try:
        content = base64.b64decode(picture)
        if not content or content[:1] == b"<":
            # Core takes both without a look: the second for a drawing (SVG).
            # A camera sends no drawings, it is the text of an error.
            raise ValueError("an empty file or a text in the place of a picture")
        image = ImageProcess(content)
    except Exception:  # pylint: disable=broad-except
        # Each format fails in its own way when it is damaged.
        _log_without_picture(camera, plate, moment)
        return False
    if not image.image or max(image.image.size) <= SNAPSHOT_MAX_SIZE:
        return picture
    quality = _quality(camera.env) if image.original_format == "JPEG" else 0
    try:
        image.resize(SNAPSHOT_MAX_SIZE, SNAPSHOT_MAX_SIZE)
        return base64.b64encode(image.image_quality(quality=quality)).decode()
    except Exception as error:  # pylint: disable=broad-except
        reason = error
    try:
        # What the field does with it (fields.Image, _image_process).
        image_process(
            content,
            size=(SNAPSHOT_MAX_SIZE, SNAPSHOT_MAX_SIZE),
            verify_resolution=True,
        )
    except Exception:  # pylint: disable=broad-except
        _log_without_picture(camera, plate, moment)
        return False
    _logger.warning(
        "Camera %s: the picture of plate %s from %s could not be made smaller here; "
        "it takes more place than the others.",
        camera.id,
        plate,
        moment,
        exc_info=reason,
    )
    return picture


def _log_without_picture(camera, plate, moment):
    _logger.warning(
        "Camera %s: the picture of plate %s from %s cannot be read; the passage "
        "is recorded without its picture.",
        camera.id,
        plate,
        moment,
        exc_info=True,
    )


def _quality(env):
    value = env["ir.config_parameter"].sudo().get_str(QUALITY_PARAMETER)
    if not value:
        return QUALITY_DEFAULT
    try:
        return int(value)
    except ValueError:
        _logger.warning(
            "The system parameter %s is not a number: %r. %s is used.",
            QUALITY_PARAMETER,
            value,
            QUALITY_DEFAULT,
        )
        return QUALITY_DEFAULT


def delete_old_snapshots(events, time_field):
    """Delete the pictures older than the company of their camera keeps them.

    The company is the one the camera is in now. The cameras of an archived
    company are passed over: its days cannot be seen or changed on a screen,
    and a deleted picture does not come back. The events are not written to, so nothing that records a passage
    waits. The error of one company is logged and does not stop the others.

    :param events: any recordset of the model of the events
    :param time_field: the field with the moment of the event
    :return: (how many went, whether there may be more) - what an
             ``@api.autovacuum`` method returns
    """
    Company = events.env["res.company"]
    return by_company(
        # The empty one: a camera may belong to no company.
        [*Company.search([]), Company],
        lambda company: _delete_of_company(events, time_field, company),
        f"pictures of {events._name} records",
    )


def _cutoff(company):
    """The moment before which the pictures of this company go, or False.

    For a camera of no company it is that of the company that keeps its
    pictures the longest, an archived one too: nobody can say on a screen for
    how long, and what is deleted does not come back.
    """
    if company:
        return company._lifetime_cutoff(LIFETIME_FIELD)
    cutoffs = [
        each._lifetime_cutoff(LIFETIME_FIELD)
        for each in company.with_context(active_test=False).search([])
    ]
    return all(cutoffs) and min(cutoffs)


def _delete_of_company(events, time_field, company):
    cutoff = _cutoff(company)
    if not cutoff:
        return 0, False
    # Through the ORM, so that the files leave the disk as well.
    return unlink_in_batches(
        events.env["ir.attachment"].sudo(),
        lambda last_id: _old_snapshots(events, time_field, company, cutoff, last_id),
        SNAPSHOTS_PER_BATCH,
        BATCHES_PER_COMPANY,
        f"picture(s) of {events._name} records of company {company.id} "
        f"from before {cutoff}",
    )


def _old_snapshots(events, time_field, company, cutoff, last_id):
    """The next pictures to go, by the files and not by the events: most events
    have lost theirs. The company is that of the camera: its events have no
    module.

    Both the passage and the file are older than the cutoff. A camera whose
    clock went back years reports the passages of today as old ones.
    """
    events.env.cr.execute(
        SQL(
            """
            SELECT a.id
              FROM ir_attachment a
              JOIN %s e ON e.id = a.res_id
              JOIN cctv_camera c ON c.id = e.camera_id
             WHERE a.res_model = %s
               AND a.res_field = 'snapshot'
               AND a.id > %s
               AND a.create_date < %s
               AND e.%s < %s
               AND c.company_id IS NOT DISTINCT FROM %s
             ORDER BY a.id
             LIMIT %s
            """,
            SQL.identifier(events._table),
            events._name,
            last_id,
            cutoff,
            SQL.identifier(time_field),
            cutoff,
            company.id or None,
            SNAPSHOTS_PER_BATCH,
        )
    )
    return [row[0] for row in events.env.cr.fetchall()]
