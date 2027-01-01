# Part of Polimex Modules. See LICENSE file for full copyright and licensing details.
"""A card opens the doors it was given, whatever mode its controller is put in.

A controller keeps the rights of a card as one bit for each reader. Which door
a reader opens is said by the mode: in an iCON180 with two doors reader 2 is
the exit of door 1, with four doors it is the entrance of door 2. Put in
another mode with the cards left as they were, the controller opens to a card
doors nobody gave it.

What is promised:

- after a change of mode every card is written again, for the doors as they
  are now, once the controller has confirmed the change - and only then;
- they are written in portions, after the controller has erased the old ones,
  and what is changed meanwhile ends as it was decided;
- when the old ones were not erased nothing is written over them, and the log of
  the controller says what to do;
- a controller without cards is left alone;
- writing the cards again never deletes the passages it still keeps.
"""

from unittest.mock import patch

from lxml import etree

from odoo import fields
from odoo.exceptions import ConcurrencyError, ValidationError
from odoo.tests.common import TransactionCase, tagged
from odoo.tools import mute_logger
from odoo.tools.safe_eval import safe_eval

from odoo.addons.hr_rfid.controllers import polimex
from odoo.addons.hr_rfid.tests.common import RFIDAppCase, f0_with_mode_byte

ICON180_HW = "10"
RELAY_HW = "31"


@tagged("post_install", "-at_install", "rfid", "rfid_mode_cards")
class TestTheCardsFollowTheModeOfTheController(TransactionCase):
    _make_F0 = RFIDAppCase._make_F0

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.Command = cls.env["hr.rfid.command"]
        # Off in a copy of a live database, where nothing may go out by itself.
        cls.env.ref("hr_rfid.hr_rfid_write_cards_cron").active = True
        cls.module = cls.env["hr.rfid.webstack"].create(
            {"name": "Mode WS", "serial": "234813", "key": "A1B2", "tz": "Europe/Sofia"}
        )
        cls.group = cls.env["hr.rfid.access.group"].create({"name": "Office"})
        department = cls.env["hr.department"].create(
            {
                "name": "Mode Department",
                "hr_rfid_allowed_access_groups": [(4, cls.group.id)],
            }
        )
        cls.employee = cls.env["hr.employee"].create(
            {"name": "Mode Employee", "department_id": department.id}
        )
        cls.card = cls.env["hr.rfid.card"].create(
            {
                "number": "0012340077",
                "card_input_type": "w34",
                "employee_id": cls.employee.id,
            }
        )

    def _describes_itself(self, ctrl, mode, **changed):
        """The controller answers what it is, in this mode."""
        ctrl.read_controller_information_cmd()
        command = self.Command.search(
            [
                ("controller_id", "=", ctrl.id),
                ("cmd", "=", "F0"),
                ("status", "=", "Wait"),
            ]
        )
        command.status = "Process"
        described = {
            "hw_version": ICON180_HW,
            "serial_number": ctrl.serial_number or "%d" % (1203 + ctrl.ctrl_id),
            "sw_version": "749",
            "inputs": 9,
            "outputs": 8,
            "readers": 4,
            "time_schedules": 15,
            "io_table_lines": 28,
            "alarm_lines": 0,
            "max_cards_count": 3000,
            "max_events_count": 1000,
            **changed,
        }
        self.module.parse_response(
            {
                "response": {
                    "id": ctrl.ctrl_id,
                    "c": "F0",
                    "e": 0,
                    "d": f0_with_mode_byte(self._make_F0(mode=1, **described), mode),
                }
            },
            direct_cmd=True,
            command=command,
        )
        self.assertEqual(ctrl.mode, mode)

    def _set_up(self, mode, number=31, **described):
        ctrl = self.env["hr.rfid.ctrl"].create(
            {
                "name": "Mode controller",
                "ctrl_id": number,
                "webstack_id": self.module.id,
            }
        )
        self._describes_itself(ctrl, mode, **described)
        self._all_went_out(ctrl)
        return ctrl

    def _all_went_out(self, ctrl):
        self.Command.search([("controller_id", "=", ctrl.id)]).status = "Success"

    def _give(self, doors):
        self.group.add_doors(doors)
        self.group._flush()
        if not self.employee.hr_rfid_access_group_ids:
            self.employee.add_acc_gr(self.group)
        self.assertEqual(self.card.door_rel_ids.door_id, doors)

    def _waiting(self, ctrl):
        """What waits for the controller about cards, in the order it goes out."""
        return [
            (c.cmd, c.cmd_data)
            if c.cmd == "DC"
            else (c.cmd, int(c.rights_data), int(c.rights_mask))
            for c in self.Command.search(
                [
                    ("controller_id", "=", ctrl.id),
                    ("cmd", "in", ("D1", "DC")),
                    ("status", "=", "Wait"),
                ],
                order="id",
            )
        ]

    def _erasing(self, ctrl):
        return self.Command.search(
            [
                ("controller_id", "=", ctrl.id),
                ("cmd", "=", "DC"),
                ("cmd_data", "=", "0303"),
            ],
            order="id",
        )[-1:]

    def _answers_the_erasing(self, ctrl, error=0):
        """The controller has erased its cards, or says why it did not."""
        command = self._erasing(ctrl)
        self.assertEqual(command.status, "Wait")
        command.status = "Process"
        self.module.parse_response(
            {"response": {"id": ctrl.ctrl_id, "c": "DC", "d": "", "e": error}},
            direct_cmd=True,
            command=command,
        )

    def _the_job_runs(self, time_left=float("inf")):
        """The scheduler, which was woken at once; its commits stay in the test."""
        self.patch(
            self.registry["ir.cron"],
            "_commit_progress",
            lambda cron, processed=0, **kwargs: cron.env.cr.commit() or time_left,
        )
        with self.enter_registry_test_mode():
            self.env.ref("hr_rfid.hr_rfid_write_cards_cron").method_direct_trigger()
        self.env.invalidate_all()

    def _written(self, ctrl):
        """The cards as they are written after the erasing."""
        self._answers_the_erasing(ctrl)
        self._the_job_runs()
        return self._waiting(ctrl)

    def test_put_to_four_doors_a_card_keeps_its_one_door(self):
        """Door 1 by readers 1 and 2; then reader 2 becomes door 2."""
        ctrl = self._set_up(2)
        self._give(ctrl.door_ids[0])
        self.assertEqual(self._waiting(ctrl), [("D1", 3, 3)])
        self._all_went_out(ctrl)

        ctrl.mode_selection_4 = "4"
        self.assertFalse(self._waiting(ctrl), "not before the controller confirms")
        self._describes_itself(ctrl, 4)

        self.assertEqual(self._waiting(ctrl), [("DC", "0303")])
        self.assertEqual(ctrl.cards_rewrite, "erasing")
        self.assertEqual(self._written(ctrl), [("D1", 1, 1)])
        self.assertFalse(ctrl.cards_rewrite, "all is written")

    def test_no_card_is_written_before_the_old_ones_are_erased(self):
        """The controller adds to the rights it has: written before that, the
        card would open its new door and the one of the old mode."""
        ctrl = self._set_up(2)
        self._give(ctrl.door_ids[0])
        self._describes_itself(ctrl, 4)

        self._the_job_runs()

        self.assertEqual(self._waiting(ctrl), [("DC", "0303")])

    def test_a_card_with_two_doors_is_written_with_one_command(self):
        ctrl = self._set_up(4)
        self._give(ctrl.door_ids[0] | ctrl.door_ids[1])
        self._describes_itself(ctrl, 2)
        self.assertEqual(self._waiting(ctrl), [("DC", "0303")])

        self.assertEqual(self._written(ctrl), [("D1", 15, 15)])

    def test_what_waited_from_the_old_mode_does_not_come_back(self):
        """The card was given while the module was out of touch, and the mode
        changed twice: only the last mapping counts."""
        ctrl = self._set_up(2)
        self._give(ctrl.door_ids[0])

        self._describes_itself(ctrl, 4)
        self._describes_itself(ctrl, 2)
        self._describes_itself(ctrl, 4)

        self.assertEqual(self._waiting(ctrl), [("DC", "0303")])
        self.assertEqual(self._written(ctrl), [("D1", 1, 1)])

    def test_put_to_two_doors_a_card_of_a_door_that_is_gone_opens_nothing(self):
        ctrl = self._set_up(4)
        self._give(ctrl.door_ids[2])
        self._all_went_out(ctrl)

        self._describes_itself(ctrl, 2)

        self.assertFalse(
            self._written(ctrl),
            "readers 3 and 4 are door 2 now, and the card was never given door 2",
        )

    # ------------------------------------------------------------------
    # Thousands of cards
    # ------------------------------------------------------------------
    def _more_cards(self, count):
        cards = self.env["hr.rfid.card"].create(
            [
                {
                    "number": "00550%05d" % number,
                    "card_input_type": "w34",
                    "employee_id": self.employee.id,
                }
                for number in range(count)
            ]
        )
        return self.card | cards

    def _numbers(self, ctrl):
        return self.Command.search(
            [
                ("controller_id", "=", ctrl.id),
                ("cmd", "=", "D1"),
                ("status", "=", "Wait"),
            ],
            order="id",
        ).mapped("card_number")

    def _put_to_four_doors(self, cards=1):
        ctrl = self._set_up(2)
        self._give(ctrl.door_ids[0])
        self._more_cards(cards - 1)
        self.assertEqual(len(ctrl.door_ids[0].card_rel_ids), cards)
        self._all_went_out(ctrl)
        self._describes_itself(ctrl, 4)
        return ctrl

    def test_the_answer_to_the_controller_does_not_wait_for_the_cards(self):
        """As many questions to the database for forty cards as for one."""

        def asked(cards, number):
            ctrl = self._set_up(2, number=number)
            self.group.add_doors(ctrl.door_ids[0])
            self.group._flush()
            self.assertEqual(len(ctrl.door_ids[0].card_rel_ids), cards)
            self._all_went_out(ctrl)
            self.env.flush_all()
            self.env.invalidate_all()
            before = self.env.cr.sql_log_count
            self._describes_itself(ctrl, 4)
            self.env.flush_all()
            return self.env.cr.sql_log_count - before

        self.employee.add_acc_gr(self.group)
        asked(1, 32)  # the first one also fills what is kept in memory
        few = asked(1, 33)
        self._more_cards(39)
        self.assertLessEqual(asked(40, 34), few + 5)

    def test_the_cards_are_written_in_portions(self):
        """The time of the job ends after each portion; the next run goes on."""
        self.patch(polimex, "CARDS_IN_A_PORTION", 2)
        ctrl = self._put_to_four_doors(cards=5)
        self._answers_the_erasing(ctrl)

        for written in (2, 4, 5):
            self.assertEqual(ctrl.cards_rewrite, "writing")
            self._the_job_runs(time_left=0)
            self.assertEqual(len(self._waiting(ctrl)), written)

        self.assertFalse(ctrl.cards_rewrite)
        self.assertEqual(self._waiting(ctrl), [("D1", 1, 1)] * 5)
        self.assertEqual(len(set(self._numbers(ctrl))), 5, "each card once")

    def test_a_card_whose_doors_fall_in_two_portions_opens_both(self):
        """A portion counts doors: cut between the two doors of a card, the
        second one was never written and its holder stood before it."""
        for number, portion in ((31, 1), (32, 3)):
            with self.subTest(portion=portion):
                self.patch(polimex, "CARDS_IN_A_PORTION", portion)
                ctrl = self._set_up(4, number=number)
                self.group.add_doors(ctrl.door_ids[0] | ctrl.door_ids[1])
                self.group._flush()
                if not self.employee.hr_rfid_access_group_ids:
                    self.employee.add_acc_gr(self.group)
                    self._more_cards(3)
                self._all_went_out(ctrl)
                self._describes_itself(ctrl, 2)
                self._answers_the_erasing(ctrl)

                for _run in range(10):
                    self._the_job_runs(time_left=0)
                    if not ctrl.cards_rewrite:
                        break

                self.assertFalse(ctrl.cards_rewrite)
                self.assertEqual(self._waiting(ctrl), [("D1", 15, 15)] * 4)
                self.assertEqual(len(set(self._numbers(ctrl))), 4, "each card once")

    def test_the_job_is_woken_when_the_old_cards_are_gone(self):
        ctrl = self._put_to_four_doors()
        job = self.env.ref("hr_rfid.hr_rfid_write_cards_cron")
        woken = self.env["ir.cron.trigger"].search_count([("cron_id", "=", job.id)])

        self._answers_the_erasing(ctrl)

        self.assertEqual(
            self.env["ir.cron.trigger"].search_count([("cron_id", "=", job.id)]),
            woken + 1,
        )

    def test_a_job_that_was_deleted_is_told_in_the_log(self):
        ctrl = self._put_to_four_doors()
        self.env.ref("hr_rfid.hr_rfid_write_cards_cron").unlink()

        with self.assertLogs("odoo.addons.hr_rfid.models.hr_rfid_ctrl", "WARNING"):
            self._answers_the_erasing(ctrl)

        self.assertEqual(ctrl.cards_rewrite, "writing")

    def test_what_changes_meanwhile_ends_as_it_was_decided(self):
        """One card stopped and one given while the rest are being written."""
        self.patch(polimex, "CARDS_IN_A_PORTION", 2)
        ctrl = self._put_to_four_doors(cards=5)
        cards = self.employee.hr_rfid_card_ids.sorted("id")
        self._answers_the_erasing(ctrl)
        self._the_job_runs(time_left=0)

        cards[0].active = False  # written already
        cards[4].active = False  # not yet
        new = self.env["hr.rfid.card"].create(
            {
                "number": "0066000001",
                "card_input_type": "w34",
                "employee_id": self.employee.id,
            }
        )
        self._the_job_runs()

        opens = {}
        for command in self.Command.search(
            [("controller_id", "=", ctrl.id), ("cmd", "=", "D1")], order="id"
        ).filtered(lambda c: c.status == "Wait"):
            mask, data = int(command.rights_mask), int(command.rights_data)
            opens[command.card_number] = (
                opens.get(command.card_number, 0) & ~mask | data & mask
            )
        self.assertEqual(
            {number for number, rights in opens.items() if rights},
            set((cards[1:4] | new).mapped("internal_number")),
        )
        self.assertFalse(ctrl.cards_rewrite)

    def test_a_second_change_of_the_mode_starts_from_the_beginning(self):
        self.patch(polimex, "CARDS_IN_A_PORTION", 2)
        ctrl = self._put_to_four_doors(cards=5)
        self._answers_the_erasing(ctrl)
        self._the_job_runs(time_left=0)

        self._describes_itself(ctrl, 2)

        self.assertEqual(self._waiting(ctrl), [("DC", "0303")], "nothing of the first")
        self._the_job_runs()
        self.assertEqual(self._waiting(ctrl), [("DC", "0303")])
        self.assertEqual(self._written(ctrl), [("D1", 3, 3)] * 5)

    def test_two_controllers_are_written_in_one_run(self):
        first = self._put_to_four_doors(cards=2)
        second = self._set_up(2, number=32)
        self.group.add_doors(second.door_ids[0])
        self.group._flush()
        self._all_went_out(second)
        self._describes_itself(second, 4)
        for ctrl in (first, second):
            self._answers_the_erasing(ctrl)

        self._the_job_runs()

        for ctrl in (first, second):
            self.assertEqual(self._waiting(ctrl), [("D1", 1, 1)] * 2)

    def test_a_card_that_cannot_be_written_does_not_stop_the_others(self):
        ctrl = self._put_to_four_doors(cards=3)
        broken = self.card
        self._answers_the_erasing(ctrl)
        add_card = type(self.Command).add_card

        def add(model, door_id, ts_id, pin_code, card_id, alarm_right):
            if card_id == broken.id:
                # pylint: disable=translation-required
                raise ValidationError("broken")
            return add_card(model, door_id, ts_id, pin_code, card_id, alarm_right)

        self.patch(type(self.Command), "add_card", add)
        with mute_logger("odoo.addons.hr_rfid.models.hr_rfid_ctrl"):
            self._the_job_runs()

        self.assertEqual(len(self._waiting(ctrl)), 2)
        self.assertNotIn(broken.internal_number, self._numbers(ctrl))
        told = self._log(ctrl)[-1].error_description
        self.assertIn(broken.internal_number, told)
        self.assertIn("Reload cards", told)

    def test_another_change_at_the_same_moment_is_tried_again(self):
        ctrl = self._put_to_four_doors()
        self._answers_the_erasing(ctrl)
        job = self.env.ref("hr_rfid.hr_rfid_write_cards_cron")
        woken = self.env["ir.cron.trigger"].search_count([("cron_id", "=", job.id)])
        with patch.object(
            type(ctrl), "_write_a_portion_of_cards", side_effect=ConcurrencyError
        ):
            self._the_job_runs()

        self.assertEqual(ctrl.cards_rewrite, "writing", "nothing is lost")
        self.assertEqual(
            self.env["ir.cron.trigger"].search_count([("cron_id", "=", job.id)]),
            woken + 1,
        )

    def test_a_card_changed_at_the_same_moment_is_not_taken_for_a_broken_one(self):
        ctrl = self._put_to_four_doors()
        self._answers_the_erasing(ctrl)
        with patch.object(type(self.Command), "add_card", side_effect=ConcurrencyError):
            self._the_job_runs()
        self.assertEqual(ctrl.cards_rewrite, "writing")
        self.assertFalse(
            self._log(ctrl).filtered(
                lambda e: "was not written" in (e.error_description or "")
            )
        )

        self._the_job_runs()
        self.assertEqual(self._waiting(ctrl), [("D1", 1, 1)])

    def test_another_answer_is_not_taken_for_the_erasing(self):
        """An emergency goes out before the erasing asked for earlier: its answer
        does not mean that the cards are gone."""
        ctrl = self._put_to_four_doors()
        ctrl.emergency_state = "soft"
        command = self.Command.search(
            [("controller_id", "=", ctrl.id), ("cmd", "=", "DB")]
        )
        command.status = "Process"
        self.module.parse_response(
            {"response": {"id": ctrl.ctrl_id, "c": "DB", "d": "6301", "e": 0}},
            direct_cmd=True,
            command=command,
        )

        self.assertEqual(command.status, "Success")
        self.assertEqual(ctrl.cards_rewrite, "erasing")

    def test_a_card_changed_on_a_working_controller_leaves_the_controller_alone(self):
        """Touching it would make the change collide with every report of it."""
        ctrl = self._set_up(2)

        def version():
            self.env.flush_all()
            self.env.cr.execute(
                "SELECT ctid::text FROM hr_rfid_ctrl WHERE id = %s", [ctrl.id]
            )
            return self.env.cr.fetchone()[0]

        before = version()
        self._give(ctrl.door_ids[0])
        self.assertTrue(self._waiting(ctrl))
        self.assertEqual(version(), before)

        ctrl.cards_rewrite = "writing"
        before = version()
        self.Command.add_card(
            ctrl.door_ids[1].id,
            self.card.door_rel_ids.time_schedule_id.id,
            "0000",
            self.card.id,
            False,
        )
        self.assertNotEqual(version(), before, "one of the two is run again")

    # ------------------------------------------------------------------
    # The old cards were not erased
    # ------------------------------------------------------------------
    def _log(self, ctrl):
        return self.env["hr.rfid.event.system"].search(
            [("controller_id", "=", ctrl.id)], order="id"
        )

    def test_cards_not_erased_are_told_and_not_written_over(self):
        for number, error in ((32, 4), (33, None)):
            with self.subTest(error=error):
                ctrl = self._set_up(2, number=number)
                self.group.add_doors(ctrl.door_ids[0])
                self.group._flush()
                if not self.employee.hr_rfid_access_group_ids:
                    self.employee.add_acc_gr(self.group)
                self._all_went_out(ctrl)
                self._describes_itself(ctrl, 4)

                if error:
                    self._answers_the_erasing(ctrl, error)
                else:
                    self._erasing(ctrl)._close_unanswered()
                self._the_job_runs()

                self.assertEqual(ctrl.cards_rewrite, "not_erased")
                self.assertFalse(self._waiting(ctrl))
                told = self._log(ctrl)[-1].error_description
                self.assertIn("may still open", told)
                self.assertIn("Reload cards", told)

                # What it says to press does it, from the erasing on.
                ctrl.button_reload_cards()
                self.assertEqual(self._waiting(ctrl), [("DC", "0303")])
                self.assertEqual(ctrl.cards_rewrite, "erasing")
                self.assertEqual(self._written(ctrl), [("D1", 1, 1)])

    def _reloaded_and_refused(self, number, hw_version, door=True, **values):
        ctrl = self.env["hr.rfid.ctrl"].create(
            {
                "name": "Another device",
                "ctrl_id": number,
                "webstack_id": self.module.id,
                "hw_version": hw_version,
                "mode": 1,
                **values,
            }
        )
        if door:
            self.env["hr.rfid.door"].create(
                {"name": "Its door", "number": 1, "controller_id": ctrl.id}
            )
        ctrl.button_reload_cards()
        self._answers_the_erasing(ctrl, 4)
        self.assertEqual(self._erasing(ctrl).status, "Failure")
        return ctrl

    def _told_as_a_danger(self, ctrl):
        told = any(
            "may still open" in (line.error_description or "")
            for line in self._log(ctrl)
        )
        self.assertEqual(told, ctrl.cards_rewrite == "not_erased")
        return told

    def test_a_device_that_keeps_no_cards_is_no_danger(self):
        """The erasing is refused by the T/RH controller and the iGas
        (T_RH_io44_V2_746.asm:5290, GAS_712_4.asm:2109): they say that they
        hold no cards. A vending machine has no doors."""
        read = {"last_f0_read": fields.Datetime.now(), "max_cards_count": 0}
        for number, (hw_version, values) in enumerate(
            (
                ("23", read),
                ("25", read),
                ("16", {"door": False, "max_cards_count": 9727}),
                ("34", {"door": False}),
            ),
            start=40,
        ):
            with self.subTest(hw_version=hw_version):
                ctrl = self._reloaded_and_refused(number, hw_version, **values)
                self.assertFalse(self._told_as_a_danger(ctrl))

    def test_cards_that_may_be_there_are_told(self):
        """How many cards it holds may be unknown: the danger is told then."""
        read = {"last_f0_read": fields.Datetime.now(), "max_cards_count": 3000}
        for number, (hw_version, values) in enumerate(
            (("11", {}), ("11", read), ("12", read)), start=50
        ):
            with self.subTest(hw_version=hw_version, values=values):
                ctrl = self._reloaded_and_refused(number, hw_version, **values)
                self.assertTrue(self._told_as_a_danger(ctrl))

    def test_a_line_that_cannot_be_written_does_not_keep_the_erasing_open(self):
        """Open, it would hold the only place of its module."""
        ctrl = self._put_to_four_doors()

        with (
            patch.object(type(ctrl), "report_sys_ev", side_effect=ValueError),
            mute_logger("odoo.addons.hr_rfid.models.hr_rfid_command"),
        ):
            self._erasing(ctrl)._close_unanswered()

        self.assertEqual(self._erasing(ctrl).status, "Failure")
        self.assertEqual(ctrl.cards_rewrite, "not_erased")

    def test_the_form_says_how_far_the_cards_are(self):
        """Whoever opens the controller sees that old cards may open its doors,
        until they are erased; and that the new ones are being written."""
        arch = etree.fromstring(
            self.env.ref("hr_rfid.hr_rfid_controller_view_form").get_combined_arch()
        )
        lines = {
            kind: arch.xpath(
                "/form/div[hasclass('alert-%s')][contains(@invisible, 'cards_rewrite')]"
                % kind
            )
            for kind in ("info", "warning")
        }
        ctrl = self._set_up(2)
        states = [False, *dict(ctrl._fields["cards_rewrite"].selection)]
        self.assertEqual(len(states), 4)
        for state in states:
            with self.subTest(state=state):
                ctrl.cards_rewrite = state
                shown = {
                    kind
                    for kind, (line,) in lines.items()
                    if not safe_eval(
                        line.get("invisible"), {"cards_rewrite": ctrl.cards_rewrite}
                    )
                }
                self.assertEqual(
                    shown,
                    {
                        "erasing": {"info"},
                        "writing": {"info"},
                        "not_erased": {"warning"},
                    }.get(state, set()),
                )

    def test_the_erasing_sent_again_writes_the_cards(self):
        """ "Send again" on the failed command is as good as the button."""
        ctrl = self._put_to_four_doors()
        self._answers_the_erasing(ctrl, 4)

        self._erasing(ctrl).resend_action()

        self.assertEqual(self._written(ctrl), [("D1", 1, 1)])
        self.assertFalse(ctrl.cards_rewrite)

    def test_an_erasing_replaced_by_a_newer_one_is_not_told(self):
        ctrl = self._put_to_four_doors()
        first = self._erasing(ctrl)
        first.status = "Process"
        self._describes_itself(ctrl, 2)
        self.assertNotEqual(self._erasing(ctrl), first)

        first._close_unanswered()

        self.assertEqual(ctrl.cards_rewrite, "erasing")
        self.assertNotIn("may still open", self._log(ctrl)[-1].error_description)

    def test_the_answer_to_a_replaced_erasing_writes_nothing(self):
        ctrl = self._put_to_four_doors()
        first = self._erasing(ctrl)
        first.status = "Process"
        self._describes_itself(ctrl, 2)

        self.module.parse_response(
            {"response": {"id": ctrl.ctrl_id, "c": "DC", "d": "", "e": 0}},
            direct_cmd=True,
            command=first,
        )

        self.assertEqual(ctrl.cards_rewrite, "erasing")

    def test_a_button_pressed_with_nothing_wrong_does_as_before(self):
        ctrl = self._set_up(2)
        self._give(ctrl.door_ids[0])
        self._all_went_out(ctrl)

        ctrl.button_reload_cards()
        self.assertFalse(ctrl.cards_rewrite)
        self._answers_the_erasing(ctrl)

        self.assertFalse(ctrl.cards_rewrite)
        self.assertEqual(self._waiting(ctrl), [("D1", 3, 3)])

    def test_the_events_erased_are_not_the_cards(self):
        """A new controller is told to erase both; only one is about cards."""
        ctrl = self._put_to_four_doors()
        events = ctrl.delete_all_events_cmd()
        events.status = "Failure"

        self.assertEqual(ctrl.cards_rewrite, "erasing")

    # ------------------------------------------------------------------
    # The mode is read after it is written
    # ------------------------------------------------------------------
    def test_the_controller_is_asked_after_the_last_change_of_its_mode(self):
        """Asked before it, it would answer with the old mode, and the cards
        would be written for that."""
        ctrl = self._set_up(2)
        ctrl.read_controller_information_cmd()

        for mode in ("4", "3"):
            ctrl.mode_selection_4 = mode
            waiting = self.Command.search(
                [
                    ("controller_id", "=", ctrl.id),
                    ("cmd", "in", ("D5", "F0")),
                    ("status", "=", "Wait"),
                ],
                order="id",
            )
            self.assertEqual(waiting.mapped("cmd")[-2:], ["D5", "F0"])
            self.assertEqual(waiting[-2].cmd_data[-1], mode)

    def test_a_controller_asked_twice_is_asked_once(self):
        ctrl = self._set_up(2)
        ctrl.mode_selection_4 = "4"
        ctrl.read_controller_information_cmd()

        self.assertEqual(
            self.Command.search_count(
                [
                    ("controller_id", "=", ctrl.id),
                    ("cmd", "=", "F0"),
                    ("status", "=", "Wait"),
                ]
            ),
            1,
        )

    # ------------------------------------------------------------------
    # Other controllers
    # ------------------------------------------------------------------
    def test_the_sensors_of_a_temperature_controller_are_not_erased(self):
        """It keeps them where the others keep cards."""
        ctrl = self._set_up(1, hw_version="22", sw_version="745")
        door = ctrl.door_ids[:1] or self.env["hr.rfid.door"].create(
            {"name": "Sensor Door", "number": 1, "controller_id": ctrl.id}
        )
        self.group.add_doors(door)
        self.group._flush()
        self.env["hr.rfid.card.door.rel"].with_context(
            no_hardware_commands=True
        ).create(
            {
                "card_id": self.card.id,
                "door_id": door.id,
                "time_schedule_id": self.env["hr.rfid.time.schedule"]
                .search([], limit=1)
                .id,
            }
        )

        self._describes_itself(ctrl, 2, hw_version="22", sw_version="745")

        self.assertFalse(self._erasing(ctrl).filtered(lambda c: c.status == "Wait"))
        self.assertFalse(ctrl.cards_rewrite)

    def test_a_relay_controller_gets_its_cards_as_the_new_mode_reads_them(self):
        """A bit for each relay in mode 1, the number of the relay in mode 3."""
        relay = dict(
            hw_version=RELAY_HW,
            sw_version="752",
            inputs=5,
            outputs=10,
            readers=2,
            time_schedules=0,
        )
        ctrl = self._set_up(1, **relay)
        self._give(ctrl.door_ids[4])
        self.assertEqual(self._waiting(ctrl), [("D1", 16, 16)])
        self._all_went_out(ctrl)

        self._describes_itself(ctrl, 3, **relay)

        self.assertEqual(self._waiting(ctrl), [("DC", "0303")])
        self.assertEqual(self._written(ctrl), [("D1", 5, -1)])

    def test_the_same_mode_read_again_writes_no_card(self):
        ctrl = self._set_up(2)
        self._give(ctrl.door_ids[0])
        self._all_went_out(ctrl)

        self._describes_itself(ctrl, 2)

        self.assertFalse(self._waiting(ctrl))

    def test_a_controller_without_cards_is_left_alone(self):
        ctrl = self._set_up(2)

        self._describes_itself(ctrl, 4)

        self.assertFalse(self._waiting(ctrl))

    def test_reloading_the_cards_keeps_the_passages_in_the_controller(self):
        """DC 0303 empties the cards, DC 0404 the events not yet reported."""
        ctrl = self._set_up(2)
        self._give(ctrl.door_ids[0])
        self._all_went_out(ctrl)

        ctrl.button_reload_cards()

        self.assertEqual(self._waiting(ctrl), [("DC", "0303"), ("D1", 3, 3)])
