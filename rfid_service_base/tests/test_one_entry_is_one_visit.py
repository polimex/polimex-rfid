# Copyright 2026 Polimex Holding Ltd.
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
"""One entry takes one visit, from one of the customer's services.

Until 25.12.2026 a customer with two services for the same door paid every
entry twice: one visit from each.
"""

from datetime import timedelta

from odoo.tests.common import tagged

from odoo.addons.hr_rfid.tests.hardware import one_door

from .test_a_card_with_no_end_buys_a_service import _AtTheTill


@tagged("post_install", "-at_install", "rfid_service_lifecycle", "rfid_service_visits")
class TestOneEntryIsOneVisit(_AtTheTill):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        # As shipped, a person holds a door through one access group only. An
        # installation that lets them hold it through several has this off.
        cls.env["ir.config_parameter"].sudo().set_param(
            "hr_rfid.raise_if_duplicate_doors", "False"
        )
        cls.door = cls.service.access_group_id.door_ids.door_id
        cls.reader_in = cls.door.reader_ids.filtered(lambda r: r.reader_type == "0")
        cls.reader_out = cls.door.reader_ids - cls.reader_in

    def _access(self, visits=0, start=-1, end=30, door=None, group=None):
        """A service of the customer, in days from now; no end when False."""
        if not group:
            group = self.env["hr.rfid.access.group"].create({"name": "Another way in"})
            group.add_doors(door or self.door)
        return self.env["hr.rfid.access.group.contact.rel"].create(
            {
                "access_group_id": group.id,
                "contact_id": self.customer.id,
                "activate_on": self.now + timedelta(days=start),
                "expiration": end is not False and self.now + timedelta(days=end),
                "visits_counting": bool(visits),
                "permitted_visits": visits,
            }
        )

    def _passes(self, reader=None, seconds=0, action="1"):
        """What every path that records a granted pass does with it."""
        reader = reader or self.reader_in
        event = self.env["hr.rfid.event.user"].create(
            {
                "ctrl_addr": self.door.controller_id.ctrl_id,
                "door_id": self.door.id,
                "reader_id": reader.id,
                "card_id": self.card.id,
                "contact_id": self.customer.id,
                "event_time": self.now + timedelta(seconds=seconds),
                "event_action": action,
            }
        )
        event._count_the_visit(reader)
        return event

    def test_the_service_that_ends_first_pays(self):
        """10 visits until next month and 5 until next week: 10 and 4 are left."""
        monthly = self._access(visits=10, end=30)
        weekly = self._access(visits=5, end=7)

        self._passes()

        self.assertEqual((monthly.visits_counter, weekly.visits_counter), (0, 1))

    def test_a_service_with_no_end_pays_last(self):
        no_end = self._access(visits=10, end=False)
        monthly = self._access(visits=10, end=30)

        self._passes()

        self.assertEqual((no_end.visits_counter, monthly.visits_counter), (0, 1))

    def test_a_service_with_unlimited_visits_goes_before_all_others(self):
        """The monthly pass opens the door: the 5 visits stay for later."""
        visits = self._access(visits=5, end=7)
        unlimited = self._access(visits=0, end=30)

        self._passes()

        self.assertEqual(visits.visits_counter, 0)
        self.assertEqual(unlimited.visits_counter, 1)

    def test_counting_with_no_limit_is_unlimited_too(self):
        visits = self._access(visits=5, end=7)
        self._access(visits=0, end=30).visits_counting = True

        self._passes()

        self.assertEqual(visits.visits_counter, 0)

    def test_after_the_last_visit_the_other_service_pays(self):
        weekly = self._access(visits=1, end=7)
        monthly = self._access(visits=10, end=30)

        self._passes()
        self._passes(seconds=60)

        self.assertEqual((weekly.visits_counter, monthly.visits_counter), (1, 1))

    def test_a_service_over_a_moment_ago_does_not_pay(self):
        """The next period of the same service has begun, and the scheduler has
        not switched the old one off yet. This happens as shipped too."""
        self.env["ir.config_parameter"].sudo().set_param(
            "hr_rfid.raise_if_duplicate_doors", "True"
        )
        group = self.service.access_group_id
        over = self._access(visits=10, start=-30, end=-1, group=group)
        running = self._access(visits=10, start=-1, end=30, group=group)
        self.env.flush_all()
        self.env.cr.execute(
            "UPDATE hr_rfid_access_group_contact_rel SET state = true WHERE id = %s",
            (over.id,),
        )
        over.invalidate_recordset()
        self.assertTrue(over.state and running.state)

        self._passes()

        self.assertEqual((over.visits_counter, running.visits_counter), (0, 1))

    def test_an_entry_reported_late_is_paid_by_the_service_of_that_time(self):
        """The module was cut off: it tells at 10:05 about an entry at 09:55."""
        group = self.service.access_group_id
        over = self._access(visits=10, start=-30, end=-0.001, group=group)
        running = self._access(visits=10, start=-0.001, end=30, group=group)

        self._passes(seconds=-600)

        self.assertEqual((over.visits_counter, running.visits_counter), (1, 0))

    def test_an_entry_with_nobody_to_pay_for_it_leaves_a_line(self):
        """It is in the log: which contact, which door."""
        self._access(visits=10, start=1, end=30)

        with self.assertLogs("odoo.addons.hr_rfid.models.hr_rfid_event_user") as log:
            self._passes()

        self.assertIn(self.door.name, "".join(log.output))
        self.assertIn(str(self.customer.id), "".join(log.output))

    def test_an_entry_a_moment_after_the_sale_with_a_slow_clock_is_paid(self):
        """The clock of the module is behind: by it, they came before the sale."""
        sold_now = self._access(visits=10, start=0, end=30)

        self._passes(seconds=-30)

        self.assertEqual(sold_now.visits_counter, 1)

    def test_an_entry_that_is_paid_leaves_no_line(self):
        """NEGATIVE: the line is for the entries nobody paid."""
        self._access(visits=10, start=-1, end=30)

        with self.assertNoLogs("odoo.addons.hr_rfid.models.hr_rfid_event_user"):
            self._passes()

    def test_a_service_for_later_or_for_another_door_does_not_pay(self):
        """NEGATIVE: both end sooner, and neither opens this door now."""
        sauna, _reader_in, _reader_out = one_door(self.env, "Sauna", 8863, 23)
        elsewhere = self._access(visits=5, end=2, door=sauna)
        later = self._access(visits=5, start=1, end=3)
        running = self._access(visits=5, end=30)

        self._passes()

        self.assertEqual(
            (
                elsewhere.visits_counter,
                later.visits_counter,
                running.visits_counter,
            ),
            (0, 0, 1),
        )

    def test_going_out_takes_no_visit(self):
        """NEGATIVE: of a door with two readers only the one going in counts."""
        access = self._access(visits=5)

        self._passes(reader=self.reader_out)

        self.assertEqual(access.visits_counter, 0)

    def test_a_refused_card_takes_no_visit(self):
        """NEGATIVE"""
        access = self._access(visits=5)

        self._passes(action="2")

        self.assertEqual(access.visits_counter, 0)

    def test_a_passage_the_module_repeats_is_one_visit(self):
        """NEGATIVE: the same passage again; five minutes later it is a new one."""
        access = self._access(visits=5)

        self.assertTrue(self._passes())
        self.assertFalse(self._passes(seconds=3))
        self.assertEqual(access.visits_counter, 1)

        self._passes(seconds=300)
        self.assertEqual(access.visits_counter, 2)
