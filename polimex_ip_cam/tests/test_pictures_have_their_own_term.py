# Copyright 2026 Polimex Holding Ltd.
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
"""The pictures of the cameras no longer fill the disk.

Every car that passes leaves a picture, and the pictures were kept as they came
and for as long as their events. Now:

- a company says for how many days it keeps the pictures, 30 when it says
  nothing; after that the picture goes and the event stays as it was;
- a picture that came a moment ago stays, whatever the clock of the camera says;
- a picture is kept with at most 1280 pixels on its long side;
- a picture that cannot be read does not cost the event.
"""

import base64
import io
import os
from datetime import datetime, timedelta
from unittest.mock import patch

from freezegun import freeze_time
from PIL import Image

from odoo import fields
from odoo.exceptions import ValidationError
from odoo.tests.common import HttpCase, TransactionCase, new_test_user, tagged
from odoo.tools import SQL
from odoo.tools.image import ImageProcess

EVENT_MODELS = {
    "hr.rfid.event.user": "event_time",
    "hr.rfid.event.system": "timestamp",
}
NOW = datetime(2027, 3, 31, 3, 0, 0)
PLATE = "CB7001AA"
CLEANUP = "odoo.addons.polimex_ip_cam.models.event_snapshots"
# What the clean-ups of the events and of the pictures have in common.
OF_FILES = "odoo.addons.hr_rfid.models.event_attachments"
OF_COMPANIES = "odoo.addons.hr_rfid.models.event_cleanup"


def picture(width, height, colour=(200, 30, 30)):
    """A JPEG as a camera sends it."""
    scene = Image.radial_gradient("L").resize((width, height))
    image = Image.merge(
        "RGB", [scene.point(lambda v, c=c: v * c // 255) for c in colour]
    )
    stream = io.BytesIO()
    image.save(stream, "JPEG", quality=80)
    return stream.getvalue()


def size_of(content):
    return Image.open(io.BytesIO(content)).size


def came_at(pictures, moment):
    """Written straight in the database: the moment a file came is not set by hand."""
    pictures.env.flush_all()
    pictures.env.cr.execute(
        "UPDATE ir_attachment SET create_date = %s WHERE id IN %s",
        (moment, pictures._ids),
    )
    pictures.invalidate_recordset(["create_date"])


def new_camera(env, company, **values):
    return env["cctv.camera"].create(
        {
            "name": "Picture Cam",
            "company_id": company.id,
            "ip_address": "10.0.0.61",
            "port": 80,
            "username": "admin",
            "password": "x",
            "tz": "Europe/Sofia",
            **values,
        }
    )


@tagged("post_install", "-at_install", "polimex_ip_cam", "ipcam_pictures")
class TestAPictureIsKeptSmall(HttpCase):
    """What the camera sends to its address, and what is kept of it."""

    _registry_readonly_enabled = False

    def setUp(self):
        super().setUp()
        self.camera = new_camera(self.env, self.env.company)

    def _known(self, plate):
        """The plate belongs to somebody, who is let in by this camera."""
        card = self.env["hr.rfid.card"].create(
            {
                "number": plate,
                "card_type": self.env.ref("hr_rfid.hr_rfid_card_type_8").id,
                "contact_id": self.env["res.partner"].create({"name": "Driver"}).id,
                "company_id": self.camera.company_id.id,
            }
        )
        self.env["cctv.camera.rfid.rel"].create(
            {
                "camera_id": self.camera.id,
                "card_id": card.id,
                "list_category": "whitelist",
            }
        )

    def _send(self, plate, content):
        """Report a car as the camera does it."""
        body = (
            "<EventNotificationAlert><eventType>ANPR</eventType>"
            "<dateTime>2026-06-11T09:00:00+02:00</dateTime>"
            f"<ANPR><licensePlate>{plate}</licensePlate>"
            "<confidenceLevel>97</confidenceLevel></ANPR></EventNotificationAlert>"
        )
        files = {"anpr.xml": ("anpr.xml", body.encode(), "application/xml")}
        if content is not None:
            files["detectionPicture.jpg"] = (
                "detectionPicture.jpg",
                content,
                "image/jpeg",
            )
        self.env.flush_all()
        answer = self.url_open(
            f"/ipcam/anpr/event/{self.camera.event_secret}", files=files
        )
        self.env.invalidate_all()
        self.assertEqual(answer.status_code, 200)

    def _events_of(self, plate):
        return [
            self.env[model].search(
                [("camera_id", "=", self.camera.id), ("license_plate", "=", plate)]
            )
            for model in EVENT_MODELS
        ]

    def _reported(self, plate, content):
        """The event recorded for a car, reported as the camera does it."""
        self._send(plate, content)
        for event in self._events_of(plate):
            if event:
                self.assertEqual(len(event), 1)
                self.assertEqual(event.anpr_confidence, 97)
                return event
        return self.fail("the passage was not recorded")

    def _kept(self, event):
        """The picture as it is on the disk."""
        return (
            self.env["ir.attachment"]
            .sudo()
            .search(
                [
                    ("res_model", "=", event._name),
                    ("res_field", "=", "snapshot"),
                    ("res_id", "=", event.id),
                ]
            )
            .raw.content
        )

    def test_a_large_picture_is_kept_at_1280_on_its_long_side(self):
        self._known("CB7001AA")
        self._known("CB7002AA")
        for plate, model, sent, kept in (
            ("CB7001AA", "hr.rfid.event.user", (2560, 1440), (1280, 720)),
            ("CB7002AA", "hr.rfid.event.user", (1000, 2000), (640, 1280)),
            ("CB7003AA", "hr.rfid.event.system", (2560, 1440), (1280, 720)),
            ("CB7004AA", "hr.rfid.event.system", (1000, 2000), (640, 1280)),
        ):
            with self.subTest(plate=plate):
                event = self._reported(plate, picture(*sent))
                self.assertEqual(event._name, model)
                self.assertEqual(size_of(self._kept(event)), kept)
                if model == "hr.rfid.event.user":
                    self.assertEqual(event.event_action, "1", "still let in")

    def test_a_picture_made_smaller_takes_less_place(self):
        """With the quality core gives large pictures: with the one of the
        field, 95, it took more place than the larger picture before it."""
        event = self._reported("CB7003AA", picture(2560, 1440))
        kept = Image.open(io.BytesIO(self._kept(event)))
        stream = io.BytesIO()
        kept.save(stream, "JPEG", quality=80)
        self.assertEqual(kept.quantization, Image.open(stream).quantization)

    def test_a_large_picture_of_another_kind_is_recorded_too(self):
        stream = io.BytesIO()
        Image.new("RGB", (1500, 750), (10, 200, 10)).save(stream, "PNG")
        kept = Image.open(
            io.BytesIO(self._kept(self._reported("CB7003AA", stream.getvalue())))
        )
        self.assertEqual((kept.format, kept.size), ("PNG", (1280, 640)))
        self.assertEqual(kept.mode, "RGB", "its colours are not reduced")

    def test_a_smaller_picture_is_kept_as_it_came(self):
        self._known("CB7001AA")
        for plate, size in (
            ("CB7001AA", (1280, 720)),
            ("CB7003AA", (1280, 1280)),
            ("CB7004AA", (320, 200)),
        ):
            with self.subTest(size=size):
                sent = picture(*size)
                self.assertEqual(self._kept(self._reported(plate, sent)), sent)

    def test_a_picture_written_on_an_event_later_is_kept_small_too(self):
        self._known("CB7001AA")
        large = base64.b64encode(picture(2560, 1440)).decode()
        for plate in ("CB7001AA", "CB7003AA"):
            event = self._reported(plate, picture(320, 200))
            event.snapshot = large
            self.env.flush_all()
            self.assertEqual(size_of(self._kept(event)), (1280, 720))

    def test_a_passage_without_a_picture_is_recorded_in_silence(self):
        with self.assertNoLogs(CLEANUP, "WARNING"):
            event = self._reported("CB7003AA", None)
        self.assertFalse(event.snapshot)

    def test_a_picture_cut_off_on_the_way_keeps_what_came_of_it(self):
        self._known("CB7001AA")
        whole = picture(2560, 1440)
        for plate in ("CB7001AA", "CB7003AA"):
            with self.subTest(plate=plate):
                event = self._reported(plate, whole[: len(whole) // 2])
                self.assertEqual(size_of(self._kept(event)), (1280, 720))

    def test_what_is_not_a_picture_does_not_cost_the_passage(self):
        """An empty file and an error page in the place of the picture too: a
        text that begins with "<" is taken by core for a drawing."""
        self._known("CB7001AA")
        for content in (
            b"this is not a picture",
            b"",
            b"<html><body>503 Service Unavailable</body></html>",
            b'<?xml version="1.0"?><ResponseStatus/>',
        ):
            for plate in ("CB7001AA", "CB7003AA"):
                with (
                    self.subTest(plate=plate, content=content),
                    self.assertLogs(CLEANUP, "WARNING") as log,
                ):
                    event = self._reported(plate, content)
                    self.assertFalse(event.snapshot)
                    self.assertFalse(self._kept(event))
                    event.unlink()
                self.assertEqual(len(log.output), 1)
                self.assertIn("without its picture", log.output[0])
                self.assertIn("Camera %d" % self.camera.id, log.output[0])
                self.assertIn(plate, log.output[0])
                self.assertIn("2026-06-11 07:00:00", log.output[0], "in UTC")

    def _shrinking_fails(self):
        class Broken(ImageProcess):
            def resize(self, *args, **kwargs):
                # pylint: disable=translation-required
                raise MemoryError("no place to work in")

        return patch(CLEANUP + ".ImageProcess", Broken)

    def test_a_picture_that_cannot_be_made_smaller_is_kept_as_the_field_takes_it(self):
        self._known("CB7001AA")
        for plate in ("CB7001AA", "CB7003AA"):
            with (
                self.subTest(plate=plate),
                self._shrinking_fails(),
                self.assertLogs(CLEANUP, "WARNING") as log,
            ):
                event = self._reported(plate, picture(2560, 1440))
            self.assertEqual(size_of(self._kept(event)), (1280, 720))
            self.assertEqual(len(log.output), 1)
            self.assertIn("could not be made smaller", log.output[0])
            self.assertIn(plate, log.output[0])
            self.assertNotIn("without its picture", log.output[0])

    def test_a_large_picture_the_field_refuses_as_well_does_not_cost_the_passage(self):
        """It opens, and then what is inside is broken."""
        broken = b"P2\n1500 750\n255\n" + b"no numbers here " * 100
        self._known("CB7001AA")
        for plate in ("CB7001AA", "CB7003AA"):
            with (
                self.subTest(plate=plate),
                self.assertLogs(CLEANUP, "WARNING") as log,
            ):
                event = self._reported(plate, broken)
            self.assertFalse(event.snapshot)
            self.assertEqual(len(log.output), 1)
            self.assertIn("without its picture", log.output[0])
            self.assertIn(plate, log.output[0])

    def test_nothing_is_said_of_the_picture_of_a_plate_the_camera_did_not_read(self):
        """Nothing is recorded of it: no passage "without its picture"."""
        with self.assertNoLogs(CLEANUP, "WARNING"):
            self._send("unknown", b"")
        self.assertFalse(any(self._events_of("unknown")))

    def test_a_quality_that_is_no_number_does_not_cost_the_picture(self):
        """Somebody typed a word in the system parameter: the usual quality is
        used, and the log names the parameter."""
        name = "base.image_autoresize_quality"
        self.env["ir.config_parameter"].sudo().set_str(name, "high")
        with self.assertLogs(CLEANUP, "WARNING") as log:
            event = self._reported("CB7003AA", picture(2560, 1440))
        self.assertEqual(len(log.output), 1)
        self.assertIn(name, log.output[0])
        self.assertIn("high", log.output[0])
        kept = Image.open(io.BytesIO(self._kept(event)))
        self.assertEqual(kept.size, (1280, 720))
        stream = io.BytesIO()
        kept.save(stream, "JPEG", quality=80)
        self.assertEqual(kept.quantization, Image.open(stream).quantization)

    def test_the_quality_of_the_system_parameter_is_used(self):
        self.env["ir.config_parameter"].sudo().set_str(
            "base.image_autoresize_quality", "40"
        )
        kept = Image.open(
            io.BytesIO(self._kept(self._reported("CB7003AA", picture(2560, 1440))))
        )
        stream = io.BytesIO()
        kept.save(stream, "JPEG", quality=40)
        self.assertEqual(kept.quantization, Image.open(stream).quantization)


@tagged("post_install", "-at_install", "polimex_ip_cam", "ipcam_pictures")
class TestPicturesHaveTheirOwnTerm(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env["res.lang"]._activate_lang("en_US")
        # Whatever the database already has is not of these companies, and stays.
        cls.env["res.company"].with_context(active_test=False).search(
            []
        ).event_snapshot_lifetime = 0
        cls.company, cls.other = cls.env["res.company"].create(
            [{"name": "Keeps A Month"}, {"name": "Keeps A Quarter"}]
        )
        cls.other.event_snapshot_lifetime = 90
        cls.camera = new_camera(cls.env, cls.company)
        cls.other_camera = new_camera(cls.env, cls.other, ip_address="10.0.0.62")

    def setUp(self):
        super().setUp()
        # The clean-up commits after every batch; a test may not.
        commit = patch.object(self.env.cr, "commit", self.env.flush_all)
        self.commit = commit.start()
        self.addCleanup(commit.stop)
        self.shade = 0

    def _event(self, model, camera, age, arrived=None):
        """An event of so long ago; its picture came with it, or ``arrived`` ago."""
        self.shade += 1
        values = {
            EVENT_MODELS[model]: NOW - age,
            "camera_id": camera.id,
            "door_id": camera.reader_ids[0].door_id.id,
            "license_plate": PLATE,
            "anpr_confidence": 97,
            # Each one its own: the same picture would be one file on the disk.
            "snapshot": base64.b64encode(
                picture(64, 48, (self.shade, 90, 90))
            ).decode(),
        }
        if model == "hr.rfid.event.user":
            values.update(reader_id=camera.reader_ids[0].id, event_action="2")
        else:
            values.update(event_action="39")
        event = self.env[model].create(values)
        came_at(self._pictures(event), NOW - (age if arrived is None else arrived))
        return event

    def _pictures(self, events):
        return (
            self.env["ir.attachment"]
            .sudo()
            .search(
                [
                    ("res_model", "=", events._name),
                    ("res_field", "=", "snapshot"),
                    ("res_id", "in", events.ids),
                ]
            )
        )

    def _clean_up(self, model):
        self.env.flush_all()
        with freeze_time(NOW):
            answer = self.env[model]._gc_event_snapshots()
        self.env.invalidate_all()
        return answer

    def _has_picture(self, event):
        return bool(self._pictures(event))

    def test_the_picture_goes_after_its_days_and_the_event_stays(self):
        for model, moment in EVENT_MODELS.items():
            with self.subTest(model=model):
                old = self._event(model, self.camera, timedelta(days=31))
                note = self.env["ir.attachment"].create(
                    {
                        "name": "note.txt",
                        "res_model": model,
                        "res_id": old.id,
                        "raw": b"attached by a person",
                    }
                )
                file = self._pictures(old)
                stored = file.store_fname
                self.assertTrue(os.path.exists(file._full_path(stored)))
                self.env.flush_all()
                before = old.read([moment, "license_plate", "write_date", "door_id"])

                self._clean_up(model)

                self.assertFalse(self._has_picture(old))
                self.assertFalse(old.snapshot)
                self.assertEqual(
                    old.read([moment, "license_plate", "write_date", "door_id"]), before
                )
                self.assertEqual(old.anpr_confidence, 97)
                self.assertEqual(old.camera_id, self.camera)
                self.assertTrue(note.exists(), "what a person attached is not touched")
                marked = file._full_path("checklist/" + stored)
                self.assertTrue(os.path.exists(marked), "core is not told of the file")

    def test_a_camera_with_a_wrong_clock_does_not_lose_the_pictures_of_today(self):
        """Its clock went back years after a power cut. And the other way round:
        a passage of today with an older file keeps it too."""
        years = timedelta(days=17 * 365)
        month = timedelta(days=30)
        second = timedelta(seconds=1)
        for model in EVENT_MODELS:
            with self.subTest(model=model):
                cases = [
                    (years, timedelta(0), True),
                    (years, month, True),
                    (years, month + second, False),
                    (timedelta(0), years, True),
                    (years, years, False),
                ]
                events = [
                    self._event(model, self.camera, age, arrived)
                    for age, arrived, _ in cases
                ]
                self._clean_up(model)
                self.assertEqual(
                    [self._has_picture(event) for event in events],
                    [stays for *_, stays in cases],
                )

    def test_the_other_kind_of_event_with_the_same_number_keeps_its_picture(self):
        """A passage and a system event are counted apart, so they meet."""
        for number, (model, twin_model) in enumerate(
            (tuple(EVENT_MODELS), tuple(EVENT_MODELS)[::-1])
        ):
            with self.subTest(model=model):
                old = self._event(model, self.camera, timedelta(days=40))
                recent = self._event(
                    twin_model, self.camera, timedelta(days=1), timedelta(days=40)
                )
                same = 2_000_000_000 + number
                for event in (old, recent):
                    files = self._pictures(event)
                    self.env.flush_all()
                    self.env.cr.execute(
                        SQL(
                            "UPDATE %s SET id = %s WHERE id = %s",
                            SQL.identifier(event._table),
                            same,
                            event.id,
                        )
                    )
                    self.env.cr.execute(
                        "UPDATE ir_attachment SET res_id = %s WHERE id IN %s",
                        (same, files._ids),
                    )
                self.env.invalidate_all()

                self._clean_up(model)

                self.assertFalse(self._has_picture(self.env[model].browse(same)))
                self.assertTrue(self._has_picture(self.env[twin_model].browse(same)))

    def test_a_camera_that_moved_follows_the_company_it_is_in_now(self):
        for model in EVENT_MODELS:
            with self.subTest(model=model):
                moved = new_camera(self.env, self.company, ip_address="10.0.0.63")
                event = self._event(model, moved, timedelta(days=40))
                moved.company_id = self.other
                self._clean_up(model)
                self.assertTrue(self._has_picture(event), "90 days there")
                moved.company_id = self.company
                self._clean_up(model)
                self.assertFalse(self._has_picture(event), "30 days here")

    def test_the_cameras_of_an_archived_company_keep_their_pictures(self):
        self.company.active = False
        for model in EVENT_MODELS:
            event = self._event(model, self.camera, timedelta(days=4000))
            self._clean_up(model)
            self.assertTrue(self._has_picture(event))

    def test_each_company_keeps_its_pictures_for_its_own_days(self):
        second = timedelta(seconds=1)
        for model in EVENT_MODELS:
            with self.subTest(model=model):
                cases = [
                    (self.camera, timedelta(days=30) - second, True),
                    (self.camera, timedelta(days=30), True),
                    (self.camera, timedelta(days=30) + second, False),
                    (self.other_camera, timedelta(days=31), True),
                    (self.other_camera, timedelta(days=90), True),
                    (self.other_camera, timedelta(days=90) + second, False),
                ]
                events = [self._event(model, camera, age) for camera, age, _ in cases]

                self._clean_up(model)

                self.assertEqual(
                    [self._has_picture(event) for event in events],
                    [stays for *_, stays in cases],
                )

    def test_without_a_number_of_days_a_picture_stays_with_its_event(self):
        # The last one is more days than there are in the calendar.
        for days in (0, False, 9_999_999):
            self.company.event_snapshot_lifetime = days
            for model in EVENT_MODELS:
                event = self._event(model, self.camera, timedelta(days=4000))
                self._clean_up(model)
                self.assertTrue(self._has_picture(event), (days, model))

    def _all_companies_keep(self, days):
        everybody = self.env["res.company"].with_context(active_test=False).search([])
        everybody.event_snapshot_lifetime = days

    def test_a_camera_of_no_company_keeps_them_as_long_as_anybody_does(self):
        """Nobody can say for how long on a screen, and a deleted picture does
        not come back: the longest term of all companies is used."""
        self._all_companies_keep(30)
        self.other.event_snapshot_lifetime = 90
        self.camera.company_id = False
        for archived in (False, True):
            self.other.active = not archived
            for model in EVENT_MODELS:
                with self.subTest(model=model, archived=archived):
                    recent = self._event(model, self.camera, timedelta(days=90))
                    old = self._event(model, self.camera, timedelta(days=90, seconds=1))
                    self._clean_up(model)
                    self.assertTrue(self._has_picture(recent))
                    self.assertFalse(self._has_picture(old))

    def test_a_camera_of_no_company_keeps_them_all_when_one_company_does(self):
        self._all_companies_keep(30)
        self.camera.company_id = False
        for days in (0, 9_999_999):
            self.other.event_snapshot_lifetime = days
            for model in EVENT_MODELS:
                with self.subTest(model=model, days=days):
                    event = self._event(model, self.camera, timedelta(days=4000))
                    self._clean_up(model)
                    self.assertTrue(self._has_picture(event))

    def test_a_camera_that_is_no_longer_used_does_not_keep_its_pictures(self):
        self.camera.active = False
        for model in EVENT_MODELS:
            old = self._event(model, self.camera, timedelta(days=31))
            self._clean_up(model)
            self.assertFalse(self._has_picture(old))

    def test_the_clean_up_goes_on_where_it_stopped(self):
        """It takes a part at a time, saves it, and asks to be called again."""
        for model in EVENT_MODELS:
            events = self.env[model].union(
                *(
                    self._event(model, self.camera, timedelta(days=40, hours=n))
                    for n in range(3)
                )
            )
            with (
                self.subTest(model=model),
                patch(CLEANUP + ".SNAPSHOTS_PER_BATCH", 1),
                patch(CLEANUP + ".BATCHES_PER_COMPANY", 2),
                patch.object(
                    type(self.env["ir.cron"]), "_commit_progress", autospec=True
                ) as saved,
            ):
                self.assertEqual(self._clean_up(model), (2, True))
                self.assertEqual(saved.call_count, 2, "each part is saved")
                self.assertEqual(self._clean_up(model), (1, False))
            self.assertFalse(self._pictures(events))
            self.assertEqual(len(events.exists()), 3)

    def test_one_picture_that_cannot_go_does_not_keep_the_others(self):
        model = "hr.rfid.event.system"
        events = [
            self._event(model, self.camera, timedelta(days=40)) for _n in range(3)
        ]
        held = self._pictures(events[0])
        Attachment = type(self.env["ir.attachment"])
        unlink = Attachment.unlink

        def refuses_one(files):
            if held in files:
                raise ValueError("this one does not go")
            return unlink(files)

        with (
            patch.object(Attachment, "unlink", refuses_one),
            self.assertLogs(OF_FILES, "ERROR") as log,
        ):
            self.assertEqual(self._clean_up(model), (2, False))
            with patch(CLEANUP + ".SNAPSHOTS_PER_BATCH", 1):
                self.assertEqual(
                    self._clean_up(model), (0, False), "not asked for again tonight"
                )
        self.assertIn("this one does not go", log.output[0])
        self.assertIn("could not be removed: [%d]" % held.id, log.output[1])
        self.assertEqual(
            [self._has_picture(event) for event in events], [True, False, False]
        )

    def test_what_is_wrong_in_one_company_does_not_stop_the_next(self):
        model = "hr.rfid.event.system"
        old = self._event(model, self.other_camera, timedelta(days=91))
        Company = type(self.company)
        real_cutoff = Company._lifetime_cutoff

        def cutoff(company, field_name):
            if company == self.company:
                # pylint: disable=translation-required
                raise ValueError("something is wrong here")
            return real_cutoff(company, field_name)

        with (
            patch.object(Company, "_lifetime_cutoff", cutoff),
            patch.object(self.env.cr, "rollback") as rollback,
            self.assertLogs(OF_COMPANIES, "ERROR"),
        ):
            self._clean_up(model)
        # Its own, and that of the cameras of no company, who ask every company.
        self.assertEqual(rollback.call_count, 2)
        self.assertFalse(self._has_picture(old))

    def test_the_log_says_how_many_went_and_nothing_on_a_quiet_night(self):
        model = "hr.rfid.event.system"
        self._event(model, self.camera, timedelta(days=31))
        with self.assertLogs(OF_FILES, "INFO") as log:
            self._clean_up(model)
        self.assertIn("Removed 1 picture(s)", log.output[0])
        with self.assertNoLogs(OF_FILES, "INFO"):
            self.assertEqual(self._clean_up(model), (0, False))

    def test_what_went_is_in_the_log_when_a_later_part_fails(self):
        """What is deleted is deleted: the log says it, whatever comes after."""
        model = "hr.rfid.event.system"
        for hours in range(3):
            self._event(model, self.camera, timedelta(days=40, hours=hours))
        saved = iter([None, ValueError("the connection was lost")])

        def commit_progress(*_args, **_kwargs):
            error = next(saved)
            if error:
                raise error

        with (
            patch(CLEANUP + ".SNAPSHOTS_PER_BATCH", 1),
            patch.object(
                type(self.env["ir.cron"]), "_commit_progress", commit_progress
            ),
            patch.object(self.env.cr, "rollback") as rollback,
            self.assertLogs(OF_FILES, "INFO") as log,
            self.assertLogs(OF_COMPANIES, "ERROR") as error,
        ):
            self._clean_up(model)
        rollback.assert_called_once_with()
        self.assertIn("Removed 1 picture(s)", log.output[0], "the saved part only")
        self.assertIn("could not be deleted", error.output[0])

    def test_the_nightly_clean_up_of_odoo_calls_it(self):
        for model in EVENT_MODELS:
            self.assertTrue(
                getattr(type(self.env[model])._gc_event_snapshots, "_autovacuum", False)
            )

    def test_a_new_company_keeps_them_thirty_days(self):
        self.assertEqual(self.company.event_snapshot_lifetime, 30)

    def test_a_negative_number_is_refused(self):
        company = self.company.with_context(lang="en_US")
        with self.assertRaises(ValidationError) as caught:
            company.event_snapshot_lifetime = -1
        self.assertIn(
            "0 to keep each picture as long as its event", str(caught.exception)
        )


@tagged("post_install", "-at_install", "polimex_ip_cam", "ipcam_pictures")
class TestTheTermIsSetOnTheScreen(HttpCase):
    _registry_readonly_enabled = False

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env["res.lang"]._activate_lang("en_US")
        cls.company = cls.env.company

    def setUp(self):
        super().setUp()
        self.company.event_snapshot_lifetime = 30

    def _on(self, size, touch):
        self.browser_size = size
        self.touch_enabled = touch

    def _settings_tour(self):
        user = new_test_user(
            self.env,
            login="picture_manager",
            groups="base.group_system,hr_rfid.hr_rfid_group_manager",
            lang="en_US",
        )
        events_kept = self.company.event_lifetime
        self.start_tour(
            "/odoo/settings", "ipcam_picture_term_settings_tour", login=user.login
        )
        self.env.invalidate_all()
        self.assertEqual(self.company.event_snapshot_lifetime, 45)
        self.assertEqual(self.company.event_lifetime, events_kept)

    def _company_tour(self):
        user = new_test_user(
            self.env,
            login="picture_manager",
            groups="base.group_erp_manager,hr_rfid.hr_rfid_group_manager",
            lang="en_US",
        )
        self.start_tour(
            "/odoo/action-base.action_res_company_form/%s" % self.company.id,
            "ipcam_picture_term_company_tour",
            login=user.login,
        )
        self.env.invalidate_all()
        self.assertEqual(self.company.event_snapshot_lifetime, 0)

    def test_a_manager_sets_it_in_the_settings_tour(self):
        self._settings_tour()

    def test_a_manager_sets_it_in_the_settings_on_a_phone_tour(self):
        self._on("375x667", True)
        self._settings_tour()

    def test_a_manager_sets_it_in_the_settings_on_a_tablet_tour(self):
        self._on("820x1180", True)
        self._settings_tour()

    def test_a_manager_sets_it_on_the_company_tour(self):
        self._company_tour()

    def test_a_manager_sets_it_on_the_company_on_a_phone_tour(self):
        self._on("375x667", True)
        self._company_tour()

    def test_a_manager_sets_it_on_the_company_on_a_tablet_tour(self):
        self._on("820x1180", True)
        self._company_tour()


@tagged("post_install", "-at_install", "polimex_ip_cam", "ipcam_pictures")
class TestAnEventWithoutItsPictureIsStillRead(HttpCase):
    """Somebody asks about a passage of two years ago: its picture is gone, all
    the rest is there."""

    _registry_readonly_enabled = False

    def _read_after_the_clean_up(self, model, action, tour):
        self.env["res.lang"]._activate_lang("en_US")
        moment = datetime(2024, 5, 14, 9, 30, 0)
        self.env.company.event_snapshot_lifetime = 30
        camera = new_camera(self.env, self.env.company, name="Barrier Of The Tour")
        values = {
            EVENT_MODELS[model]: moment,
            "camera_id": camera.id,
            "door_id": camera.reader_ids[0].door_id.id,
            "license_plate": PLATE,
            "anpr_confidence": 97,
            "snapshot": base64.b64encode(picture(64, 48)).decode(),
        }
        if model == "hr.rfid.event.user":
            values.update(reader_id=camera.reader_ids[0].id, event_action="2")
        else:
            values.update(event_action="39")
        # Somebody passed today as well: the list opens with today's events.
        today = {**values, EVENT_MODELS[model]: fields.Datetime.now()}
        del today["snapshot"]
        event = self.env[model].create(values)
        self.env[model].create(today)
        files = self.env["ir.attachment"].sudo()
        ours = [
            ("res_model", "=", model),
            ("res_field", "=", "snapshot"),
            ("res_id", "=", event.id),
        ]
        came_at(files.search(ours), moment)
        user = new_test_user(
            self.env,
            login="picture_reader",
            groups="hr_rfid.hr_rfid_group_viewer,polimex_ip_cam.group_cctv_user",
            lang="en_US",
            tz="UTC",
        )
        with patch.object(self.env.cr, "commit", self.env.flush_all):
            self.env[model]._gc_event_snapshots()
        self.assertFalse(files.search(ours))
        self.start_tour("/odoo/action-hr_rfid.%s" % action, tour, login=user.login)

    def _passage(self):
        self._read_after_the_clean_up(
            "hr.rfid.event.user",
            "hr_rfid_event_user_action",
            "ipcam_passage_without_picture_tour",
        )

    def _system_event(self):
        self._read_after_the_clean_up(
            "hr.rfid.event.system",
            "hr_rfid_event_system_action",
            "ipcam_system_event_without_picture_tour",
        )

    def _phone(self):
        self.browser_size = "375x667"
        self.touch_enabled = True

    def test_an_old_passage_is_read_tour(self):
        self._passage()

    def test_an_old_passage_is_read_on_a_phone_tour(self):
        self._phone()
        self._passage()

    def test_an_old_system_event_is_read_tour(self):
        self._system_event()

    def test_an_old_system_event_is_read_on_a_phone_tour(self):
        self._phone()
        self._system_event()
