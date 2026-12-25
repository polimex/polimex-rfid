"""What a later run may add to records that are here already.

- a card event says the direction and the controller number it had over there;
  an event brought earlier without them gets them, one decided here does not;
- an approved balance says who approved it, also from the older system that
  keeps the approver under another name;
- the vending money of a person moves only while nothing has been spent or put
  in here;
- the cards stay behind when "Import Cards" is not ticked.
"""

from unittest.mock import patch

from odoo.tests.common import tagged

from .common import TransferCase
from .test_second_run_changes_nothing import _StubbedSource

WEBSTACK, CONTROLLER, DOOR, READER, CARD_TYPE = 30, 40, 50, 60, 1
PERSON, APPROVER, SECOND = 100, 101, 102
CARD, LEAVE_TYPE, ALLOCATION, HISTORY = 130, 11, 21, 500
EVENT = 140
VENDING = "hr.employee (vending fields)"


@tagged("post_install", "-at_install", "rfid_odoo_import", "rfid_import_later_adds")
class TestALaterRunAddsOnlyWhatIsMissing(TransferCase):
    def _people(self, **values):
        return [
            self.person(PERSON, "Holder", **values),
            self.person(APPROVER, "Approver"),
            self.person(SECOND, "Second"),
        ]

    def _hardware(self):
        return {
            "ir.model.data": [
                {
                    "id": 900,
                    "module": "hr_rfid",
                    "name": "hr_rfid_card_type_def",
                    "model": "hr.rfid.card.type",
                    "res_id": CARD_TYPE,
                }
            ],
            "hr.rfid.card.type": [{"id": CARD_TYPE, "name": "Standard card"}],
            "hr.rfid.webstack": [
                {
                    "id": WEBSTACK,
                    "name": "Later module",
                    "serial": "990077",
                    "key": "0000",
                    "company_id": self.there,
                    "active": True,
                    "behind_nat": True,
                    "available": "u",
                }
            ],
            "hr.rfid.ctrl": [
                {
                    "id": CONTROLLER,
                    "name": "Later controller",
                    "ctrl_id": 1,
                    "webstack_id": [WEBSTACK, "m"],
                }
            ],
            "hr.rfid.door": [
                {
                    "id": DOOR,
                    "name": "Later door",
                    "number": 1,
                    "controller_id": [CONTROLLER, "c"],
                    "card_type": [CARD_TYPE, "t"],
                }
            ],
            "hr.rfid.reader": [
                {
                    "id": READER,
                    "name": "Later reader",
                    "number": 1,
                    "controller_id": [CONTROLLER, "c"],
                    "reader_type": "0",
                    "door_ids": [DOOR],
                }
            ],
            "hr.employee": self._people(),
            "res.partner": [],
        }

    # ── the direction and the controller number of an event ───

    def _events(self, *values):
        """Events of the other system, one per given dict of extra values."""
        data = self._hardware()
        data["hr.rfid.event.user"] = [
            dict(
                {
                    "id": EVENT + number,
                    "event_time": "2026-01-02 08:%02d:00" % number,
                    "event_action": "1",
                    "door_id": [DOOR, "d"],
                    "reader_id": [READER, "r"],
                    "employee_id": [PERSON, "p"],
                },
                **extra,
            )
            for number, extra in enumerate(values)
        ]
        return self.transfer(data, import_user_events=True)

    def _needs_direction(self):
        if "in_or_out" not in self.env["hr.rfid.event.user"]._fields:
            self.skipTest("attendance by card is not part of this installation")

    def _event(self, number=0):
        return self.here("hr.rfid.event.user", EVENT + number)

    def _stored(self, number=0):
        """The two values as the database holds them, empty told from zero."""
        self.env.cr.execute(
            "SELECT in_or_out, ctrl_addr FROM hr_rfid_event_user WHERE id = %s",
            [self._event(number).id],
        )
        return self.env.cr.fetchone()

    def test_an_event_keeps_its_direction_and_controller_number(self):
        self._needs_direction()
        self._events(
            {"in_or_out": "in", "ctrl_addr": 7},
            {"in_or_out": "out", "ctrl_addr": 0},
            {"in_or_out": False, "ctrl_addr": 3},
        )

        self.assertEqual(self._stored(0), ("in", 7))
        self.assertEqual(
            self._stored(1), ("out", None), "zero is how Odoo says there is none"
        )
        self.assertEqual(self._stored(2), ("no_info", 3))

    def test_a_card_event_gets_no_plate(self):
        """NEGATIVE: "no info" is an answer about the direction only."""
        self._needs_direction()
        if "license_plate" not in self.env["hr.rfid.event.user"]._fields:
            self.skipTest("cameras are not part of this installation")
        self._events({"in_or_out": False, "ctrl_addr": 7, "license_plate": False})

        self.assertEqual(self._stored(), ("no_info", 7))
        self.assertFalse(self._event().license_plate)

    def test_events_brought_earlier_are_completed(self):
        self._needs_direction()
        self._events({}, {}, {})
        self.assertEqual(self._stored(0), (None, None))
        self._event(1).in_or_out = "no_info"
        self.env.flush_all()

        complete = (
            {"in_or_out": "in", "ctrl_addr": 7},
            {"in_or_out": "out", "ctrl_addr": 0},
            {"in_or_out": "no_info", "ctrl_addr": 0},
        )
        lines = self._events(*complete)

        self.assertEqual(self._stored(0), ("in", 7))
        self.assertEqual(self._stored(1), ("out", None))
        self.assertEqual(self._stored(2), ("no_info", None))
        line = lines["hr.rfid.event.user"]
        self.assertEqual((line["imported_count"], line["linked_count"]), (0, 3))
        self.assertIn("2 event(s)", line["error"], "no info is not something brought")
        again = self._events(*complete)["hr.rfid.event.user"]
        self.assertEqual(again["error"], "", "nothing was left to complete")

    def test_what_this_system_decided_about_an_event_stays(self):
        """NEGATIVE: another direction, or a reason why it counts for nothing."""
        self._needs_direction()
        self._events({}, {})
        self._event(0).write({"in_or_out": "out", "ctrl_addr": 9})
        self._event(1).write(
            {"in_or_out": "no_info", "no_attendance_reason": "already_inside"}
        )
        self.env.flush_all()

        self._events(
            {"in_or_out": "in", "ctrl_addr": 7}, {"in_or_out": "in", "ctrl_addr": 7}
        )

        self.assertEqual(self._stored(0), ("out", 9))
        self.assertEqual(self._stored(1), ("no_info", 7))

    # ── who approved a balance ────────────────────────────────

    def _allocations(self, **approvers):
        if "hr.leave.allocation" not in self.env:
            self.skipTest("time off is not part of this installation")
        return self.transfer(
            {
                "hr.employee": self._people(),
                "res.partner": [],
                "hr.leave.type": [
                    {
                        "id": LEAVE_TYPE,
                        "name": "Later Leave",
                        "active": True,
                        "requires_allocation": "yes",
                        "company_id": self.there,
                    }
                ],
                "hr.leave.allocation": [
                    dict(
                        {
                            "id": ALLOCATION,
                            "employee_id": [PERSON, "p"],
                            "holiday_status_id": [LEAVE_TYPE, "l"],
                            "state": "validate",
                            "name": "Yearly",
                            "number_of_days": 20.0,
                            "date_from": "2026-01-01",
                        },
                        **approvers,
                    )
                ],
                "hr.leave": [],
            },
            import_leaves=True,
        )

    def _allocation(self):
        return self.here("hr.leave.allocation", ALLOCATION)

    def test_the_older_name_of_the_approver_is_read(self):
        self._allocations(
            first_approver_id=[APPROVER, "a"], second_approver_id=[SECOND, "s"]
        )
        self.assertEqual(self._allocation().state, "validate")
        self.assertEqual(
            self._allocation().approver_id, self.here("hr.employee", APPROVER)
        )
        self.assertEqual(
            self._allocation().second_approver_id, self.here("hr.employee", SECOND)
        )

    def test_the_newer_name_wins_where_there_are_both(self):
        self._allocations(first_approver_id=[SECOND, "s"], approver_id=[APPROVER, "a"])
        self.assertEqual(
            self._allocation().approver_id, self.here("hr.employee", APPROVER)
        )

    def test_a_newer_system_is_not_asked_for_the_older_name(self):
        """NEGATIVE: a field it does not have would refuse the whole read."""
        read, asked = _StubbedSource._search_read, set()

        def listen(source, model, domain, fields, *args, **kwargs):
            if model == "hr.leave.allocation":
                asked.update(fields)
            return read(source, model, domain, fields, *args, **kwargs)

        with patch.object(_StubbedSource, "_search_read", listen):
            self._allocations(approver_id=[APPROVER, "a"])

        self.assertIn("approver_id", asked)
        self.assertNotIn("first_approver_id", asked)

    def _without_approver(self):
        self._allocations(approver_id=False)
        self._allocation().approver_id = False
        self.env.flush_all()

    def test_a_balance_brought_earlier_gets_its_approver(self):
        self._without_approver()

        lines = self._allocations(first_approver_id=[APPROVER, "a"])

        self.assertEqual(
            self._allocation().approver_id, self.here("hr.employee", APPROVER)
        )
        self.assertEqual(self._allocation().state, "validate")
        self.assertIn("1 balance(s)", lines["hr.leave.allocation"]["error"])

    def test_an_approver_chosen_here_stays(self):
        self._without_approver()
        chosen = self.here("hr.employee", SECOND)
        self._allocation().approver_id = chosen

        for approver in ([999, "elsewhere"], [APPROVER, "a"]):
            with self.subTest(approver=approver):
                lines = self._allocations(first_approver_id=approver)

                self.assertEqual(self._allocation().approver_id, chosen)
                self.assertEqual(lines["hr.leave.allocation"]["error"], "")

    # ── the vending money ─────────────────────────────────────

    def _vending(self, history=True, **values):
        if "hr_rfid_vending_balance" not in self.env["hr.employee"]._fields:
            self.skipTest("vending is not part of this installation")
        people = [dict(self.NOTHING_SET, **person) for person in self._people(**values)]
        data = dict(
            self._hardware(),
            **{
                "hr.employee": people,
                "hr.rfid.vending.balance.history": [
                    {
                        "id": HISTORY,
                        "employee_id": [PERSON, "p"],
                        "balance_change": 20.0,
                        "balance_result": 20.0,
                        "create_date": "2026-01-02 08:00:00",
                    }
                ]
                if history
                else [],
            },
        )
        return self.transfer(data, import_vending=True)[VENDING]

    #: What the other system answers for somebody who never used a machine.
    NOTHING_SET = {
        "hr_rfid_vending_balance": 0.0,
        "hr_rfid_vending_recharge_balance": 0.0,
        "hr_rfid_vending_limit": 0.0,
        "hr_rfid_vending_auto_refill": False,
        "hr_rfid_vending_refill_amount": 0.0,
        "hr_rfid_vending_refill_type": "fixed",
        "hr_rfid_vending_refill_max": 0.0,
    }

    MONEY = {
        "hr_rfid_vending_balance": 20.0,
        "hr_rfid_vending_recharge_balance": 5.0,
    }

    def _money(self):
        person = self.here("hr.employee", PERSON)
        return (
            person.hr_rfid_vending_balance,
            person.hr_rfid_vending_recharge_balance,
        )

    def test_the_money_arrives_and_follows_until_something_happens_here(self):
        self._vending(**self.MONEY)
        self.assertEqual(self._money(), (20.0, 5.0))

        line = self._vending(**dict(self.MONEY, hr_rfid_vending_balance=12.0))

        self.assertEqual(
            self._money(),
            (12.0, 5.0),
            "history that came with the transfer is not something done here",
        )
        self.assertEqual(line["imported_count"], 1)

    def test_a_system_that_keeps_only_the_rules_brings_the_rules(self):
        """No balance over there is not a balance of zero here."""
        self._vending(**self.MONEY)
        names = ("hr_rfid_vending_balance", "hr_rfid_vending_recharge_balance")
        rules = {k: v for k, v in self.NOTHING_SET.items() if k not in names}
        with patch.object(type(self), "NOTHING_SET", rules):
            self._vending(**self.SETTINGS)

        self.assertEqual(self._settings(), self.SETTINGS)
        self.assertEqual(self._money(), (20.0, 5.0))

    def test_a_purchase_here_is_not_given_back(self):
        """The case with money in it: spent here, then the transfer runs again."""
        self._vending(**self.MONEY)
        self.here("hr.employee", PERSON).hr_rfid_vending_purchase(4.0)
        self.env.flush_all()

        line = self._vending(**self.MONEY)

        self.assertEqual(self._money(), (16.0, 5.0))
        self.assertEqual(line["imported_count"], 0)
        self.assertIn("16.00 here, 20.00 there", line["error"])

    def test_a_balance_spent_to_zero_here_stays_zero(self):
        self._vending(**self.MONEY)
        self.here("hr.employee", PERSON).hr_rfid_vending_set_balance(0.0)
        self.env.flush_all()

        self._vending(**self.MONEY)

        self.assertEqual(self._money(), (0.0, 5.0))

    def test_private_money_set_here_stays(self):
        """It leaves no history entry, so what is here is kept."""
        self._vending(**self.MONEY)
        self.here("hr.employee", PERSON).hr_rfid_vending_recharge_balance = 1.0

        line = self._vending(**self.MONEY)

        self.assertEqual(self._money(), (20.0, 1.0))
        self.assertIn("1 person(s)", line["error"])

    SETTINGS = {
        "hr_rfid_vending_limit": 50.0,
        "hr_rfid_vending_auto_refill": True,
        "hr_rfid_vending_refill_amount": 30.0,
        "hr_rfid_vending_refill_type": "up_to",
        "hr_rfid_vending_refill_max": 60.0,
    }

    def _settings(self):
        person = self.here("hr.employee", PERSON)
        return {name: person[name] for name in self.SETTINGS}

    def test_the_vending_rules_reach_a_person_who_has_none_here(self):
        self._vending()
        self._vending(**self.SETTINGS)

        self.assertEqual(self._settings(), self.SETTINGS)

    def test_a_top_up_switched_off_here_stays_off(self):
        """Ticked again by the transfer it would hand out money every month."""
        self._vending(**self.SETTINGS)
        self.here("hr.employee", PERSON).write(
            {"hr_rfid_vending_auto_refill": False, "hr_rfid_vending_limit": 0.0}
        )
        line = self._vending(**self.SETTINGS)

        kept = dict(
            self.SETTINGS,
            hr_rfid_vending_auto_refill=False,
            hr_rfid_vending_limit=0.0,
        )
        self.assertEqual(self._settings(), kept)
        self.assertIn("1 person(s)", line["error"])

    # ── the cards ─────────────────────────────────────────────

    def _cards(self, **options):
        data = self._hardware()
        data.update(
            {
                "hr.rfid.access.group": [
                    {
                        "id": 70,
                        "name": "Later group",
                        "company_id": self.there,
                        "inherited_ids": [],
                        "department_ids": [],
                    }
                ],
                "hr.rfid.card": [
                    {
                        "id": CARD,
                        "number": "0000770001",
                        "company_id": self.there,
                        "active": True,
                        "card_type": [CARD_TYPE, "t"],
                        "employee_id": [PERSON, "p"],
                    }
                ],
            }
        )
        return self.transfer(data, import_access=True, **options)

    def test_cards_left_unticked_stay_behind_and_the_rest_comes(self):
        lines = self._cards(import_cards=False)

        self.assertFalse(self.here("hr.rfid.card", CARD))
        self.assertTrue(self.here("hr.rfid.access.group", 70))
        self.assertEqual(lines["hr.rfid.card"]["status"], "skipped")
        self.assertIn("not ticked", lines["hr.rfid.card"]["error"])
        self.assertEqual(
            lines["cards"]["status"],
            "skipped",
            "cards nobody asked for were reported as lost: %s"
            % lines["cards"]["error"],
        )

    def test_cards_come_when_ticked(self):
        """NEGATIVE: the choice keeps back only what was left unticked."""
        self._cards(import_cards=True)

        card = self.here("hr.rfid.card", CARD)
        self.assertEqual(card.employee_id, self.here("hr.employee", PERSON))
