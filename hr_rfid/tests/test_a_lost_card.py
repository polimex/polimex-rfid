# Copyright 2026 Polimex Holding Ltd.
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
"""A person reports a lost card: it stops at once, and nothing but "Card Found"
lets it open a door again."""

from datetime import timedelta

from freezegun import freeze_time

from odoo import Command, fields
from odoo.exceptions import AccessError, UserError
from odoo.tests import Form, HttpCase, new_test_user, tagged
from odoo.tests.common import TransactionCase

from odoo.addons.hr_rfid.tests.hardware import one_door


class _TheOffice:
    @classmethod
    def _open_the_office(cls):
        cls.env["res.lang"]._activate_lang("en_US")
        cls.now = fields.Datetime.now()
        for role in ("officer", "viewer"):
            user = new_test_user(
                cls.env,
                login=f"lost_{role}",
                groups=f"base.group_user,hr.group_hr_user,hr_rfid.hr_rfid_group_{role}",
                lang="en_US",
                tz="UTC",
            )
            setattr(cls, role, user)
        cls.door = one_door(cls.env, "LostCard", 7183, 5)[0]
        group = cls.env["hr.rfid.access.group"].create({"name": "LostCard Hall"})
        group.add_doors(cls.door)
        cls.person = cls.env["res.partner"].create(
            {
                "name": "LostCard Visitor",
                "hr_rfid_access_group_ids": [
                    Command.create({"access_group_id": group.id})
                ],
            }
        )
        cls.card = cls._card("0718300001")

    @classmethod
    def _card(cls, number, **values):
        return cls.env["hr.rfid.card"].create(
            {"number": number, "contact_id": cls.person.id, **values}
        )

    def _in_days(self, days):
        with freeze_time(self.now + timedelta(days=days)):
            self.env["hr.rfid.card"]._update_cards()
        self.env.invalidate_all()

    def _assert_lost(self, card=None):
        card = card or self.card
        self.assertTrue(card.lost)
        self.assertFalse(card.active)
        self.assertFalse(card.door_rel_ids)

    def _assert_opens(self, card=None):
        card = card or self.card
        self.assertTrue(card.active)
        self.assertFalse(card.lost)
        self.assertFalse(card.stopped_by)
        self.assertEqual(card.door_ids, self.door)


@tagged("post_install", "-at_install", "rfid", "rfid_card", "rfid_lost_card")
class TestALostCard(_TheOffice, TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._open_the_office()

    def setUp(self):
        super().setUp()
        self._assert_opens()
        self.card.with_user(self.officer).action_report_lost()

    def test_it_stops_at_once_and_stays_off(self):
        self._assert_lost()

        self._in_days(1)

        self._assert_lost()

    def test_the_controller_is_told_to_forget_it(self):
        other = self._card("0718300006")
        before = self._orders()

        other.with_user(self.officer).action_report_lost()

        order = self._orders() - before
        self.assertEqual(order.controller_id, self.door.controller_id)
        self.assertEqual(order.card_number, other.internal_number)
        self.assertFalse(int(order.rights_data) & int(order.rights_mask))

    def _orders(self):
        return self.env["hr.rfid.command"].search([("cmd", "=", "D1")])

    def _still_off(self, card, why):
        self.assertFalse(card.active)
        self.assertFalse(card.lost)
        self.assertIn(why, "".join(card.message_ids.mapped("body")))

    def test_found_it_opens_the_doors_again(self):
        self.card.with_user(self.officer).action_found()

        self._assert_opens()

    def test_whatever_switches_cards_on_leaves_it_lost(self):
        self.card.write({"active": True})
        self._assert_lost()
        self.card.write({"active": True, "stopped_by": False})
        self._assert_lost()

        self.card.with_user(self.officer).action_found()
        self._assert_opens()

    def test_stopped_by_hand_before_it_was_lost_it_stays_stopped(self):
        other = self._card("0718300007")
        other.active = False

        other.with_user(self.officer).action_report_lost()
        other.with_user(self.officer).action_found()

        self._still_off(other, "it had been stopped before that")
        self.assertEqual(other.stopped_by, "hand")

    def test_stopped_for_good_while_lost_it_stays_stopped(self):
        """The reception ends the stay of a guest whose card is lost."""
        self.card.write({"active": False, "stopped_by": "hand"})
        self._assert_lost()

        self.card.with_user(self.officer).action_found()

        self._still_off(self.card, "it had been stopped before that")
        self.assertEqual(self.card.stopped_by, "hand")

    def test_switched_on_together_with_others_only_they_work(self):
        other = self._card("0718300002")
        other.active = False

        (self.card | other).write({"active": True, "card_reference": "Badge"})

        self._assert_opens(other)
        self._assert_lost()
        self.assertEqual(self.card.card_reference, "Badge")

    def test_new_dates_do_not_start_it(self):
        self.card.activate_on = self.now - timedelta(days=1)
        self.card.deactivate_on = self.now + timedelta(days=30)
        self._assert_lost()

        with Form(self.card.with_user(self.officer)) as form:
            form.activate_on = self.now - timedelta(days=2)
        self._assert_lost()

        with Form(self.card.with_user(self.officer)) as form:
            form.activate_on = self.now + timedelta(days=2)
        self._in_days(3)
        self._assert_lost()

    def test_a_restored_person_does_not_bring_it_back(self):
        self.person.active = False
        self.person.active = True

        self._assert_lost()

    def test_unarchived_from_the_list_it_says_what_to_do(self):
        with self.assertRaisesRegex(UserError, "Reported lost: 0718300001.*Card Found"):
            self.card.with_user(self.officer).action_unarchive()

        self._assert_lost()

    def test_a_card_stopped_with_its_person_is_reported_lost(self):
        other = self._card("0718300003")
        self.person.active = False
        self.assertEqual(other.stopped_by, "owner")

        other.with_user(self.officer).action_report_lost()
        self.person.active = True

        self._assert_lost(other)

    def test_found_while_its_person_is_archived_it_waits_for_the_person(self):
        self.person.active = False

        self.card.with_user(self.officer).action_found()

        self._still_off(self.card, "its owner is archived")
        self.person.active = True
        self._assert_opens()

    def test_found_before_its_start_it_waits_for_the_start(self):
        self.card.activate_on = self.now + timedelta(days=2)

        self.card.with_user(self.officer).action_found()

        self._still_off(self.card, "it starts by itself on its start date")
        self._in_days(1)
        self.assertFalse(self.card.active)
        self._in_days(3)
        self.assertTrue(self.card.active)

    def test_found_after_its_end_it_stays_off(self):
        self.card.deactivate_on = self.now - timedelta(hours=1)

        self.card.with_user(self.officer).action_found()

        self._still_off(self.card, "Give it a new end date")
        self._in_days(1)
        self.assertFalse(self.card.active)

    def test_found_does_nothing_to_a_card_stopped_by_hand(self):
        other = self._card("0718300004")
        other.active = False

        other.with_user(self.officer).action_found()

        self.assertFalse(other.active)
        self.assertEqual(other.stopped_by, "hand")

    def test_who_only_looks_at_cards_reports_nothing(self):
        other = self._card("0718300005")

        with self.assertRaises(AccessError):
            other.with_user(self.viewer).action_report_lost()
        with self.assertRaises(AccessError):
            self.card.with_user(self.viewer).action_found()

        self._assert_opens(other)
        self._assert_lost()

    def test_it_is_not_given_out_by_its_number(self):
        with self.assertRaisesRegex(UserError, "0718300001 was reported lost"):
            self.env["hr.rfid.card"]._with_number("0718300001", self.env.company)

    def test_an_outside_system_does_not_give_it_to_somebody_else(self):
        for delete_the_old_one in (True, False):
            with self.assertRaises(UserError) as refused:
                self.env["res.partner"].generate_partner(
                    "LostCard Next",
                    card_number="0718300001",
                    unlink_card_if_exsist=delete_the_old_one,
                )
            self.assertIn("was reported lost", str(refused.exception))

        self._assert_lost()
        self.assertEqual(self.card.contact_id, self.person)


@tagged("post_install", "-at_install", "rfid", "rfid_tour", "rfid_lost_card")
class TestALostCardOnTheScreen(_TheOffice, HttpCase):
    _registry_readonly_enabled = False

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._open_the_office()

    def _tour(self, name):
        self.start_tour(
            f"/odoo/action-hr_rfid.hr_rfid_card_action/{self.card.id}",
            name,
            login="lost_officer",
        )
        self.env.invalidate_all()

    def test_reported_lost_and_found_again(self):
        self._tour("hr_rfid_report_lost_tour")
        self._assert_lost()

        self._tour("hr_rfid_card_found_tour")
        self._assert_opens()
