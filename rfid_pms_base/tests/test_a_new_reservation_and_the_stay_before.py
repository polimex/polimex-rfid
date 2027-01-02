# Copyright 2026 Polimex Holding Ltd.
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
"""The reception opens a new reservation for a room somebody still uses.

"New" for tomorrow must not put the guest of today out of the room: their stay
ends when the next guest comes. And "New" ends stays only - the access of the
maintenance to the room, and what a guest has besides the room, are not its
business.
"""

from datetime import timedelta

import psycopg2
from freezegun import freeze_time

from odoo.exceptions import UserError
from odoo.tests import Form, HttpCase
from odoo.tests.common import tagged
from odoo.tools import mute_logger
from odoo.tools.misc import format_datetime

from .test_a_room_card_is_not_taken_from_its_holder import NUMBER, _TheReception

THE_NEXT = "0001234577"


class _TheStayBefore(_TheReception):
    def _day(self, days):
        return self.now + timedelta(days=days)

    def _told(self, *words):
        """The receptionist reads these words in the result."""
        self.assertTrue(self.answer, "nothing is shown")
        self.assertEqual(self.answer["tag"], "display_notification")
        message = self.answer["params"]["message"]
        for word in words:
            self.assertIn(word, message)

    def _on_the_receptions_clock(self, moment):
        return format_datetime(self.env(user=self.receptionist), moment)

    def _access_to(self, group, contact, **values):
        return self.env["hr.rfid.access.group.contact.rel"].create(
            {"access_group_id": group.id, "contact_id": contact.id, **values}
        )


@tagged("post_install", "-at_install", "rfid_pms", "rfid_pms_card")
class TestTheNextGuestComesLater(_TheStayBefore):
    def test_the_guest_in_the_room_stays_until_the_next_one_comes(self):
        """In until day 5; the next one comes on day 2."""
        guest = self._encode(self.room, end=5)

        self._encode(self.room, number=THE_NEXT, start=2, end=4)

        card = self._card()
        self.assertEqual(guest.hr_rfid_access_group_ids.expiration, self._day(2))
        self.assertEqual(card.deactivate_on, self._day(2))
        self.assertTrue(card.active)
        self.assertFalse(card.stopped_by)
        self.assertEqual(card.door_rel_ids.door_id, self.room.door_id)
        self._told(
            guest.name, "Room T-101", self._on_the_receptions_clock(self._day(2))
        )

    def test_on_the_day_the_room_goes_to_the_next_guest(self):
        self._encode(self.room, end=5)
        following = self._encode(self.room, number=THE_NEXT, start=2, end=4)
        self.assertFalse(self._card(THE_NEXT).door_rel_ids)

        with freeze_time(self._day(2) + timedelta(minutes=2)):
            self.env["hr.rfid.card"].do_cron_jobs()
            self.env.invalidate_all()

            self.assertFalse(self._card().door_rel_ids)
            self.assertEqual(
                self._card(THE_NEXT).door_rel_ids.door_id, self.room.door_id
            )
            self.assertEqual(self.room.reservation, following.parent_id)

    def test_a_guest_who_leaves_before_that_keeps_the_agreed_day(self):
        """NEGATIVE: nothing is shortened, and nothing is said."""
        guest = self._encode(self.room, end=1)

        self._encode(self.room, number=THE_NEXT, start=2, end=4)

        self.assertEqual(guest.hr_rfid_access_group_ids.expiration, self._day(1))
        self.assertEqual(self._card().deactivate_on, self._day(1))
        self.assertTrue(self._card().active)
        self.assertFalse(self.answer)

    def test_a_guest_who_leaves_at_that_very_moment(self):
        """NEGATIVE: the usual case - one leaves, the other comes."""
        guest = self._encode(self.room, end=2)

        self._encode(self.room, number=THE_NEXT, start=2, end=4)

        self.assertEqual(guest.hr_rfid_access_group_ids.expiration, self._day(2))
        self.assertFalse(self.answer)

    def test_the_card_of_the_guest_in_the_room_is_not_given_to_the_next(self):
        """NEGATIVE: they still need it."""
        guest = self._encode(self.room, end=5)

        with self.assertRaises(UserError) as refused:
            self._encode(self.room, start=2, end=4)

        self.assertIn(guest.name, str(refused.exception))

    def test_a_card_stopped_by_hand_is_not_switched_on(self):
        self._encode(self.room, end=5)
        self._card().active = False

        self._encode(self.room, number=THE_NEXT, start=2, end=4)

        self.assertFalse(self._card().active)
        self.assertEqual(self._card().stopped_by, "hand")

    def test_a_booking_for_after_that_is_cancelled_and_named(self):
        """The room has one next guest; the receptionist reads who lost it."""
        booked = self._encode(self.room, start=6, end=8)

        self._encode(self.room, number=THE_NEXT, start=2, end=7)

        self.assertFalse(booked.hr_rfid_access_group_ids)
        self.assertEqual(self._card().stopped_by, "hand")
        self._told(booked.name, "cancelled")

    def test_a_booking_from_the_day_they_leave_is_kept(self):
        """NEGATIVE: the two stays do not meet, so nobody loses the room."""
        booked = self._encode(self.room, start=4, end=6)

        self._encode(self.room, number=THE_NEXT, start=2, end=4)

        stay = booked.hr_rfid_access_group_ids
        self.assertEqual(
            (stay.activate_on, stay.expiration), (self._day(4), self._day(6))
        )
        self.assertFalse(self._card().stopped_by, "the card waits for its day")
        self.assertFalse(self.answer)
        with freeze_time(self._day(4) + timedelta(minutes=2)):
            self.env["hr.rfid.card"].do_cron_jobs()
            self.env.invalidate_all()
            self.assertEqual(self._card().door_rel_ids.door_id, self.room.door_id)


@tagged("post_install", "-at_install", "rfid_pms", "rfid_pms_card")
class TestTheNextGuestIsHere(_TheStayBefore):
    def test_the_stay_before_ends_now_and_the_reception_reads_whose(self):
        guest = self._encode(self.room, end=5)

        self._encode(self.room, number=THE_NEXT)

        self.assertFalse(guest.hr_rfid_access_group_ids)
        self.assertFalse(self._card().active)
        self._told(guest.name, "Room T-101")

    def test_after_a_stay_that_is_over_nothing_is_said(self):
        """NEGATIVE."""
        self._leaves(self._encode(self.room))

        self._encode(self.room, number=THE_NEXT)

        self.assertFalse(self.answer)

    def test_in_an_empty_room_nothing_is_said(self):
        """NEGATIVE."""
        self._encode(self.room)

        self.assertFalse(self.answer)

    def test_a_guest_with_a_paid_parking_keeps_it_and_the_card(self):
        guest = self._encode(self.room, end=5)
        parking = self.env["hr.rfid.access.group"].create({"name": "Parking"})
        paid = self._access_to(parking, guest, expiration=self._day(5))

        for start in (3, 0):
            self._encode(self.room, number=f"000123457{start}", start=start, end=4)

            self.assertEqual(paid.exists().expiration, self._day(5))
            self.assertTrue(self._card().active)
            self.assertEqual(self._card().deactivate_on, self._day(5))
        self.assertEqual(guest.hr_rfid_access_group_ids, paid)
        self.assertFalse(self._card().door_rel_ids)

    def test_a_guest_whose_parking_is_over_does_not_keep_the_card(self):
        """NEGATIVE."""
        guest = self._encode(self.room, end=5)
        parking = self.env["hr.rfid.access.group"].create({"name": "Parking"})
        self._access_to(
            parking, guest, activate_on=self._day(-3), expiration=self._day(-1)
        )

        self._encode(self.room, number=THE_NEXT)

        self.assertFalse(self._card().active)

    def test_the_maintenance_is_no_guest(self):
        """NEGATIVE: in the group of the room itself, with no end."""
        maintenance = self.env["res.partner"].create({"name": "Lift Repairs"})
        access = self._access_to(self.room.access_group_id, maintenance)
        card = self.env["hr.rfid.card"].create(
            {"number": "0007654322", "contact_id": maintenance.id}
        )

        for start in (2, 0):
            self._encode(self.room, number=f"000123457{start}", start=start, end=4)

            self.assertTrue(access.exists())
            self.assertFalse(access.expiration)
            self.assertTrue(card.active)
            self.assertFalse(card.deactivate_on)
            self.assertEqual(card.door_rel_ids.door_id, self.room.door_id)

    def test_a_card_the_reception_may_not_see_stops_as_well(self):
        """The guest got it from another hotel of the same owner."""
        guest = self._encode(self.room, end=5)
        card = self._card()
        card.company_id = self.env["res.company"].create({"name": "Another Hotel"})
        self.env.invalidate_all()
        self.assertFalse(
            self.env["hr.rfid.card"]
            .with_user(self.receptionist)
            .search([("id", "=", card.id)]),
            "the starting point",
        )

        self._encode(self.room, number=THE_NEXT)

        self.assertFalse(guest.hr_rfid_access_group_ids)
        self.assertFalse(card.active)
        self.assertFalse(card.door_rel_ids)


@tagged("post_install", "-at_install", "rfid_pms", "rfid_pms_card")
class TestARoomWithNoGuests(_TheStayBefore):
    """The cleaner has a card for all rooms, the maintenance has one for this."""

    def setUp(self):
        super().setUp()
        self.company_of_the_cleaner = self.env["res.partner"].create(
            {"name": "Cleaning Company"}
        )
        self.cleaner, self.repairs = self.env["res.partner"].create(
            [
                {"name": name, "parent_id": self.company_of_the_cleaner.id}
                for name in ("The Cleaner", "Lift Repairs")
            ]
        )
        self.all_rooms = self.env["hr.rfid.access.group"].create(
            {
                "name": "All rooms",
                "inherited_ids": [
                    (6, 0, (self.room | self.other_room).access_group_id.ids)
                ],
            }
        )
        self._access_to(self.all_rooms, self.cleaner)
        self._access_to(self.room.access_group_id, self.repairs)
        self.env.invalidate_all()

    def test_their_company_is_no_reservation(self):
        self.assertFalse(self.room.reservation)
        self.assertFalse(self.other_room.reservation)

    def test_guests_can_move_in(self):
        self._encode(self.other_room)
        wizard = self.env["rfid_pms_base.room_move_wiz"].with_user(self.receptionist)

        free = wizard.with_context(active_id=self.other_room.id)._get_free_room_domain()
        self.assertIn(self.room, self.env["rfid_pms_base.room"].search(free))
        free = wizard.with_context(active_id=self.room.id)._get_free_room_domain()
        self.assertNotIn(self.other_room, self.env["rfid_pms_base.room"].search(free))


@tagged("post_install", "-at_install", "rfid_pms", "rfid_pms_card")
class TestTwoReservationsForOneRoom(_TheStayBefore):
    """The one in the room, and the one that comes on day 2."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.maintenance = cls.env["res.partner"].create({"name": "Lift Repairs"})
        cls.env["hr.rfid.access.group.contact.rel"].create(
            {
                "access_group_id": cls.room.access_group_id.id,
                "contact_id": cls.maintenance.id,
            }
        )

    def setUp(self):
        super().setUp()
        self.guest = self._encode(self.room, end=5)
        self.following = self._encode(self.room, number=THE_NEXT, start=2, end=4)
        # Their order in the database is not the order of their stays.
        self.assertNotEqual(self.guest.parent_id, self.following.parent_id)

    def test_the_room_shows_the_one_who_is_in(self):
        self.assertEqual(self.room.reservation, self.guest.parent_id)

    def test_with_nobody_in_the_room_shows_the_one_who_comes(self):
        self.guest.hr_rfid_access_group_ids.unlink()
        self.env.invalidate_all()

        self.assertEqual(self.room.reservation, self.following.parent_id)

    def test_a_card_is_always_for_a_room(self):
        with (
            self.assertRaises(psycopg2.errors.NotNullViolation) as refused,
            mute_logger("odoo.sql_db"),
        ):
            self.env["rfid_pms_base.card_encode_wiz"].with_context(new=True).create(
                {"card_number": "0001234588"}
            )
        self.assertEqual(refused.exception.diag.column_name, "room_id")

    def test_add_gives_a_card_to_the_reservation_that_is_in(self):
        wizard = (
            self.env["rfid_pms_base.card_encode_wiz"]
            .with_user(self.receptionist)
            .with_context(active_id=self.room.id, current=True)
            .create({"card_number": "0001234588"})
        )
        self.assertEqual(wizard.checkin_date, self.now)
        self.assertEqual(wizard.checkout_date, self._day(2))

        wizard.write_card()

        self.env.invalidate_all()
        added = self._card("0001234588").contact_id
        self.assertEqual(added.parent_id, self.guest.parent_id)
        self.assertIn("2", added.name.split(" for ")[0])
        self.assertEqual(added.hr_rfid_access_group_ids.expiration, self._day(2))

    def test_add_gives_a_second_card_to_the_reservation_that_comes(self):
        """Two guests come on day 2: the second card is of their reservation."""
        wizard = Form(
            self.env["rfid_pms_base.card_encode_wiz"]
            .with_user(self.receptionist)
            .with_context(active_id=self.room.id, current=True)
        )
        self.assertEqual(wizard.booked_reservation_id, self.guest.parent_id)

        wizard.booked_reservation_id = self.following.parent_id
        self.assertEqual(wizard.checkin_date, self._day(2))
        self.assertEqual(wizard.checkout_date, self._day(4))
        wizard.card_number = "0001234588"
        wizard.save().write_card()

        self.env.invalidate_all()
        added = self._card("0001234588").contact_id
        self.assertEqual(added.parent_id, self.following.parent_id)
        self.assertIn("2", added.name.split(" for ")[0])
        self.assertFalse(self._card("0001234588").door_rel_ids, "not before their day")
        self.assertTrue(
            self.following.hr_rfid_access_group_ids, "the first of them keeps the room"
        )

    def _add_on_day(self, day):
        """The form as it opens, with the card scanned and nothing else changed."""
        with freeze_time(self._day(day)):
            form = Form(
                self.env["rfid_pms_base.card_encode_wiz"]
                .with_user(self.receptionist)
                .with_context(active_id=self.room.id, current=True)
            )
            form.card_number = "0001234588"
            form.save().write_card()
            self.env.invalidate_all()
            card = self._card("0001234588")
            self.assertEqual(
                card.door_rel_ids.door_id, self.room.door_id, "it opens the door"
            )
            return card

    def test_add_after_the_first_of_two_guests_has_left(self):
        """One stays two days, the other five; on day 3 one more card."""
        self._end_of_the_following()
        second = self._add_on_day(0).contact_id
        second.hr_rfid_access_group_ids.expiration = self._day(5)
        self.guest.hr_rfid_access_group_ids.expiration = self._day(2)
        second.hr_rfid_card_ids.write(
            {"number": "0001234577", "deactivate_on": self._day(5)}
        )

        card = self._add_on_day(3)

        self.assertEqual(card.contact_id.parent_id, self.guest.parent_id)
        self.assertEqual(card.deactivate_on, self._day(5))

    def test_add_for_guests_who_should_have_left(self):
        """The check-out was two hours ago and they stay on: a card that opens."""
        self._end_of_the_following()
        self.guest.hr_rfid_access_group_ids.expiration = self._day(2) - timedelta(
            hours=2
        )

        card = self._add_on_day(2)

        self.assertEqual(card.contact_id.parent_id, self.guest.parent_id)
        self.assertEqual(card.deactivate_on.date(), self._day(3).date())

    def _end_of_the_following(self):
        self._card(THE_NEXT).unlink()
        self.following.hr_rfid_access_group_ids.unlink()
        self.env.invalidate_all()

    def test_a_check_out_that_has_passed_is_refused(self):
        wizard = (
            self.env["rfid_pms_base.card_encode_wiz"]
            .with_context(active_id=self.room.id, current=True)
            .create(
                {
                    "card_number": "0001234588",
                    "checkin_date": self._day(-2),
                    "checkout_date": self._day(-1),
                }
            )
        )

        with self.assertRaisesRegex(UserError, "already passed"):
            wizard.write_card()

    def test_add_without_a_reservation_is_refused(self):
        wizard = (
            self.env["rfid_pms_base.card_encode_wiz"]
            .with_context(active_id=self.room.id, current=True)
            .create(
                {
                    "card_number": "0001234588",
                    "booked_reservation_id": False,
                }
            )
        )

        with self.assertRaisesRegex(UserError, "Choose the reservation"):
            wizard.write_card()

    def test_add_offers_the_reservations_of_this_room_only(self):
        self._encode(self.other_room, number="0001234599")

        self.assertEqual(
            self._opens_the_form("current").offered_reservation_ids._origin,
            self.guest.parent_id | self.following.parent_id,
        )

    def _opens_the_form(self, mode):
        return (
            self.env["rfid_pms_base.card_encode_wiz"]
            .with_user(self.receptionist)
            .with_context(active_id=self.room.id, **{mode: True})
            .new({})
        )

    def test_the_next_day_add_still_offers_the_days_of_the_stay(self):
        with freeze_time(self._day(1)):
            form = self._opens_the_form("current")

            self.assertEqual(form.checkin_date, self.now)
            self.assertEqual(form.checkout_date, self._day(2))

    def test_new_does_not_offer_the_days_of_the_guest_who_is_in(self):
        """NEGATIVE: from now, until 09:00 on the next day."""
        with freeze_time(self._day(1)):
            form = self._opens_the_form("new")

            self.assertEqual(form.checkin_date, self._day(1))
            self.assertEqual(form.checkout_date.date(), self._day(2).date())
            self.assertEqual(form.checkout_date.hour, 9)

    def test_move_takes_only_who_is_in_the_room(self):
        self.env["rfid_pms_base.room_move_wiz"].with_user(
            self.receptionist
        ).with_context(active_id=self.room.id).create(
            {"room_to_id": self.other_room.id}
        ).move_customers()

        self.env.invalidate_all()
        moved = self.other_room.access_group_id.contact_ids.contact_id
        self.assertEqual(moved, self.guest)
        self.assertEqual(
            self.room.access_group_id.contact_ids.contact_id,
            self.following | self.maintenance,
        )


@tagged("post_install", "-at_install", "rfid_pms", "rfid_pms_card")
class TestTheCardOpensTheDoorOfTheRoom(_TheStayBefore):
    """The room has its own kind of lock; the card is made for it."""

    def _encoded_opens(self):
        for number in (THE_NEXT, NUMBER):
            self._encode(self.other_room, number=number)
            self.assertEqual(
                self._card(number).door_rel_ids.door_id, self.other_room.door_id
            )

    def _a_free_card(self):
        self._leaves(self._encode(self.room))

    def test_a_lock_for_another_type_of_cards(self):
        self._a_free_card()
        barcode = self.env.ref("hr_rfid.hr_rfid_card_type_barcode")
        self.other_room.door_id.card_type = barcode

        self._encoded_opens()

        self.assertEqual(self._card().card_type, barcode)

    def test_a_lock_that_keeps_its_own_list_of_cards(self):
        self._a_free_card()
        self.other_room.door_id.controller_id.external_db = True

        self._encoded_opens()

        self.assertFalse(self._card().cloud_card)

    def test_the_usual_lock(self):
        """NEGATIVE: the card stays as cards usually are."""
        self._a_free_card()

        self._encoded_opens()

        self.assertTrue(self._card().cloud_card)


@tagged("post_install", "-at_install", "rfid_pms", "rfid_pms_card")
class TestACardTheReceptionMayNotSee(_TheStayBefore):
    """A card with no company is hidden from the receptionist, not free."""

    def _card_of(self, **holder):
        card = self.env["hr.rfid.card"].create({"number": NUMBER, **holder})
        card.company_id = False
        self.env.invalidate_all()
        self.assertFalse(
            self.env["hr.rfid.card"]
            .with_user(self.receptionist)
            .search([("id", "=", card.id)]),
            "the starting point",
        )
        return card

    def test_the_card_of_an_employee_is_refused_by_name_only(self):
        employee = self.env["hr.employee"].create(
            {"name": "Night Guard", "work_email": "guard@example.com"}
        )
        self._card_of(employee_id=employee.id, card_reference="Badge 7")

        said = self._assert_refused(NUMBER, "Night Guard")

        self.assertNotIn("Badge 7", said)
        self.assertNotIn("example.com", said)

    def test_the_card_of_a_contact_is_refused(self):
        supplier = self.env["res.partner"].create({"name": "Laundry Driver"})
        self._card_of(contact_id=supplier.id)

        self._assert_refused("Laundry Driver")

    def test_a_free_one_goes_to_the_guest(self):
        """NEGATIVE: one card, not a second one with the same number."""
        supplier = self.env["res.partner"].create({"name": "Laundry Driver"})
        card = self._card_of(contact_id=supplier.id)
        card.active = False

        guest = self._encode(self.other_room)

        self.assertEqual(self._card(), card)
        self.assertEqual(card.contact_id, guest)
        self.assertEqual(card.company_id, self.other_room.company_id)


class _TheScreenOfTheReception(_TheStayBefore, HttpCase):
    _registry_readonly_enabled = False

    def _book_for_later_on_the_screen(self):
        """The next guest comes in two days; who is in is named, with the day."""
        guest = self._encode(self.room, number=THE_NEXT, end=5)
        guest.name = "Guest Still In"

        self.start_tour(
            "/odoo/action-rfid_pms_base.action_window_room",
            "rfid_pms_base_book_for_later",
            login="receptionist",
        )

        self.env.invalidate_all()
        following = self._card().contact_id
        self.assertTrue(following)
        comes = following.hr_rfid_access_group_ids.activate_on
        self.assertGreater(comes, self._day(1))
        self.assertEqual(guest.hr_rfid_access_group_ids.expiration, comes)
        self.assertTrue(self._card(THE_NEXT).active)

    def _a_second_card_for_later_on_the_screen(self):
        """Two guests come on day 2; somebody else is in the room until then."""
        self._encode(self.room, number=THE_NEXT, end=2)
        following = self._encode(self.room, number="0001234588", start=2, end=4)
        following.parent_id.name = "R-Comes-Later"

        self.start_tour(
            "/odoo/action-rfid_pms_base.action_window_room",
            "rfid_pms_base_add_to_a_later_reservation",
            login="receptionist",
        )

        self.env.invalidate_all()
        added = self._card().contact_id
        self.assertEqual(added.parent_id, following.parent_id)
        self.assertEqual(added.hr_rfid_access_group_ids.activate_on, self._day(2))
        self.assertEqual(added.hr_rfid_access_group_ids.expiration, self._day(4))


@tagged("post_install", "-at_install", "rfid_pms", "rfid_pms_tour")
class TestTheReceptionBooksForLater(_TheScreenOfTheReception):
    def test_whose_stay_became_shorter_is_on_the_screen(self):
        self._book_for_later_on_the_screen()

    def test_a_second_card_for_a_later_reservation(self):
        self._a_second_card_for_later_on_the_screen()


@tagged("post_install", "-at_install", "rfid_pms", "rfid_pms_tour")
class TestTheReceptionBooksForLaterOnAPhone(_TheScreenOfTheReception):
    browser_size = "375x667"
    touch_enabled = True

    def test_whose_stay_became_shorter_is_on_the_screen(self):
        self._book_for_later_on_the_screen()

    def test_a_second_card_for_a_later_reservation(self):
        self._a_second_card_for_later_on_the_screen()
