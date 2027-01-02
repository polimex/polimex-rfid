# Copyright 2026 Polimex Holding Ltd..
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
"""Cameras that answer at the level of the network, and the ground to test on.

Everything of this module runs for real, the camera client included; only the
requests end here instead of at a device.
"""

import json
from contextlib import contextmanager
from datetime import timedelta
from unittest.mock import patch
from urllib.parse import urlsplit

import requests
from freezegun import freeze_time
from lxml import etree
from urllib3.exceptions import LocationParseError, ProtocolError

from odoo import SUPERUSER_ID, Command, api, fields
from odoo.tests.common import HttpCase, TransactionCase
from odoo.tools import mute_logger

from odoo.addons.hr_rfid.tests.common import read_english
from odoo.addons.polimex_ip_cam.helpers import camera_api
from odoo.addons.polimex_ip_cam.helpers.camera_api import HikvisionCamera

NOT_ACCEPTED = (
    '{"statusCode":6,"statusString":"Invalid XML Content",'
    '"subStatusCode":"badParameters","MErrCode":"0x38410029"}'
)

#: What the client raises when the camera took the request and gave no answer,
#: or only the beginning of one.
LOST = {
    "no answer in time": requests.exceptions.ReadTimeout("read timed out"),
    "cut in the middle": requests.exceptions.ChunkedEncodingError("broken"),
    "hung up": requests.exceptions.ConnectionError(
        ProtocolError("Connection aborted.")
    ),
}


class Answer:
    def __init__(self, status_code=200, text='{"statusCode":1}'):
        self.status_code = status_code
        self.text = text


class FakeCamera:
    """One camera: what is on its list, and whether it answers.

    :param legacy: speaks the older plate list (VCL) instead of the newer one
    """

    def __init__(self, legacy=False):
        self.legacy = legacy
        self.silent = False
        #: Plates it refuses; True refuses everything, as a wrong password does.
        self.refuses = ()
        #: Whether taking off a plate it does not hold is a refusal.
        self.refuses_unknown = False
        #: The words with which it refuses to show its list.
        self.refuses_reading = ""
        #: Pages of its list that come out otherwise: {number: text of the page}.
        self.odd_pages = {}
        self.plates = {}
        #: Every change it was asked for: ("add" | "remove", plate).
        self.asked = []
        #: How many times it was called at all.
        self.calls = 0
        #: Called with what is asked and for which plates before it is done; it
        #: may do something meanwhile, or raise as a request does.
        self.meanwhile = lambda what, plates: None
        #: Called the same way, and when it is asked which list it has ("probe").
        #: What it returns is the answer, in place of doing what was asked.
        self.instead = lambda what, plates: None

    def answer(self, method, url, data):
        self.calls += 1
        if self.silent:
            # The real text carries an address that is another every time.
            raise requests.exceptions.ConnectionError(
                "no route to host (object at 0x%x)" % self.calls
            )
        if url.endswith("/VCL/capabilities"):
            known = Answer(200 if self.legacy else 403, "notSupport")
            return self.instead("probe", []) or known
        if "barrierGate" in url:
            self.asked.append(("barrier", ""))
            return Answer()
        if url.endswith("/Entrance/VCL"):
            root = etree.fromstring(data)
            if method == "delete":
                return self._remove([node.text for node in root.iter("plateNum")])
            return self._add(
                {
                    node.findtext("plateNum"): {child.tag: child.text for child in node}
                    for node in root.iter("singleVCLData")
                }
            )
        if url.endswith("/searchLPListAudit"):
            self.meanwhile("read", [])
            if answer := self.instead("read", []):
                return answer
            if self.refuses_reading:
                return Answer(403, self.refuses_reading)
            asked = etree.fromstring(data)
            size = int(asked.findtext("maxResults"))
            start = int(asked.findtext("searchResultPosition"))
            page = self.page(list(self.plates)[start : start + size], len(self.plates))
            return Answer(text=self.odd_pages.get(start // size + 1, page))
        if self.legacy:
            return Answer(404, "notSupport")
        body = json.loads(data)
        if "DelLicensePlateAuditData" in url:
            return self._remove([body["CompoundCond"]["licensePlate"]])
        return self._add(
            {record["LicensePlate"]: record for record in body["LicensePlateInfoList"]}
        )

    @staticmethod
    def page(plates, total=None):
        """One page of the list; without a total it does not say how many."""
        count = "" if total is None else f"<totalMatches>{total}</totalMatches>"
        records = "".join(
            f"<LicensePlateInfo><LicensePlate>{plate}</LicensePlate></LicensePlateInfo>"
            for plate in plates
        )
        return f"<Result>{count}{records}</Result>"

    def _refused(self, plates):
        return self.refuses is True or any(plate in self.refuses for plate in plates)

    def _add(self, records):
        self.asked += [("add", plate) for plate in records]
        self.meanwhile("add", list(records))
        if answer := self.instead("add", list(records)):
            return answer
        # Neither kind takes a plate it already holds: seen on the newer one,
        # assumed of the older.
        if self._refused(records) or any(plate in self.plates for plate in records):
            return Answer(400, NOT_ACCEPTED)
        self.plates.update(records)
        return Answer()

    def _remove(self, plates):
        self.asked += [("remove", plate) for plate in plates]
        self.meanwhile("remove", plates)
        if answer := self.instead("remove", plates):
            return answer
        unknown = self.refuses_unknown and not self.plates.keys() & set(plates)
        if self.refuses is True or unknown:
            return Answer(400, NOT_ACCEPTED)
        for plate in plates:
            self.plates.pop(plate, None)
        return Answer()


def answered_by(devices):
    """The requests to these addresses are answered by the fakes.

    :param devices: {address: FakeCamera}, looked in at every request
    """

    def call(method):
        real = getattr(requests, method)

        def answer(url, data=None, **kwargs):
            address = urlsplit(url).hostname
            if ".." in address:
                # As the real client; the tests of Odoo stop the request before.
                raise LocationParseError(f"'{address}', label empty or too long")
            device = devices.get(address)
            if not device:
                # The test browser and the like.
                return real(url, data=data, **kwargs)
            return device.answer(method, url, data)

        return answer

    return patch.multiple(
        camera_api.requests,
        **{method: call(method) for method in ("get", "put", "post", "delete")},
    )


def allow_plates(camera, *numbers):
    """These plates have access; the camera itself was not told."""
    env = camera.env(context=dict(camera.env.context, no_hardware_commands=True))
    holder = env["res.partner"].create({"name": "Holder of Plates"})
    cards = env["hr.rfid.card"].create(
        [
            {
                "number": number,
                "card_type": env.ref("hr_rfid.hr_rfid_card_type_8").id,
                "contact_id": holder.id,
                "company_id": env.company.id,
            }
            for number in numbers
        ]
    )
    rels = env["cctv.camera.rfid.rel"].create(
        [{"camera_id": camera.id, "card_id": card.id} for card in cards]
    )
    return rels.with_env(camera.env)


class SavesCase(TransactionCase):
    """What follows a save happens in the test as well."""

    @contextmanager
    def _saved(self):
        """What is done inside is saved, and what follows a save happens."""
        yield
        self._save()

    @contextmanager
    def _other_cursors(self):
        """What runs inside opens cursors of its own and sees this test."""
        self.env.flush_all()
        if isinstance(self, HttpCase):
            yield
        else:
            with self.registry_test_mode():
                yield
        self.env.invalidate_all()

    def _save(self):
        with self._other_cursors():
            self.env.cr.postcommit.run()


class CameraCase(SavesCase):
    """A company with cameras, plates and a door behind each camera."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        read_english(cls.env)
        cls.env = cls.env(context=dict(cls.env.context, lang="en_US"))
        cls.Command = cls.env["cctv.camera.command"]
        cls.plate_type = cls.env.ref("hr_rfid.hr_rfid_card_type_8")
        cls.holder = cls.env["res.partner"].create({"name": "Plate Holder"})
        # What is in the database already is nobody's business here.
        cls.Command.search([]).unlink()
        cls.camera = cls._make_camera("192.0.2.11")

    def setUp(self):
        super().setUp()
        self.device = FakeCamera()
        self.devices = {self.camera.ip_address: self.device}

        answers = answered_by(self.devices)
        answers.start()
        self.addCleanup(answers.stop)

    def _new_camera(self, address, legacy=False):
        self.devices[address] = FakeCamera(legacy)
        return self._make_camera(address)

    @classmethod
    def _make_camera(cls, address):
        return cls.env["cctv.camera"].create(
            {
                "name": "Gate %s" % address,
                "company_id": cls.env.company.id,
                "ip_address": address,
                "username": "admin",
                "password": "x",
                "tz": "UTC",
            }
        )

    def _card(self, number, **vals):
        return self.env["hr.rfid.card"].create(
            {
                "number": number,
                "card_type": self.plate_type.id,
                "contact_id": self.holder.id,
                "company_id": self.env.company.id,
                **vals,
            }
        )

    def _on_list(self, card, camera=None, category="whitelist"):
        return self.env["cctv.camera.rfid.rel"].create(
            {
                "camera_id": (camera or self.camera).id,
                "card_id": card.id,
                "list_category": category,
            }
        )

    def _access_to(self, camera, holder=None):
        """The holder of the plates gets the door of the camera."""
        group = self.env["hr.rfid.access.group"].create(
            {
                "name": "Through the gate",
                "door_ids": [
                    Command.create(
                        {
                            "door_id": camera.reader_ids.door_ids[:1].id,
                            "time_schedule_id": self.env["hr.rfid.time.schedule"]
                            .search([], limit=1, order="number")
                            .id,
                        }
                    )
                ],
            }
        )
        return self.env["hr.rfid.access.group.contact.rel"].create(
            {"access_group_id": group.id, "contact_id": (holder or self.holder).id}
        )

    def _round(self):
        """The scheduled job runs once."""
        cron = self.env.ref("polimex_ip_cam.ir_cron_send_waiting_plates")
        with self._other_cursors():
            cron.method_direct_trigger()

    def _order(self, command_type, *numbers, camera=None):
        """An order for a camera as it stands in its list of commands."""
        return self.Command.create(
            {
                "camera_id": (camera or self.camera).id,
                "command_type": command_type,
                "request_data": json.dumps(
                    [
                        {"plateNum": number, "listType": "0"}
                        if command_type == "add_plate"
                        else {"plateNum": number}
                        for number in numbers
                    ]
                ),
            }
        )

    def _send_list(self, plates, camera=None):
        """What reloading the list does, for rows that are there."""
        camera = camera or self.camera
        allow_plates(camera, *plates)
        return self._order("add_plate", *plates, camera=camera)

    def _commands(self, camera=None):
        return self.Command.search(
            [("camera_id", "=", (camera or self.camera).id)], order="id"
        )


class WaitingCase(CameraCase):
    """Time goes by while plates wait for their camera."""

    def setUp(self):
        super().setUp()
        self.start = fields.Datetime.now().replace(microsecond=0)
        # The clock stands still: a second that passes before the first plate is
        # sent would put the next try after the "minute later" of the test.
        clock = freeze_time(self.start)
        clock.start()
        self.addCleanup(clock.stop)
        muted = mute_logger(
            "odoo.addons.polimex_ip_cam.helpers.camera_api",
            "odoo.addons.polimex_ip_cam.models.cctv_camera",
            "odoo.addons.polimex_ip_cam.models.cctv_camera_command",
        )
        muted.__enter__()
        self.addCleanup(muted.__exit__, None, None, None)

    def _round_after(self, minutes):
        with freeze_time(self.start + timedelta(minutes=minutes)):
            self._round()

    def _let_in(self, number="CB1001AA", camera=None):
        with self._saved():
            rel = self._on_list(self._card(number), camera)
        return rel

    def _counts(self, *devices):
        """How many requests each device got since the last look."""
        counts = [device.calls for device in devices]
        for device in devices:
            device.calls = 0
        return counts

    def _to_dos(self):
        return self.camera.activity_ids


class TwoPeopleCase(TransactionCase):
    """Two real transactions, saved for real and taken away after."""

    def setUp(self):
        super().setUp()
        self.device = FakeCamera()
        self.address = "192.0.2.41"
        for patcher in (
            answered_by({self.address: self.device}),
            patch.object(
                HikvisionCamera,
                "check_connection",
                return_value={"status": "connected"},
            ),
            mute_logger(
                "odoo.addons.polimex_ip_cam.helpers.camera_api",
                "odoo.addons.polimex_ip_cam.models.cctv_camera_command",
                # Two at the same moment: it is said of every such UPDATE.
                "odoo.sql_db",
            ),
        ):
            patcher.__enter__()
            self.addCleanup(patcher.__exit__, None, None, None)
        self.addCleanup(self._take_away)
        with self._another() as env:
            # Without a door and readers of its own: less to take away after.
            cameras = env["cctv.camera"].with_context(no_hardware_commands=True)
            camera = cameras.create(
                {
                    "name": "Gate of two",
                    "company_id": env.company.id,
                    "ip_address": self.address,
                    "username": "admin",
                    "password": "x",
                }
            )
            rels = allow_plates(camera, "CB1001AA", "CB1002AA", "CB1003AA", "CB1004AA")
            self.camera_id, self.stopped_id = camera.id, rels[0].card_id.id
            self.made = {
                "cctv.camera": camera.ids,
                "hr.rfid.card": rels.card_id.ids,
                "res.partner": rels.card_id.contact_id.ids,
            }

    def _another(self):
        """Another person: a cursor and a transaction of his own."""
        cursor = self.registry.cursor()
        cursor.execute("SET LOCAL lock_timeout = '10s'")

        class Person:
            def __enter__(self):
                return api.Environment(cursor, SUPERUSER_ID, {})

            def __exit__(self, failed, *_args):
                try:
                    # A request (retrying) has saved and closed it already.
                    if not failed and not cursor.closed:
                        cursor.commit()
                finally:
                    cursor.close()

        return Person()

    def _take_away(self):
        with self._another() as env:
            env = env(context={"no_hardware_commands": True, "active_test": False})
            for model, ids in getattr(self, "made", {}).items():
                env[model].browse(ids).exists().unlink()
