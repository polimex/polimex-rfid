# Copyright 2026 Polimex Holding Ltd.
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
"""The reception encodes a card that has been in use before.

The card of a guest who has left goes to the next guest and keeps its history.
Until 25.12.2026 any card with that number that was archived or belonged to a
contact was deleted without a question - also the one of a guest still in.
"""

from datetime import timedelta

from freezegun import freeze_time

from odoo import fields
from odoo.exceptions import UserError
from odoo.tests import HttpCase
from odoo.tests.common import TransactionCase, new_test_user, tagged

from odoo.addons.hr_rfid.tests.hardware import one_door

NUMBER = "0001234567"


class _TheReception(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env.ref("base.lang_en").active = True
        cls.env = cls.env(context=dict(cls.env.context, lang="en_US"))
        cls.now = fields.Datetime.now()
        cls.receptionist = new_test_user(
            cls.env,
            login="receptionist",
            password="receptionist",
            groups="rfid_pms_base.group_card_user,hr_rfid.hr_rfid_group_officer,"
            "base.group_partner_manager",
            lang="en_US",
        )
        cls.room = cls._make_room("Room T-101", 40101)
        cls.other_room = cls._make_room("Room 102", 40102)

    @classmethod
    def _make_room(cls, name, number):
        door, reader_in, _reader_out = one_door(
            cls.env, name, number % 10000, number % 100
        )
        group = cls.env["hr.rfid.access.group"].create({"name": f"{name} guests"})
        group.add_doors(door)
        return cls.env["rfid_pms_base.room"].create(
            {
                "name": name,
                "number": number,
                "access_group_id": group.id,
                "door_id": door.id,
            }
        )

    def _encode(self, room, number=NUMBER, mode="new", start=0, end=2):
        """What the "New" and "Add" buttons of the room do; days from now."""
        before = room.access_group_id.all_contact_ids.contact_id
        wizard = (
            self.env["rfid_pms_base.card_encode_wiz"]
            .with_user(self.receptionist)
            .with_context(active_id=room.id, **{mode: True})
            .create(
                {
                    "card_number": number,
                    "checkin_date": self.now + timedelta(days=start),
                    "checkout_date": self.now + timedelta(days=end),
                }
            )
        )
        # What the screen shows after the button.
        self.answer = wizard.write_card()
        self.env.invalidate_all()
        guest = room.access_group_id.all_contact_ids.contact_id - before
        self.assertEqual(len(guest), 1)
        return guest

    def _leaves(self, guest):
        """The reservation is over: the check-out was yesterday."""
        stay = {
            "activate_on": self.now - timedelta(days=3),
        }
        guest.hr_rfid_access_group_ids.write(
            {**stay, "expiration": self.now - timedelta(days=1)}
        )
        guest.hr_rfid_card_ids.write(
            {**stay, "deactivate_on": self.now - timedelta(days=1)}
        )
        self.env["hr.rfid.card"].do_cron_jobs()

    def _card(self, number=NUMBER):
        return (
            self.env["hr.rfid.card"]
            .with_context(active_test=False)
            .search([("number", "=", number)])
        )

    def _passage(self, card):
        return self.env["hr.rfid.event.user"].create(
            {
                "ctrl_addr": 1,
                "door_id": self.room.door_id.id,
                "reader_id": self.room.door_id.reader_ids[:1].id,
                "card_id": card.id,
                "contact_id": card.contact_id.id,
                "employee_id": card.employee_id.id,
                "event_time": self.now - timedelta(days=2),
                "event_action": "1",
            }
        )

    def _assert_refused(self, *words, **encode):
        card = self._card(encode.get("number", NUMBER))
        holder, active = card.get_owner(), card.active
        with self.assertRaises(UserError) as refused:
            self._encode(self.other_room, **encode)
        for word in words:
            self.assertIn(word, str(refused.exception))
        self.assertEqual(card.exists().get_owner(), holder)
        self.assertEqual(card.active, active)
        return str(refused.exception)


@tagged("post_install", "-at_install", "rfid_pms", "rfid_pms_card")
class TestARoomCardIsNotTakenFromItsHolder(_TheReception):
    def test_the_card_of_a_guest_who_left_goes_to_the_next(self):
        old = self._encode(self.room)
        card = self._card()
        passage = self._passage(card)
        self._leaves(old)
        self.assertFalse(card.active)

        guest = self._encode(self.other_room)

        self.assertEqual(self._card(), card)
        self.assertEqual(card.contact_id, guest)
        self.assertTrue(card.active)
        self.assertEqual(card.deactivate_on, self.now + timedelta(days=2))
        self.assertEqual(card.door_rel_ids.door_id, self.other_room.door_id)
        self.assertEqual(passage.card_id, card)
        self.assertEqual(passage.contact_id, old)

    def test_the_guest_left_a_moment_ago(self):
        """The scheduler has not switched the card off yet."""
        old = self._encode(self.room)
        card = self._card()
        over = {"activate_on": self.now - timedelta(days=1)}
        old.hr_rfid_access_group_ids.write(
            {**over, "expiration": self.now - timedelta(seconds=5)}
        )
        card.write({**over, "deactivate_on": self.now - timedelta(seconds=5)})
        self.assertTrue(card.active)

        guest = self._encode(self.other_room)

        self.assertEqual(card.contact_id, guest)

    def test_a_stay_ended_early_frees_the_card(self):
        """The access of the room was taken back; the card has days left."""
        old = self._encode(self.room)
        old.hr_rfid_access_group_ids.expiration = self.now - timedelta(minutes=1)
        self.assertTrue(self._card().active)

        guest = self._encode(self.other_room)

        self.assertEqual(self._card().contact_id, guest)

    def test_a_card_switched_off_by_hand_is_free(self):
        self._encode(self.room)
        self._card().active = False

        guest = self._encode(self.other_room)

        self.assertEqual(self._card().contact_id, guest)
        self.assertTrue(self._card().active)

    def test_a_lost_card_is_not_encoded(self):
        """NEGATIVE: whoever found it would enter the room of the next guest."""
        guest = self._encode(self.room)
        self._card().action_report_lost()

        with self.assertRaisesRegex(UserError, "was reported lost"):
            self._encode(self.other_room)

        self.assertFalse(self._card().active)
        self.assertEqual(self._card().contact_id, guest)

    def _assert_opens_from_tomorrow(self):
        card = self._card()
        self.assertFalse(card.door_rel_ids)
        with freeze_time(self.now + timedelta(days=1, minutes=2)):
            self.env["hr.rfid.card"].do_cron_jobs()
            self.assertEqual(card.door_rel_ids.door_id, self.other_room.door_id)

    def test_a_used_card_for_a_later_stay_opens_on_its_day(self):
        self._leaves(self._encode(self.room))

        self._encode(self.other_room, start=1, end=3)

        self._assert_opens_from_tomorrow()

    def test_a_stopped_card_for_a_later_stay_opens_on_its_day(self):
        self._encode(self.room)
        self._card().active = False
        self.assertEqual(self._card().stopped_by, "hand")

        self._encode(self.other_room, start=1, end=3)

        self._assert_opens_from_tomorrow()

    def test_a_new_card_for_a_later_stay_opens_on_its_day(self):
        """Until 25.12.2026 it stayed shut: it was never switched on."""
        self._encode(self.other_room, start=1, end=3)

        self._assert_opens_from_tomorrow()

    def test_a_card_whose_period_is_over_is_free(self):
        """A supplier's card that ran out: their other access has another card."""
        supplier = self.env["res.partner"].create({"name": "Laundry Driver"})
        self.env["hr.rfid.access.group.contact.rel"].create(
            {
                "access_group_id": self.env["hr.rfid.access.group"]
                .create({"name": "Back door"})
                .id,
                "contact_id": supplier.id,
            }
        )
        self.env["hr.rfid.card"].create(
            {
                "number": NUMBER,
                "contact_id": supplier.id,
                "activate_on": self.now - timedelta(days=9),
                "deactivate_on": self.now - timedelta(days=1),
                "active": False,
            }
        )

        guest = self._encode(self.other_room)

        self.assertEqual(self._card().contact_id, guest)

    def test_a_card_that_is_off_with_no_end_and_no_access_is_free(self):
        """Switched off before the system noted by whom."""
        supplier = self.env["res.partner"].create({"name": "Laundry Driver"})
        self.env["hr.rfid.card"].create(
            {
                "number": NUMBER,
                "contact_id": supplier.id,
                "activate_on": self.now - timedelta(days=9),
                "active": False,
            }
        )

        guest = self._encode(self.other_room)

        self.assertEqual(self._card().contact_id, guest)

    def test_the_card_of_a_guest_who_is_in_is_refused(self):
        """NEGATIVE: and the message says who has it and what to do."""
        guest = self._encode(self.room)

        self._assert_refused(NUMBER, guest.name, "another card", "Active")

    def test_a_guest_who_arrives_later_keeps_the_card(self):
        """NEGATIVE: the card waits for them."""
        guest = self._encode(self.room, start=1, end=3)

        self._assert_refused(guest.name)

    def test_a_guest_whose_stay_was_prolonged_keeps_the_card(self):
        """NEGATIVE: the card ran out, the access to the room did not."""
        guest = self._encode(self.room)
        self._card().write(
            {
                "activate_on": self.now - timedelta(days=2),
                "deactivate_on": self.now - timedelta(days=1),
            }
        )
        self.env["hr.rfid.card"].do_cron_jobs()

        self._assert_refused(guest.name)

    def test_added_twice_to_one_reservation_it_is_refused(self):
        """NEGATIVE: the second guest of the room needs a second card."""
        first = self._encode(self.room)

        with self.assertRaises(UserError) as refused:
            self._encode(self.room, mode="current")

        self.assertIn(first.name, str(refused.exception))

    def test_the_card_of_an_employee_is_refused(self):
        """NEGATIVE: also one that is off - the till does the same."""
        employee = self.env["hr.employee"].create({"name": "Night Guard"})
        card = self.env["hr.rfid.card"].create(
            {"number": NUMBER, "employee_id": employee.id}
        )

        self._assert_refused(NUMBER, "Night Guard", "another card")
        card.active = False
        self._assert_refused("Night Guard")

    def test_the_card_of_a_contact_is_refused(self):
        """NEGATIVE: a supplier's card, with an end date and without."""
        supplier = self.env["res.partner"].create({"name": "Laundry Driver"})
        card = self.env["hr.rfid.card"].create(
            {"number": NUMBER, "contact_id": supplier.id}
        )

        self._assert_refused("Laundry Driver")
        card.deactivate_on = self.now + timedelta(days=30)
        self._assert_refused("Laundry Driver")

    def test_the_card_of_a_guest_with_other_access_is_refused(self):
        """NEGATIVE: the stay ended early, the parking is paid until the end."""
        guest = self._encode(self.room)
        guest.hr_rfid_access_group_ids.expiration = self.now - timedelta(minutes=1)
        parking = self.env["hr.rfid.access.group"].create({"name": "Parking"})
        self.env["hr.rfid.access.group.contact.rel"].create(
            {"access_group_id": parking.id, "contact_id": guest.id}
        )

        self._assert_refused(guest.name)

    def test_a_card_made_ready_for_a_contact_is_refused(self):
        """NEGATIVE: off until Monday it is not a card nobody needs."""
        supplier = self.env["res.partner"].create({"name": "Laundry Driver"})
        for start, end in ((2, 30), (-0.0002, 30), (-0.0002, None)):
            group = self.env["hr.rfid.access.group"].create({"name": "Back door"})
            access = self.env["hr.rfid.access.group.contact.rel"].create(
                {
                    "access_group_id": group.id,
                    "contact_id": supplier.id,
                    "activate_on": self.now + timedelta(days=start),
                }
            )
            with freeze_time(self.now + timedelta(days=start, hours=-1)):
                card = self.env["hr.rfid.card"].create(
                    {
                        "number": NUMBER,
                        "contact_id": supplier.id,
                        "activate_on": self.now + timedelta(days=start),
                        "deactivate_on": end and self.now + timedelta(days=end),
                        "active": False,
                    }
                )

            self._assert_refused("Laundry Driver")
            card.unlink()
            access.unlink()

    def test_another_company_uses_the_same_number(self):
        """NEGATIVE: their card is left as it is, and the room gets its own."""
        other = self.env["res.company"].create({"name": "Another Hotel"})
        theirs = self.env["hr.rfid.card"].create(
            {
                "number": NUMBER,
                "company_id": other.id,
                "contact_id": self.env["res.partner"]
                .create({"name": "Their Guest"})
                .id,
            }
        )
        self.receptionist.company_ids |= other

        guest = self._encode(self.room)

        self.assertEqual(theirs.contact_id.name, "Their Guest")
        self.assertEqual(guest.hr_rfid_card_ids.number, NUMBER)
        self.assertEqual(guest.hr_rfid_card_ids.company_id, self.room.company_id)

    def test_a_new_card_is_made_for_a_new_number(self):
        guest = self._encode(self.room)

        self.assertEqual(guest.hr_rfid_card_ids.number, NUMBER)
        self.assertEqual(guest.hr_rfid_card_ids.door_rel_ids.door_id, self.room.door_id)


@tagged("post_install", "-at_install", "rfid_pms", "rfid_pms_card")
class TestANewReservationInTheSameRoom(_TheReception):
    """ "New" ends the stay in this room; the cards change hands."""

    def test_the_same_card_goes_to_the_next_guest_of_the_room(self):
        self._encode(self.room)
        card = self._card()
        passage = self._passage(card)

        guest = self._encode(self.room)

        self.assertEqual(self._card(), card)
        self.assertEqual(card.contact_id, guest)
        self.assertTrue(card.active)
        self.assertEqual(passage.card_id, card)

    def test_the_other_card_of_the_old_guest_stops_and_keeps_its_history(self):
        old = self._encode(self.room, number="0001234568")
        card = self._card("0001234568")
        passage = self._passage(card)

        self._encode(self.room)

        self.assertFalse(card.active)
        self.assertFalse(card.door_rel_ids)
        self.assertEqual(card.contact_id, old)
        self.assertEqual(passage.card_id, card)
        self.assertFalse(old.hr_rfid_access_group_ids)
        guest = self._encode(self.other_room, number="0001234568")
        self.assertEqual(card.contact_id, guest)

    def test_somebody_who_opens_all_rooms_is_no_guest_of_this_one(self):
        """NEGATIVE: their group includes the room's; the card stays theirs."""
        everywhere = self.env["hr.rfid.access.group"].create(
            {
                "name": "All rooms",
                "inherited_ids": [(6, 0, self.room.access_group_id.ids)],
            }
        )
        cleaner = self.env["res.partner"].create({"name": "Cleaning Company"})
        access = self.env["hr.rfid.access.group.contact.rel"].create(
            {"access_group_id": everywhere.id, "contact_id": cleaner.id}
        )
        card = self.env["hr.rfid.card"].create(
            {"number": "0007654321", "contact_id": cleaner.id}
        )
        self.assertIn(cleaner, self.room.all_contact_ids.contact_id)

        self._encode(self.room)

        self.assertTrue(card.exists().active)
        self.assertTrue(access.exists())
        self.assertIn(self.room.door_id, card.door_rel_ids.door_id)


class _TheScreenOfTheReception(_TheReception, HttpCase):
    _registry_readonly_enabled = False

    def _encode_on_the_screen(self):
        """A number in use is refused by name; the card of who left goes on."""
        still_in = self._encode(self.other_room, number="0001234599")
        left = self._encode(self.room)
        self._leaves(left)
        left.hr_rfid_access_group_ids.unlink()
        card = self._card()
        card.contact_id = left
        still_in.name = "Guest Still In"

        self.start_tour(
            "/odoo/action-rfid_pms_base.action_window_room",
            "rfid_pms_base_encode_a_used_card",
            login="receptionist",
        )

        self.env.invalidate_all()
        guest = self.room.all_contact_ids.contact_id
        self.assertEqual(len(guest), 1)
        self.assertEqual(card.contact_id, guest)
        self.assertEqual(still_in.hr_rfid_card_ids.number, "0001234599")


@tagged("post_install", "-at_install", "rfid_pms", "rfid_pms_tour")
class TestTheReceptionEncodesAUsedCard(_TheScreenOfTheReception):
    def test_the_card_in_use_is_refused_and_the_free_one_encoded(self):
        self._encode_on_the_screen()


@tagged("post_install", "-at_install", "rfid_pms", "rfid_pms_tour")
class TestTheReceptionEncodesAUsedCardOnAPhone(_TheScreenOfTheReception):
    browser_size = "375x667"
    touch_enabled = True

    def test_the_card_in_use_is_refused_and_the_free_one_encoded(self):
        self._encode_on_the_screen()
