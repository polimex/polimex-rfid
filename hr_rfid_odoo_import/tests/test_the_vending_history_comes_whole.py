"""The vending history of a person tells the same story here as over there: what
was bought, what was given back, what a person changed by hand, and whose money
it was. The balance is the one the other system shows, however often the
transfer is run.
"""

from odoo.tests.common import tagged

from .common import TransferCase

PERSON, OTHER_PERSON = 100, 101
REFILL_RUN = 7
EARLY_SALE, SALE = 400, 401
REFILL, EARLY_PURCHASE, GIVEN_BACK, BY_HAND, PURCHASE = 500, 501, 502, 503, 504
NOBODY_KNOWS = 505
HISTORY = "hr.rfid.vending.balance.history"


@tagged("post_install", "-at_install", "rfid_odoo_import", "rfid_import_vending_kind")
class TestTheVendingHistoryComesWhole(TransferCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        if HISTORY not in cls.env:
            cls.skipTest(cls, "vending is not part of this installation")

    def _line(self, source_id, change, result, **links):
        return dict(
            {
                "id": source_id,
                "employee_id": [PERSON, "Buyer"],
                "balance_change": change,
                "balance_result": result,
                "vending_event_id": False,
                "auto_refill_id": False,
                "item_id": False,
                "create_date": "2026-01-02 08:00:00",
            },
            **links,
        )

    def _source(self, history=None, **money):
        """20.00 come from the refill, 1.50 are spent and given back, 2.00 are
        taken by hand and 1.00 is spent: 17.00 are left. Neither of the sales
        comes across, as when only the newer events are asked for."""
        return {
            "hr.employee": [
                self.person(
                    PERSON,
                    "Buyer",
                    **dict(
                        {
                            "hr_rfid_vending_balance": 17.0,
                            "hr_rfid_vending_recharge_balance": 0.0,
                        },
                        **money,
                    ),
                ),
                self.person(OTHER_PERSON, "Other"),
            ],
            "hr.rfid.vending.event": [],
            "hr.rfid.vending.auto.refill": [
                {
                    "id": REFILL_RUN,
                    "auto_refill_total": 20.0,
                    "create_date": "2026-01-01 08:00:00",
                }
            ],
            HISTORY: history
            or [
                self._line(REFILL, 20.0, 20.0, auto_refill_id=[REFILL_RUN, "r"]),
                self._line(
                    EARLY_PURCHASE, -1.5, 18.5, vending_event_id=[EARLY_SALE, "s"]
                ),
                self._line(GIVEN_BACK, 1.5, 20.0, vending_event_id=[EARLY_SALE, "s"]),
                self._line(BY_HAND, -2.0, 18.0),
                self._line(PURCHASE, -1.0, 17.0, vending_event_id=[SALE, "s"]),
            ],
        }

    def _newer_source(self):
        """The same history in a system that keeps the kind and whose money."""
        source = self._source(hr_rfid_vending_recharge_balance=3.0)
        kinds = {
            REFILL: "refill",
            EARLY_PURCHASE: "purchase",
            GIVEN_BACK: "reversal",
            BY_HAND: "manual",
            PURCHASE: "purchase",
        }
        for line in source[HISTORY]:
            line.update(
                kind=kinds[line["id"]],
                reversed_line_id=False,
                recharge_balance_change=0.0,
                recharge_balance_result=3.0,
                balance_parts_known=True,
            )
        early, back = source[HISTORY][1:3]
        early.update(recharge_balance_change=-0.5, recharge_balance_result=2.5)
        back.update(recharge_balance_change=0.5, reversed_line_id=[EARLY_PURCHASE, "l"])
        source[HISTORY].append(
            dict(
                self._line(NOBODY_KNOWS, -4.0, 0.0, item_id=False),
                kind=False,
                reversed_line_id=False,
                recharge_balance_change=0.0,
                recharge_balance_result=0.0,
                balance_parts_known=False,
            )
        )
        return source

    def _run(self, source, **options):
        return self.transfer(source, import_vending=True, **options)

    def _here(self, *source_ids):
        return [self.here(HISTORY, source_id) for source_id in source_ids]

    def _assert_the_story(self):
        lines = self._here(REFILL, EARLY_PURCHASE, GIVEN_BACK, BY_HAND, PURCHASE)
        refill, early, back, by_hand, purchase = lines
        self.assertEqual(refill.kind, "refill")
        self.assertEqual(early.kind, "purchase")
        self.assertEqual(back.kind, "reversal")
        self.assertEqual(back.reversed_line_id, early)
        self.assertEqual(purchase.kind, "purchase")
        self.assertFalse((refill | early | by_hand | purchase).reversed_line_id)
        # Only the 1.00 is sold: the other one was given back.
        self.assertEqual((early | back | by_hand | purchase)._purchases(), purchase)

    def test_an_older_system_gets_the_kinds_its_upgrade_would_give(self):
        self._run(self._source())

        self._assert_the_story()
        by_hand = self.here(HISTORY, BY_HAND)
        # Nothing tells it from a sale whose event was deleted.
        self.assertFalse(by_hand.kind)
        self.assertFalse(by_hand.balance_parts_known)

    def test_the_same_when_the_transfer_takes_many_passes(self):
        self._run(self._source(), one_by_one=True)

        self.assertGreater(self.passes, 5)
        self._assert_the_story()

    def test_a_purchase_without_its_sale_is_told_by_its_product(self):
        history = [
            self._line(PURCHASE, -1.0, 17.0, item_id=[200, "Cake"]),
            self._line(GIVEN_BACK, 1.0, 18.0, item_id=[200, "Cake"]),
            self._line(BY_HAND, -1.0, 17.0),
        ]
        self._run(self._source(history))

        bought, back, by_hand = self._here(PURCHASE, GIVEN_BACK, BY_HAND)
        self.assertEqual((bought.kind, back.kind), ("purchase", "reversal"))
        self.assertFalse(back.reversed_line_id, "nothing says which one it was")
        self.assertFalse(by_hand.kind)

    def test_a_purchase_of_somebody_else_is_not_the_reversed_one(self):
        history = [
            self._line(
                EARLY_PURCHASE,
                -1.0,
                0.0,
                vending_event_id=[SALE, "s"],
                employee_id=[OTHER_PERSON, "Other"],
            ),
            self._line(PURCHASE, -1.0, 16.0, vending_event_id=[SALE, "s"]),
            self._line(NOBODY_KNOWS, 1.0, 17.0, vending_event_id=[SALE, "s"]),
        ]
        self._run(self._source(history))

        bought, back = self._here(PURCHASE, NOBODY_KNOWS)
        self.assertEqual(back.reversed_line_id, bought)

    def test_the_reversed_purchase_is_never_another_reversal(self):
        """The line given back is listed before the purchase it gave back."""
        history = [
            self._line(EARLY_PURCHASE, 1.0, 18.0, vending_event_id=[SALE, "s"]),
            self._line(PURCHASE, -1.0, 17.0, vending_event_id=[SALE, "s"]),
        ]
        self._run(self._source(history))

        back, bought = self._here(EARLY_PURCHASE, PURCHASE)
        self.assertEqual(back.reversed_line_id, bought)

    def test_a_newer_system_says_itself_which_purchase_was_reversed(self):
        """Its sale was deleted there, so nothing else would tell it."""
        source = self._newer_source()
        for line in source[HISTORY]:
            line["vending_event_id"] = False

        self._run(source)

        early, back = self._here(EARLY_PURCHASE, GIVEN_BACK)
        self.assertEqual(back.reversed_line_id, early)

    def test_a_newer_system_brings_what_it_wrote(self):
        self._run(self._newer_source())

        self._assert_the_story()
        early, back, by_hand, unknown = self._here(
            EARLY_PURCHASE, GIVEN_BACK, BY_HAND, NOBODY_KNOWS
        )
        self.assertEqual(by_hand.kind, "manual")
        self.assertEqual(
            [
                (
                    line.recharge_balance_change,
                    line.recharge_balance_result,
                    line.balance_parts_known,
                )
                for line in (early, back, by_hand, unknown)
            ],
            [(-0.5, 2.5, True), (0.5, 3.0, True), (0.0, 3.0, True), (0.0, 0.0, False)],
        )
        self.assertFalse(unknown.kind, "the other system does not know it either")

    def test_the_balance_is_what_the_other_system_shows_every_time(self):
        for source in (self._source(), self._newer_source()):
            for run in ("first", "repeated"):
                with self.subTest(run=run, kinds="kind" in source[HISTORY][0]):
                    self._run(source)
                    person = self.here("hr.employee", PERSON)
                    self.assertEqual(person.hr_rfid_vending_balance, 17.0)
                    lines = self._here(
                        REFILL, EARLY_PURCHASE, GIVEN_BACK, BY_HAND, PURCHASE
                    )
                    self.assertEqual(sum(line.balance_change for line in lines), 17.0)
                    self.assertEqual(lines[-1].balance_result, 17.0)

    def test_a_repeated_transfer_completes_the_lines_of_an_older_one(self):
        """Brought by a version that left the kind and the parts behind."""
        source = self._newer_source()
        self._run(source)
        lines = self.env[HISTORY].browse(
            [line.id for line in self._here(REFILL, EARLY_PURCHASE, GIVEN_BACK)]
        )
        lines.write(
            {
                "kind": False,
                "reversed_line_id": False,
                "balance_parts_known": False,
                "recharge_balance_change": 0,
                "recharge_balance_result": 0,
            }
        )
        count = self.env[HISTORY].search_count([])

        self._run(source)

        self._assert_the_story()
        self.assertEqual(lines.mapped("balance_parts_known"), [True] * 3)
        self.assertEqual(lines[1].recharge_balance_change, -0.5)
        self.assertEqual(lines.mapped("balance_change"), [20.0, -1.5, 1.5])
        self.assertEqual(self.env[HISTORY].search_count([]), count)

    def test_a_repeated_transfer_changes_nothing_that_is_known_here(self):
        """Whose money it was and which purchase was given back is known here,
        and the other system says another thing now: what is here stays."""
        source = self._newer_source()
        self._run(source)
        early, back, purchase = self._here(EARLY_PURCHASE, GIVEN_BACK, PURCHASE)
        back.reversed_line_id = purchase
        early.write({"recharge_balance_change": -0.7, "recharge_balance_result": 2.3})
        for line in source[HISTORY]:
            line["balance_change"] *= 2
            line["balance_result"] += 5
            line["recharge_balance_result"] += 5

        self._run(source)

        self.assertEqual(back.reversed_line_id, purchase)
        self.assertAlmostEqual(early.recharge_balance_change, -0.7)
        self.assertAlmostEqual(early.recharge_balance_result, 2.3)
        self.assertAlmostEqual(purchase.recharge_balance_result, 3.0)
        self.assertEqual(
            [(line.balance_change, line.balance_result) for line in (early, back)],
            [(-1.5, 18.5), (1.5, 20.0)],
        )

    def test_a_kind_known_here_is_not_replaced(self):
        source = self._source()
        self._run(source)
        purchase = self.here(HISTORY, PURCHASE)
        purchase.kind = "manual"

        self._run(source)

        self.assertEqual(purchase.kind, "manual")

    def test_the_period_of_the_daily_limit_comes_with_the_limit(self):
        self._run(
            self._source(hr_rfid_vending_daily_limit=5.0, daily_limit_type="last_24")
        )

        person = self.here("hr.employee", PERSON)
        self.assertEqual(person.hr_rfid_vending_daily_limit, 5.0)
        self.assertEqual(person.daily_limit_type, "last_24")
        self.assertEqual(self.here("hr.employee", OTHER_PERSON).daily_limit_type, "day")
