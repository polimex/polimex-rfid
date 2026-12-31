# Copyright 2026 Polimex Holding Ltd.
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
"""Access and cards given to a contact through the API.

res.partner.add_access_group and add_card_number are what an integration
calls (a reception desk, a booking system) to let a visitor in. Given a
second time for the same group or card they widen what the contact already
has. They wrote fields that do not exist and compared a date with nothing,
so the second call always failed.
"""

from datetime import datetime

from odoo.exceptions import ValidationError
from odoo.tests.common import TransactionCase, tagged


@tagged("post_install", "-at_install", "rfid", "rfid_access_group")
class TestAccessGivenThroughTheApi(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.contact = cls.env["res.partner"].create({"name": "A Visitor"})
        cls.group = cls.env["hr.rfid.access.group"].create(
            {"name": "Visitors", "company_id": cls.env.company.id}
        )

    def _membership(self):
        return self.contact.hr_rfid_access_group_ids.filtered(
            lambda rel: rel.access_group_id == self.group
        )

    def test_a_second_grant_widens_the_period_and_adds_the_visits(self):
        self.contact.add_access_group(
            self.group.id,
            activate_on=datetime(2026, 12, 2, 8),
            expire_on=datetime(2026, 12, 5, 18),
            visits=3,
        )
        self.contact.add_access_group(
            self.group.id,
            activate_on=datetime(2026, 12, 1, 8),
            expire_on=datetime(2026, 12, 10, 18),
            visits=2,
        )

        rel = self._membership()
        self.assertEqual(len(rel), 1)
        self.assertEqual(rel.activate_on, datetime(2026, 12, 1, 8))
        self.assertEqual(rel.expiration, datetime(2026, 12, 10, 18))
        self.assertTrue(rel.visits_counting)
        self.assertEqual(rel.permited_visits, 5)

    def test_a_second_grant_without_dates_keeps_them(self):
        self.contact.add_access_group(
            self.group.id,
            activate_on=datetime(2026, 12, 2, 8),
            expire_on=datetime(2026, 12, 5, 18),
        )
        self.contact.add_access_group(self.group.id)

        rel = self._membership()
        self.assertEqual(rel.activate_on, datetime(2026, 12, 2, 8))
        self.assertEqual(rel.expiration, datetime(2026, 12, 5, 18))

    def test_a_second_grant_takes_nothing_away(self):
        """A shorter period, an end where there was none, a date as text."""
        first = {
            "activate_on": "2026-12-02 08:00:00",
            "expire_on": "2026-12-10 18:00:00",
        }
        self.contact.add_access_group(self.group.id, visits=3, **first)
        self.contact.add_card_number("0012340098", **first)
        later = {
            "activate_on": "2026-12-03 08:00:00",
            "expire_on": "2026-12-04 18:00:00",
        }
        self.contact.add_access_group(self.group.id, **later)
        self.contact.add_card_number("0012340098", **later)

        rel = self._membership()
        card = self.contact.hr_rfid_card_ids
        for start, end in (
            (rel.activate_on, rel.expiration),
            (card.activate_on, card.deactivate_on),
        ):
            self.assertEqual(start, datetime(2026, 12, 2, 8))
            self.assertEqual(end, datetime(2026, 12, 10, 18))
        self.assertTrue(rel.visits_counting)
        self.assertEqual(rel.permited_visits, 3)

    def test_access_with_no_end_and_no_limit_of_visits_stays_so(self):
        self.contact.add_access_group(self.group.id)
        self.contact.add_access_group(
            self.group.id, expire_on=datetime(2026, 12, 4, 18), visits=2
        )

        rel = self._membership()
        self.assertFalse(rel.expiration)
        self.assertFalse(rel.visits_counting)

    def test_the_last_visit_is_not_taken_away_by_a_number(self):
        """0 permits any number of visits."""
        self.contact.add_access_group(self.group.id, visits=3)
        with self.assertRaises(ValidationError):
            self.contact.add_access_group(self.group.id, visits=-3)
        self.contact.add_access_group(self.group.id, visits=-2)
        self.assertEqual(self._membership().permited_visits, 1)

    def test_counted_visits_without_a_limit_stay_without_one(self):
        self.contact.add_access_group(self.group.id)
        rel = self._membership()
        rel.write({"visits_counting": True, "visits_counter": 40})
        self.contact.add_access_group(self.group.id, visits=2)
        self.assertEqual(rel.permited_visits, 0)

    def test_a_first_grant_with_less_than_no_visits_is_refused(self):
        with self.assertRaises(ValidationError):
            self.contact.add_access_group(self.group.id, visits=-1)
        self.assertFalse(self._membership())

    def test_visits_already_made_are_not_left(self):
        self.contact.add_access_group(self.group.id, visits=5)
        rel = self._membership()
        rel.visits_counter = 4
        with self.assertRaises(ValidationError):
            self.contact.add_access_group(self.group.id, visits=-1)
        self.contact.add_access_group(self.group.id, visits=1)
        self.assertEqual(rel.permited_visits, 6)

    def test_a_new_start_after_the_end_gives_access_again(self):
        """No end was given: as with a first grant, there is none."""
        self.contact.add_access_group(
            self.group.id,
            activate_on=datetime(2026, 1, 1),
            expire_on=datetime(2026, 1, 10),
        )
        # Right from the end of the old one: the periods only touch.
        self.contact.add_access_group(self.group.id, activate_on="2026-01-10 00:00:00")
        self.assertFalse(self._membership().expiration)

    def test_a_card_given_twice_widens_its_period(self):
        self.contact.add_card_number(
            "0012340099",
            activate_on=datetime(2026, 12, 2, 8),
            expire_on=datetime(2026, 12, 5, 18),
        )
        self.contact.add_card_number("0012340099", expire_on=datetime(2026, 12, 9, 18))

        card = self.contact.hr_rfid_card_ids
        self.assertEqual(len(card), 1)
        self.assertEqual(card.activate_on, datetime(2026, 12, 2, 8))
        self.assertEqual(card.deactivate_on, datetime(2026, 12, 9, 18))


@tagged("post_install", "-at_install", "rfid", "rfid_access_group")
class TestAnEmptyPinIsRefused(TransactionCase):
    def test_the_person_who_clears_the_pin_is_told_what_it_is(self):
        """0000 is no PIN; an empty one stopped with a server error."""
        for model in ("res.partner", "hr.employee"):
            for wrong in (False, "", "12"):
                with self.subTest(model=model, wrong=wrong):
                    person = self.env[model].create({"name": "A Visitor"})
                    with self.assertRaisesRegex(ValidationError, "exactly 4"):
                        person.hr_rfid_pin_code = wrong
                        person.flush_recordset()
            self.env[model].create({"name": "B", "hr_rfid_pin_code": "1234"})
