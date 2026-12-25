"""The vending money and rules of a person, transfer after transfer.

A transfer remembers what it brought to every person. A later one writes a
value only where nobody has touched it here since:

- what is here is still what the last transfer brought - it follows;
- somebody changed it here, also to zero, to "no" or to nothing - it stays,
  and the line names the person with both amounts;
- a transfer made by a version that remembered nothing: what is the same is
  remembered from now on, what differs stays;
- a person whose vending never came gets all of it, whenever they arrived.
"""

from odoo.tests.common import tagged

from .common import TransferCase

PERSON, OTHER, HISTORY = 100, 101, 500
LINE = "hr.employee (vending fields)"
BALANCE = "hr_rfid_vending_balance"
PRIVATE = "hr_rfid_vending_recharge_balance"

NOTHING = {
    BALANCE: 0.0,
    PRIVATE: 0.0,
    "hr_rfid_vending_in_attendance": False,
    "hr_rfid_vending_limit": 0.0,
    "hr_rfid_vending_auto_refill": False,
    "hr_rfid_vending_refill_amount": 0.0,
    "hr_rfid_vending_refill_type": "fixed",
    "hr_rfid_vending_refill_max": 0.0,
    "hr_rfid_vending_negative_balance": False,
    "hr_rfid_vending_daily_limit": 0.0,
}
MONEY = {BALANCE: 20.0, PRIVATE: 5.0}


@tagged("post_install", "-at_install", "rfid_odoo_import", "rfid_import_vending_memory")
class TestVendingFollowsOnlyWhatItBrought(TransferCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        if BALANCE not in cls.env["hr.employee"]._fields:
            cls.skipTest(cls, "vending is not part of this installation")

    def _transfer(self, vending=True, other=None, **values):
        data = {
            "hr.employee": [
                self.person(PERSON, "Holder", **dict(NOTHING, **values)),
                self.person(OTHER, "Other", **dict(NOTHING, **(other or {}))),
            ],
            "hr.rfid.vending.balance.history": [
                {
                    "id": HISTORY,
                    "employee_id": [PERSON, "p"],
                    "balance_change": 20.0,
                    "balance_result": 20.0,
                    "create_date": "2026-01-02 08:00:00",
                }
            ],
        }
        lines = self.transfer(data, import_vending=vending)
        return lines.get(LINE)

    def _person(self):
        return self.here("hr.employee", PERSON)

    def _forget(self):
        """As if the transfers so far were made by a version without a memory."""
        self.env["hr.rfid.odoo.import.run"].search([]).brought_json = False

    # ── what was changed here ─────────────────────────────────

    def test_private_money_taken_away_here_does_not_come_back(self):
        """Set to zero from the screen; that leaves no entry in the history."""
        self._transfer(**MONEY)
        self.env["hr.employee.vending.balance.wiz"].with_context(
            setting_balance=3
        ).create(
            {"employee_ids": [(6, 0, self._person().ids)], "value": 0.0}
        ).set_value()

        for _run in range(2):
            line = self._transfer(**MONEY)

            self.assertEqual(self._person()[PRIVATE], 0.0)
            self.assertEqual(self._person()[BALANCE], 20.0)
            self.assertIn("Holder", line["error"])
            self.assertIn("0.00 here, 5.00 there", line["error"])
            self.assertEqual(line["status"], "partial")
            self.assertEqual(line["imported_count"], 0)

    def test_the_only_rule_removed_here_does_not_come_back(self):
        """Nothing else is set on the person: all of it looks never set."""
        for rule, value in (
            ("hr_rfid_vending_in_attendance", True),
            ("hr_rfid_vending_daily_limit", 20.0),
            ("hr_rfid_vending_auto_refill", True),
        ):
            with self.subTest(rule=rule):
                self._transfer(**{rule: value})
                self.assertEqual(self._person()[rule], value)
                self._person()[rule] = False

                line = self._transfer(**{rule: value})

                self.assertFalse(self._person()[rule])
                self.assertIn("1 person(s) keep the vending rules", line["error"])
                self.assertIn("Holder", line["error"])
                self.assertEqual(line["status"], "done", "no money differs")
                self._transfer()

    def test_a_balance_corrected_here_without_an_entry_stays(self):
        self._transfer(**MONEY)
        self._person()[BALANCE] = 7.0

        line = self._transfer(**MONEY)

        self.assertEqual(self._person()[BALANCE], 7.0)
        self.assertIn("7.00 here, 20.00 there", line["error"])

    # ── what was not touched here ─────────────────────────────

    def test_untouched_values_follow_also_down_to_nothing(self):
        """NEGATIVE: what the transfer brought is not a decision made here."""
        rules = {
            "hr_rfid_vending_auto_refill": True,
            "hr_rfid_vending_refill_amount": 30.0,
            "hr_rfid_vending_refill_type": "up_to",
            "hr_rfid_vending_daily_limit": 9.0,
        }
        self._transfer(**MONEY, **rules)
        self._transfer(
            **{BALANCE: 3.0, PRIVATE: 2.0},
            **dict(rules, hr_rfid_vending_refill_amount=40.0),
        )
        self.assertEqual(
            (
                self._person()[BALANCE],
                self._person()[PRIVATE],
                self._person().hr_rfid_vending_refill_amount,
            ),
            (3.0, 2.0, 40.0),
        )

        line = self._transfer(hr_rfid_vending_refill_type=False)

        for name in (BALANCE, PRIVATE, *rules):
            self.assertFalse(self._person()[name], name)
        self.assertEqual(line["error"], "")
        self.assertEqual((line["status"], line["imported_count"]), ("done", 1))

    def test_one_rule_changed_here_lets_the_others_follow(self):
        self._transfer(
            hr_rfid_vending_daily_limit=9.0, hr_rfid_vending_refill_amount=30.0
        )
        self._person().hr_rfid_vending_daily_limit = 1.0

        self._transfer(
            hr_rfid_vending_daily_limit=9.0, hr_rfid_vending_refill_amount=40.0
        )

        self.assertEqual(self._person().hr_rfid_vending_daily_limit, 1.0)
        self.assertEqual(self._person().hr_rfid_vending_refill_amount, 40.0)

    def test_brought_back_to_what_was_brought_it_follows_again(self):
        self._transfer(**MONEY)
        self._person()[PRIVATE] = 1.0
        self._transfer(**MONEY)
        self._person()[PRIVATE] = 5.0

        self._transfer(**{BALANCE: 20.0, PRIVATE: 8.0})

        self.assertEqual(self._person()[PRIVATE], 8.0)

    # ── a person whose vending never came ─────────────────────

    def test_a_transfer_without_vending_does_not_count_as_brought(self):
        """The person came first, the vending is ticked only later."""
        self.assertFalse(self._transfer(vending=False, **MONEY))
        self._person().hr_rfid_vending_daily_limit = 1.0

        for _run in range(2):
            line = self._transfer(**MONEY, hr_rfid_vending_daily_limit=9.0)

            self.assertEqual(
                (self._person()[BALANCE], self._person()[PRIVATE]), (20, 5)
            )
            self.assertEqual(self._person().hr_rfid_vending_daily_limit, 1.0)
            self.assertIn("1 person(s) keep the vending rules", line["error"])
            self.assertIn("Holder", line["error"])

    def test_own_money_given_here_first_is_not_overwritten(self):
        """The vending comes later than the person, who was given money here."""
        self._transfer(vending=False, **MONEY)
        self._person()[PRIVATE] = 12.0

        line = self._transfer(**MONEY)

        self.assertEqual((self._person()[BALANCE], self._person()[PRIVATE]), (20, 12))
        self.assertIn("12.00 here, 5.00 there", line["error"])
        self.assertEqual(line["status"], "partial")

    def test_a_person_no_transfer_is_known_to_have_brought_keeps_all(self):
        """The list of the transfers was cleared: nobody can tell whether the
        zero here was typed or never filled."""
        self._transfer(**MONEY, hr_rfid_vending_daily_limit=9.0)
        self._person().write({PRIVATE: 0.0, "hr_rfid_vending_daily_limit": 0.0})
        self.env["hr.rfid.odoo.import.run"].search([]).unlink()

        for _run in range(2):
            line = self._transfer(**MONEY, hr_rfid_vending_daily_limit=9.0)

            self.assertEqual(self._person()[PRIVATE], 0.0)
            self.assertEqual(self._person().hr_rfid_vending_daily_limit, 0.0)
            self.assertIn("0.00 here, 5.00 there", line["error"])
            self.assertIn("keep the vending rules", line["error"])

    def test_an_older_transfer_without_vending_does_not_count_either(self):
        self._transfer(vending=False, **MONEY)
        self._forget()

        self._transfer(**MONEY)

        self.assertEqual((self._person()[BALANCE], self._person()[PRIVATE]), (20, 5))

    # ── transfers made before there was a memory ──────────────

    def test_after_an_older_version_what_differs_stays_and_is_named(self):
        self._transfer(**MONEY, hr_rfid_vending_daily_limit=9.0)
        self._person().write({PRIVATE: 0.0, "hr_rfid_vending_daily_limit": 0.0})
        self._forget()

        for _run in range(2):
            line = self._transfer(**MONEY, hr_rfid_vending_daily_limit=9.0)

            self.assertEqual(self._person()[PRIVATE], 0.0)
            self.assertEqual(self._person().hr_rfid_vending_daily_limit, 0.0)
            self.assertIn("0.00 here, 5.00 there", line["error"])
            self.assertIn("keep the vending rules", line["error"])

    def test_after_an_older_version_what_is_the_same_is_remembered(self):
        self._transfer(**MONEY)
        self._forget()
        self._transfer(**MONEY)

        self._transfer(**{BALANCE: 6.0, PRIVATE: 2.0})

        self.assertEqual((self._person()[BALANCE], self._person()[PRIVATE]), (6, 2))

    def test_after_an_older_version_a_changed_amount_over_there_stays_out(self):
        """Nobody can tell which side moved, so nothing is written."""
        self._transfer(**MONEY)
        self._forget()

        self._transfer(**{BALANCE: 6.0, PRIVATE: 2.0})

        self.assertEqual((self._person()[BALANCE], self._person()[PRIVATE]), (20, 5))

    def test_another_system_is_not_asked_about_this_one(self):
        """NEGATIVE: a transfer from elsewhere says nothing about these people."""
        self._transfer(vending=False, **MONEY)
        self._forget()
        elsewhere = self.env["hr.rfid.odoo.import.run"].create(
            {
                "source_url": "http://localhost:2",
                "source_db": "somewhere_else",
                "source_login": "admin",
                "brought_json": '{"vending": {"%s": {"%s": 1.0}}}' % (PERSON, PRIVATE),
                "log_ids": [
                    (0, 0, {"phase": "Phase 6a", "model": LINE, "status": "done"})
                ],
            }
        )
        elsewhere.brought_json = False

        self._transfer(**MONEY)

        self.assertEqual(self._person()[PRIVATE], 5.0)

    # ── the line ──────────────────────────────────────────────

    def test_money_and_rules_are_counted_apart_for_every_person(self):
        self._transfer(**MONEY, other={PRIVATE: 4.0})
        self._person()[PRIVATE] = 1.0
        self.here("hr.employee", OTHER).write(
            {PRIVATE: 2.0, "hr_rfid_vending_daily_limit": 3.0}
        )

        line = self._transfer(**MONEY, other={PRIVATE: 4.0})

        self.assertIn("2 person(s) keep the vending money", line["error"])
        self.assertIn("1 person(s) keep the vending rules", line["error"])
        self.assertIn("1.00 here, 5.00 there", line["error"])
        self.assertIn("2.00 here, 4.00 there", line["error"])
        self.assertEqual((line["source_count"], line["linked_count"]), (2, 2))

    def test_a_transfer_in_many_passes_remembers_the_same(self):
        data = dict(NOTHING, **MONEY)
        people = [self.person(PERSON, "Holder", **data)]
        self.transfer({"hr.employee": people}, one_by_one=True, import_vending=True)
        self.assertGreater(self.passes, 5)
        self._person()[PRIVATE] = 0.0

        self._transfer(**MONEY)

        self.assertEqual((self._person()[BALANCE], self._person()[PRIVATE]), (20, 0))
