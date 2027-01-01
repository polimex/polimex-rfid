# Copyright 2026 Polimex Holding Ltd..
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
"""What the camera lets through is what Odoo says NOW: a new term, another
number, a plate moved to the black list, a card that stops and comes back."""

from datetime import timedelta

from freezegun import freeze_time

from odoo import fields
from odoo.tests.common import new_test_user, tagged

from .fake_camera import CameraCase


@tagged("post_install", "-at_install", "polimex_ip_cam", "ipcam_plates")
class TestTheListOnTheCameraFollowsOdoo(CameraCase):
    def setUp(self):
        super().setUp()
        self.now = fields.Datetime.now().replace(microsecond=0)
        self.week = self.now + timedelta(days=7)

    def _let_in(self, number="CB1001AA", camera=None, **vals):
        """A plate that is on the white list of the camera already."""
        with self._saved():
            card = self._card(number, **vals)
            rel = self._on_list(card, camera)
        self.assertIn(number, self.device.plates)
        self.device.asked.clear()
        return card, rel

    def test_a_shorter_term_reaches_the_camera(self):
        card, _rel = self._let_in(deactivate_on=self.week)
        tomorrow = self.now + timedelta(days=1)

        with self._saved():
            card.deactivate_on = tomorrow

        self.assertEqual(
            self.device.plates["CB1001AA"]["effectiveTime"],
            tomorrow.strftime("%Y-%m-%dT%H:%M:%S"),
        )

    def test_a_term_that_is_taken_away_reaches_the_camera(self):
        card, _rel = self._let_in(deactivate_on=self.week)

        with self._saved():
            card.deactivate_on = False

        self.assertEqual(
            self.device.plates["CB1001AA"]["effectiveTime"], "2099-12-31T23:59:59"
        )
        self.assertEqual(
            self.device.plates["CB1001AA"]["createTime"],
            "2000-01-01T00:00:00",
            "a start that has passed is no term",
        )

    def test_a_plate_with_only_an_end_is_not_let_in_for_ever(self):
        card, _rel = self._let_in(activate_on=False, deactivate_on=self.week)

        on_camera = self.device.plates["CB1001AA"]
        self.assertEqual(
            on_camera["effectiveTime"], self.week.strftime("%Y-%m-%dT%H:%M:%S")
        )
        # The start is a real moment in the past: when the card was made.
        self.assertEqual(
            on_camera["createTime"], card.create_date.strftime("%Y-%m-%dT%H:%M:%S")
        )

    def test_a_plate_that_begins_later_is_not_let_in_today(self):
        with self._saved():
            self._on_list(self._card("CB1001AA", activate_on=self.week, active=True))

        self.assertEqual(
            self.device.plates["CB1001AA"]["createTime"],
            self.week.strftime("%Y-%m-%dT%H:%M:%S"),
        )

    def test_a_changed_number_takes_the_old_one_off(self):
        card, _rel = self._let_in()

        with self._saved():
            card.number = "CB2002BB"

        self.assertEqual(set(self.device.plates), {"CB2002BB"})

    def test_a_plate_moved_to_the_black_list_stops_opening(self):
        _card, rel = self._let_in()

        with self._saved():
            rel.list_category = "blacklist"

        self.assertEqual(self.device.plates["CB1001AA"]["listType"], "blockList")

    def test_a_row_given_to_another_plate_changes_both(self):
        _card, rel = self._let_in()
        other = self._card("CB2002BB")

        with self._saved():
            rel.card_id = other

        self.assertEqual(set(self.device.plates), {"CB2002BB"})

    def test_a_row_moved_to_another_camera_changes_both(self):
        _card, rel = self._let_in()
        second = self._new_camera("192.0.2.12")

        with self._saved():
            rel.camera_id = second

        self.assertFalse(self.device.plates)
        self.assertEqual(set(self.devices["192.0.2.12"].plates), {"CB1001AA"})

    def test_a_camera_is_told_only_what_changes_for_it_and_once(self):
        second = self._new_camera("192.0.2.12")
        card, _rel = self._let_in(deactivate_on=self.week)
        with self._saved():
            self._on_list(card, second)
        told = [len(self._commands(camera)) for camera in (self.camera, second)]

        with self._saved():
            card.write({"card_reference": "Blue car", "deactivate_on": self.week})
        self.assertEqual(
            [len(self._commands(camera)) for camera in (self.camera, second)], told
        )

        with self._saved():
            card.write({"deactivate_on": self.now + timedelta(days=2), "active": True})
        self.assertEqual(
            [len(self._commands(camera)) for camera in (self.camera, second)],
            [count + 1 for count in told],
        )

    def test_several_cards_changed_together_each_reach_the_camera(self):
        first, _rel = self._let_in()
        second, _rel = self._let_in("CB2002BB")

        with self._saved():
            (first + second).write({"deactivate_on": self.week})

        self.assertEqual(
            {record["effectiveTime"] for record in self.device.plates.values()},
            {self.week.strftime("%Y-%m-%dT%H:%M:%S")},
        )

    # Stops and comes back --------------------------------------------------

    def test_an_archived_card_stops_opening_and_a_restored_one_opens(self):
        card, _rel = self._let_in()

        with self._saved():
            card.action_archive()
        self.assertFalse(self.device.plates)

        with self._saved():
            card.action_unarchive()
        self.assertEqual(set(self.device.plates), {"CB1001AA"})

    def test_a_card_whose_term_ends_is_taken_off(self):
        card, _rel = self._let_in(deactivate_on=self.week)

        with freeze_time(self.week + timedelta(minutes=1)), self._saved():
            self.env["hr.rfid.card"]._update_cards()

        self.assertFalse(card.active)
        self.assertFalse(self.device.plates)

    def test_a_term_that_is_already_over_takes_the_plate_off_at_once(self):
        card, _rel = self._let_in(deactivate_on=self.week)

        with self._saved():
            card.deactivate_on = self.now - timedelta(seconds=1)

        self.assertFalse(self.device.plates)

    def test_a_stopped_card_put_on_the_white_list_does_not_open(self):
        card = self._card("CB1001AA")
        with self._saved():
            card.action_archive()
            self._on_list(card)

        self.assertFalse(self.device.plates)

    def test_through_the_door_the_card_stops_and_comes_back(self):
        """The plate is there because its holder may use the door, not because
        somebody put it on the list."""
        card = self._card("CB1001AA")
        with self._saved():
            self._access_to(self.camera)
        self.assertEqual(set(self.device.plates), {"CB1001AA"})

        with self._saved():
            card.action_archive()
        self.assertFalse(self.device.plates)
        self.assertFalse(self.camera.rfid_rel_ids, "it is still on the list in Odoo")

        with self._saved():
            card.action_unarchive()
        self.assertEqual(set(self.device.plates), {"CB1001AA"})

    def _refused_though_it_has_access(self):
        card = self._card("CB1001AA")
        with self._saved():
            access = self._access_to(self.camera)
            self.camera.rfid_rel_ids.list_category = "blacklist"
        self.assertEqual(self.device.plates["CB1001AA"]["listType"], "blockList")
        return card, access

    def test_a_refused_plate_stays_refused_when_its_card_stops_and_is_back(self):
        card, _access = self._refused_though_it_has_access()

        with self._saved():
            card.action_archive()
        self.assertEqual(self.device.plates["CB1001AA"]["listType"], "blockList")

        with self._saved():
            card.action_unarchive()
        self.assertEqual(self.device.plates["CB1001AA"]["listType"], "blockList")
        self.assertEqual(len(self.camera.rfid_rel_ids), 1, "one row says it all")

    def test_a_refused_plate_leaves_the_list_when_its_access_ends(self):
        """As it has always been: the row goes with the access, whichever list
        it is on."""
        _card, access = self._refused_though_it_has_access()

        with self._saved():
            access.unlink()

        self.assertFalse(self.camera.rfid_rel_ids)
        self.assertFalse(self.device.plates)

    def test_the_right_given_to_another_card_moves_the_plate(self):
        first = self._card("CB1001AA")
        with self._saved():
            self._access_to(self.camera)
        second = self._card("CB2002BB", contact_id=self._somebody_else().id)

        with self._saved():
            first.door_rel_ids.write({"card_id": second.id})

        self.assertEqual(set(self.device.plates), {"CB2002BB"})

    def test_a_right_saved_without_a_new_door_leaves_the_plate_alone(self):
        """Taking the plate off and putting it back would close the gate."""
        card = self._card("CB1001AA")
        with self._saved():
            self._access_to(self.camera)
        right = card.door_rel_ids
        row = self.camera.rfid_rel_ids
        self.device.asked.clear()

        with self._saved():
            right.write({"time_schedule_id": right.time_schedule_id.id})

        self.assertEqual(self.camera.rfid_rel_ids, row)
        self.assertFalse(self.device.asked)

    def _somebody_else(self):
        return self.env["res.partner"].create({"name": "Somebody Else"})

    def test_a_deleted_card_is_taken_off(self):
        card, _rel = self._let_in()

        with self._saved():
            card.unlink()

        self.assertFalse(self.device.plates)

    def test_the_officer_who_stops_a_card_stops_the_plate(self):
        """Who may stop a card need not know of the cameras."""
        card = self._card("CB1001AA")
        with self._saved():
            self._access_to(self.camera)
        officer = new_test_user(
            self.env,
            login="stops_cards",
            groups="hr_rfid.hr_rfid_group_officer",
            company_id=self.env.company.id,
        )
        self.assertFalse(self.env["cctv.camera"].with_user(officer).has_access("read"))

        with self._saved():
            card.with_user(officer).action_archive()
        self.assertFalse(self.device.plates)

        with self._saved():
            card.with_user(officer).action_unarchive()
        self.assertEqual(set(self.device.plates), {"CB1001AA"})

        with self._saved():
            card.with_user(officer).unlink()
        self.assertFalse(self.device.plates)

    # Two rows for one plate ------------------------------------------------

    def test_a_plate_on_both_lists_does_not_open(self):
        card, rel = self._let_in()
        with self._saved():
            black = self._on_list(card, category="blacklist")
        self.assertEqual(self.device.plates["CB1001AA"]["listType"], "blockList")

        with self._saved():
            rel.unlink()
        self.assertEqual(self.device.plates["CB1001AA"]["listType"], "blockList")

        with self._saved():
            self._on_list(card)
        self.assertEqual(self.device.plates["CB1001AA"]["listType"], "blockList")

        with self._saved():
            black.unlink()
        self.assertEqual(self.device.plates["CB1001AA"]["listType"], "allowList")

        with self._saved():
            self._on_list(card)
            card.sudo().camera_rel_ids[0].unlink()
        self.assertIn("CB1001AA", self.device.plates, "it is on the list still")

    def test_a_row_of_a_stopped_card_taken_away_frees_the_camera_of_it(self):
        """A plate left in the camera from before: taking the row away always
        takes the plate off, whatever Odoo thinks the camera holds."""
        card, rel = self._let_in()
        card.with_context(no_hardware_commands=True).action_archive()
        self._save()
        self.assertIn("CB1001AA", self.device.plates)

        with self._saved():
            rel.unlink()

        self.assertFalse(self.device.plates)

    # What must not go out --------------------------------------------------

    def test_nothing_is_sent_while_data_is_brought_over(self):
        card, rel = self._let_in()
        quiet = {"no_hardware_commands": True}

        with self._saved():
            card.with_context(**quiet).write(
                {"number": "CB2002BB", "deactivate_on": self.week}
            )
            rel.with_context(**quiet).list_category = "blacklist"
            card.with_context(**quiet).unlink()

        self.assertFalse(self.device.asked)

    def test_a_card_that_is_no_plate_is_not_sent(self):
        card = self.env["hr.rfid.card"].create(
            {
                "number": "0000012345",
                "contact_id": self.holder.id,
                "company_id": self.env.company.id,
            }
        )
        with self._saved():
            rel = self._on_list(card)
            self.assertFalse(self.camera._plates_to_hold())
            rel.list_category = "blacklist"
            rel.unlink()

        self.assertFalse(self.device.asked)

    def test_a_camera_of_another_make_is_not_sent_anything(self):
        self.camera.brand = "dahua"
        with self._saved():
            self._on_list(self._card("CB1001AA"))

        self.assertFalse(self._commands())

    # The older cameras -----------------------------------------------------

    def test_an_older_camera_takes_the_changed_plate(self):
        camera = self._new_camera("192.0.2.13", legacy=True)
        device = self.devices["192.0.2.13"]
        with self._saved():
            card = self._card("CB1001AA", activate_on=False, deactivate_on=self.week)
            rel = self._on_list(card, camera)
        self.assertEqual(
            device.plates["CB1001AA"]["endTime"], self.week.isoformat() + "Z"
        )
        self.assertEqual(device.asked, [("add", "CB1001AA")])

        with self._saved():
            rel.list_category = "blacklist"

        self.assertEqual(device.plates["CB1001AA"]["listType"], "1")

    def test_an_older_camera_is_sent_no_lonely_start(self):
        """Whether it takes a start without an end nobody knows; it gets the
        record it has always taken."""
        camera = self._new_camera("192.0.2.13", legacy=True)
        with self._saved():
            self._on_list(
                self._card("CB1001AA", activate_on=self.week, active=True), camera
            )

        self.assertEqual(
            self.devices["192.0.2.13"].plates["CB1001AA"]["startTime"],
            "0000-00-00T00:00:00Z",
        )
