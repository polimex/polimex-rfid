# Copyright 2026 Polimex Holding Ltd.
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
"""Which validator decides about a scanned code, and what it is told to ask."""

from datetime import UTC, datetime, time, timedelta
from unittest.mock import patch
from zoneinfo import ZoneInfo

from odoo import fields
from odoo.tests.common import tagged

from odoo.addons.hr_rfid.models.hr_rfid_barcode_validator import (
    GRANTED,
    BarcodeVerdict,
)
from odoo.addons.hr_rfid.tests.barcode import BarcodeCase
from odoo.addons.hr_rfid.tests.test_a_controller_without_cards_asks_odoo import (
    UNUSED_INTERVALS,
    _schedule_data,
)


@tagged("post_install", "-at_install", "rfid", "rfid_barcode")
class TestWhichValidatorDecides(BarcodeCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.door = cls._open_the_door_to_everybody()
        cls.Validator = cls.env["hr.rfid.barcode.validator"]
        # Only the ones of this test, whatever the database holds.
        cls.cards = cls.env.ref("hr_rfid.hr_rfid_barcode_validator_card")
        (cls.Validator.search([]) - cls.cards).active = False
        cls.code = cls.employee_card.barcode_number

    def _decided(self):
        scan = self._scan_of(self._ask(self.code))
        return scan.verdict, scan.validator_id

    def test_a_validator_of_another_door_is_not_asked(self):
        self.assertEqual(self._decided(), ("granted", self.cards))
        self.cards.door_ids = self._a_module("481330", "3A3A")._bc_reader(1).door_ids

        self.assertEqual(self._decided(), ("unknown", self.Validator))

        self.cards.door_ids |= self.door
        self.assertEqual(self._decided(), ("granted", self.cards))

    def test_a_validator_that_is_off_is_not_asked(self):
        self.cards.active = False

        self.assertEqual(self._decided(), ("unknown", self.Validator))

    def test_the_first_that_knows_the_code_decides(self):
        second = self.cards.copy({"name": "Second", "sequence": 20})
        self.cards.sequence = 10
        self.assertEqual(self._decided(), ("granted", self.cards))

        second.sequence = 5

        self.assertEqual(self._decided(), ("granted", second))

    def test_the_next_one_is_asked_when_the_first_does_not_know(self):
        self.cards.pattern = "T[0-9]+"
        second = self.cards.copy({"name": "Second", "sequence": 20, "pattern": False})

        self.assertEqual(self._decided(), ("granted", second))

    def test_a_code_outside_the_pattern_is_not_looked_up(self):
        self.cards.pattern = "T[0-9]+"
        with patch.object(type(self.cards), "_bc_decide_card") as look_up:
            self.assertEqual(self._decided(), ("unknown", self.Validator))
        look_up.assert_not_called()

    def test_a_ticket_with_a_person_and_no_card_is_that_persons_pass(self):
        """A module may bring codes that are no access cards; whose they are is
        known all the same, on the pass as on the scan."""
        people = [self.test_partner, self.env["res.partner"].create({"name": "Next"})]
        for person in people:
            with patch.object(
                type(self.cards),
                "_bc_decide_card",
                return_value=BarcodeVerdict(GRANTED, person=person),
            ):
                answer = self._ask(self.code)
            self._report(answer)

            scan = self._scan_of(answer)
            self.assertEqual((scan.state, scan.contact_id), ("confirmed", person))
            self.assertEqual(
                self.UserEvent.search(
                    [("contact_id", "=", person.id)], order="id"
                ).mapped("event_action"),
                ["64", "1"],
                "also when the next person passes within seconds",
            )


@tagged("post_install", "-at_install", "rfid", "rfid_barcode")
class TestTheWorkingTimeOfTheDoor(BarcodeCase):
    """The hours are the ones on the clock at the door, not of the server."""

    MONDAY = 0

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.door = cls.module._bc_reader(1).door_ids
        cls.schedule = cls.env["hr.rfid.time.schedule"].search(
            [("company_id", "=", cls.company.id), ("number", "=", 1)], limit=1
        )
        cls.schedule.ts_data = _schedule_data(
            1, {cls.MONDAY: "06000800" + UNUSED_INTERVALS}
        )
        cls.test_ag_employee_1.add_doors(cls.door, cls.schedule)

    def _shown_on_monday_at(self, hour, minute):
        """The answer to the employee's code at this hour in Sofia."""
        # Two days ahead at least, so the card and its access have started.
        ahead = (fields.Datetime.now() + timedelta(days=2)).date()
        monday = ahead + timedelta(days=(self.MONDAY - ahead.weekday()) % 7)
        sofia = ZoneInfo("Europe/Sofia")
        moment = (
            datetime.combine(monday, time(hour, minute), tzinfo=sofia)
            .astimezone(UTC)
            .replace(tzinfo=None)
        )
        ago = int((fields.Datetime.now() - moment).total_seconds())
        with patch.object(fields.Datetime, "now", return_value=moment):
            return self._ask(self.employee_card.barcode_number, ago=ago)

    def test_within_the_hours_of_the_door(self):
        """06:30 in Sofia is 04:30 or 03:30 for the server."""
        answer = self._shown_on_monday_at(6, 30)

        self.assertEqual(answer["cmd"]["type"], 0, self._scan_of(answer).reason)

    def test_outside_the_hours_of_the_door(self):
        """09:30 in Sofia is 07:30 or 06:30 for the server: within the hours,
        if they were read by its clock."""
        answer = self._shown_on_monday_at(9, 30)

        scan = self._scan_of(answer)
        self.assertEqual((answer["cmd"]["type"], scan.verdict), (1, "denied"))
        self.assertEqual(scan.reason, "no_access_now")
        self.assertEqual(self._actions(self.employee_card), ["2"])
