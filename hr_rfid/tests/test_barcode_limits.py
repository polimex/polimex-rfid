# Copyright 2026 Polimex Holding Ltd.
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
"""What a barcode module, or somebody who pretends to be one, cannot do to the
site: fill it, slow it down, keep a real module out, open a door with an old
scan, or leave its key and the codes in the server log."""

import json
import logging
import time
from datetime import timedelta
from unittest.mock import patch

from odoo import fields
from odoo.exceptions import ValidationError
from odoo.tests.common import new_test_user, tagged
from odoo.tools import mute_logger

from odoo.addons.hr_rfid.controllers.main import (
    BARCODE_BODY_MAX_BYTES,
    BARCODE_MAX_ITEMS,
)
from odoo.addons.hr_rfid.models.barcode_pattern import (
    PATTERN_CODE_MAX_CHARS,
)
from odoo.addons.hr_rfid.models.hr_rfid_barcode_exchange import CODE_MAX_CHARS
from odoo.addons.hr_rfid.tests.barcode import (
    BARCODE_URL,
    EXCHANGE_LOGGER,
    KEY,
    KEY_AS_NUMBER,
    SCAN_LOGGER,
    SERIAL,
    BarcodeCase,
)

CONTROLLER = "odoo.addons.hr_rfid.controllers.main"
SHARED_URL = "/hr/rfid/event"
UNKNOWN_CODE = "SECRET-CODE-77"
DAY = 24 * 3600


@tagged("post_install", "-at_install", "rfid", "rfid_barcode")
class TestWhatTheLogSays(BarcodeCase):
    def _log_of(self, send):
        with self.assertLogs("odoo", level=logging.INFO) as said:
            send()
        return "\n".join(said.output)

    def test_no_key_and_no_code_in_the_log(self):
        """Whichever address the module uses, and whether it is accepted."""
        for url in (BARCODE_URL, SHARED_URL):
            for key in (KEY, "BAD1"):
                with self.subTest(url=url, key=key):
                    said = self._log_of(
                        lambda url=url, key=key: self._scans(
                            [self._quick(UNKNOWN_CODE)], key=key, url=url
                        )
                    )
                    self.assertNotIn(UNKNOWN_CODE, said)
                    self.assertNotIn(key, said)
                    self.assertIn(str(SERIAL), said, "which module it was")

    def test_a_scan_that_cannot_be_read_is_not_written_in_the_log(self):
        unreadable = dict(self._quick(UNKNOWN_CODE), type=99)

        said = self._log_of(lambda: self._scans([unreadable]))

        self.assertIn("cannot be read", said)
        self.assertNotIn(UNKNOWN_CODE, said)

    def test_an_answer_that_cannot_be_read_is_not_written_in_the_log(self):
        said = self._log_of(
            lambda: self._post(
                {
                    "results": [{"id": "x", "result": 0, "data": UNKNOWN_CODE}],
                    "security": KEY_AS_NUMBER,
                    "serial": str(SERIAL),
                }
            )
        )

        self.assertIn("cannot be read", said)
        self.assertNotIn(UNKNOWN_CODE, said)

    def test_a_barcode_request_without_its_key_is_not_written_in_the_log(self):
        """At the shared address nothing says it is one but the scans or the
        answers; it is answered as any document nobody knows."""
        for document in (
            {"serial": SERIAL, "events": [self._quick(UNKNOWN_CODE)]},
            {"events": [self._quick(UNKNOWN_CODE)], "security": KEY},
            {"serial": UNKNOWN_CODE, "events": UNKNOWN_CODE},
            {"serial": SERIAL, "results": [{"id": 1, "data": UNKNOWN_CODE}]},
        ):
            with self.subTest(document=sorted(document)):
                replies = []
                said = self._log_of(
                    lambda document=document, replies=replies: replies.append(
                        self._post(document, SHARED_URL)
                    )
                )
                self.assertNotIn(UNKNOWN_CODE, said)
                self.assertNotIn(KEY, said)
                self.assertIn("Barcode request of module", said)
                self.assertEqual(replies[0].json(), {"status": 200})

    def test_the_line_of_an_ordinary_module_stays(self):
        """NEGATIVE: support reads it, word for word as it was."""
        report = {"convertor": 410999, "key": "7F7F", "heartbeat": 1, "FW": "1.0"}

        said = self._log_of(lambda: self._post(report, SHARED_URL))

        self.assertIn("Received=" + str(report), said)


@tagged("post_install", "-at_install", "rfid", "rfid_barcode")
class TestHowMuchAModuleMaySend(BarcodeCase):
    def _nothing_is_kept(self, reply, status=403):
        self.assertEqual(reply.status_code, status)
        self.assertNotIn("[", reply.text, "no command for the module")
        self.assertFalse(self.Exchange.search_count([]))
        self.assertFalse(self.Scan.search_count([]))

    def test_a_request_that_is_too_big_is_refused(self):
        """At its own address it is not even read."""
        for url, status in ((BARCODE_URL, 413), (SHARED_URL, 403)):
            with self.subTest(url=url):
                self._nothing_is_kept(
                    self._scans([self._quick("A" * BARCODE_BODY_MAX_BYTES)], url=url),
                    status,
                )

    def test_a_request_with_too_many_scans_or_answers_is_refused(self):
        many = BARCODE_MAX_ITEMS + 1
        for url in (BARCODE_URL, SHARED_URL):
            with self.subTest(url=url):
                self._nothing_is_kept(
                    self._scans(
                        [self._kept("A%s" % n, 2, 900) for n in range(many)], url=url
                    )
                )
                self._nothing_is_kept(
                    self._post(
                        {
                            "results": [{"id": 1, "result": 0}] * many,
                            "security": KEY_AS_NUMBER,
                            "serial": str(SERIAL),
                        },
                        url,
                    )
                )

    def test_the_biggest_a_module_can_send_is_accepted(self):
        """NEGATIVE: a full memory of 20 scans, and a code as long as the buffer
        of the reader port, sent twice in one event."""
        batch = self._scans([self._kept("B%s" % n, 2, 900 + n) for n in range(20)])
        self.assertEqual(batch.status_code, 200)
        self.assertEqual(self.Scan.search_count([]), 20)

        longest = "\x01" * 6143

        self.assertEqual(self._scans([self._quick(longest)]).status_code, 200)
        self.assertEqual(self.Scan.search([], limit=1, order="id desc").code, longest)

    def test_one_code_that_is_too_long_does_not_stop_the_others(self):
        with mute_logger(EXCHANGE_LOGGER):
            reply = self._scans(
                [
                    self._kept("C" * (CODE_MAX_CHARS + 1), 2, 900),
                    self._kept("C1", 2, 800),
                ]
            )

        self.assertEqual(reply.status_code, 200)
        self.assertEqual(self.Scan.search([]).mapped("code"), ["C1"])
        self.assertIn("1 of the scans", self.Exchange.search([], limit=1).error)

    def test_a_scan_without_any_code_is_a_fault_of_the_module(self):
        """It was recorded as a card nobody knows."""
        event = self._quick("X")
        del event["data"], event["code"]
        with mute_logger(EXCHANGE_LOGGER):
            reply = self._scans([event, self._kept("C1", 2, 800)])

        self.assertEqual(reply.status_code, 200)
        self.assertEqual(self.Scan.search([]).mapped("code"), ["C1"])
        self.assertIn("1 of the scans", self.Exchange.search([], limit=1).error)

    def test_a_time_no_clock_can_show_does_not_stop_the_request(self):
        for number, moment in enumerate((10**400, -(10**400))):
            event = self._quick("T%s" % number)
            event["timestamp"] = moment
            del event["q"]
            with self.subTest(negative=moment < 0):
                self.assertEqual(self._scans([event]).status_code, 200)
                self.assertEqual(
                    self.Scan.search_count([("code", "=", "T%s" % number)]), 1
                )
                self.assertFalse(self.Exchange.search([], limit=1).error)

    def test_a_number_too_long_to_read_loses_only_its_own_scan(self):
        """Python reads no number of more than 4300 digits."""
        good = [self._kept("GOOD-1", 2, 900), self._kept("GOOD-2", 2, 800)]
        long = dict(self._kept("LONG", 2, 700), timestamp="LONG-NUMBER")
        body = json.dumps(
            {"events": [*good, long], "security": KEY, "serial": int(SERIAL)}
        ).replace('"LONG-NUMBER"', "9" * 4301)

        with mute_logger(EXCHANGE_LOGGER):
            reply = self._post(body.encode())

        self.assertEqual((reply.status_code, reply.json()), (200, []))
        self.assertEqual(set(self.Scan.search([]).mapped("code")), {"GOOD-1", "GOOD-2"})
        self.assertIn("1 of the scans", self.Exchange.search([], limit=1).error)

    def test_what_is_no_number_is_not_read_as_one(self):
        """A pass is written for the answer 0 - not for "false" or a half."""
        self._open_the_door_to_everybody()
        for result in (False, True, 0.5, None, "", [0]):
            with self.subTest(result=result):
                command = self._ask(self.employee_card.barcode_number)
                with mute_logger(SCAN_LOGGER):
                    self._post(
                        {
                            "results": [{"id": command["id"], "result": result}],
                            "security": KEY,
                            "serial": int(SERIAL),
                        }
                    )
                scan = self.Scan.browse(command["id"])
                self.assertEqual(scan.state, "decided")
                self.assertFalse(scan.pass_event_id)

    def test_only_one_says_that_somebody_waits(self):
        for said in ("0", "false", 0, None, False, 2, [1]):
            with self.subTest(q=said):
                event = self._quick(self.employee_card.barcode_number, q=said)
                self.assertEqual(self._scans([event]).json(), [])
        event = self._quick(self.employee_card.barcode_number, q=True)
        self.assertEqual(len(self._scans([event]).json()), 1)

    def test_a_key_in_other_letters_is_a_wrong_key(self):
        """Never an error of the server."""
        for key in ("\u041a\u041b\u042e\u0427", "\ud800"):
            with self.subTest(key=ascii(key)):
                reply = self._scans([self._quick(UNKNOWN_CODE)], key=key)
                self.assertEqual((reply.status_code, reply.text), (403, ""))
        self.module.key = "\u041a\u041b\u042e\u0427"
        reply = self._scans([self._quick(UNKNOWN_CODE)])
        self.assertEqual((reply.status_code, reply.text), (403, ""))

    def test_a_reader_no_module_has_is_not_taken_for_the_entry(self):
        for where in (3, -1, 77):
            with self.subTest(where=where), mute_logger(EXCHANGE_LOGGER):
                self.Exchange.search([]).unlink()

                reply = self._scans([self._quick("P%s" % where, reader=where)])

                self.assertEqual((reply.status_code, reply.json()), (200, []))
                self.assertFalse(self.Scan.search_count([]))
                self.assertIn("1 of the scans", self.Exchange.search([]).error)
        self.assertFalse(self.module.barcode_reader_ids)

    def test_what_an_error_brings_with_it_is_kept_short(self):
        self._keep_what_modules_say()
        self._post(
            {
                "err": 12,
                "additional_info": "I" * 50000,
                "security": KEY_AS_NUMBER,
                "serial": str(SERIAL),
            }
        )

        event = self.SystemEvent.search([("webstack_id", "=", self.module.id)])
        self.assertEqual(len(event), 1)
        self.assertLess(len(event.input_js), 1000)

    def test_an_ordinary_module_has_no_new_limit(self):
        """NEGATIVE: its report is read, however big, and the module is told."""
        report = {
            "convertor": int(self.module.serial),
            "key": KEY,
            "heartbeat": 1,
            "FW": "1.0",
            "more": "M" * (2 * BARCODE_BODY_MAX_BYTES),
        }

        self.assertEqual(self._post(report, SHARED_URL).status_code, 200)
        self.assertEqual(self.module.version, "1.0")


@tagged("post_install", "-at_install", "rfid", "rfid_barcode")
class TestWrongKeysFromElsewhere(BarcodeCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.Fail = cls.env["hr.rfid.barcode.auth.fail"]

    def _knock(self, address, key="BAD1"):
        with patch(CONTROLLER + "._get_remote_ip_address", return_value=address):
            return self._scans([self._quick(UNKNOWN_CODE)], key=key).status_code

    def test_a_stranger_does_not_keep_the_module_out(self):
        for _attempt in range(10):
            self.assertEqual(self._knock("203.0.113.7"), 403)

        self.assertEqual(self._knock("198.51.100.20", KEY), 200, "the module")
        self.assertEqual(self._knock("203.0.113.7", KEY), 403, "the stranger is locked")
        told = [t for t in self._module_events() if "wrong keys" in t]
        self.assertEqual(len(told), 1)
        self.assertIn("203.0.113.7", told[0])

    def test_wrong_keys_of_several_addresses_are_not_added_up(self):
        for number in range(12):
            self._knock("203.0.113.%s" % number)

        self.assertEqual(self._knock("203.0.113.1", KEY), 200)

    def test_an_ipv6_network_is_one_address(self):
        """Whoever has one IPv6 address has a whole network of them."""
        for number in range(10):
            self._knock("2001:db8:1:2::%x" % (number + 1))

        self.assertEqual(self._knock("2001:db8:1:2:ffff::1", KEY), 403)
        self.assertEqual(self._knock("2001:db8:1:3::1", KEY), 200)


@tagged("post_install", "-at_install", "rfid", "rfid_barcode")
class TestTheTimeOfAScan(BarcodeCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.door = cls._open_the_door_to_everybody()
        cls.code = cls.employee_card.barcode_number

    def _the_claims_are_gone(self):
        """As the daily clean-up leaves the module after seven days."""
        claims = self.env["hr.rfid.ws.dedup"].search(
            [("webstack_id", "=", self.module.id)]
        )
        self.assertTrue(claims)
        claims.unlink()

    def test_a_repeat_after_the_claims_are_gone_is_still_a_repeat(self):
        event = self._quick(self.code)
        self.assertEqual(self._scans([event]).json()[0]["cmd"]["type"], 0)
        self._the_claims_are_gone()

        self.assertEqual(self._scans([event]).json(), [], "the door does not open")

        self.assertEqual(self.Scan.search_count([]), 1)
        self.assertEqual(self._actions(self.employee_card), ["64"])

    def test_an_old_pass_sent_again_is_counted_once(self):
        event = self._kept(self.code, 0, 9 * DAY)
        self._scans([event])
        self._the_claims_are_gone()

        self._scans([event])

        self.assertEqual(self._actions(self.employee_card), ["1"])

    def test_an_old_scan_opens_nothing_even_when_it_says_somebody_waits(self):
        reply = self._scans([self._quick(self.code, ago=8 * DAY)])

        self.assertEqual(reply.json(), [])
        self.assertEqual(self.Scan.search([]).state, "history")
        self.assertTrue(
            [t for t in self._module_events() if "clock of the module" in t],
            "a module whose clock is behind would never open, so it is told",
        )

    def test_a_clock_a_little_behind_opens(self):
        """NEGATIVE."""
        self.assertEqual(self._ask(self.code, ago=120)["cmd"]["type"], 0)

    def test_a_time_that_cannot_be_is_a_clock_not_set(self):
        """The scan has the time of its reception; its repeat still brings the
        time of the module, so it is known by it."""
        now = int(time.time())
        for timestamp in (now + 2 * DAY, now + 400 * DAY, 10**18, 10**40, 86400, -5):
            for event_type in (0, 1, 2, 4):
                with self.subTest(timestamp=timestamp, event_type=event_type):
                    self.Exchange.search([]).unlink()
                    event = self._kept(UNKNOWN_CODE, event_type, 0)
                    event["timestamp"] = timestamp

                    self._scans([event])
                    self._scans([event])
                    self._scans([dict(event, timestamp=timestamp + 1)])

                    scans = self.Scan.search([])
                    self.assertEqual(len(scans), 2, "the repeat is not recorded")
                    for scan in scans:
                        self.assertLess(
                            abs(scan.scanned_at - fields.Datetime.now()),
                            timedelta(minutes=5),
                        )

    def test_a_scan_with_no_time_is_never_taken_for_a_repeat(self):
        """NEGATIVE: every scan of a module without a clock has the time 0."""
        for event_type, timestamp in ((3, 0), (3, 86400), (2, 0)):
            with self.subTest(event_type=event_type, timestamp=timestamp):
                self.Exchange.search([]).unlink()
                event = self._kept(UNKNOWN_CODE, event_type, 0)
                event["timestamp"] = timestamp

                self._scans([event])
                self._scans([event])

                self.assertEqual(self.Scan.search_count([]), 2)

    def test_a_clock_a_little_ahead_is_believed(self):
        """NEGATIVE."""
        ahead = 20 * 3600
        self._scans([self._kept(UNKNOWN_CODE, 2, -ahead)])

        self.assertGreater(
            self.Scan.search([]).scanned_at,
            fields.Datetime.now() + timedelta(hours=19),
        )


@tagged("post_install", "-at_install", "rfid", "rfid_barcode")
class TestThePatternOfAValidator(BarcodeCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.manager = new_test_user(
            cls.env,
            login="barcode_pattern_manager",
            groups="hr_rfid.hr_rfid_group_manager",
            company_id=cls.company.id,
            company_ids=[(6, 0, cls.company.ids)],
        )
        cls.validator = (
            cls.env["hr.rfid.barcode.validator"]
            .with_user(cls.manager)
            .create({"name": "Tickets"})
        )

    def test_a_pattern_that_would_not_finish_is_refused(self):
        for pattern in (
            "(a+)+b",
            "(?:a*)*",
            "(?:a|a)*b",
            "(?:a|ab|b)+c",
            "(?:[0-9A-F]+)*",
            "(?:a?){200}b",
            ".*.*.*b",
            ".*-.*-.*-.*",
            "(?:(?:){60000}){60000}",
            r"(?i)(?:[a-z]+[A-Z]*)+1",
            r"(?:\d+\w*)+-",
        ):
            with self.subTest(pattern=pattern):
                with self.assertRaises(ValidationError) as refusal:
                    self.validator.pattern = pattern
                self.assertIn("repeat", str(refusal.exception))
                self.assertIn("{1,9}", str(refusal.exception), "what to write")

    def test_looking_ahead_many_times_is_refused(self):
        """Each look walks over the code once more, for every way to begin."""
        look = "(?=(?:[ab][ab]){400})"
        for pattern in (
            ".{0,69}.{0,69}" + look * 22 + "x",
            ".{0,69}.{0,69}(?=" + look * 5 + ")x",
        ):
            with self.subTest(pattern=pattern[:40]):
                with self.assertRaises(ValidationError):
                    self.validator.pattern = pattern

    def test_signs_outside_the_first_plane_are_counted_too(self):
        """Each kind of sign the count does not walk over by itself: picture
        signs, letters with and without case, digits, private signs."""
        for sign in (
            "\U0001f601",
            "\U0001f3fd",
            "\U00010428",
            "\U0001e922",
            "\U00020001",
            "\U0001d7cf",
            "\U0001fbf0",
            "\U000e0100",
            "\U0010fffd",
        ):
            for shape in (
                "(%s+)+x",
                "(?:[%sa]%s?)+x",
                "(?i)(?:[%sa]+[%sb]*)+x",
                "(?:%s|[^a])+x",
                r"(?:%s+[^\d]*)+x",
            ):
                pattern = shape.replace("%s", sign)
                with self.subTest(sign=hex(ord(sign)), shape=shape):
                    with self.assertRaises(ValidationError):
                        self.validator.pattern = pattern
        next_to_it = "(?:[\U0001f602-\U0001f610]+[\U0001f605-\U0001f640]*)+x"
        other_case = "(?i)(?:\U00010400+\U00010428*)+x"
        for pattern in (next_to_it, other_case, r"(?:\U0001f601+)+x"):
            with self.subTest(pattern=pattern), self.assertRaises(ValidationError):
                self.validator.pattern = pattern

    def test_a_pattern_that_cannot_be_counted_is_refused(self):
        for pattern in (
            r"(?:(?a:\D)|\d)+x",
            r"(?a:\w)+x",
            "(?i:a)+b",
            "(?-i:a)b",
            "(?:(?=(?:(?=(?:(?=[^y]*y)a)+y)a)+y)a)+b",
            "(?:(?!x)[a-z])+-",
            "(?:(?<=a)a|b){2,}",
            "(a)?(?(1)b|c)",
        ):
            with self.subTest(pattern=pattern):
                with self.assertRaises(ValidationError) as refusal:
                    self.validator.pattern = pattern
                self.assertIn("(?i)", str(refusal.exception), "what to write")

    def test_a_pattern_too_big_to_read_says_what_to_do(self):
        for pattern in ("a{99999999999999999999}", "(" * 5000 + ")" * 5000, "[0-9"):
            with self.subTest(pattern=pattern[:30]):
                with self.assertRaises(ValidationError) as refusal:
                    self.validator.pattern = pattern
                self.assertIn("cannot be read", str(refusal.exception))

    def test_sensible_patterns_are_accepted_and_work(self):
        """NEGATIVE."""
        for pattern, code in (
            ("[0-9A-F]{8}", "0A1B2C3D"),
            ("[0-9A-F]{8}(?:-[0-9]{2})?", "0A1B2C3D-07"),
            ("T[0-9]+", "T123456"),
            ("TICKET-.*", "TICKET-what ever"),
            (".*-.*", "left-right"),
            ("(?:AB|CD)[0-9]{4,10}", "CD12345"),
            ("(?:AB|CD)+", "ABCDAB"),
            ("(?:[0-9]+-)*[0-9]+", "1-22-333"),
            (r"[0-9A-Za-z]{8}\*[0-9]+\*[0-9-]+\*[0-9:]+\*[0-9.]+", None),
            (r"https://[^/]+/[^/?]+(?:\?.*)?", "https://example.com/t?x=1"),
            (r"(?i)[a-z]+\d+", "abC12"),
            (r"^\d{13}$", "3800123456789"),
            ("(?!00)[0-9]{8}", "12345678"),
            ("[^-]{1,9}-.{1,9}-[0-9]{1,9}", "left-mid-12"),
            (".{1,9}-.{1,9}-[0-9]+", "left-mid-12"),
            ("(?:\U0001f601+-)+x", "\U0001f601\U0001f601-\U0001f601-x"),
        ):
            with self.subTest(pattern=pattern):
                self.validator.pattern = pattern
                code = code or "FM012345*0042*2026-11-11*10:00:00*12.50"
                scan = self.Scan.new({"code": code})
                self.assertTrue(self.validator.sudo()._bc_claims(scan))
                self.assertFalse(
                    self.validator.sudo()._bc_claims(self.Scan.new({"code": "\n"}))
                )

    def test_an_accepted_pattern_is_quick_on_the_longest_code(self):
        """The worst that is let through, against the worst code for it."""
        self.validator.pattern = ".*a[^c]*c"
        scan = self.Scan.new({"code": "a" * PATTERN_CODE_MAX_CHARS})

        started = time.monotonic()
        self.assertFalse(self.validator.sudo()._bc_claims(scan))
        self.assertLess(time.monotonic() - started, 2)

    def test_a_code_longer_than_the_limit_matches_no_pattern(self):
        self.validator.pattern = "A+"

        for length, claimed in (
            (PATTERN_CODE_MAX_CHARS, True),
            (PATTERN_CODE_MAX_CHARS + 1, False),
        ):
            scan = self.Scan.new({"code": "A" * length})
            self.assertEqual(self.validator.sudo()._bc_claims(scan), claimed)


@tagged("post_install", "-at_install", "rfid", "rfid_barcode")
class TestTheAnswerToAScanOfAPerson(BarcodeCase):
    def test_the_system_event_names_the_scan_and_not_the_code(self):
        """The module is shared: its owner reads this event, and the code may be
        the card of a person of the guest company."""
        self._keep_what_modules_say()
        self._open_the_door_to_everybody()
        code = self.employee_card.barcode_number
        command = self._ask(code)
        with mute_logger(SCAN_LOGGER):
            self._report(command, 5)

        event = self._scan_of(command).system_event_id
        self.assertTrue(event)
        self.assertNotIn(code, event.input_js)
        self.assertEqual(json.loads(event.input_js)["scan"], command["id"])
