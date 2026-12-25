# Copyright 2026 Polimex Holding Ltd.
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
"""The nine business processes of a door opened with a barcode or QR code.

One group of tests per process. What is expected is what the contract of the
module's barcode exchange and the approved processes say, never what the code
happens to return.
"""

import json
import time
from datetime import datetime, timedelta
from unittest.mock import patch

from psycopg2.errors import SerializationFailure

from odoo import fields
from odoo.exceptions import ConcurrencyError
from odoo.sql_db import db_connect
from odoo.tests.common import TransactionCase, new_test_user, tagged
from odoo.tools import mute_logger

from odoo.addons.hr_rfid.controllers.polimex import OLD_CLOUD_EVENT_PATH
from odoo.addons.hr_rfid.tests.barcode import (
    BARCODE_URL,
    EXCHANGE_LOGGER,
    KEY,
    KEY_AS_NUMBER,
    PREFIX,
    SCAN_LOGGER,
    SERIAL,
    BarcodeCase,
)

UNKNOWN_CODE = "ZZ-NOT-A-CARD"
# A receipt the module accepted itself: the 8 characters of the fiscal device,
# "*", and as many digits of the receipt number as its memory holds (4).
RECEIPT = "XX000001*0042"


@tagged("post_install", "-at_install", "rfid", "rfid_barcode")
class TestAnEmployeePassesWithABarcodeCard(BarcodeCase):
    """Process 1."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.door = cls._open_the_door_to_everybody()
        cls.zone = cls.env["hr.rfid.zone"].create(
            {
                "name": "Barcode Zone",
                "company_id": cls.company.id,
                "door_ids": [(6, 0, cls.door.ids)],
            }
        )

    def test_in_at_reader_one_and_out_at_reader_two(self):
        code = self.employee_card.barcode_number

        entry = self._ask(code)

        scan = self._scan_of(entry)
        self.assertEqual(
            entry,
            {"id": scan.id, "action": 4, "cmd": {"reader": 1, "type": 0}},
            "the module reads exactly this command: open at reader 1",
        )
        self.assertEqual((scan.code, scan.raw_code), (code, PREFIX + code))
        self.assertEqual((scan.verdict, scan.state), ("granted", "decided"))
        self.assertEqual(scan.employee_id, self.test_employee_id)
        self.assertEqual(self._actions(self.employee_card), ["64"])
        self.assertFalse(
            self.zone.employee_ids, "nobody is inside before the door has opened"
        )

        self._report(entry)

        self.assertEqual(scan.state, "confirmed")
        self.assertEqual(self._actions(self.employee_card), ["64", "1"])
        self.assertEqual(scan.pass_event_id.event_action, "1")
        self.assertEqual(scan.pass_event_id.event_time, scan.scanned_at)
        self.assertEqual(scan.pass_event_id.door_id, self.door)
        self.assertEqual(self.zone.employee_ids, self.test_employee_id)

        way_out = self._ask(code, reader=2)
        self.assertEqual(way_out["cmd"], {"reader": 2, "type": 0})
        self._report(way_out)

        self.assertFalse(self.zone.employee_ids, "the employee has left")
        self.assertEqual(
            self._scan_of(way_out).pass_event_id.reader_id.reader_type, "1"
        )

    def test_the_answer_is_an_array_and_nothing_around_it(self):
        reply = self._scans([self._quick(self.employee_card.barcode_number)])

        self.assertTrue(reply.text.startswith("["), reply.text)
        self.assertNotIn(": ", reply.text, "the module is sent compact JSON")
        self.assertTrue(reply.headers["Content-Type"].startswith("application/json"))

    def test_the_answer_reported_twice_is_one_pass(self):
        entry = self._ask(self.employee_card.barcode_number)

        self._report(entry)
        with self.assertNoLogs(SCAN_LOGGER, level="WARNING"):
            self._report(entry)

        self.assertEqual(self._actions(self.employee_card), ["64", "1"])

    def test_scans_from_firmware_that_says_less(self):
        """A build that names no quick scan and cuts no prefix, seconds old."""
        event = self._quick(self.employee_card.barcode_number)
        del event["q"], event["code"]
        event["data"] = self.employee_card.barcode_number

        reply = self._post(
            {"events": [event], "security": KEY, "serial": str(SERIAL)}
        ).json()

        self.assertEqual(reply[0]["cmd"], {"reader": 1, "type": 0})

    def test_a_module_whose_clock_is_not_set_lets_in_every_time(self):
        """Every scan of such a module has the time 0: the second visit of the
        day is not a repeat of the first."""
        code = self.employee_card.barcode_number

        first = self._ask(code, event_type=3)
        second = self._ask(code, event_type=3)

        self.assertEqual(first["cmd"]["type"], 0)
        self.assertEqual(second["cmd"]["type"], 0)
        self.assertNotEqual(first["id"], second["id"])
        self.assertIn("clock", self._scan_of(first).system_event_id.error_description)

    def test_a_clock_not_set_and_a_prefix_is_refused(self):
        """Older software sends such a scan only as read, and a module does not
        tell Odoo what prefix it is set to: the code is not known, the door stays
        shut, and the operator sees what was read and that the clock is not set."""
        as_read = PREFIX + self.employee_card.barcode_number
        refused = self._ask(as_read, event_type=3)

        self.assertEqual(refused["cmd"]["type"], 1)
        scan = self._scan_of(refused)
        self.assertEqual((scan.verdict, scan.code), ("unknown", as_read))
        self.assertEqual((scan.code_kind, scan.raw_code), ("0", False))
        self.assertFalse(scan.card_id)
        self.assertTrue(any("clock" in text for text in self._module_events()))

    def test_a_clock_not_set_and_the_code_without_the_prefix(self):
        """Newer software cuts the prefix off itself and tells a barcode (1)
        from a card (2): either is let in by the card, at the time of Odoo."""
        cards = self.env.ref("hr_rfid.hr_rfid_barcode_validator_card")
        # What the validator is asked about is the code, not what was read.
        cards.pattern = "[0-9A-F]{8}"
        code = self.employee_card.barcode_number
        for kind in (1, 2):
            with self.subTest(kind=kind):
                event = self._quick(code, event_type=3, bc_t=kind)
                self.assertEqual(
                    (event["data"], event["code"], event["timestamp"]),
                    (PREFIX + code, code, 0),
                )
                shown_at = fields.Datetime.now()
                answer = self._scans([event]).json()[0]

                self.assertEqual(answer["cmd"], {"reader": 1, "type": 0})
                scan = self._scan_of(answer)
                self.assertEqual((scan.code, scan.raw_code), (code, PREFIX + code))
                self.assertEqual(scan.code_kind, str(kind))
                self.assertEqual(scan.validator_id, cards)
                self.assertEqual(
                    (scan.card_id, scan.employee_id),
                    (self.employee_card, self.test_employee_id),
                )
                self.assertGreaterEqual(scan.scanned_at, shown_at)
                self.assertIn("clock", scan.system_event_id.error_description)

    def test_a_clock_not_set_and_a_module_with_no_prefixes(self):
        """It has nothing to cut off: the code is the whole scan, a barcode (1)."""
        code = self.employee_card.barcode_number
        event = self._quick(code, event_type=3, bc_t=1, data=code)
        self.assertEqual((event["data"], event["code"]), (code, code))

        answer = self._scans([event]).json()[0]

        self.assertEqual(answer["cmd"], {"reader": 1, "type": 0})
        scan = self._scan_of(answer)
        self.assertEqual((scan.code, scan.raw_code), (code, False))
        self.assertEqual((scan.code_kind, scan.card_id), ("1", self.employee_card))
        self.assertIn("clock", scan.system_event_id.error_description)

    def test_a_clock_not_set_is_answered_without_being_told_to(self):
        """Software that does not send ``q``: alone and with its reader, the scan
        comes at once and somebody is waiting, in both shapes. Firmware 1.66 and
        1.69 send no ``bc_t`` with such a scan."""
        code = self.employee_card.barcode_number
        for more in ({}, {"bc_t": 1}, {"bc_t": 2}):
            with self.subTest(**more):
                event = self._quick(code, event_type=3, **more)
                del event["q"]
                if not more:
                    del event["bc_t"]
                reply = self._scans([event]).json()
                self.assertEqual([c["cmd"]["type"] for c in reply], [0])

    def test_answers_that_do_not_fit_are_not_sent_and_not_hidden(self):
        """The module reads 2048 bytes: what it is sent is whole, and what was
        left out is not written down as sent."""
        code = self.employee_card.barcode_number
        events = [self._quick("%s-%s" % (UNKNOWN_CODE, n)) for n in range(60)]
        events[0] = self._quick(code)

        with self.assertLogs(EXCHANGE_LOGGER, level="WARNING") as said:
            reply = self._scans(events)

        self.assertLessEqual(len(reply.content), 1900)
        sent = reply.json()
        self.assertTrue(0 < len(sent) < 60)
        self.assertEqual(sent[0]["cmd"], {"reader": 1, "type": 0})
        self.assertIn("%s of its 60" % (60 - len(sent)), said.output[0])
        self.assertEqual(self.Exchange.search([], limit=1).reply, reply.text)
        self.assertEqual(
            self.Scan.search_count([("webstack_id", "=", self.module.id)]), 60
        )


@tagged("post_install", "-at_install", "rfid", "rfid_barcode")
class TestAClientPassesWithATicket(BarcodeCase):
    """Process 2."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._open_the_door_to_everybody()

    def test_the_visits_run_out(self):
        self.test_partner_ag_rel.write({"visits_counting": True, "permitted_visits": 1})
        code = self.client_card.barcode_number

        entry = self._ask(code)
        self.assertEqual(entry["cmd"]["type"], 0)
        self.assertEqual(self.test_partner_ag_rel.visits_counter, 0)
        self._report(entry)
        self.assertEqual(self.test_partner_ag_rel.visits_counter, 1)

        again = self._ask(code)

        self.assertEqual(again["cmd"], {"reader": 1, "type": 1})
        self.assertEqual(self._actions(self.client_card), ["64", "1", "2"])
        self._report(again)
        self.assertEqual(self.test_partner_ag_rel.visits_counter, 1)

    def test_going_out_takes_no_visit(self):
        self.test_partner_ag_rel.write({"visits_counting": True, "permitted_visits": 5})

        self._report(self._ask(self.client_card.barcode_number, reader=2))

        self.assertEqual(self.test_partner_ag_rel.visits_counter, 0)

    def test_a_visit_the_module_let_in_itself_counts_too(self):
        """Reported later, from its memory: one entry, one exit, one refusal."""
        self.test_partner_ag_rel.write({"visits_counting": True, "permitted_visits": 5})
        code = self.client_card.barcode_number
        kept = [
            self._kept(code, 0, 900),
            self._kept(code, 0, 800, port=2),
            self._kept(code, 1, 700),
        ]

        self._scans(kept)
        self._scans(kept)

        self.assertEqual(self._actions(self.client_card), ["1", "1", "2"])
        self.assertEqual(self.test_partner_ag_rel.visits_counter, 1)

    def test_an_expired_ticket_is_refused(self):
        self.client_card.deactivate_on = fields.Datetime.now() - timedelta(minutes=5)

        refused = self._ask(self.client_card.barcode_number)

        self.assertEqual(refused["cmd"]["type"], 1)
        self.assertEqual(self._scan_of(refused).verdict, "denied")
        self.assertEqual(self._scan_of(refused).contact_id, self.test_partner)
        self.assertEqual(self._actions(self.client_card), ["2"])


@tagged("post_install", "-at_install", "rfid", "rfid_barcode")
class TestARefusalSaysWhy(BarcodeCase):
    """Process 3."""

    def test_a_code_nobody_knows(self):
        refused = self._ask(UNKNOWN_CODE)

        scan = self._scan_of(refused)
        self.assertEqual(
            refused, {"id": scan.id, "action": 4, "cmd": {"reader": 1, "type": 1}}
        )
        self.assertEqual((scan.verdict, scan.code), ("unknown", UNKNOWN_CODE))
        self.assertTrue(scan.reason)
        self.assertTrue(scan.door_id)
        self.assertEqual(
            scan.system_event_id.error_description, "Could not find the card"
        )
        self.assertFalse(scan.event_id)

    def test_a_card_without_rights_for_the_door(self):
        """The door is new and in no access group yet."""
        refused = self._ask(self.employee_card.barcode_number)

        scan = self._scan_of(refused)
        self.assertEqual(refused["cmd"]["type"], 1)
        self.assertEqual(
            (scan.verdict, scan.employee_id), ("denied", self.test_employee_id)
        )
        self.assertTrue(scan.reason)
        self.assertEqual(scan.event_id.event_action, "2")
        self._report(refused)
        self.assertFalse(scan.pass_event_id, "a refusal carried out is no pass")

    def test_a_card_of_another_kind_does_not_open_as_a_barcode(self):
        """NEGATIVE: the number of a plastic card, printed as a code, is refused."""
        self._open_the_door_to_everybody()
        plastic = self.test_card_employee
        self.assertNotEqual(plastic.card_type, self.barcode_type)

        self.assertEqual(self._ask(plastic.barcode_number)["cmd"]["type"], 1)

    def test_a_code_of_a_wrong_length_or_prefix(self):
        """The module could not check the code; Odoo knows it, or does not."""
        self._open_the_door_to_everybody()
        code = self.employee_card.barcode_number
        for event_type, shown, expected in (
            (6, code, 0),
            (6, "123", 1),
            (7, "#" + code, 1),
        ):
            answer = self._ask(shown, event_type=event_type)
            scan = self._scan_of(answer)
            self.assertEqual(answer["cmd"]["type"], expected, (event_type, shown))
            self.assertEqual((scan.code, scan.fw_type), (shown, str(event_type)))

        self._scans([self._kept("456", 6, 900), self._kept("#789", 7, 800)])

        for shown, text in (("456", "length"), ("#789", "prefix")):
            scan = self.Scan.search([("code", "=", shown)])
            self.assertEqual(scan.state, "history")
            self.assertIn(text, scan.system_event_id.error_description)

    def test_a_scan_that_cannot_be_read_does_not_stop_the_others(self):
        """The readable one is recorded, and the others are not passed over in
        silence: the request and a system event say so."""
        code = self.client_card.barcode_number
        unreadable = [
            {"type": "x"},
            self._kept(code, 99, 7000),
            "not a scan",
            dict(self._kept(code, 0, 0), timestamp="yesterday"),
        ]
        with mute_logger(EXCHANGE_LOGGER):
            reply = self._scans([*unreadable, self._kept(code, 0, 7200)])

        self.assertEqual((reply.status_code, reply.json()), (200, []))
        self.assertEqual(self._actions(self.client_card), ["1"])
        exchange = self.Exchange.search([], limit=1)
        self.assertEqual(exchange.state, "done")
        self.assertIn("4 of the scans", exchange.error)
        told = [text for text in self._module_events() if "could not be read" in text]
        self.assertEqual(len(told), 1)

    def test_a_list_that_is_no_list_is_not_passed_over_either(self):
        with mute_logger(EXCHANGE_LOGGER, SCAN_LOGGER):
            for document in (
                {"events": {"type": 2}},
                {"results": "x"},
                {"results": [{"id": "x", "result": 0}]},
                {"results": [{"id": 10**30, "result": 0}]},
            ):
                reply = self._post({**document, "security": KEY, "serial": SERIAL})
                self.assertEqual((reply.status_code, reply.json()), (200, []))
                self.assertIn("1 of the", self.Exchange.search([], limit=1).error)

    def test_a_request_read_whole_shows_no_error(self):
        """NEGATIVE."""
        self._ask(UNKNOWN_CODE)

        self.assertFalse(self.Exchange.search([], limit=1).error)

    def test_bytes_that_are_not_text_are_still_answered(self):
        """A receipt is coded in ISO 8859-5 and its bytes come raw; at the old
        addresses too, where Odoo itself reads the body as text."""
        raw = b"\xbd\xde\xdc\xd5\xe0"
        for url in (BARCODE_URL, OLD_CLOUD_EVENT_PATH, "/hr/rfid/event"):
            event = json.dumps(self._quick("CODE"))
            body = (
                '{"events":[%s],"security":"%s","serial":%s}' % (event, KEY, SERIAL)
            ).encode()

            reply = self._post(body.replace(b"CODE", raw), url)

            self.assertEqual(reply.json()[0]["cmd"], {"reader": 1, "type": 1}, url)
            exchange = self.Exchange.search([], limit=1)
            self.assertTrue(exchange.body_is_latin1, url)
            self.assertEqual(exchange.state, "done")
            self.assertEqual(exchange.scan_ids.code, raw.decode("latin-1"), url)

    def test_signs_the_database_cannot_hold_do_not_stop_the_module(self):
        """Refused by the database, the request would come again for ever. A
        code longer than an index row is told from its repeat all the same."""
        for code in ("A\x00B", "A\ud800B", "L" * 5000):
            event = self._quick(code)
            for _time in range(2):
                self.assertEqual(self._scans([event]).status_code, 200)
            self.assertEqual(self.Exchange.search([], limit=1).state, "done")

        self.assertEqual(
            self.Scan.search([("webstack_id", "=", self.module.id)]).mapped("code"),
            ["L" * 5000, "A?B", "AB"],
        )


@tagged("post_install", "-at_install", "rfid", "rfid_barcode")
class TestApprovedButTheDoorStayedShut(BarcodeCase):
    """Process 4."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._open_the_door_to_everybody()

    def test_the_answer_came_too_late(self):
        entry = self._ask(self.employee_card.barcode_number)

        self._report(entry, result=11)

        scan = self._scan_of(entry)
        self.assertEqual((scan.state, scan.result_code), ("not_opened", 11))
        self.assertFalse(scan.pass_event_id)
        self.assertEqual(self._actions(self.employee_card), ["64"])

    def test_the_module_never_said(self):
        entry = self._ask(self.employee_card.barcode_number)
        scan = self._scan_of(entry)
        cron = self.env.ref("hr_rfid.hr_rfid_barcode_expire_cron")

        cron.method_direct_trigger()
        self.assertEqual(scan.state, "decided", "a minute has not gone by yet")

        scan.decided_at -= timedelta(seconds=61)
        cron.method_direct_trigger()

        self.assertEqual(scan.state, "unconfirmed")
        self.assertEqual(self._actions(self.employee_card), ["64"])

        self._report(entry)

        self.assertEqual(scan.state, "confirmed", "it did say, only late")
        self.assertEqual(self._actions(self.employee_card), ["64", "1"])

    def test_the_module_could_not_carry_out_the_answer(self):
        """A fault to look into, and not a person who was too slow: somebody is
        told. An answer that came too late is told to nobody."""
        late = self._ask(self.employee_card.barcode_number)
        self._report(late, result=11)
        self.assertFalse(self._module_events())
        told = 0
        for card, state in (
            (self.client_card.barcode_number, "not_opened"),
            (UNKNOWN_CODE, "confirmed"),
        ):
            answer = self._ask(card)
            with self.assertLogs(SCAN_LOGGER, level="ERROR"):
                self._report(answer, result=5)

            scan = self._scan_of(answer)
            self.assertEqual((scan.state, scan.result_code), (state, 5))
            self.assertFalse(scan.pass_event_id)
            told += 1
            self.assertEqual(
                len([t for t in self._module_events() if "could not carry out" in t]),
                told,
                "one more, about this answer",
            )

    def test_the_answers_of_another_module_change_nothing(self):
        """NEGATIVE: a module speaks for its own scans only. A door may have
        opened for it, so the log says it."""
        entry = self._ask(self.employee_card.barcode_number)
        self._a_module("481299", "9F8E")

        with self.assertLogs(SCAN_LOGGER, level="WARNING") as log:
            self._post(
                {
                    "results": [{"data": 17, "id": entry["id"], "result": 0}],
                    "security": 0x9F8E,
                    "serial": "481299",
                }
            )
        self.assertIn("481299", log.output[0])
        self.assertIn("scan %s" % entry["id"], log.output[0])

        self.assertEqual(self._scan_of(entry).state, "decided")
        self.assertEqual(self._actions(self.employee_card), ["64"])


@tagged("post_install", "-at_install", "rfid", "rfid_barcode")
class TestAModuleThatWasOffline(BarcodeCase):
    """Process 5."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.door = cls._open_the_door_to_everybody()

    def _the_kept_scans(self):
        employee, client = (
            self.employee_card.barcode_number,
            self.client_card.barcode_number,
        )
        return [
            self._kept(employee, 0, 7200),
            self._kept(client, 1, 7100),
            self._kept(client, 5, 7000),
            self._kept(employee, 4, 6900, port=2),
            self._kept(UNKNOWN_CODE, 2, 6800),
        ]

    def test_the_old_scans_are_history(self):
        reply = self._scans(self._the_kept_scans())

        self.assertEqual((reply.status_code, reply.json()), (200, []))
        self.assertEqual(self._actions(self.employee_card), ["1", "4"])
        self.assertEqual(self._actions(self.client_card), ["2", "2"])
        scans = self.Scan.search([("webstack_id", "=", self.module.id)])
        self.assertEqual(len(scans), 5)
        self.assertEqual(set(scans.mapped("state")), {"history"})
        self.assertFalse(any(scans.mapped("verdict")), "nobody decides the past")
        way_out = scans.filtered(lambda s: s.fw_type == "4")
        self.assertEqual(way_out.reader_id.number, 2, "port 2 is reader 2")
        unknown = scans.filtered(lambda s: s.fw_type == "2")
        self.assertTrue(unknown.system_event_id)
        self.assertFalse(unknown.event_id)

    def test_sent_again_they_are_not_recorded_twice(self):
        kept = self._the_kept_scans()
        self._scans(kept)
        before = self.UserEvent.search_count([]), self.SystemEvent.search_count([])

        reply = self._scans(kept)

        self.assertEqual((reply.status_code, reply.json()), (200, []))
        self.assertEqual(
            self.Scan.search_count([("webstack_id", "=", self.module.id)]), 5
        )
        self.assertEqual(
            (self.UserEvent.search_count([]), self.SystemEvent.search_count([])), before
        )

    def test_a_scan_already_answered_comes_back_with_the_old_ones(self):
        """The reader gave up waiting and kept the scan: by its code without
        the prefix, and with the port in the place of the reader (0, or 2 for a
        reader the first answer called 1)."""
        asked = self._quick(self.employee_card.barcode_number)
        self._scans([asked])
        for port in (0, 2):
            kept = dict(asked, data=asked["code"], where=port, bc_t=0)
            del kept["q"], kept["code"]

            reply = self._scans([kept])

            self.assertEqual(reply.json(), [], port)
            self.assertEqual(
                self.Scan.search_count([("webstack_id", "=", self.module.id)]), 1, port
            )
        self.assertEqual(self._actions(self.employee_card), ["64"])

    def test_a_pass_sent_again_from_another_port_is_one_pass(self):
        kept = self._kept(self.employee_card.barcode_number, 0, 900, port=1)
        self._scans([kept])
        self._scans([dict(kept, where=2)])

        self.assertEqual(self._actions(self.employee_card), ["1"])

    def test_an_old_or_accompanied_scan_of_older_firmware_opens_nothing(self):
        """NEGATIVE: firmware that names no quick scan and calls the reader 1.
        An hour old, or not alone, it is no scan somebody waits for."""

        def said_less(ago):
            event = self._quick(self.employee_card.barcode_number, ago=ago)
            del event["q"], event["code"]
            return dict(event, data=self.employee_card.barcode_number)

        for events in ([said_less(3600)], [said_less(0), said_less(0)]):
            self.assertEqual(self._scans(events).json(), [])

        scans = self.Scan.search([("webstack_id", "=", self.module.id)])
        self.assertEqual(scans.mapped("state"), ["history"] * 3)
        self.assertFalse(self._actions(self.employee_card))

    def test_scans_with_no_time_are_all_recorded(self):
        """With no time nothing tells the next scan of a code from a repeat."""
        event = dict(self._kept(self.employee_card.barcode_number, 3, 0), timestamp=0)
        self._scans([event])
        self._scans([event])

        scans = self.Scan.search([("webstack_id", "=", self.module.id)])
        self.assertEqual(scans.mapped("state"), ["history"] * 2)
        self.assertFalse(self._actions(self.employee_card))

    def test_one_fresh_scan_from_the_memory_opens_nothing(self):
        """NEGATIVE: seconds old and alone, but kept - nobody waits for it.

        One with the clock not set as well: it has no time to be judged by. A kept
        scan has ``bc_t`` 0, also in the builds that name the reader and not the
        port."""
        code = self.employee_card.barcode_number
        for event in (
            self._kept(code, 2, 3),
            dict(self._kept(code, 3, 0), timestamp=0),
            dict(self._kept(code, 3, 0, port=1), timestamp=0),
            dict(self._kept(code, 3, 0, port=2), timestamp=0),
        ):
            reply = self._scans([event])
            self.assertEqual(reply.json(), [])

        self.assertEqual(
            set(
                self.Scan.search([("webstack_id", "=", self.module.id)]).mapped("state")
            ),
            {"history"},
        )
        self.assertFalse(self._actions(self.employee_card))

    def test_receipts_are_passes_of_nobody_in_particular(self):
        """Two people one behind the other, three seconds apart."""
        with self.assertNoLogs(
            "odoo.addons.hr_rfid.models.hr_rfid_event_user", level="WARNING"
        ):
            self._scans(
                [self._kept(RECEIPT, 0, 600), self._kept("XX000001*0043", 0, 597)]
            )

        passes = self.UserEvent.search(
            [("reader_id.barcode_webstack_id", "=", self.module.id)]
        )
        self.assertEqual(passes.mapped("event_action"), ["1", "1"])
        self.assertFalse(passes.employee_id or passes.contact_id or passes.card_id)
        first = self.Scan.search([("code", "=", RECEIPT)]).event_id
        self.assertEqual(
            json.loads(first.more_json),
            {"fiscal_device": "XX000001", "receipt": "0042"},
        )


@tagged("post_install", "-at_install", "rfid", "rfid_barcode")
class TestTheFirstStartOfASite(BarcodeCase):
    """Process 6."""

    def _the_door_is_there(self, readers):
        self.env.invalidate_all()
        self.assertEqual(
            sorted(self.module.barcode_reader_ids.mapped("number")), sorted(readers)
        )
        door = self.module.barcode_door_id
        self.assertEqual(len(self.module.barcode_reader_ids.door_ids), 1, "one door")
        self.assertEqual(door.company_id, self.module.company_id)
        self.assertEqual(door.card_type, self.barcode_type)
        self.assertFalse(self.module.controllers, "no controller is invented")
        self.assertFalse(
            self.env["hr.rfid.command"].search_count(
                [("webstack_id", "=", self.module.id)]
            )
        )

    def test_the_first_scan_makes_the_door(self):
        self.assertFalse(self.module.barcode_reader_ids)

        self._ask(UNKNOWN_CODE, reader=2)
        self._the_door_is_there([2])
        self._ask(UNKNOWN_CODE, reader=1)
        self._ask(self.client_card.barcode_number, reader=1)

        self._the_door_is_there([1, 2])

    def test_the_door_belongs_to_the_company_of_the_module(self):
        other = self.env["res.company"].create({"name": "Barcode Other Company"})
        self._a_module("481300", "77AA", company=other)

        self._post(
            {"events": [self._quick("X1")], "security": "77AA", "serial": 481300}
        )

        door = self.env["hr.rfid.door"].search(
            [("reader_ids.barcode_webstack_id.serial", "=", "481300")]
        )
        self.assertEqual(door.company_id, other)

    def test_the_settings_page_of_the_module_makes_the_door(self):
        class Answer:
            status_code = 200

            def json(self):
                return {
                    "sdk": {"devFound": 0},
                    "netConfig": {"Host_Name": "barcode"},
                    "uartConfig": [
                        {"port": 0, "usage": 2},
                        {"port": 1, "usage": 1},
                        {"port": 2, "usage": 2},
                    ],
                }

        self.module.write({"behind_nat": False, "last_ip": "192.0.2.10"})
        with patch(
            "odoo.addons.hr_rfid.models.hr_rfid_webstack.requests.get",
            return_value=Answer(),
        ):
            said = self.module.get_controllers()

        self._the_door_is_there([1, 2])
        self.assertEqual(said["params"]["type"], "success", "nothing went wrong")
        self.assertIn("Barcode page", said["params"]["message"])

    def test_a_module_with_nothing_on_it_says_so_as_before(self):
        """NEGATIVE."""

        class Answer:
            status_code = 200

            def json(self):
                return {"sdk": {"devFound": 0}, "netConfig": {}}

        self.module.write({"behind_nat": False, "last_ip": "192.0.2.10"})
        with patch(
            "odoo.addons.hr_rfid.models.hr_rfid_webstack.requests.get",
            return_value=Answer(),
        ):
            said = self.module.get_controllers()

        self.assertEqual(said["params"]["type"], "warning")
        self.assertIn("No controllers", said["params"]["message"])

    def test_the_greeting_of_the_module_makes_the_door(self):
        self.env["ir.config_parameter"].sudo().set_param("hr_rfid.ws_fw_secret", "")
        self.module.action_ws_enable()
        self._greet({"bc": {"r": [1], "cu": 1, "cv": 1, "p": [[0, 0, 0]] * 3, "fq": 1}})

        self._the_door_is_there([1])
        self.assertEqual(self._flags(), [True] * 3, "the page warns about receipts")

        self._greet({"evq": 1}, "hb")
        self.assertEqual(self._flags(), [True] * 3, "a heartbeat with no news")
        self._greet({"bc": {"r": [], "cu": 0, "cv": 0, "p": [], "fq": 0}}, "hb")
        self.assertEqual(self._flags(), [False] * 3)
        self._the_door_is_there([1])

    def test_a_greeting_without_a_barcode_reader_after_one_with(self):
        """The reader port was taken off while the module was not connected."""
        self.env["ir.config_parameter"].sudo().set_param("hr_rfid.ws_fw_secret", "")
        self.module.action_ws_enable()
        self._greet({"bc": {"r": [1], "cu": 1, "cv": 1, "p": [[0, 0, 0]] * 3, "fq": 1}})
        self._greet({"evq": 1})

        self.assertEqual(self._flags(), [False] * 3)
        self._the_door_is_there([1])

    def _flags(self):
        self.env.invalidate_all()
        return [
            self.module.barcode_cloud_use,
            self.module.barcode_cloud_validation,
            self.module.barcode_local_fiscal,
        ]

    def test_a_deleted_door_is_made_again(self):
        self._ask(UNKNOWN_CODE)
        self._ask(UNKNOWN_CODE, reader=2)
        # The scans and the door are of one transaction here, and PostgreSQL
        # checks such rows again; on a site they were written long ago.
        self.Exchange.search([("webstack_id", "=", self.module.id)]).unlink()
        self.module.barcode_door_id.unlink()

        self._ask(UNKNOWN_CODE, reader=2)
        self._ask(UNKNOWN_CODE)

        self._the_door_is_there([1, 2])

    def test_the_mode_of_a_barcode_reader_sends_nothing(self):
        """There is no controller behind it to tell."""
        reader = self.module._bc_reader(1)

        reader.mode = "02"

        self.assertEqual(reader.mode, "02")
        self._the_door_is_there([1])

    def test_a_module_nobody_registered(self):
        """With the setting to accept new modules its first scan registers it,
        switched off, as a report does; it opens nothing until the operator
        switches it on. The factory key registers nobody."""
        self.env["ir.config_parameter"].sudo().set_param(
            "hr_rfid.save_new_webstacks", "True"
        )
        Module = self.env["hr.rfid.webstack"].with_context(active_test=False)
        scan = {"events": [self._quick("X1")], "serial": 381305}

        self.assertEqual(self._post({**scan, "security": "0000"}).status_code, 403)
        self.assertFalse(Module.search([("serial", "=", "381305")]))

        self.assertEqual(self._post({**scan, "security": "5D5D"}).status_code, 403)
        self.module = Module.search([("serial", "=", "381305")])
        self.assertEqual((self.module.sudo().key, self.module.active), ("5D5D", False))
        self.assertFalse(self.module.barcode_reader_ids)

        self.module.active = True
        reply = self._post({**scan, "security": "5D5D"})

        self.assertEqual(reply.json()[0]["cmd"], {"reader": 1, "type": 1})
        self._the_door_is_there([1])

    def test_a_module_without_a_key_takes_its_first_one(self):
        """But never the factory one: such a request is refused, and whoever
        looks after the module is told what to do."""
        module = self._a_module("481306", False)
        for key, status in (("0000", 403), ("5E5E", 200), ("5F5F", 403)):
            reply = self._post(
                {"events": [self._quick("X1")], "security": key, "serial": 481306}
            )
            self.assertEqual(reply.status_code, status, key)
            if key == "0000":
                self.assertFalse(module.sudo().key)

        self.assertEqual(module.sudo().key, "5E5E")
        self.assertTrue(
            any("no key of its own" in text for text in self._module_events(module))
        )

    def _greet(self, cap, kind="hello"):
        message = {
            "v": 3,
            "s": self.module.serial,
            "k": self.module.sudo().key,
            "t": kind,
            "fw": "2.01",
            "ctrl": [],
            "cap": cap,
        }
        with patch.object(type(self.env["bus.bus"]), "_sendone"):
            self.env["ir.websocket"]._serve_ir_websocket("hr_rfid", message)

    def test_a_module_without_a_barcode_reader_gets_none(self):
        """NEGATIVE."""
        self.env["ir.config_parameter"].sudo().set_param("hr_rfid.ws_fw_secret", "")
        self.module.action_ws_enable()
        self._greet({"evq": 1})

        self.assertFalse(self.module.barcode_reader_ids)


@tagged("post_install", "-at_install", "rfid", "rfid_barcode")
class TestAModuleThatIsNotAccepted(BarcodeCase):
    """Process 7."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env["ir.config_parameter"].sudo().set_param(
            "hr_rfid.save_new_webstacks", "False"
        )
        cls.Fail = cls.env["hr.rfid.barcode.auth.fail"]

    def _knock(self, key="BAD1", serial=SERIAL, url=BARCODE_URL):
        return self._post(
            {"events": [self._quick("X1")], "security": key, "serial": serial}, url
        )

    def _assert_refused(self, reply):
        self.assertEqual((reply.status_code, reply.text), (403, ""))

    def test_every_refusal_is_the_same(self):
        self._a_module("481301", "77AB", active=False)
        refusals = [
            self._knock(serial=499999),
            self._knock(key="BAD1"),
            self._knock(serial=481301, key="77AB"),
            self._knock(key="0000"),
            self._knock(key=""),
            self._knock(key=None),
            self._knock(serial="not a number"),
            self._knock(serial=0),
            self._knock(serial=-SERIAL),
            self._knock(serial=10**12),
            self._post(b'{"events":[],"security":"1A2B","serial":1e999}'),
            self._post(b'{"events":[],"security":"1A2B","serial":NaN}'),
            self._post(b"[" * 100000),
            self._post(b"not json"),
            self._post([1]),
            self._post({"events": []}),
        ]

        for reply in refusals:
            self._assert_refused(reply)
        names = {
            frozenset(name for name in r.headers if name != "Date") for r in refusals
        }
        self.assertEqual(len(names), 1, "the headers do not tell them apart either")
        self.assertFalse(self.Exchange.search_count([]))
        self.assertFalse(self.Scan.search_count([]))
        self.assertFalse(
            self.env["hr.rfid.webstack"].search_count([("serial", "=", "499999")])
        )

    def test_a_body_that_cannot_be_read_is_in_the_log_without_its_text(self):
        with self.assertLogs(
            "odoo.addons.hr_rfid.controllers.main", level="INFO"
        ) as said:
            self._assert_refused(self._post(b'{"security":"1A2B", broken'))

        self.assertIn("not JSON", said.output[0])
        self.assertNotIn("1A2B", said.output[0])

    def test_strangers_leave_no_system_events(self):
        """Whatever serial and key they try: the address is public."""
        before = self.SystemEvent.search_count([])
        for key in ("BAD1", "0000", None):
            self._assert_refused(self._knock(serial=499999, key=key))

        self.assertEqual(self.SystemEvent.search_count([]), before)

    def test_the_factory_key_of_a_known_module_is_told_once(self):
        for _attempt in range(3):
            self._assert_refused(self._knock(key="0000"))

        told = [text for text in self._module_events() if "no key of its own" in text]
        self.assertEqual(len(told), 1)

    def test_the_key_is_not_kept_anywhere(self):
        self._keep_what_modules_say()
        self._ask(UNKNOWN_CODE)
        self._knock(key="BAD1")

        self.assertTrue(
            self.SystemEvent.search(
                [("webstack_id", "=", self.module.id), ("input_js", "!=", False)]
            )
        )
        kept = self.Exchange.search([]).mapped("body") + self.SystemEvent.search(
            [("webstack_id", "=", self.module.id)]
        ).mapped(lambda e: "%s %s" % (e.input_js, e.error_description))
        for text in kept:
            self.assertNotIn(KEY, text)
            self.assertNotIn("BAD1", text)

    def _locked_events(self):
        return self.SystemEvent.search(
            [
                ("webstack_id", "=", self.module.id),
                ("error_description", "like", "are refused for 10 minutes"),
            ]
        )

    def _the_last_wrong_key_was(self, **ago):
        """Move the wrong keys counted so far back in time."""
        self.Fail.flush_model()
        self.env.cr.execute(
            "UPDATE hr_rfid_barcode_auth_fail SET create_date = create_date - %s",
            [timedelta(**ago)],
        )
        self.env.invalidate_all()

    def test_ten_wrong_keys_close_the_door_for_ten_minutes(self):
        for _attempt in range(9):
            self._assert_refused(self._knock())
        self.assertFalse(self._locked_events())
        self._ask(UNKNOWN_CODE)

        self._assert_refused(self._knock())

        self.assertEqual(len(self._locked_events()), 1, "the owner is told")
        self._assert_refused(self._knock(key=KEY))
        self._assert_refused(self._knock())
        self.assertEqual(len(self._locked_events()), 1, "and told once")

        self._the_last_wrong_key_was(minutes=9)
        self._assert_refused(self._knock(key=KEY))

        self._the_last_wrong_key_was(minutes=2)
        self.assertEqual(self._knock(key=KEY).status_code, 200)

    def test_the_lock_lasts_from_the_last_wrong_key(self):
        """Nine wrong keys, a pause of nine minutes, the tenth: the ten minutes
        start now and not with the first one."""
        for _attempt in range(9):
            self._knock()
        self._the_last_wrong_key_was(minutes=9)
        self._knock()

        self._the_last_wrong_key_was(minutes=5)

        self._assert_refused(self._knock(key=KEY))

    def test_ten_wrong_keys_in_a_day_lock_nothing(self):
        """NEGATIVE."""
        for _attempt in range(9):
            self._knock()
            self._the_last_wrong_key_was(minutes=2)
        self._knock()

        self.assertEqual(self._knock(key=KEY).status_code, 200)

    def test_strangers_cannot_switch_the_guard_off(self):
        """The table strangers fill has a ceiling; a real module is counted past it."""
        with (
            patch(
                "odoo.addons.hr_rfid.models.hr_rfid_barcode_auth_fail"
                ".BARCODE_AUTH_FAIL_MAX_ROWS",
                3,
            ),
            mute_logger("odoo.addons.hr_rfid.models.hr_rfid_barcode_auth_fail"),
        ):
            for serial in range(490001, 490006):
                self._knock(serial=serial)
            self.assertEqual(self.Fail.search_count([]), 3)
            for _attempt in range(10):
                self._knock()
            self._assert_refused(self._knock(key=KEY))

    def test_the_lock_is_of_one_module(self):
        """NEGATIVE: the module next to it works on."""
        self._a_module("481302", "77AC")
        for _attempt in range(10):
            self._knock()

        self.assertEqual(self._knock(serial=481302, key="77AC").status_code, 200)


@tagged("post_install", "-at_install", "rfid", "rfid_barcode")
class TestARequestThatCouldNotBeHandled(BarcodeCase):
    """Process 8."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._open_the_door_to_everybody()

    def _the_employee_failed(self):
        code = self.employee_card.barcode_number
        exchange = self._a_failed_request(code)
        self.assertIn("could not be handled", exchange.error)
        self.assertIn(str(exchange.id), exchange.error, "found in the log by it")
        self.assertNotIn(
            "the validator broke", exchange.error, "that is for the server log"
        )
        self.assertEqual(json.loads(exchange.body)["events"][0]["code"], code)
        self.assertFalse(self.Scan.search_count([]), "nothing half written")
        return exchange

    def test_whoever_looks_after_the_module_is_told(self):
        self._the_employee_failed()

        self.assertEqual(len(self._module_events()), 1)
        self.assertIn("could not be handled", self._module_events()[0])

    def test_the_request_is_kept_when_the_events_are_what_broke(self):
        with patch.object(
            type(self.module), "report_sys_ev", side_effect=RuntimeError("no events")
        ):
            self._the_employee_failed()

    def test_a_conflict_with_another_request_is_no_failure(self):
        """Two requests writing the same row is ordinary: Odoo runs the later
        one again from the start, and the person is let in."""
        Validator = type(self.env["hr.rfid.barcode.validator"])
        decide = Validator._bc_decide
        calls = []

        def lose_once(records, scan):
            calls.append(1)
            if len(calls) == 1:
                raise ConcurrencyError("somebody else wrote this row first")
            return decide(records, scan)

        with (
            patch.object(Validator, "_bc_decide", lose_once),
            patch("odoo.service.model.time.sleep"),
        ):
            command = self._ask(self.employee_card.barcode_number)

        self.assertEqual(len(calls), 2, "Odoo ran the request again")
        self.assertEqual(command["cmd"]["type"], 0)
        self.assertEqual(self.Exchange.search([]).mapped("state"), ["done"])
        self.assertEqual(self.Scan.search([]), self._scan_of(command))
        self.assertFalse(self._module_events())

    def test_the_button_says_how_it_went(self):
        exchange = self._the_employee_failed()
        with (
            patch.object(
                type(self.Scan),
                "_bc_record_history",
                side_effect=RuntimeError("broken"),
            ),
            self.assertLogs(EXCHANGE_LOGGER, level="ERROR") as log,
        ):
            failed = exchange.action_reprocess()
        went_well = exchange.action_reprocess()

        self.assertEqual(failed["params"]["type"], "warning")
        self.assertIn("could not be handled", failed["params"]["message"])
        self.assertNotIn("broken", failed["params"]["message"])
        self.assertIn("broken", log.output[0])
        self.assertEqual(went_well["params"]["type"], "success")

    def test_the_button_handles_it_without_an_answer(self):
        exchange = self._the_employee_failed()

        exchange.action_reprocess()

        self.assertEqual((exchange.state, exchange.error), ("done", False))
        self.assertEqual(json.loads(exchange.reply), [])
        self.assertEqual(exchange.scan_ids.state, "history")
        self.assertFalse(exchange.scan_ids.verdict, "nobody waits any more")
        exchange.action_reprocess()
        self.assertEqual(len(exchange.scan_ids), 1)

    def test_a_scan_of_a_module_without_a_clock_is_not_lost(self):
        """An earlier scan of the same code has the same time, 0."""
        self._ask(self.employee_card.barcode_number, event_type=3)
        earlier = self.Scan.search([])
        with self._break_the_handling(), mute_logger(EXCHANGE_LOGGER):
            self._scans([self._quick(self.employee_card.barcode_number, event_type=3)])

        self.Exchange.search([("state", "=", "failed")]).action_reprocess()

        self.assertEqual(len(self.Scan.search([]) - earlier), 1)

    def _failed_days_ago(self, days, **event):
        """A request of the past: its scan and its reception are ``days`` old."""
        exchange = self._a_failed_request(self.employee_card.barcode_number)
        exchange.received_at -= timedelta(days=days)
        body = json.loads(exchange.body)
        body["events"][0].update(event)
        exchange.body = json.dumps(body)
        return exchange

    def test_a_pass_with_no_time_gets_the_time_of_its_request(self):
        """And not of the click that handled it days later."""
        for days, timestamp in ((3, 0), (4, 86400)):
            with self.subTest(timestamp=timestamp):
                exchange = self._failed_days_ago(days, type=0, timestamp=timestamp)

                exchange.action_reprocess()

                self.assertEqual(exchange.scan_ids.scanned_at, exchange.received_at)
                event = exchange.scan_ids.event_id
                self.assertEqual(event.event_action, "1")
                self.assertEqual(event.event_time, exchange.received_at)

    def test_a_time_ahead_of_the_request_does_not_become_true_later(self):
        """The clock of the module was two days ahead: handled again after three,
        that time is in the past and still false."""
        ahead = int(time.time()) - 86400
        exchange = self._failed_days_ago(3, type=0, timestamp=ahead)

        exchange.action_reprocess()

        self.assertEqual(exchange.scan_ids.event_id.event_time, exchange.received_at)

    def test_the_cron_handles_it(self):
        exchange = self._the_employee_failed()

        self.env.ref("hr_rfid.hr_rfid_barcode_reprocess_cron").method_direct_trigger()

        self.assertEqual(exchange.state, "done")
        self.assertEqual(len(exchange.scan_ids), 1)

    def test_the_cron_gives_up_after_three_attempts(self):
        exchange = self._the_employee_failed()
        cron = self.env.ref("hr_rfid.hr_rfid_barcode_reprocess_cron")
        with (
            patch.object(
                type(self.Scan), "_bc_record_history", side_effect=RuntimeError("again")
            ),
            mute_logger(EXCHANGE_LOGGER),
        ):
            for _run in range(5):
                cron.method_direct_trigger()

        self.assertEqual((exchange.state, exchange.attempts), ("failed", 3))
        given_up = [text for text in self._module_events() if "still not" in text]
        self.assertEqual(len(given_up), 1, "and somebody is told, once")

    def test_a_conflict_on_one_request_does_not_stop_the_others(self):
        """The other one is handled and kept; the one in conflict waits for the
        next run and loses no attempt."""
        first, second = self._a_failed_request("ONE"), self._a_failed_request("TWO")
        self.assertNotEqual(first, second)
        run = type(first)._run
        in_conflict = self.Exchange.search([("state", "=", "failed")])[0]
        other = (first | second) - in_conflict

        def conflict(exchange, **how):
            if exchange == in_conflict:
                raise ConcurrencyError("somebody else wrote this row first")
            return run(exchange, **how)

        attempts = in_conflict.attempts
        with (
            patch.object(type(first), "_run", conflict),
            self.assertLogs(EXCHANGE_LOGGER, level="WARNING"),
        ):
            self.env.ref(
                "hr_rfid.hr_rfid_barcode_reprocess_cron"
            ).method_direct_trigger()

        self.assertEqual((in_conflict.state, other.state), ("failed", "done"))
        self.assertEqual(in_conflict.attempts, attempts)

    def test_the_cron_stops_when_its_time_is_up(self):
        failed = self._a_failed_request("ONE") | self._a_failed_request("TWO")
        self.patch(
            self.registry["ir.cron"],
            "_commit_progress",
            lambda cron, processed=0, remaining=None, **kwargs: 0,
        )

        self.env.ref("hr_rfid.hr_rfid_barcode_reprocess_cron").method_direct_trigger()

        self.assertEqual(sorted(failed.mapped("state")), ["done", "failed"])

    def test_the_answers_of_a_request_that_failed_are_not_lost(self):
        """The module said the door opened and what broke was writing the pass:
        handled again, the pass is there, once."""
        entry = self._ask(self.employee_card.barcode_number)
        scan = self._scan_of(entry)
        with (
            patch.object(
                type(self.Scan), "_bc_user_event", side_effect=RuntimeError("broken")
            ),
            mute_logger(EXCHANGE_LOGGER),
        ):
            self._report(entry)
        exchange = self.Exchange.search([("state", "=", "failed")])
        self.assertEqual(len(exchange), 1)
        self.assertEqual(scan.state, "decided")

        scan.decided_at -= timedelta(seconds=61)
        self.env.ref("hr_rfid.hr_rfid_barcode_expire_cron").method_direct_trigger()
        self.assertEqual(scan.state, "unconfirmed")
        exchange.action_reprocess()

        self.assertEqual((exchange.state, scan.state), ("done", "confirmed"))
        self.assertEqual(self._actions(self.employee_card), ["64", "1"])
        exchange.action_reprocess()
        self._report(entry)
        self.assertEqual(self._actions(self.employee_card), ["64", "1"])

    def test_the_same_scan_sent_again_meanwhile_is_one_scan(self):
        exchange = self._the_employee_failed()
        event = json.loads(exchange.body)["events"][0]
        kept = dict(event, data=event["code"], where=0, bc_t=0)
        del kept["q"], kept["code"]
        self._scans([kept])

        exchange.action_reprocess()

        self.assertEqual(exchange.state, "done")
        self.assertEqual(self.Scan.search_count([]), 1)

    def test_an_error_the_module_reports_is_a_system_event(self):
        """It could not read our answer: whoever looks after it is told."""
        reply = self._post(
            {
                "additional_info": 1,
                "err": 67,
                "security": KEY_AS_NUMBER,
                "serial": str(SERIAL),
            }
        )

        self.assertEqual((reply.status_code, reply.json()), (200, []))
        event = self.SystemEvent.search([("webstack_id", "=", self.module.id)])
        self.assertEqual(len(event), 1)
        self.assertIn("could not read the answer", event.error_description)
        exchange = self.Exchange.search([], limit=1)
        self.assertEqual((exchange.state, exchange.kind), ("done", "unknown"))
        self.assertEqual(json.loads(exchange.body)["err"], 67)

    def test_another_error_is_told_with_its_number(self):
        self._post(
            {"err": 12, "security": KEY_AS_NUMBER, "serial": str(SERIAL)},
            url=OLD_CLOUD_EVENT_PATH,
        )

        event = self.SystemEvent.search([("webstack_id", "=", self.module.id)])
        self.assertIn("12", event.error_description)


@tagged("post_install", "-at_install", "rfid", "rfid_barcode")
class TestOldRecordsAreCleanedUp(BarcodeCase):
    """Each company keeps its events as long as it has set, the barcode ones
    too: the module has no controller to tell the company by."""

    def test_by_the_life_time_of_the_company_of_the_module(self):
        other = self.env["res.company"].create({"name": "Barcode Short Memory"})
        theirs = self._a_module("481307", "7D7D", company=other)
        self.company.event_lifetime = 60
        other.event_lifetime = 10
        for module, key in ((self.module, KEY), (theirs, "7D7D")):
            for days in (5, 30, 90):
                ago = days * 86400
                code = "XX%s*00%s" % (module.serial, days)
                scans = [self._kept(code, 0, ago), self._kept("NO%s" % days, 2, ago)]
                self._scans(scans, module=module, key=key)
                self.Exchange.search([], limit=1).received_at = (
                    fields.Datetime.now() - timedelta(days=days)
                )
        self.env.flush_all()

        # The clean-up of the events commits after every batch; a test may not.
        with patch.object(self.env.cr, "commit", self.env.flush_all):
            self.Exchange._gc_barcode_exchanges()
            self.UserEvent._gc_user_events_life()
            self.SystemEvent._gc_events_life()
        self.env.invalidate_all()

        for module, kept in ((self.module, 2), (theirs, 1)):
            of_module = [("webstack_id", "=", module.id)]
            self.assertEqual(self.Exchange.search_count(of_module), kept)
            self.assertEqual(self.Scan.search_count(of_module), 2 * kept)
            self.assertEqual(
                self.UserEvent.search_count(
                    [("reader_id.barcode_webstack_id", "=", module.id)]
                ),
                kept,
            )
            self.assertEqual(self.SystemEvent.search_count(of_module), kept)

    def test_a_company_with_no_number_of_days_keeps_all_requests(self):
        self.company.event_lifetime = 0
        self._scans([self._kept("NOTHING", 2, 900)])
        self.Exchange.search([]).received_at = fields.Datetime.now() - timedelta(
            days=4000
        )

        self.Exchange._gc_barcode_exchanges()

        self.assertEqual(
            self.Exchange.search_count([("webstack_id", "=", self.module.id)]), 1
        )

    def test_the_requests_of_a_module_of_no_company_go_too(self):
        """By the life time a new company starts with: a year."""
        nobodys = self._a_module("481308", "7D7D", company_id=False)
        for days in (5, 360, 370):
            self._scans([self._kept("N%s" % days, 2, 900)], nobodys, "7D7D")
            self.Exchange.search([], limit=1).received_at = (
                fields.Datetime.now() - timedelta(days=days)
            )

        self.Exchange._gc_barcode_exchanges()

        self.assertEqual(
            sorted(self.Scan.search([("webstack_id", "=", nobodys.id)]).mapped("code")),
            ["N360", "N5"],
        )


@tagged("post_install", "-at_install", "rfid", "rfid_barcode")
class TestTheLanguageOfWhatIsWritten(BarcodeCase):
    """A module speaks no language: what is written for it is read later, by
    somebody else than whoever caused it."""

    BULGARIAN = "\u041a\u0430\u0440\u0442\u0430\u0442\u0430"

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env["res.lang"]._activate_lang("bg_BG")
        cls.reader_of_english, cls.reader_of_bulgarian = (
            new_test_user(
                cls.env,
                login="barcode_%s" % lang,
                groups="hr_rfid.hr_rfid_group_manager",
                company_id=cls.company.id,
                company_ids=[(6, 0, cls.company.ids)],
                lang=lang,
            )
            for lang in ("en_US", "bg_BG")
        )

    def _reason_for(self, user, scan):
        scan = scan.with_user(user).with_context(lang=user.lang)
        return scan._fields["reason"].convert_to_export(scan.reason, scan)

    def test_the_reason_is_shown_in_the_language_of_the_reader(self):
        self.env.ref(
            "hr_rfid.selection__hr_rfid_barcode_scan__reason__unknown_code"
        ).with_context(lang="bg_BG").name = self.BULGARIAN

        scan = self._scan_of(self._ask(UNKNOWN_CODE))

        self.assertEqual(scan.reason, "unknown_code")
        self.assertEqual(self._reason_for(self.reader_of_english, scan), "Unknown code")
        self.assertEqual(
            self._reason_for(self.reader_of_bulgarian, scan), self.BULGARIAN
        )

    def test_every_refusal_has_a_reason(self):
        nobody = self.env["hr.employee"]
        with patch.object(
            type(self.client_card), "get_owner", autospec=True, return_value=nobody
        ):
            no_holder = self._scan_of(self._ask(self.client_card.barcode_number))
        self.assertEqual(no_holder.reason, "no_holder")
        no_access = self._scan_of(self._ask(self.employee_card.barcode_number))
        self.assertEqual(no_access.reason, "no_access_now")

    def test_a_system_event_is_in_the_language_of_the_company(self):
        self.company.partner_id.lang = "bg_BG"

        scan = self._scan_of(self._ask(UNKNOWN_CODE))

        self.assertIn(self.BULGARIAN, scan.system_event_id.error_description)

    def test_whoever_handles_a_request_again_does_not_change_the_language(self):
        """The event is for everybody who looks after the module, the message
        for the one who pressed the button."""
        self.company.partner_id.lang = "bg_BG"
        exchange = self._a_failed_request("PLAIN", event_type=3)
        body = json.loads(exchange.body)
        body["events"][0].update(type=0, code="PLAIN")
        exchange.body = json.dumps(body)
        user = self.reader_of_english
        exchange_of_user = exchange.with_user(user).with_context(lang="en_US")
        with (
            patch.object(
                type(self.Scan),
                "_bc_record_history",
                side_effect=RuntimeError("broken"),
            ),
            mute_logger(EXCHANGE_LOGGER),
        ):
            failed = exchange_of_user.action_reprocess()
        self.assertIn("could not be handled", failed["params"]["message"])
        self.assertIn(str(exchange.id), failed["params"]["message"])

        exchange_of_user.action_reprocess()

        self.assertIn(
            self.BULGARIAN, exchange.scan_ids.system_event_id.error_description
        )


@tagged("post_install", "-at_install", "rfid", "rfid_barcode")
class TestTwoFirstRequestsAtOnce(TransactionCase):
    """Two real transactions, as two workers have them: what one has not seen of
    the other cannot be tested inside one transaction."""

    def _a_transaction(self):
        cursor = db_connect(self.env.cr.dbname).cursor()
        self.addCleanup(cursor.close)
        return self.env(cr=cursor)

    def test_the_module_gets_one_door(self):
        first, second = self._a_transaction(), self._a_transaction()
        module = first["hr.rfid.webstack"].create(
            {"name": "Two at once", "serial": "481309", "key": "7E7E"}
        )
        first.cr.commit()
        self.addCleanup(self._forget, module.id)
        # First of all, or the deletion would wait for what it holds.
        self.addCleanup(second.cr.rollback)
        # From here on the second one sees the database as it is now.
        of_second = second["hr.rfid.webstack"].browse(module.id)
        self.assertFalse(of_second.barcode_reader_ids)

        entry = module._bc_reader(1)
        first.cr.commit()
        with self.assertRaises(SerializationFailure), mute_logger("odoo.sql_db"):
            of_second._bc_reader(2)
        # As Odoo does with a request that lost: again, from the start.
        second.cr.rollback()
        second.invalidate_all()
        leaving = of_second._bc_reader(2)
        second.cr.commit()

        self.assertEqual(leaving.door_ids.ids, entry.door_ids.ids)
        self.assertEqual(len(of_second.barcode_reader_ids), 2)

    def _forget(self, module_id):
        env = self._a_transaction()
        module = env["hr.rfid.webstack"].browse(module_id)
        module.barcode_reader_ids.unlink()
        module.unlink()
        env.cr.commit()


@tagged("post_install", "-at_install", "rfid", "rfid_barcode")
class TestTheOldAddresses(BarcodeCase):
    """Process 9, the barcode side; the reports of every other module are the
    subject of test_a_module_reports_and_is_answered and
    test_the_old_cloud_address_is_served, which are not changed by this entry."""

    def test_a_barcode_module_set_to_an_old_address_is_answered(self):
        self._open_the_door_to_everybody()
        for url in (OLD_CLOUD_EVENT_PATH, "/hr/rfid/event"):
            reply = self._scans(
                [self._quick(self.employee_card.barcode_number)], url=url
            )
            self.assertEqual(reply.json()[0]["cmd"], {"reader": 1, "type": 0}, url)

    def test_the_reports_of_the_controllers_are_answered_as_before(self):
        """An old module (10.3), a new one (100.1) without a barcode reader."""
        new = self._a_module("481303", "77AD")
        for module, expected in (
            (self.test_webstack_10_3_id, ""),
            (new, '{"status": 200}'),
        ):
            for url in ("/hr/rfid/event", OLD_CLOUD_EVENT_PATH):
                reply = self._post(
                    {
                        "convertor": module.serial,
                        "key": module.key,
                        "FW": "1.35",
                        "heartbeat": 1,
                    },
                    url,
                )
                self.assertEqual((reply.status_code, reply.text), (200, expected), url)
            self.assertFalse(module.barcode_reader_ids)
        self.assertFalse(self.Exchange.search_count([]))

    def test_a_shape_nobody_knows_is_answered_as_before(self):
        """NEGATIVE: a serial and a key alone are not a barcode request."""
        reply = self._post(
            {"serial": SERIAL, "security": KEY, "hello": 1}, "/hr/rfid/event"
        )

        self.assertEqual((reply.status_code, reply.json()), (200, {"status": 200}))
        self.assertFalse(self.Exchange.search_count([]))

    def test_the_scan_time_is_the_moment_and_not_the_local_hour(self):
        """The module sends Unix seconds; the event keeps the same moment."""
        moment = int(time.time()) - 5000
        self._scans(
            [dict(self._kept(self.client_card.barcode_number, 0, 0), timestamp=moment)]
        )

        event = self.UserEvent.search([("card_id", "=", self.client_card.id)])
        self.assertEqual(
            event.event_time, datetime(1970, 1, 1) + timedelta(seconds=moment)
        )
