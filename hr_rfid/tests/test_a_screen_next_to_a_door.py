"""A module may have a small screen, and Odoo can answer a passage on it.

What the people who look after a site need:

- a screen appears in Odoo when the module says that it has one, and is shown as
  missing when the module stops saying it;
- a card at a reader next to the screen brings the message there, and Odoo learns
  what became of it; a card at any other reader brings nothing;
- a message that is late, repeated or not wanted never comes out, and nothing
  about the screen holds back the passage itself;
- modules without a screen are answered exactly as before.

What to say is decided by another module; here a small composer stands for it.
"""

from datetime import timedelta
from unittest.mock import patch

from freezegun import freeze_time

from odoo import fields
from odoo.exceptions import AccessError, ConcurrencyError, ValidationError
from odoo.tests.common import new_test_user, tagged
from odoo.tools import mute_logger

from odoo.addons.hr_rfid.controllers.main import WebRfidController
from odoo.addons.hr_rfid.models import hr_rfid_webstack_screen
from odoo.addons.polimex_ws.models.ws_mixin import WS_PROTO_VERSION

from .hardware import one_door
from .test_a_module_is_approved_once import Firmware
from .test_a_module_says_its_inputs_and_outputs import InputsAndOutputsCase

BOOT = 3141592653
SCREEN = {
    "n": 1,
    "text": 220,
    "opts": 6,
    "opt": 24,
    "abc": ["latin", "cyrillic", "greek"],
}
UNKNOWN_CARD = "0099990001"
GRANTED, REFUSED, GRANTED_OTHER_WAY = 3, 4, 7
WORDS = {
    "kind": "greeting",
    "text": "Entry 08:02",
    "show_s": 5,
    "lang": "bg_BG",
}
UNREADABLE = (
    "The module reported what became of a message on its screen, and Odoo could "
    "not read it."
)


def said(mid, n=1, **changes):
    """What the module sends when a message has ended; None takes a part out."""
    block = {"boot": BOOT, "n": n, "mid": mid, "scr": 1, "st": "shown", **changes}
    return {name: value for name, value in block.items() if value is not None}


class ScreenCase(InputsAndOutputsCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.Webstack = cls.env["hr.rfid.webstack"]
        cls.Screen = cls.env["hr.rfid.screen"]
        cls.Message = cls.env["hr.rfid.screen.message"]
        cls.env["ir.config_parameter"].set_param("hr_rfid.ws_fw_secret", "")
        cls.place = 0

    def setUp(self):
        super().setUp()
        self.asked = []
        self.words = dict(WORDS)

        def compose(_module, screen, event):
            self.asked.append((screen.id, event._name, event.id))
            return dict(self.words) if self.words else None

        self.compose(compose)

    def compose(self, composer):
        """This composer, and nothing of a module that talks to the screens."""
        self.patch(type(self.Webstack), "_screen_say_after_event", composer)
        self.patch(type(self.Webstack), "_screens_are_welcome", lambda _module: False)

    def a_screen(self, readers=None, module=None, **changes):
        """The module says that it has a screen; a person sets its readers."""
        module = module or self.new
        self.beat(module, screens=[{**SCREEN, **changes}])
        screen = self.Screen.search(
            [("webstack_id", "=", module.id)], order="id desc", limit=1
        )
        screen.reader_ids = self.new_in if readers is None else readers
        return screen

    def raw(self, event_n=GRANTED, card=None, when=None, ago=0, **changes):
        """One event as the module writes it, each in a place of its own."""
        type(self).place += 1
        when = when or fields.Datetime.now() - timedelta(seconds=ago)
        local = self.new._clock_at(when)
        return {
            "id": self.new_ctrl.ctrl_id,
            "cmd": "FA",
            "tos": 9,
            "bos": self.place,
            "err": 0,
            "event_n": event_n,
            "reader": 2 if event_n == GRANTED_OTHER_WAY else 1,
            "card": card or self.card.number,
            "dt": "0000",
            "date": local.strftime("%m.%d.%y"),
            "time": local.strftime("%H:%M:%S"),
            "day": local.isoweekday(),
            **changes,
        }

    def report(self, event, **how):
        """The event in a request; what the module is told, without the settings
        of the real-time connection."""
        told = self.say(self.new, {"event": event}, json_rpc=True, **how).told
        told.pop("ws", None)
        return told

    def go_live(self):
        self.new.action_ws_enable()

    def send(self, kind, **more):
        """One message through the entry of the real-time connection."""
        frame = {
            "v": WS_PROTO_VERSION,
            "t": kind,
            "s": self.new.serial,
            "k": self.new.key,
            **more,
        }
        with patch.object(type(self.env["bus.bus"]), "_sendone") as sendone:
            self.env["ir.websocket"]._serve_ir_websocket("hr_rfid", frame)
        self.env.invalidate_all()
        return [call.args[-2:] for call in sendone.call_args_list]

    def batch(self, *events):
        """The events in one message; what goes to the screens."""
        answers = self.send("ev", bid=7, ev=list(events))
        self.assertEqual(answers[0][0], "hr_rfid.ev_ack", "the event is first")
        self.assertTrue(all(entry["ok"] for entry in answers[0][1]["res"]))
        return [payload for kind, payload in answers if kind == "hr_rfid.say"]

    def messages(self):
        return self.Message.search(
            [("screen_id.webstack_id", "=", self.new.id)], order="id"
        )

    def passages(self):
        return self.UserEvent.search_count([("reader_id", "=", self.new_in.id)])


@tagged("post_install", "-at_install", "rfid", "rfid_conversation", "rfid_screen")
class TestAScreenAppearsByItself(ScreenCase):
    def screens(self, module=None):
        return self.Screen.with_context(active_test=False).search(
            [("webstack_id", "=", (module or self.new).id)], order="number"
        )

    def test_it_appears_once_with_what_the_module_says_of_it(self):
        before = fields.Datetime.now()
        for _again in range(2):
            told = self.beat(screens=[SCREEN]).told
            self.assertEqual(told, {"status": 200})
        screen = self.screens()
        self.assertEqual(len(screen), 1)
        self.assertEqual(screen.name, "Screen 1")
        self.assertEqual(
            (screen.number, screen.text_max, screen.alphabets),
            (1, 220, "latin, cyrillic, greek"),
        )
        self.assertTrue(screen.announced)
        self.assertGreaterEqual(screen.announced_at, before)
        self.assertEqual(screen.company_id, self.new.company_id)
        self.assertFalse(screen.reader_ids, "a person chooses where it stands")

    def test_it_is_heard_in_each_place_the_module_may_say_it(self):
        self.go_live()
        for way, tell in (
            ("heartbeat", lambda **cap: self.beat(**cap)),
            ("cap of a heartbeat", lambda **cap: self.beat(cap=cap)),
            ("hello", lambda **cap: self.send("hello", fw="2.01", cap=cap)),
        ):
            with self.subTest(way):
                tell(screens=[SCREEN])
                self.assertTrue(self.screens().announced)
                tell()
                self.assertFalse(self.screens().announced)
        self.assertEqual(len(self.screens()), 1)

    def test_a_heartbeat_of_the_connection_says_nothing_of_the_screen(self):
        """A change is told in a new hello."""
        self.go_live()
        self.a_screen()
        self.send("hb")
        self.assertTrue(self.screens().announced)

    def test_a_screen_that_is_gone_stays_as_missing_and_comes_back(self):
        screen = self.a_screen()
        screen.name = "At the front door"
        self.beat()
        self.assertFalse(screen.announced)
        self.assertEqual(self.report(self.raw()), {"status": 200})
        self.assertEqual(self.asked, [])
        self.beat(screens=[{**SCREEN, "text": 100, "abc": ["latin"]}])
        self.assertTrue(screen.announced)
        self.assertEqual((screen.text_max, screen.alphabets), (100, "latin"))
        self.assertEqual(screen.name, "At the front door")
        self.assertEqual(screen.reader_ids, self.new_in)

    def test_one_of_two_screens_may_be_missing(self):
        second = {**SCREEN, "n": 2}
        self.beat(screens=[SCREEN, second])
        self.assertEqual(self.screens().mapped("number"), [1, 2])
        self.beat(screens=[second])
        self.assertEqual(self.screens().mapped("announced"), [False, True])
        self.assertTrue(self.new.has_screens)

    def test_the_row_of_the_module_is_held_only_for_a_new_screen(self):
        """Two messages at once add the screen once, and a heartbeat that brings
        nothing new stands in nobody's way."""
        written = []
        write = type(self.new).write

        def note(module, vals):
            written.append("has_screens" in vals)
            return write(module, vals)

        held = patch.object(type(self.new), "_hold_while_a_controller_is_added")
        with held as hold, patch.object(type(self.new), "write", note):
            self.beat(screens=[SCREEN])
            self.assertEqual((hold.call_count, written.count(True)), (1, 1))
            self.beat(screens=[SCREEN])
            self.assertEqual((hold.call_count, written.count(True)), (1, 1))

    def test_the_last_number_a_screen_can_have(self):
        self.beat(screens=[{**SCREEN, "n": 255}])
        self.assertEqual(self.screens().number, 255)

    def test_a_screen_that_cannot_be_read_is_told_to_the_administrator(self):
        """One row however long it goes on, and none when the module itself no
        longer speaks of a screen."""
        second = {**SCREEN, "n": 2}
        broken = {**second, "text": "220"}

        def told():
            return self.env["hr.rfid.event.system"].search(
                [
                    ("webstack_id", "=", self.new.id),
                    ("error_description", "like", "cannot read"),
                ]
            )

        self.beat(screens=[SCREEN, second])
        self.beat(screens=[SCREEN])
        self.beat()
        self.assertFalse(told())
        for before, screens, left in (
            ([], [broken], []),
            ([SCREEN, second], [SCREEN, broken], [1]),
            ([SCREEN], {"n": 1}, []),
        ):
            with self.subTest(screens=screens):
                self.beat(screens=before)
                told().unlink()
                self.beat(screens=screens)
                self.beat(screens=screens)
                self.assertEqual(told().occurrences, 2)
                self.assertIn('"n"', told().input_js)
                self.assertEqual(
                    self.screens().filtered("announced").mapped("number"), left
                )
        told().unlink()
        self.beat(self.old, FW="1.35", screens=[broken])
        self.assertFalse(self.screens(self.old))

    def test_an_archived_screen_is_not_made_again(self):
        self.a_screen().active = False
        self.beat(screens=[SCREEN])
        self.assertEqual(len(self.screens()), 1)
        self.assertFalse(self.screens().active)

    def test_what_makes_no_sense_is_passed_over(self):
        for screens in (
            None,
            1,
            "screen",
            {},
            {"n": 1},
            [],
            [1, None, "one", ["n"]],
            [{}],
            [{**SCREEN, "n": 0}],
            [{**SCREEN, "n": True}],
            [{**SCREEN, "n": "1"}],
            [{**SCREEN, "n": 256}],
            [{**SCREEN, "text": 0}],
            [{**SCREEN, "text": 2**31}],
            [{"n": 1}],
        ):
            with self.subTest(screens=screens):
                self.assertEqual(self.beat(screens=screens).told, {"status": 200})
                self.assertFalse(self.screens())
        self.beat(screens=[None, {**SCREEN, "n": 0}, SCREEN])
        self.assertEqual(self.screens().number, 1)

    def test_strange_alphabets_are_left_out(self):
        for alphabets, kept in (
            (None, ""),
            ("latin", ""),
            (["latin", 5, None, "a\x00b", "x" * 33, "greek"], "latin, greek"),
        ):
            with self.subTest(alphabets=alphabets):
                self.beat(screens=[{**SCREEN, "abc": alphabets}])
                self.assertEqual(self.screens().alphabets or "", kept)

    def test_an_old_module_has_no_screen(self):
        self.assertEqual(self.beat(self.old, FW="1.35", screens=[SCREEN]).text, "")
        self.assertFalse(self.screens(self.old))

    def test_only_readers_of_the_same_module(self):
        _door, other, _out = one_door(self.env, "Other", 7713, 35, serial="400713")
        screen = self.a_screen()
        with self.assertRaises(ValidationError) as caught:
            screen.reader_ids = self.new_in | other
        self.assertIn("another module", str(caught.exception))

    def test_a_controller_moved_to_another_module_leaves_the_screen(self):
        stays = self.new_ctrl.copy({"ctrl_id": 36, "serial_number": "7799"})
        reader = self.new_in.copy({"controller_id": stays.id})
        screen = self.a_screen(self.new_in | reader)
        self.new_ctrl.webstack_id = self.old
        self.assertEqual(screen.reader_ids, reader)


@tagged("post_install", "-at_install", "rfid", "rfid_conversation", "rfid_screen")
class TestNothingChangesWithoutAScreen(ScreenCase):
    def test_nobody_is_told_that_screens_are_welcome(self):
        for json_rpc in (False, True):
            silent = self.beat(json_rpc=json_rpc).text
            with_screen = self.beat(json_rpc=json_rpc, screens=[SCREEN]).text
            self.assertEqual(with_screen, silent)
        self.assertEqual(self.beat(screens=[SCREEN]).text, '{"status": 200}')
        self.go_live()
        hello = dict(self.send("hello", fw="2.01", cap={"screens": [SCREEN]}))
        self.assertNotIn("screens", hello["hr_rfid.hello_ack"])

    def test_only_a_module_with_a_screen_is_told_when_they_are_welcome(self):
        self.patch(type(self.Webstack), "_screens_are_welcome", lambda _module: True)
        self.assertEqual(self.beat().text, '{"status": 200}')
        self.assertEqual(
            self.beat(screens=[SCREEN]).told, {"status": 200, "screens": 1}
        )
        self.assertEqual(self.beat(screens=[]).text, '{"status": 200}')
        self.assertEqual(self.beat(self.old, FW="1.35", screens=[SCREEN]).text, "")
        self.a_screen()
        self.words = None
        self.assertEqual(self.report(self.raw()), {"status": 200})
        self.go_live()
        for cap, sign in (({"screens": [SCREEN]}, 1), ({}, None), (None, None)):
            with self.subTest(cap=cap):
                hello = dict(self.send("hello", fw="2.01", cap=cap))
                self.assertEqual(hello["hr_rfid.hello_ack"].get("screens"), sign)

    def test_the_answer_to_an_event_is_the_same_to_the_byte(self):
        plain = self.passage(self.new_ctrl, 1)
        self.assertEqual(plain.text, '{"status": 200}')
        wrapped = self.say(self.new, {"event": self.raw(REFUSED)}, json_rpc=True)
        self.assertEqual(
            wrapped.text, '{"jsonrpc": "2.0", "id": 7, "result": {"status": 200}}'
        )
        self.assertEqual(self.passage(self.old_ctrl, 1).text, "")
        self.assertEqual(self.asked, [])

    def test_a_passage_asks_the_database_nothing_more(self):
        """Counted with and without the question about the screens."""
        event = {"event": self.raw()}
        self.new._hw_parse_event({"event": self.raw(ago=60)})
        written = "_screen_event_written"

        def queries():
            self.env.invalidate_all()
            self.new.mapped("serial")  # the request has read the module
            before = self.env.cr.sql_log_count
            with self.env.cr.savepoint() as savepoint:
                self.new._hw_parse_event(event)
                self.env.flush_all()
                count = self.env.cr.sql_log_count - before
                savepoint.rollback()
            return count

        with patch.object(type(self.new), written, lambda *_args: None):
            queries()  # what is read once and remembered
            without = queries()
        self.assertEqual(queries(), without)

    def test_the_base_module_has_nothing_to_say(self):
        self.a_screen()
        own = hr_rfid_webstack_screen.HrRfidWebstackScreen
        self.compose(own._screen_say_after_event)
        with self.assertNoLogs(own.__module__, "WARNING"):
            self.assertEqual(self.report(self.raw()), {"status": 200})
        self.assertFalse(self.messages())

    def test_nothing_is_looked_up_for_a_module_without_a_screen(self):
        self.go_live()
        with (
            patch.object(type(self.Screen), "search") as screens,
            patch.object(type(self.Message), "search") as messages,
        ):
            self.beat()
            self.report(self.raw(ago=10))
            self.send("hello", fw="2.01", cap={})
            self.send("ev", bid=7, ev=[self.raw()])
        screens.assert_not_called()
        messages.assert_not_called()
        self.assertEqual(self.passages(), 2)


@tagged("post_install", "-at_install", "rfid", "rfid_conversation", "rfid_screen")
class TestAPassageIsAnsweredOnTheScreen(ScreenCase):
    def test_a_card_brings_the_message_and_odoo_learns_it_was_shown(self):
        screen = self.a_screen()
        now = fields.Datetime.now()
        told = self.report(self.raw())
        message = self.messages()
        say = told.pop("say")
        until = fields.Datetime.to_datetime(say.pop("until"))
        self.assertEqual(told, {"status": 200})
        self.assertEqual(
            say,
            {
                "mid": message.id,
                "scr": 1,
                "text": "Entry 08:02",
                "show_s": 5,
                "lang": "bg",
            },
        )
        self.assertTrue(now <= until - timedelta(seconds=30) <= fields.Datetime.now())
        event = self.UserEvent.search([("reader_id", "=", self.new_in.id)])
        self.assertEqual(self.asked, [(screen.id, "hr.rfid.event.user", event.id)])
        self.assertEqual((message.state, message.kind), ("sent", "greeting"))
        ended = self.ended()
        for _again in range(2):
            self.assertEqual(self.tell_said(said(message.id)), {"status": 200})
        self.assertEqual(message.state, "shown")
        self.assertTrue(message.ended_at)
        self.assertFalse(message.text, "the words do not stay in Odoo")
        self.assertEqual(ended, [(message.id, "shown")])

    def ended(self):
        """The messages whose end is told to the module that composes them."""
        ended = []
        self.patch(
            type(self.Message),
            "_on_ended",
            lambda message: ended.append((message.id, message.state)),
        )
        return ended

    def tell_said(self, block, module=None, **how):
        body = {"FW": "2.01", "said": block}
        return self.say(module or self.new, body, **how).told

    def test_the_message_goes_next_to_a_command(self):
        for json_rpc in (False, True):
            with self.subTest(json_rpc=json_rpc):
                self.a_screen()
                self.Command.search([("webstack_id", "=", self.new.id)]).unlink()
                self.a_change_of_access(self.new_ctrl)
                event = {"event": self.raw(ago=10 * json_rpc)}
                if not json_rpc:
                    # Without the envelope a 100.1 writes the day first.
                    today = self.new._clock_at(fields.Datetime.now())
                    event["event"]["date"] = today.strftime("%d.%m.%y")
                told = self.say(self.new, event, json_rpc=json_rpc).told
                self.assertEqual(sorted(told), ["cmd", "say", "status"])

    def test_the_message_stays_beside_a_command_that_goes_alone(self):
        """Such a request does not come from the tests' own client, so what
        makes the reply is asked itself."""
        self.a_screen()._say(**WORDS)
        reply = WebRfidController()._reply_with_settings
        result = {"status": 200, "cmd": {"id": 5}}
        told = reply(self.new, {"event": {}}, result, plain=True)
        self.assertEqual(sorted(told), ["cmd", "say"])

    def test_it_goes_over_the_real_time_connection_after_the_event(self):
        self.a_screen()
        self.go_live()
        (say,) = self.batch(self.raw())
        message = self.messages()
        self.assertEqual(
            (say["mid"], say["scr"], say["text"]), (message.id, 1, "Entry 08:02")
        )
        self.assertEqual(sorted(say), ["lang", "mid", "scr", "show_s", "text", "until"])
        self.assertEqual(message.state, "sent")
        self.assertEqual(
            self.send("said", said=said(message.id)),
            [("hr_rfid.said_ack", {"boot": BOOT, "n": 1, "status": 200})],
        )
        self.assertEqual(message.state, "shown")
        self.assertNotIn("say", self.beat(screens=[SCREEN]).told, "said once")

    def test_a_card_at_the_other_reader_brings_nothing(self):
        self.a_screen()
        self.assertNotIn("say", self.report(self.raw(GRANTED_OTHER_WAY)))
        self.go_live()
        self.assertEqual(self.batch(self.raw(GRANTED_OTHER_WAY, ago=10)), [])
        self.assertEqual(self.asked, [])

    def test_a_screen_without_a_reader_and_an_archived_one_say_nothing(self):
        screen = self.a_screen(self.new_in.browse())
        self.assertNotIn("say", self.report(self.raw(ago=20)))
        screen.reader_ids = self.new_in
        screen.active = False
        self.assertNotIn("say", self.report(self.raw(ago=10)))
        self.assertEqual(self.asked, [])
        screen.active = True
        self.assertIn("say", self.report(self.raw()))

    def test_two_screens_at_one_reader_are_asked_each_for_itself(self):
        self.beat(screens=[SCREEN, {**SCREEN, "n": 2}])
        screens = self.Screen.search([("webstack_id", "=", self.new.id)])
        screens.reader_ids = self.new_in
        self.go_live()
        self.assertEqual(sorted(say["scr"] for say in self.batch(self.raw())), [1, 2])

    def test_each_kind_of_event_about_a_card_is_asked_about(self):
        user, system = "hr.rfid.event.user", "hr.rfid.event.system"
        self.a_screen()
        for event_n, card, model, more in (
            (REFUSED, None, user, {}),
            (GRANTED, UNKNOWN_CARD, system, {}),
            (REFUSED, UNKNOWN_CARD, system, {}),
            (32, None, user, {"ago": 12}),
            (32, UNKNOWN_CARD, system, {}),
            (33, None, user, {}),
            (33, UNKNOWN_CARD, system, {}),
            (35, None, user, {}),
            (35, UNKNOWN_CARD, system, {}),
            (36, None, user, {"dt": "0001"}),
            (36, UNKNOWN_CARD, system, {"dt": "0000"}),
            (36, UNKNOWN_CARD, system, {"dt": "0001"}),
            (64, None, user, {}),
            (64, UNKNOWN_CARD, system, {}),
        ):
            with self.subTest(event_n=event_n, card=card):
                self.asked.clear()
                told = self.report(self.raw(event_n, card, **more))
                self.assertIn("say", told)
                self.assertEqual([name for _id, name, _event in self.asked], [model])

    def test_an_event_without_a_card_is_not_asked_about(self):
        self.a_screen()
        for event_n in (GRANTED, 21, 25, 30, 31, 32, 33):
            with self.subTest(event_n=event_n):
                told = self.report(self.raw(event_n, "0000000000"))
                self.assertNotIn("say", told)
        self.assertEqual(self.asked, [])

    def test_a_late_event_is_recorded_and_brings_nothing(self):
        self.a_screen()
        self.go_live()
        before = self.passages()
        self.assertNotIn("say", self.report(self.raw(ago=31)))
        self.assertEqual(self.batch(self.raw(ago=60)), [])
        self.assertEqual(self.passages(), before + 2)
        self.assertEqual(self.asked, [])
        self.assertIn("say", self.report(self.raw(ago=20)), "still in front of it")

    def test_an_event_of_exactly_thirty_seconds_ago_is_still_in_time(self):
        self.a_screen()
        with freeze_time(fields.Datetime.now()):
            self.assertIn("say", self.report(self.raw(ago=30)))
            self.assertNotIn("say", self.report(self.raw(REFUSED, ago=31)))

    def test_the_message_is_good_for_thirty_seconds_after_the_passage(self):
        """A clock that runs ahead does not keep it longer; the one who composes
        the message may say otherwise."""
        self.a_screen()
        now = fields.Datetime.now()
        own = now + timedelta(minutes=10)
        with freeze_time(now):
            for event_n, ago, until, told in (
                (GRANTED, 20, None, now + timedelta(seconds=10)),
                (REFUSED, 0, None, now + timedelta(seconds=30)),
                (GRANTED, -120, None, now + timedelta(seconds=30)),
                (REFUSED, 10, own, own),
            ):
                with self.subTest(ago=ago, until=until):
                    self.words = {**WORDS, "until": until}
                    say = self.report(self.raw(event_n, ago=ago))["say"]
                    self.assertEqual(say["until"], fields.Datetime.to_string(told))

    def test_a_person_sees_why_the_screen_stays_empty(self):
        """The clock of the controller is behind: a card brings nothing."""
        screen = self.a_screen().with_context(lang="en_US")
        self.assertFalse(screen.why_empty)
        with freeze_time(fields.Datetime.now()):
            self.report(self.raw(ago=300))
            self.assertEqual(screen.late_by, 300)
            self.assertIn("300 seconds", screen.why_empty)
            self.assertIn("clock of the controller", screen.why_empty)
            self.report(self.raw(1))
            self.assertEqual(screen.late_by, 300, "duress is not told here")
            self.report(self.raw())
        self.assertFalse(screen.late_by)
        self.assertFalse(screen.why_empty)
        with patch.object(type(self.Screen), "write") as write:
            self.report(self.raw(REFUSED))
        write.assert_not_called()  # passages at once do not wait for each other

    def test_a_card_is_answered_at_the_door_when_its_time_cannot_be_read(self):
        """Event 64: the controller asks, and the person waits. Without a time
        of its own the event is of now."""
        self.a_screen()
        event = self.raw(64, date="99.99.99")
        told = self.report(event)
        self.assertEqual(sorted(told), ["cmd", "say", "status"])
        self.assertEqual(self.passages(), 1)

    def test_a_card_is_answered_at_the_door_when_the_clock_is_behind(self):
        """The door opens all the same; the screen says why it stays empty."""
        screen = self.a_screen()
        with freeze_time(fields.Datetime.now()):
            told = self.report(self.raw(64, ago=300))
        self.assertEqual(sorted(told), ["cmd", "status"])
        self.assertEqual(screen.late_by, 300)

    def test_a_repeated_event_brings_nothing_more(self):
        self.a_screen()
        self.go_live()
        event = self.raw()
        self.assertIn("say", self.report(event))
        self.assertEqual(self.report(event), {"status": 200})
        self.assertEqual(self.batch(event), [])
        held = self.raw(ago=1)
        self.assertEqual(
            self.report(held), {"status": 200}, "the card is held at the reader"
        )
        self.assertEqual(len(self.asked), 1)

    def test_a_code_under_duress_shows_nothing(self):
        self.a_screen()
        self.go_live()
        for event_n in (1, 2):
            with self.subTest(event_n=event_n):
                self.assertNotIn("say", self.report(self.raw(event_n)))
                self.assertEqual(self.batch(self.raw(event_n)), [])
        self.assertEqual(self.asked, [])

    def test_of_a_batch_only_the_last_event_of_the_screen_counts(self):
        screen = self.a_screen()
        self.go_live()
        events = [self.raw(ago=9), self.raw(REFUSED, ago=5), self.raw(ago=2)]
        elsewhere = self.raw(GRANTED_OTHER_WAY)
        self.assertEqual(len(self.batch(*events, elsewhere)), 1)
        last = self.UserEvent.search(
            [("reader_id", "=", self.new_in.id)], order="id desc", limit=1
        )
        self.assertEqual(self.asked, [(screen.id, last._name, last.id)])

    def test_an_earlier_event_does_not_stand_in_for_the_last_one(self):
        self.a_screen()
        self.go_live()
        self.assertEqual(self.batch(self.raw(), self.raw(1)), [], "duress")
        self.assertEqual(
            self.batch(self.raw(REFUSED), self.raw(REFUSED, ago=50)), [], "late"
        )
        self.assertEqual(self.asked, [])

    def test_an_event_that_failed_is_not_the_last_one(self):
        """It is taken back and comes again; the one before it stands."""
        self.a_screen()
        self.go_live()
        first, second = self.raw(ago=9), self.raw(REFUSED)
        written = type(self.new)._screen_event_written

        def fail_the_second(module, event, reader, report):
            written(module, event, reader, report)
            if report["event_n"] == REFUSED:
                raise RuntimeError("no room")

        with (
            patch.object(type(self.new), "_screen_event_written", fail_the_second),
            mute_logger("odoo.addons.hr_rfid.models.hr_rfid_webstack_ws"),
        ):
            answers = self.send("ev", bid=7, ev=[first, second])
        self.assertEqual([entry["ok"] for entry in answers[0][1]["res"]], [True, False])
        event = self.UserEvent.search([("reader_id", "=", self.new_in.id)])
        self.assertEqual([asked[2] for asked in self.asked], event.ids)
        self.assertEqual(answers[1][0], "hr_rfid.say")

    def test_a_new_controller_is_asked_what_it_is_as_before(self):
        self.a_screen()
        told = self.report(self.raw(id=77))
        self.assertEqual(sorted(told), ["cmd", "status"])
        self.assertEqual(self.asked, [])


@tagged("post_install", "-at_install", "rfid", "rfid_conversation", "rfid_screen")
class TestThePassageDoesNotWaitForTheScreen(ScreenCase):
    LOGGER = hr_rfid_webstack_screen.__name__

    def broken(self, error):
        def compose(_module, _screen, event):
            event.write({"event_action": "2"})
            raise error

        self.compose(compose)

    def test_a_failing_composer_changes_nothing(self):
        self.a_screen()
        self.broken(RuntimeError("no words"))
        with self.assertLogs(self.LOGGER, "WARNING") as log:
            told = self.report(self.raw())
        self.assertIn("no words", log.output[0])
        self.assertEqual(told, {"status": 200})
        event = self.UserEvent.search([("reader_id", "=", self.new_in.id)])
        self.assertEqual(event.event_action, "1", "what it half did is undone")
        self.assertFalse(self.messages())
        self.assertEqual(
            self.failures(), ["A message for the screen could not be prepared."]
        )

    def failures(self):
        """What the administrator reads in the events of the module."""
        events = self.SystemEvent.search(
            [("webstack_id", "=", self.new.id), ("event_action", "=", "99")]
        )
        return [event.error_description.split(" The ")[0] for event in events]

    def test_a_failure_around_the_answer_leaves_the_answer_as_it_was(self):
        screen = self.a_screen()
        broken = patch.object(
            type(self.Message), "_for_the_module", side_effect=RuntimeError("no room")
        )
        with broken, mute_logger(self.LOGGER):
            self.assertEqual(self.report(self.raw()), {"status": 200})
        self.assertEqual(self.passages(), 1)
        self.assertEqual(self.messages().state, "waiting")
        self.assertEqual(
            self.failures(), ["A message for the screen could not be sent."]
        )
        self.assertTrue(screen.announced)

    def test_a_failure_around_the_announcement_leaves_the_heartbeat(self):
        self.go_live()
        broken = patch.object(
            type(self.Webstack), "_screen_alphabets", side_effect=RuntimeError("no")
        )
        with broken, mute_logger(self.LOGGER):
            self.assertEqual(self.beat(screens=[SCREEN]).told["status"], 200)
            hello = dict(self.send("hello", fw="2.01", cap={"screens": [SCREEN]}))
        self.assertTrue(hello["hr_rfid.hello_ack"]["ok"])
        self.assertFalse(self.new.has_screens)
        self.assertEqual(
            self.failures(), ["What the module says of its screens could not be kept."]
        )

    def test_a_clash_around_the_answer_runs_the_report_again(self):
        self.a_screen()
        told = type(self.Message)._for_the_module
        clashes = [ConcurrencyError("clash")]

        def for_the_module(message):
            if clashes:
                raise clashes.pop()
            return told(message)

        self.patch(type(self.Message), "_for_the_module", for_the_module)
        with patch("odoo.service.model.time.sleep"):
            self.assertIn("say", self.report(self.raw()))
        self.assertEqual(self.passages(), 1)

    def test_a_failing_composer_does_not_lose_the_answer_on_the_connection(self):
        """The answer waits in the transaction when the composer fails."""
        self.a_screen()
        self.go_live()
        self.broken(RuntimeError("no words"))
        Bus = self.env["bus.bus"]
        before = Bus.search([], order="id desc", limit=1).id
        frame = {
            "v": WS_PROTO_VERSION,
            "t": "ev",
            "s": self.new.serial,
            "k": self.new.key,
            "bid": 7,
            "ev": [self.raw()],
        }
        with mute_logger(self.LOGGER):
            self.env["ir.websocket"]._serve_ir_websocket("hr_rfid", frame)
        self.env.cr.flush()
        rows = Bus.search([("id", ">", before)])
        self.assertTrue(any("hr_rfid.ev_ack" in row.message for row in rows))
        self.assertEqual(self.passages(), 1)

    def test_a_clash_runs_the_whole_report_again(self):
        self.a_screen()
        clashes = [ConcurrencyError("clash")]

        def compose(_module, _screen, _event):
            if clashes:
                raise clashes.pop()
            return dict(WORDS)

        self.compose(compose)
        with patch("odoo.service.model.time.sleep"):
            self.assertIn("say", self.report(self.raw()))
        self.assertEqual(self.passages(), 1)

    def test_an_answer_without_its_parts_is_an_error_of_the_composer(self):
        self.a_screen()
        for ago, words in ((20, {"text": "Hello"}), (10, {**WORDS, "colour": "red"})):
            self.words = words
            with self.assertLogs(self.LOGGER, "WARNING"):
                self.assertEqual(self.report(self.raw(ago=ago)), {"status": 200})
        self.assertEqual(self.passages(), 2)

    def test_what_the_screen_cannot_show_is_refused_and_not_cut(self):
        self.a_screen()
        for event_n, ago, words, fits in (
            (GRANTED, 20, {"text": "Ж" * 110}, True),
            (GRANTED, 10, {"text": "Ж" * 110 + "!"}, False),
            (GRANTED, 0, {"text": ""}, False),
            (REFUSED, 20, {"show_s": 2}, False),
            (REFUSED, 10, {"show_s": 61}, False),
            (REFUSED, 0, {"show_s": 60}, True),
            (32, 0, {"show_s": 3}, True),
        ):
            with self.subTest(words=words):
                self.words = {**WORDS, **words}
                told = self.report(self.raw(event_n, ago=ago))
                self.assertEqual("say" in told, fits)
                message = self.messages()[-1]
                self.assertEqual(message.state, "sent" if fits else "bad")
                self.assertEqual(bool(message.text), fits)
                self.assertEqual(bool(message.ended_at), not fits)
        self.assertEqual(self.passages(), 7)

    def test_only_the_part_that_varies_is_made_shorter(self):
        screen = self.a_screen(text=40)

        def entry(door):
            return f"{door}: вход 08:02"

        self.assertEqual(screen._text_that_fits(entry, "Склад"), "Склад: вход 08:02")
        text = screen._text_that_fits(entry, "Централен склад на едро")
        self.assertTrue(text.endswith("...: вход 08:02"), text)
        self.assertLessEqual(len(text.encode()), 40)
        self.assertGreater(len(text.encode()), 36)
        whole = "Я" * 11 + "abc"
        self.assertEqual(len(entry(whole).encode()), 41)
        self.assertIn("Я...:", screen._text_that_fits(entry, whole))
        screen.text_max = 10
        self.assertEqual(
            screen._text_that_fits(entry, "Склад"),
            ": вход 08:02",
            "it does not fit without the door either, and is refused when said",
        )


@tagged("post_install", "-at_install", "rfid", "rfid_conversation", "rfid_screen")
class TestWhatBecameOfAMessage(ScreenCase):
    def setUp(self):
        super().setUp()
        self.screen = self.a_screen()

    def a_message(self):
        message = self.screen._say(**WORDS)
        self.beat(screens=[SCREEN])
        self.assertEqual(message.state, "sent")
        return message

    def tell_said(self, block, module=None, **how):
        body = {"FW": "2.01", "said": block}
        return self.say(module or self.new, body, **how).told

    def test_each_end_is_kept_as_the_module_says_it(self):
        for n, state in enumerate(
            (
                "shown",
                "answer",
                "timeout",
                "closed",
                "replaced",
                "late",
                "no_screen",
                "bad",
                "insecure",
            )
        ):
            with self.subTest(state=state):
                message = self.a_message()
                block = said(message.id, n, st=state, opt=2, after_ms=3400)
                self.assertEqual(self.tell_said(block), {"status": 200})
                self.assertEqual(message.state, state)
                self.assertFalse(message.text)

    def test_a_message_ends_once(self):
        message = self.a_message()
        logger = hr_rfid_webstack_screen.__name__
        with (
            self.assertNoLogs(logger, "INFO"),
            patch.object(type(self.Message), "_on_ended") as on_ended,
        ):
            self.tell_said(said(message.id, 1, st="replaced"))
            message._end("late")
        on_ended.assert_called_once_with()
        ended_at = message.ended_at
        self.assertEqual(self.tell_said(said(message.id, 2)), {"status": 200})
        self.assertEqual(message.state, "replaced")
        self.assertEqual(message.ended_at, ended_at)

    def test_the_same_numbers_are_another_message_after_a_restart(self):
        first, second = self.a_message(), self.a_message()
        self.tell_said(said(first.id, 1))
        self.tell_said(said(second.id, 1))
        self.assertEqual(second.state, "sent", "a repeat, whatever it carries")
        self.tell_said(said(second.id, 1, boot=5))
        self.assertEqual(second.state, "shown")

    def test_a_row_of_the_inputs_with_the_same_numbers_is_not_a_repeat(self):
        message = self.a_message()
        self.tell(
            {
                "boot": BOOT,
                "n": 1,
                "kind": "in",
                "num": 1,
                "on": 1,
                "in": [1],
                "out": [],
            }
        )
        self.tell_said(said(message.id, 1))
        self.assertEqual(message.state, "shown")

    def test_an_unknown_message_is_accepted_and_noted_in_the_log(self):
        logger = hr_rfid_webstack_screen.__name__
        with self.assertLogs(logger, "INFO") as log:
            self.assertEqual(self.tell_said(said(2**32 - 1)), {"status": 200})
        self.assertIn(str(2**32 - 1), log.output[0])

    def test_a_module_cannot_end_the_message_of_another(self):
        message = self.a_message()
        other = self.new.copy({"serial": "400713", "key": "C3D4", "active": True})
        self.assertEqual(
            self.tell_said(said(message.id), module=other), {"status": 200}
        )
        self.assertEqual(message.state, "sent")

    def test_what_cannot_be_read_is_refused_and_the_operator_is_told(self):
        message = self.a_message()
        refused = (
            1,
            [1],
            said(message.id, boot=None),
            said(message.id, boot=0),
            said(message.id, n=None),
            said(message.id, n=-1),
            said(None),
            said(0),
            said("5"),
            said(message.id, st=None),
            said(message.id, st="gone"),
            said(message.id, st=["shown"]),
            said(message.id, st="waiting"),
            said(message.id, st="no_answer"),
        )
        for block in refused:
            with self.subTest(block=block):
                self.assertEqual(self.tell_said(block), {"status": 400})
        self.assertEqual(message.state, "sent")
        self.assertEqual(
            self.reports(UNREADABLE), [{"said": block} for block in refused]
        )
        self.go_live()
        self.assertEqual(
            self.send("said", said=None),
            [("hr_rfid.said_ack", {"boot": None, "n": None, "status": 400})],
        )

    def test_a_failure_here_is_told_and_the_row_comes_again(self):
        message = self.a_message()
        self.go_live()
        broken = patch.object(
            type(self.Message), "_end", side_effect=RuntimeError("no room")
        )
        with (
            broken,
            mute_logger("odoo.addons.hr_rfid.controllers.main"),
            mute_logger("odoo.addons.hr_rfid.models.hr_rfid_webstack_ws"),
        ):
            told = self.tell_said(said(message.id), expect_failure=True)
            self.assertEqual(told, {"status": 500})
            ((_kind, ack),) = self.send("said", said=said(message.id))
            self.assertEqual(ack["status"], 500)
        self.assertEqual(message.state, "sent")
        self.assertEqual(self.tell_said(said(message.id))["status"], 200)
        self.assertEqual(message.state, "shown")

    def later(self, message, seconds):
        """The latest moment for the message was so many seconds ago."""
        message.until = fields.Datetime.now() - timedelta(seconds=seconds)
        self.Message._cron_end_unanswered()
        return message.state

    def test_a_message_nobody_answers_for_has_no_answer(self):
        message = self.a_message()
        self.assertEqual(self.later(message, 170), "sent")
        self.assertTrue(message.text)
        self.assertEqual(self.later(message, 181), "no_answer")
        self.assertFalse(message.text)
        self.assertTrue(message.ended_at)
        self.tell_said(said(message.id))
        self.assertEqual(message.state, "no_answer", "a message ends once")

    def nothing_follows(self):
        """What the other module does after the end of a message fails."""

        def on_ended(message):
            message.kind = "half done"
            raise RuntimeError("no room")

        return patch.object(type(self.Message), "_on_ended", on_ended)

    def assert_ended_and_told(self, message, state):
        self.assertEqual((message.state, message.kind), (state, "greeting"))
        self.assertTrue(message.ended_at)
        self.assertFalse(message.text)
        events = self.SystemEvent.search(
            [("webstack_id", "=", self.new.id), ("event_action", "=", "99")]
        )
        self.assertEqual(len(events), 1)
        self.assertIn("what had to follow", events.error_description)

    def test_what_follows_the_end_never_holds_the_end(self):
        """The words go away and the module gets its answer; the administrator
        reads that something is missing."""
        message = self.a_message()
        with (
            self.nothing_follows(),
            self.assertLogs(hr_rfid_webstack_screen.__name__, "WARNING") as log,
        ):
            self.assertEqual(self.tell_said(said(message.id)), {"status": 200})
        self.assertIn("no room", log.output[0])
        self.assert_ended_and_told(message, "shown")

    def test_what_follows_the_end_never_holds_the_next_message(self):
        first = self.screen._say(**WORDS)
        with (
            self.nothing_follows(),
            mute_logger(hr_rfid_webstack_screen.__name__),
        ):
            told = self.report(self.raw())
        self.assert_ended_and_told(first, "replaced")
        self.assertEqual(told["say"]["mid"], self.messages()[-1].id)
        self.assertNotEqual(told["say"]["mid"], first.id)

    def test_the_scheduled_action_ends_each_message_by_itself(self):
        cron = self.env.ref("hr_rfid.hr_rfid_screen_message_cron")
        # A neutralized database has every scheduled action switched off on purpose.
        neutralized = self.env["ir.config_parameter"].get_param(
            "database.is_neutralized"
        )
        self.assertTrue(cron.active or neutralized)
        first, second = self.a_message(), self.a_message()
        waiting = self.screen._say(**WORDS)
        long_ago = fields.Datetime.now() - timedelta(minutes=10)
        (first | second | waiting).write({"until": long_ago})
        clashes = [ConcurrencyError("clash")]

        def on_ended(message):
            if message == second and clashes:
                raise clashes.pop()

        with (
            patch.object(type(self.Message), "_on_ended", on_ended),
            mute_logger("odoo.addons.hr_rfid.models.each_by_itself"),
        ):
            cron.method_direct_trigger()
            states = (first | second | waiting).mapped("state")
            self.assertEqual(states, ["no_answer", "sent", "late"])
            cron.method_direct_trigger()
        self.assertEqual(second.state, "no_answer", "a clash is tried again")

    def test_the_messages_are_kept_for_thirty_days(self):
        old, young = self.a_message(), self.a_message()
        for message, days in ((old, 31), (young, 29)):
            self.env.cr.execute(
                "UPDATE hr_rfid_screen_message SET create_date = %s WHERE id = %s",
                [fields.Datetime.now() - timedelta(days=days), message.id],
            )
        self.env.invalidate_all()
        done, more = self.Message._gc_screen_messages()
        self.assertGreaterEqual(done, 1)
        self.assertFalse(more)
        self.assertEqual((old | young).exists(), young)


@tagged("post_install", "-at_install", "rfid", "rfid_conversation", "rfid_screen")
class TestAMessageWithoutAPassage(ScreenCase):
    def setUp(self):
        super().setUp()
        self.screen = self.a_screen()

    def now_and(self, seconds):
        return fields.Datetime.now() + timedelta(seconds=seconds)

    def test_it_waits_for_the_next_request_while_it_is_in_time(self):
        message = self.screen._say(**WORDS, until=self.now_and(90))
        self.assertEqual(message.state, "waiting")
        until = fields.Datetime.to_string(message.until)
        self.assertNotIn("say", self.tell({"boot": 1}).told, "not a heartbeat")
        told = self.beat(screens=[SCREEN]).told
        self.assertEqual(
            (told["say"]["mid"], told["say"]["until"]), (message.id, until)
        )
        self.assertNotIn("say", self.beat(screens=[SCREEN]).told)

    def test_the_answer_to_an_event_brings_it_too(self):
        self.words = None
        message = self.screen._say(**WORDS)
        told = self.report(self.raw(GRANTED_OTHER_WAY))
        self.assertEqual(told["say"]["mid"], message.id)

    def test_past_its_time_it_does_not_go_and_is_late(self):
        message = self.screen._say(**WORDS, until=self.now_and(-1))
        self.assertNotIn("say", self.beat(screens=[SCREEN]).told)
        self.Message._cron_end_unanswered()
        self.assertEqual(message.state, "late")
        self.assertFalse(message.text)

    def test_one_in_time_is_left_waiting(self):
        message = self.screen._say(**WORDS)
        self.Message._cron_end_unanswered()
        self.assertEqual(message.state, "waiting")

    def test_the_newest_takes_the_place_of_one_that_waits(self):
        first, second = self.screen._say(**WORDS), self.screen._say(**WORDS)
        self.assertEqual(first.state, "replaced")
        self.assertEqual(self.beat(screens=[SCREEN]).told["say"]["mid"], second.id)
        third = self.screen._say(**WORDS)
        self.assertEqual(second.state, "sent", "the module says what became of it")
        self.assertEqual(third.state, "waiting")

    def test_on_a_live_connection_it_goes_at_once(self):
        self.go_live()
        self.send("hb")
        with patch.object(type(self.env["bus.bus"]), "_sendone") as sendone:
            message = self.screen._say(**WORDS)
        (call,) = sendone.call_args_list
        self.assertEqual(call.args[-2], "hr_rfid.say")
        self.assertEqual(call.args[-1]["mid"], message.id)
        self.assertEqual(message.state, "sent")

    def test_one_that_cannot_be_shown_does_not_take_the_place_of_a_good_one(self):
        good = self.screen._say(**WORDS)
        self.assertEqual(self.screen._say(**{**WORDS, "text": ""}).state, "bad")
        self.assertEqual(good.state, "waiting")

    def test_an_archived_screen_is_told_nothing_on_a_live_connection(self):
        self.go_live()
        self.send("hb")
        self.screen.active = False
        with patch.object(type(self.env["bus.bus"]), "_sendone") as sendone:
            message = self.screen._say(**WORDS)
        sendone.assert_not_called()
        self.assertEqual(message.state, "no_screen")

    def test_a_screen_that_is_not_there_is_told_nothing(self):
        self.screen.active = False
        self.assertEqual(self.screen._say(**WORDS).state, "no_screen")
        self.screen.active = True
        waiting = self.screen._say(**WORDS)
        self.beat()
        self.assertEqual(self.screen._say(**WORDS).state, "no_screen")
        self.assertFalse(self.messages().filtered("ended_at").filtered("text"))
        self.assertNotIn("say", self.beat().told)
        self.assertEqual(waiting.state, "waiting")

    def test_a_screen_switched_off_meanwhile_gets_nothing(self):
        self.screen._say(**WORDS)
        self.screen.active = False
        self.assertNotIn("say", self.beat(screens=[SCREEN]).told)

    def test_the_other_screen_has_its_turn(self):
        self.beat(screens=[SCREEN, {**SCREEN, "n": 2}])
        both = self.Screen.search([("webstack_id", "=", self.new.id)], order="number")
        for screen in both:
            screen._say(**WORDS)
        announced = [SCREEN, {**SCREEN, "n": 2}]
        turns = [self.beat(screens=announced).told["say"]["scr"] for _turn in "12"]
        self.assertEqual(sorted(turns), [1, 2])

    def test_values_of_the_composer_are_kept_with_the_message(self):
        message = self.screen._say(**WORDS, values={"kind": "note"})
        self.assertEqual(message.kind, "note")


@tagged("post_install", "-at_install", "rfid", "rfid_conversation", "rfid_screen")
class TestWhoSeesTheScreens(ScreenCase):
    def user(self, name, group, company=None):
        company = company or self.env.company
        return new_test_user(
            self.env,
            f"screen_{name}",
            f"base.group_user,hr_rfid.hr_rfid_group_{group}",
            company_id=company.id,
            company_ids=[(6, 0, company.ids)],
        )

    def test_the_manager_sets_it_and_the_others_look(self):
        screen = self.a_screen()
        message = screen._say(**WORDS)
        manager = self.user("manager", "manager")
        screen.with_user(manager).write(
            {"name": "Front", "reader_ids": [(6, 0, self.new_out.ids)]}
        )
        self.assertEqual(screen.reader_ids, self.new_out)
        for user in (manager, self.user("officer", "officer")):
            self.assertEqual(message.with_user(user).text, WORDS["text"])
        guard = self.user("guard", "viewer")
        self.assertEqual(message.with_user(guard).state, "waiting")
        self.assertEqual(screen.with_user(guard).name, "Front")
        with self.assertRaises(AccessError):
            message.with_user(guard).read(["text"])
        for record in (screen, message):
            with self.assertRaises(AccessError):
                record.with_user(manager).unlink()
        with self.assertRaises(AccessError):
            message.with_user(manager).write({"state": "shown"})
        with self.assertRaises(AccessError):
            screen.with_user(manager).create({"webstack_id": self.new.id, "number": 9})
        with self.assertRaises(AccessError):
            screen.with_user(self.user("officer2", "officer")).write({"name": "Mine"})

    def test_another_company_sees_neither_the_screen_nor_the_messages(self):
        screen = self.a_screen()
        message = screen._say(**WORDS)
        other = self.env["res.company"].create({"name": "Another Company"})
        theirs = self.user("theirs", "manager", other)
        self.new.shared_company_ids = other
        for record in (screen, message):
            self.assertFalse(record.with_user(theirs).search([("id", "=", record.id)]))
            with self.assertRaises(AccessError):
                record.with_user(theirs).read(["id", "create_date"])
        self.new.company_id = False
        for record in (screen, message):
            self.assertTrue(record.with_user(theirs).search([("id", "=", record.id)]))


@tagged("post_install", "-at_install", "rfid", "rfid_ws", "rfid_screen")
class TestAScreenOfAModuleWithItsOwnKey(ScreenCase):
    """Every message is signed, and the hello is answered before it is handled."""

    def setUp(self):
        super().setUp()
        self.firmware = Firmware(self.env, self.new.serial)
        self.firmware.hello(enroll=True)
        self.new.with_context(ws_check_code=self.new.ws_check_code).action_ws_allow()
        self.env.invalidate_all()

    def test_from_the_hello_to_shown(self):
        self.patch(type(self.Webstack), "_screens_are_welcome", lambda _module: True)
        answer, _commands = self.firmware.hello(cap={"screens": [SCREEN]})
        self.assertEqual(answer["screens"], 1)
        answer, _commands = self.firmware.hello()
        self.assertNotIn("screens", answer)
        self.firmware.hello(cap={"screens": [SCREEN]})
        screen = self.Screen.search([("webstack_id", "=", self.new.id)])
        self.assertTrue(screen.announced)
        screen.reader_ids = self.new_in
        answers = dict(self.firmware.send("ev", bid=1, ev=[self.raw()]))
        say = answers["hr_rfid.say"]
        self.assertEqual(say["text"], "Entry 08:02")
        ack = dict(self.firmware.send("said", said=said(say["mid"])))
        self.assertEqual(ack["hr_rfid.said_ack"]["status"], 200)
        self.assertEqual(self.messages().state, "shown")
