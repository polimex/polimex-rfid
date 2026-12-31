# Copyright 2026 Polimex Holding Ltd.
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
"""Access and cards given to a contact through the API.

res.partner.add_access_group and add_card_number are what an integration
calls (a reception desk, a booking system) to let a visitor in. Given a
second time for the same group or card they widen what the contact already
has. They wrote fields that do not exist and compared a date with nothing,
so the second call always failed.
"""

from datetime import datetime, timedelta

from odoo.exceptions import ValidationError
from odoo.tests.common import TransactionCase, tagged

from ..models.res_partner import widened_period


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
        self.assertEqual(rel.permitted_visits, 5)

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
        self.assertEqual(rel.permitted_visits, 3)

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
        self.assertEqual(self._membership().permitted_visits, 1)

    def test_counted_visits_without_a_limit_stay_without_one(self):
        self.contact.add_access_group(self.group.id)
        rel = self._membership()
        rel.write({"visits_counting": True, "visits_counter": 40})
        self.contact.add_access_group(self.group.id, visits=2)
        self.assertEqual(rel.permitted_visits, 0)

    def test_of_several_periods_the_one_that_is_on_is_widened(self):
        """A service sold for the last month, for today and for the next one."""
        now = datetime.now().replace(microsecond=0)
        day = timedelta(days=1)

        def period(start, end):
            return {
                "contact_id": self.contact.id,
                "access_group_id": self.group.id,
                "activate_on": now + start * day,
                "expiration": now + end * day,
            }

        Rel = self.env["hr.rfid.access.group.contact.rel"]
        last, running, coming = (
            Rel.create(period(*days)) for days in ((-40, -30), (-1, 1), (30, 40))
        )
        self.contact.add_access_group(self.group.id, expire_on=now + 5 * day)
        self.assertEqual(running.expiration, now + 5 * day)
        self.contact.add_access_group(
            self.group.id, activate_on=now + 30 * day, expire_on=now + 45 * day
        )
        self.assertEqual(
            (running.expiration, coming.expiration), (now + 5 * day, now + 45 * day)
        )
        running.unlink()
        self.contact.add_access_group(self.group.id, expire_on=now + 60 * day)
        self.assertEqual(coming.expiration, now + 60 * day)
        self.assertEqual(last.expiration, now - 30 * day)

    def test_the_period_the_grant_falls_in_is_widened(self):
        """It begins between the two and reaches into the second."""
        now = datetime.now().replace(microsecond=0)
        day = timedelta(days=1)
        running, coming = self.env["hr.rfid.access.group.contact.rel"].create(
            [
                {
                    "contact_id": self.contact.id,
                    "access_group_id": self.group.id,
                    "activate_on": now + start * day,
                    "expiration": now + end * day,
                }
                for start, end in ((-1, 1), (30, 40))
            ]
        )
        self.contact.add_access_group(
            self.group.id, activate_on=now + 20 * day, expire_on=now + 35 * day
        )
        self.assertEqual(running.expiration, now + day)
        self.assertEqual(
            (coming.activate_on, coming.expiration), (now + 20 * day, now + 40 * day)
        )

    def test_a_period_without_a_start_stays_without_one(self):
        end = datetime(2026, 12, 5)
        self.assertEqual(widened_period(False, end), (False, end))

    def test_a_first_grant_with_less_than_no_visits_is_refused(self):
        with self.assertRaises(ValidationError):
            self.contact.add_access_group(self.group.id, visits=-1)
        self.assertFalse(self._membership())

    def test_a_grant_outside_every_period_widens_the_nearest_one(self):
        now = datetime.now().replace(microsecond=0)
        day = timedelta(days=1)
        running, coming = self.env["hr.rfid.access.group.contact.rel"].create(
            [
                {
                    "contact_id": self.contact.id,
                    "access_group_id": self.group.id,
                    "activate_on": now + start * day,
                    "expiration": now + end * day,
                }
                for start, end in ((-1, 1), (30, 40))
            ]
        )
        self.contact.add_access_group(
            self.group.id, activate_on=now + 50 * day, expire_on=now + 60 * day
        )
        self.assertEqual(
            (running.expiration, coming.expiration), (now + day, now + 60 * day)
        )

    def test_a_period_whose_visits_are_used_up_is_not_the_one_that_is_on(self):
        now = datetime.now().replace(microsecond=0)
        day = timedelta(days=1)
        used_up, with_visits = self.env["hr.rfid.access.group.contact.rel"].create(
            [
                {
                    "contact_id": self.contact.id,
                    "access_group_id": self.group.id,
                    "activate_on": now - start * day,
                    "expiration": now + end * day,
                    "visits_counting": True,
                    "permitted_visits": 5,
                    "visits_counter": visits,
                }
                for start, end, visits in ((3, 1, 5), (2, 2, 1))
            ]
        )
        self.contact.add_access_group(self.group.id, visits=2)
        self.assertEqual(
            (used_up.permitted_visits, with_visits.permitted_visits), (5, 7)
        )

    def test_visits_already_made_are_not_left(self):
        self.contact.add_access_group(self.group.id, visits=5)
        rel = self._membership()
        rel.visits_counter = 4
        with self.assertRaises(ValidationError):
            self.contact.add_access_group(self.group.id, visits=-1)
        self.contact.add_access_group(self.group.id, visits=1)
        self.assertEqual(rel.permitted_visits, 6)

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


@tagged("post_install", "-at_install", "rfid", "rfid_access_group")
class TestTheZoneOfADocumentIsRead(TransactionCase):
    PASSPORT = (
        "P<UTOERIKSSON<<ANNA<MARIA<<<<<<<<<<<<<<<<<<<",
        "L898902C36UTO7408122F{expiry}ZE184226B<<<<<10",
    )
    CARD = (
        "I<UTOD231458907<<<<<<<<<<<<<<<",
        "7408122F{expiry}UTO<<<<<<<<<<<6",
        "ERIKSSON<<ANNA<MARIA<<<<<<<<<<",
    )

    def _read(self, lines, expiry="4604159"):
        zone = "\n".join(lines).format(expiry=expiry)
        return self.env["res.partner"].decode_mrz(zone)

    def test_a_passport_and_an_identity_card_say_the_same_of_the_person(self):
        for lines, kind, number in (
            (self.PASSPORT, "P", "L898902C3"),
            (self.CARD, "I", "D23145890"),
        ):
            with self.subTest(kind=kind):
                read = self._read(lines)
                self.assertEqual(read["document_type"], kind)
                self.assertEqual(read["document_number"], number)
                self.assertEqual(read["last_name"], "ERIKSSON")
                self.assertEqual(read["first_name"], "ANNA MARIA")
                self.assertEqual(read["dob"], datetime(1974, 8, 12))
                self.assertEqual(read["expiry_date"], datetime(2046, 4, 15))
                self.assertEqual((read["nationality"], read["gender"]), ("UTO", "F"))
        self.assertEqual(self._read(self.PASSPORT)["personal_id_number"], "ZE184226B")

    def test_a_person_born_in_the_last_century_is_not_yet_to_be_born(self):
        lines = (self.PASSPORT[0], self.PASSPORT[1].replace("7408122", "5508121"))
        self.assertEqual(self._read(lines)["dob"], datetime(1955, 8, 12))

    def test_each_part_that_cannot_be_right_is_named(self):
        first, second = self.PASSPORT
        for lines, wrong in (
            ((first, second.replace("F{", "X{")), "gender"),
            ((first, second.replace("6UTO", "6U1O")), "country"),
            ((first.replace("P<UTO", "P<U1O"), second), "country"),
            ((first, second.replace("L898902C3", "L898+02C3")), "document number"),
        ):
            with self.subTest(wrong=wrong), self.assertRaisesRegex(ValueError, wrong):
                self._read(lines)

    def test_what_is_not_a_valid_document_is_refused(self):
        for lines, expiry in (
            (("INVALID",), ""),
            (self.PASSPORT[:1], ""),
            (self.PASSPORT, "2004159"),
            (self.PASSPORT, "2099999"),
        ):
            with self.subTest(lines=lines, expiry=expiry):
                with self.assertRaises(ValueError):
                    self._read(lines, expiry)
