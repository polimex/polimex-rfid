# Copyright 2026 Polimex Holding Ltd.
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
from odoo.exceptions import AccessError
from odoo.tests.common import TransactionCase, new_test_user, tagged


@tagged("post_install", "-at_install", "rfid_pms")
class TestRfidPmsRoom(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env.company
        cls.access_group = cls.env["hr.rfid.access.group"].create({
            "name": "PMS-AG-Test",
            "company_id": cls.company.id,
        })
        cls.webstack = cls.env["hr.rfid.webstack"].create({
            "name": "PMS Test Stack",
            "serial": "PMS001",
            "company_id": cls.company.id,
            "available": "a",
            "tz": "Europe/Sofia",
            "active": True,
        })
        cls.controller = cls.env["hr.rfid.ctrl"].create({
            "name": "PMS Ctrl",
            "ctrl_id": 1,
            "webstack_id": cls.webstack.id,
        })
        cls._door_counter = 0

    @classmethod
    def _next_door(cls, label):
        cls._door_counter += 1
        return cls.env["hr.rfid.door"].create({
            "name": f"Door for {label}",
            "number": cls._door_counter,
            "controller_id": cls.controller.id,
            "company_id": cls.company.id,
        })

    def _make_room(self, name, number, group="Ungrouped"):
        door = self._next_door(name)
        return self.env["rfid_pms_base.room"].create({
            "name": name,
            "number": number,
            "group": group,
            "company_id": self.company.id,
            "access_group_id": self.access_group.id,
            "door_id": door.id,
        })

    def test_create_room(self):
        room = self._make_room("Suite 1101", 1101)
        self.assertEqual(room.name, "Suite 1101")
        self.assertEqual(room.number, 1101)
        self.assertEqual(room.access_group_id, self.access_group)

    def test_room_default_group_value(self):
        door = self._next_door("Standalone")
        room = self.env["rfid_pms_base.room"].create({
            "name": "Standalone",
            "number": 200,
            "company_id": self.company.id,
            "access_group_id": self.access_group.id,
            "door_id": door.id,
        })
        self.assertEqual(room.group, "Ungrouped")

    def test_room_number_must_be_globally_unique(self):
        from odoo.tools import mute_logger
        self._make_room("Room A", 300, group="Floor 3")
        with mute_logger("odoo.sql_db"):
            with self.assertRaises(Exception):
                self._make_room("Room B", 300, group="Floor 4")

    def test_room_number_must_be_within_range(self):
        from odoo.exceptions import ValidationError
        with self.assertRaises(ValidationError):
            self._make_room("Out of range", 70000)

    def test_reservation_is_empty_when_no_contacts(self):
        room = self._make_room("Empty", 500)
        self.assertFalse(room.reservation,
                         "A room with no AG contacts must report no reservation")

    def test_room_move_wiz_lists_only_free_rooms(self):
        # `reservation` is a non-stored compute, so the helper must
        # materialise the free-room set instead of putting it in the domain.
        room_from = self._make_room("Source", 600)
        free_room = self._make_room("Free Target", 601)
        self.assertFalse(room_from.reservation)
        self.assertFalse(free_room.reservation)

        wiz_record = self.env["rfid_pms_base.room_move_wiz"].with_context(
            active_id=room_from.id,
        ).new()
        domain = wiz_record._get_free_room_domain()
        self.assertEqual(len(domain), 1)
        field, op, candidates = domain[0]
        self.assertEqual(field, "id")
        self.assertEqual(op, "in")
        self.assertIn(free_room.id, candidates)
        self.assertNotIn(room_from.id, candidates,
                         "Source room must be excluded from the target choices")

    def test_room_move_wiz_default_room_from(self):
        room = self._make_room("Active", 700)
        target = self._make_room("Idle", 701)
        wiz = self.env["rfid_pms_base.room_move_wiz"].with_context(
            active_id=room.id,
        ).create({"room_to_id": target.id})
        wiz.invalidate_recordset()
        self.assertEqual(wiz.room_from_id, room)

    def test_compute_temperature_returns_stub_values(self):
        # Placeholder until a BMS sensor module supplies live data.
        room = self._make_room("Sensor stub", 800)
        self.assertEqual(room.last_temperature, 21.5)
        self.assertEqual(room.last_humidity, 45.7)
        self.assertEqual(room.last_occupancy, "1")

    def test_compute_last_insert_name_unknown_when_no_event(self):
        room = self._make_room("Quiet", 900)
        self.assertEqual(room.last_insert_name, "Unknown")

    def test_last_insert_name_is_of_the_card_inside(self):
        room = self._make_room("Two cards", 950)
        reader = self.env["hr.rfid.reader"].create({
            "name": "Room reader",
            "number": 1,
            "reader_type": "0",
            "controller_id": self.controller.id,
            "door_ids": [(6, 0, room.door_id.ids)],
        })
        first, second = self.env["res.partner"].create(
            [{"name": "First Guest"}, {"name": "Second Guest"}])

        def happens(minute, action, guest):
            self.env["hr.rfid.event.user"].create({
                "ctrl_addr": self.controller.ctrl_id,
                "door_id": room.door_id.id,
                "reader_id": reader.id,
                "contact_id": guest.id,
                "event_time": "2026-12-01 10:%02d:00" % minute,
                "event_action": action,
            })
            room.invalidate_recordset(["last_insert_name"])

        happens(1, "7", first)
        self.assertEqual(room.last_insert_name, "First Guest")
        happens(2, "9", first)
        # A card nobody knows leaves no passage of a person.
        self.assertEqual(room.last_insert_name, "Unknown")
        happens(3, "8", second)
        self.assertEqual(room.last_insert_name, "Second Guest")

    def test_the_buttons_are_shown_only_where_the_controller_has_them(self):
        room = self._make_room("Readers only", 960)
        self.assertTrue(room.has_hotel_buttons)
        self.controller.hw_version = "10"
        self.assertFalse(room.has_hotel_buttons)
        room.with_context(btn="dnd").toggle_hotel()
        self.env.invalidate_all()
        self.assertFalse(room.hb_dnd)

    def test_a_door_without_a_controller_has_no_buttons(self):
        """A camera or a barcode reader opens it: pressing them was an error."""
        room = self._make_room("Camera room", 961)
        room.door_id.controller_id = False
        self.assertFalse(room.has_hotel_buttons)
        for button in ("dnd", "clean"):
            room.with_context(btn=button).toggle_hotel()
        self.env.invalidate_all()
        self.assertFalse(room.hb_dnd)
        self.assertFalse(room.hb_clean)

    def test_toggle_hotel_dnd_flips_door_flag(self):
        room = self._make_room("DND test", 1000)
        self.assertFalse(room.hb_dnd)
        room.with_context(btn="dnd").toggle_hotel()
        self.assertTrue(room.hb_dnd)
        room.with_context(btn="dnd").toggle_hotel()
        self.assertFalse(room.hb_dnd)

    def test_toggle_hotel_clean_flips_door_flag(self):
        room = self._make_room("Clean test", 1100)
        self.assertFalse(room.hb_clean)
        room.with_context(btn="clean").toggle_hotel()
        self.assertTrue(room.hb_clean)
        room.with_context(btn="clean").toggle_hotel()
        self.assertFalse(room.hb_clean)

    def _desk(self, login, *groups):
        return new_test_user(
            self.env, login, ",".join(["rfid_pms_base.group_card_user", *groups])
        )

    def test_the_reception_switches_the_hotel_buttons(self):
        """The buttons on the room are the work of the reception: no right to
        open the doors is asked for them there, and none is given with them."""
        room = self._make_room("Reception", 960)
        desk = self._desk("pms_desk", "hr_rfid.hr_rfid_group_officer")
        self.assertFalse(desk.has_group("hr_rfid.hr_rfid_view_door_open_close"))
        for button, field in (("dnd", "hb_dnd"), ("clean", "hb_clean")):
            with self.subTest(button=button):
                as_desk = room.with_user(desk).with_context(btn=button)
                as_desk.toggle_hotel()
                self.assertTrue(room[field])
                as_desk.toggle_hotel()
                self.assertFalse(room[field])

    def test_who_may_not_change_the_controller_switches_no_button(self):
        room = self._make_room("Watched", 963)
        for label, role in (("none", ()), ("view", ("hr_rfid.hr_rfid_group_viewer",))):
            desk = self._desk(f"pms_desk_{label}", *role)
            with self.subTest(role=label), self.assertRaises(AccessError):
                room.with_user(desk).with_context(btn="dnd").toggle_hotel()

    def test_who_does_not_see_the_room_switches_nothing_in_it(self):
        room = self._make_room("Closed", 961)
        guard = new_test_user(
            self.env, "pms_guard", "base.group_user,hr_rfid.hr_rfid_group_officer"
        )
        with self.assertRaises(AccessError):
            room.with_user(guard).with_context(btn="dnd").toggle_hotel()

    def test_the_door_itself_asks_the_right_to_open(self):
        """Writing the button on the door is a command to its controller."""
        room = self._make_room("Direct", 962)
        officer = self._desk("pms_officer", "hr_rfid.hr_rfid_group_officer")
        for field in ("hb_dnd", "hb_clean"):
            with self.subTest(field=field), self.assertRaises(AccessError) as caught:
                room.door_id.with_user(officer).write({field: True})
            self.assertIn("may not send this command", str(caught.exception))
        officer.group_ids += self.env.ref("hr_rfid.hr_rfid_view_door_open_close")
        room.door_id.with_user(officer).write({"hb_dnd": True})
        self.assertTrue(room.hb_dnd)

    def test_toggle_hotel_unknown_btn_is_noop(self):
        # Defensive: an unrecognised btn must not raise.
        room = self._make_room("Noop test", 1200)
        room.with_context(btn="bogus").toggle_hotel()
        self.assertFalse(room.hb_dnd)
        self.assertFalse(room.hb_clean)

    def test_user_events_act_returns_action_for_door(self):
        room = self._make_room("Events", 1300)
        action = room.user_events_act()
        self.assertIsInstance(action, dict)
        self.assertEqual(action.get("type"), "ir.actions.act_window")
        self.assertEqual(action.get("res_model"), "hr.rfid.event.user")
