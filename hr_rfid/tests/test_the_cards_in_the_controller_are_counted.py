"""How many cards a controller holds, against how many it should.

A controller that has lost cards leaves their holders in front of the door, and
one with cards too many may let in somebody who has no access. Neither was seen
until a person said so.
"""

from unittest.mock import patch

from freezegun import freeze_time
from psycopg2.errors import SerializationFailure

from odoo import Command
from odoo.tests import HttpCase, TransactionCase, new_test_user, tagged

from odoo.addons.hr_rfid.controllers import polimex

from .hardware import one_door


class ThreeCardsOnTwoDoors(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env["res.lang"]._activate_lang("en_US")
        cls.env = cls.env(context=dict(cls.env.context, lang="en_US"))
        cls.door, _reader_in, _reader_out = one_door(cls.env, "Counted", 4712, 9)
        # The fixture was made without commands; from here on they are written.
        cls.door = cls.door.with_env(cls.env)
        cls.ctrl = cls.door.controller_id
        cls.module = cls.ctrl.webstack_id
        # Behind NAT: nothing is sent from here, what is asked waits.
        cls.module.write({"behind_nat": True, "last_update": True})
        # The second door of the same controller: a card with both is one card.
        cls.door_2 = cls.door.copy(
            {"name": "Counted 2", "number": 2, "reader_ids": False}
        )
        cls.door_2.reader_ids = [
            Command.create(
                {
                    "name": "Counted 2 IN",
                    "number": 3,
                    "reader_type": "0",
                    "controller_id": cls.ctrl.id,
                }
            )
        ]
        cls.group = cls.env["hr.rfid.access.group"].create({"name": "Counted"})
        cls.group.add_doors(cls.door | cls.door_2)
        for number in range(3):
            person = cls.env["res.partner"].create({"name": f"Holder {number}"})
            person.add_acc_gr(cls.group)
            cls.env["hr.rfid.card"].create(
                {"number": f"000009000{number}", "contact_id": person.id}
            )
        cls.all_reached_the_controller()

    @classmethod
    def all_reached_the_controller(cls):
        cls.env["hr.rfid.command"].search(
            [
                ("controller_id", "=", cls.ctrl.id),
                ("status", "in", ("Wait", "Process")),
            ]
        ).status = "Success"

    def _asked(self):
        return self._waiting("F2")

    def _the_day_comes(self):
        # The job works over a connection of its own.
        with self.enter_registry_test_mode():
            self.env.ref("hr_rfid.hr_rfid_count_cards_cron").method_direct_trigger()

    def _it_holds(self, cards):
        """The controller is asked by the daily job and answers."""
        self._the_day_comes()
        self._it_answers(cards)

    def _it_answers(self, cards):
        """:param cards: their number, None for an answer without it"""
        self._waiting("F2", "Process").status = "Process"
        number = {}
        if cards is not None:
            number["d"] = "".join(f"0{digit}" for digit in f"{cards:05d}")
        self.module.parse_response(
            {
                "convertor": int(self.module.serial),
                "key": self.module.key,
                "response": {
                    "id": self.ctrl.ctrl_id,
                    "c": "F2",
                    "e": 0,
                    **number,
                },
            }
        )

    def _waiting(self, cmd, or_status="Wait"):
        return self.env["hr.rfid.command"].search(
            [
                ("controller_id", "=", self.ctrl.id),
                ("status", "in", ("Wait", or_status)),
                ("cmd", "=", cmd),
            ],
            order="id",
        )

    def _told(self, words="Reload cards"):
        events = self.env["hr.rfid.event.system"].search(
            [("controller_id", "=", self.ctrl.id)], order="id"
        )
        return [
            text
            for text in events.mapped("error_description")
            if text and words in text
        ]


@tagged("post_install", "-at_install", "rfid", "rfid_cards_counted")
class TestTheCardsAreCounted(ThreeCardsOnTwoDoors):
    def test_the_operator_sees_how_many_cards_the_controller_holds(self):
        self.assertFalse(self.ctrl.cards_counted_at)
        self._it_holds(3)
        self.assertEqual(self.ctrl.cards_count, 3)
        self.assertTrue(self.ctrl.cards_counted_at)

    def test_all_cards_are_there_and_nothing_is_said(self):
        """NEGATIVE: three people with two doors each are three cards."""
        self._it_holds(3)
        self.assertEqual(self.ctrl.cards_difference, 0)
        self.assertEqual(self._told(), [])

    def test_lost_cards_are_told_before_somebody_stays_outside(self):
        self._it_holds(1)
        self.assertEqual(self.ctrl.cards_difference, -2)
        [told] = self._told()
        self.assertIn("holds 1 cards", told)
        self.assertIn("should hold 3", told)
        self.assertIn("may not be let in", told)

    def test_cards_too_many_are_told_as_a_way_in(self):
        self._it_holds(5)
        self.assertEqual(self.ctrl.cards_difference, 2)
        [told] = self._told()
        self.assertIn("without access", told)

    def test_the_same_difference_is_told_once(self):
        """NEGATIVE: not every day; another difference is news."""
        self._it_holds(2)
        self._it_holds(2)
        self.assertEqual(len(self._told()), 1)
        self._it_holds(1)
        self.assertEqual(len(self._told()), 2)

    def test_a_count_with_no_news_leaves_the_open_screens_alone(self):
        """NEGATIVE: a changed difference renews them, the daily count alone
        does not (hr_rfid_refresh_views goes by the fields that are written)."""
        self._it_holds(2)
        controllers = type(self.ctrl)
        with patch.object(
            controllers, "write", autospec=True, side_effect=controllers.write
        ) as written:
            self._it_holds(2)
        counted = [
            call.args[1]
            for call in written.call_args_list
            if "cards_counted_at" in call.args[1]
        ]
        self.assertEqual(
            [set(values) for values in counted], [{"cards_count", "cards_counted_at"}]
        )

    def test_after_it_is_put_right_the_next_loss_is_told(self):
        self._it_holds(2)
        self._it_holds(3)
        self.assertEqual(self.ctrl.cards_difference, 0)
        self._it_holds(2)
        self.assertEqual(len(self._told()), 2)

    def test_a_card_on_its_way_is_not_a_lost_card(self):
        """NEGATIVE: while cards wait to be written the numbers differ."""
        person = self.env["res.partner"].create({"name": "New holder"})
        person.add_acc_gr(self.group)
        self.env["hr.rfid.card"].create(
            {"number": "0000090009", "contact_id": person.id}
        )
        self._it_holds(3)
        self.assertEqual(self.ctrl.cards_count, 3)
        self.assertEqual(self._told(), [])
        self.all_reached_the_controller()
        self._it_holds(3)
        self.assertEqual(self.ctrl.cards_difference, -1)

    def test_nothing_is_compared_while_a_change_of_the_cards_is_open(self):
        """NEGATIVE: waiting or already handed over, a card or the erasing."""
        for cmd, cmd_data, status in (
            ("DC", "0303", "Wait"),
            ("DC", "0303", "Process"),
            ("D1", False, "Process"),
        ):
            with self.subTest(cmd=cmd, status=status):
                self.ctrl._ask_how_many_cards()
                change = self.env["hr.rfid.command"].create(
                    {
                        "webstack_id": self.module.id,
                        "controller_id": self.ctrl.id,
                        "cmd": cmd,
                        "cmd_data": cmd_data,
                        "status": status,
                    }
                )
                self._it_answers(5)
                self.assertEqual(self.ctrl.cards_count, 5)
                self.assertEqual(self._told(), [])
                change.status = "Success"

    def test_an_old_difference_is_not_shown_with_a_new_count(self):
        """What is missing was missing yesterday; today it is not known yet."""
        self._it_holds(1)
        self.ctrl._ask_how_many_cards()
        change = self.env["hr.rfid.command"].create(
            {
                "webstack_id": self.module.id,
                "controller_id": self.ctrl.id,
                "cmd": "D1",
                "status": "Process",
            }
        )
        self._it_answers(3)
        self.assertEqual((self.ctrl.cards_count, self.ctrl.cards_difference), (3, 0))
        change.status = "Success"
        self._it_holds(1)
        self.assertEqual(self.ctrl.cards_difference, -2)
        self.assertEqual(len(self._told()), 1)

    def test_a_reload_that_did_not_help_is_told(self):
        """The operator did what the warning says and the cards still lack."""
        self._it_holds(1)
        self.ctrl.button_reload_cards()
        self.all_reached_the_controller()
        self._it_holds(1)
        self.assertEqual(len(self._told()), 2)

    def test_the_count_comes_after_the_cards_where_the_module_is_reached(self):
        """Odoo hands a command over at once to a module it reaches; the
        question would arrive before the cards and be answered with none."""
        self.module.behind_nat = False
        with patch.object(type(self.module), "direct_execute", autospec=True) as sent:
            self.ctrl.button_reload_cards()
        handed_over = [
            command.cmd
            for call in sent.call_args_list
            for command in (*call.args[2:], *call.kwargs.values())
        ]
        self.assertIn("DC", handed_over)
        self.assertNotIn("F2", handed_over)
        self.assertEqual(len(self._asked()), 1)

    def test_a_question_from_before_the_reload_does_not_count_for_it(self):
        self._the_day_comes()
        self.ctrl.button_reload_cards()
        [question] = self._asked()
        self.assertGreater(question.id, max(self._waiting("D1").ids))

    def test_a_controller_switched_off_is_told_once(self):
        """NEGATIVE: not a line in its log for every day it is off."""
        events = self.env["hr.rfid.event.system"]
        of_it = [("controller_id", "=", self.ctrl.id)]
        before = events.search_count(of_it)
        for _day in range(3):
            self._the_day_comes()
            self._asked()._close_unanswered()
        self.assertEqual(events.search_count(of_it) - before, 1)

    def test_the_sensors_of_a_temperature_controller_are_not_cards(self):
        """NEGATIVE: it answers the same question with their number."""
        self._it_holds(1)
        self.ctrl.hw_version = "22"
        self.ctrl.read_cards_cmd()
        self._it_answers(4)
        self.assertEqual((self.ctrl.cards_count, self.ctrl.cards_difference), (4, 0))
        self.assertEqual(len(self._told()), 1)

    def test_a_door_without_a_reader_brings_no_cards(self):
        """Except on a relay controller, whose doors have none of their own."""
        door_3 = self.door.copy({"name": "Counted 3", "number": 3, "reader_ids": False})
        group = self.env["hr.rfid.access.group"].create({"name": "Counted 3"})
        group.add_doors(door_3)
        person = self.env["res.partner"].create({"name": "Holder 3"})
        person.add_acc_gr(group)
        self.env["hr.rfid.card"].create(
            {"number": "0000090003", "contact_id": person.id}
        )
        self.all_reached_the_controller()
        self.assertFalse(door_3.reader_ids)
        self._it_holds(3)
        self.assertEqual(self.ctrl.cards_difference, 0)
        self.ctrl.write({"hw_version": "31", "mode": 1})
        self._it_holds(4)
        self.assertEqual(self.ctrl.cards_difference, 0)

    def test_while_the_cards_are_renewed_nothing_is_compared(self):
        """NEGATIVE: after a change of the mode they are erased first."""
        self._the_day_comes()
        self.ctrl.cards_rewrite = "writing"
        self._it_holds(0)
        self.assertEqual(self._told(), [])

    def test_the_cards_are_counted_after_they_are_reloaded(self):
        """Behind the cards themselves, so all of them are in the count."""
        self.ctrl.button_reload_cards()
        [question] = self._asked()
        self.assertEqual(question.cmd_data, polimex.HOW_MANY_CARDS)
        written = self._waiting("D1")
        self.assertTrue(written)
        self.assertGreater(question.id, max(written.ids))

    def test_the_cards_are_counted_after_a_change_of_the_mode(self):
        self._it_holds(1)
        self.ctrl._write_all_cards_again()
        self.ctrl.cards_rewrite = "writing"
        self.assertFalse(self._asked())
        while self.ctrl.cards_rewrite == "writing":
            self.ctrl._write_a_portion_of_cards()
        self.assertEqual(len(self._asked()), 1)
        self.all_reached_the_controller()
        self._it_holds(1)
        self.assertEqual(len(self._told()), 2, "the renewal did not help")

    def test_cards_that_could_not_be_erased_are_still_counted(self):
        """The erasing was refused and the cards went out behind it: the
        controller is asked, and what is missing stays on the screen."""
        self.ctrl.cards_rewrite = "not_erased"
        self._it_holds(1)
        self.assertEqual(self.ctrl.cards_difference, -2)
        self.assertEqual(len(self._told()), 1)

    def test_a_count_answered_without_its_number_is_told_once(self):
        """Every attempt of the day is without it. It is said after the last
        one, once, and not again the next day; after a count that came it is
        news again, also when the module was silent for a while."""
        told = []
        for day, came, silent in (
            (1, False, False),
            (2, False, False),
            (3, True, False),
            (4, False, True),
        ):
            with freeze_time(f"2026-11-0{day} 08:00:00"):
                if came:
                    self._it_holds(3)
                else:
                    self._the_day_comes()
                    if silent:
                        self._asked().retries = 1
                    attempts = 0
                    while self._waiting("F2", "Process") and attempts < 10:
                        self._it_answers(None)
                        attempts += 1
                    self.assertIn(attempts, range(2, 10), "again, not for ever")
            told.append(len(self._told("the number did not arrive")))
        self.assertEqual(told, [1, 1, 1, 2])

    def test_a_count_that_came_damaged_is_told_once_with_what_to_check(self):
        told = []
        for day in (1, 2):
            with freeze_time(f"2026-11-0{day} 08:00:00"):
                self._the_day_comes()
                self._asked()._close_unanswered("22")
            told.append(len(self._told("holds, but its answers came damaged")))
        self.assertEqual(told, [1, 1])

    def test_a_module_that_is_busy_does_not_stop_the_count_of_the_others(self):
        other = one_door(self.env, "Counted too", 4713, 9)[0].controller_id
        other.webstack_id.write({"behind_nat": True, "last_update": True})
        controllers = type(self.ctrl)
        ask = controllers._ask_how_many_cards
        busy = self.ctrl

        def one_is_busy(asked, **kwargs):
            if busy in asked:
                raise SerializationFailure
            return ask(asked, **kwargs)

        with patch.object(controllers, "_ask_how_many_cards", one_is_busy):
            self._the_day_comes()
        self.assertFalse(self._asked())
        self.assertEqual(
            self.env["hr.rfid.command"].search_count(
                [("controller_id", "=", other.id), ("cmd", "=", "F2")]
            ),
            1,
        )

    def test_the_actions_menu_says_what_became_of_it(self):
        """What was pressed there answered nothing, also when a door was not
        opened."""
        for name, record in (
            ("action_reload_cards", self.ctrl),
            ("action_open_door", self.door),
            ("action_close_door", self.door),
        ):
            with self.subTest(action=name):
                said = (
                    self.env.ref(f"hr_rfid.{name}")
                    .with_context(active_model=record._name, active_id=record.id)
                    .run()
                )
                self.assertEqual(said["tag"], "display_notification")
                self.assertTrue(said["params"]["message"])

    def test_who_keeps_no_cards_for_doors_is_not_asked(self):
        """NEGATIVE: a silent or archived module, one not managed from here,
        a temperature controller (its sensors stand where the cards do), one
        that says it holds no cards."""
        for name, change, back in (
            ("silent", {"last_update": False}, {"last_update": True}),
            ("archived", {"active": False}, {"active": True}),
        ):
            with self.subTest(module=name):
                self.module.write(change)
                self._the_day_comes()
                self.assertFalse(self._asked())
                self.module.write(back)
        for name, change in (
            ("not managed", {"not_managed": True}),
            ("temperature", {"not_managed": False, "hw_version": "22"}),
            (
                "no cards",
                {
                    "hw_version": "11",
                    "max_cards_count": 0,
                    "last_f0_read": "2026-12-01 08:00:00",
                },
            ),
        ):
            with self.subTest(controller=name):
                self.ctrl.write(change)
                self._the_day_comes()
                self.assertFalse(self._asked())

    def test_a_relay_controller_is_counted_by_its_cards_too(self):
        """It keeps one record for a card, whatever the relays it opens."""
        self.ctrl.write({"hw_version": "31", "mode": 1})
        self._it_holds(3)
        self.assertEqual(self._told(), [])
        self._it_holds(2)
        self.assertEqual(self.ctrl.cards_difference, -1)

    def test_a_question_that_still_waits_is_not_asked_again(self):
        """NEGATIVE: a busy line does not gather them."""
        self._the_day_comes()
        self._the_day_comes()
        self.assertEqual(len(self._asked()), 1)


@tagged("post_install", "-at_install", "rfid_tour", "rfid_cards_counted")
class TestTheOperatorPutsTheCardsRight(ThreeCardsOnTwoDoors, HttpCase):
    _registry_readonly_enabled = False

    def test_the_operator_finds_the_loss_and_puts_it_right(self):
        """An officer sees the loss on the controller, reads what to press,
        presses it, and all three cards are written again."""
        self.ctrl._ask_how_many_cards()
        self._it_answers(1)
        self.all_reached_the_controller()
        new_test_user(
            self.env, "count_officer", "hr_rfid.hr_rfid_group_officer", lang="en_US"
        )
        self.start_tour(
            f"/odoo/action-hr_rfid.hr_rfid_ctrl_action/{self.ctrl.id}",
            "hr_rfid_cards_are_counted_tour",
            login="count_officer",
        )
        self.assertEqual(len(set(self._waiting("D1").mapped("card_number"))), 3)
        self.assertEqual(len(self._asked()), 1)
