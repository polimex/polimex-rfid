# Copyright 2027 Polimex Holding Ltd.
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
"""The windows of the reception open, and a guest is moved to a free room."""

from ast import literal_eval

from odoo.tests.common import Form, TransactionCase, tagged


@tagged("post_install", "-at_install", "rfid", "rfid_hotel")
class TestTheReceptionMovesAGuest(TransactionCase):
    def setUp(self):
        super().setUp()
        webstack = self.env["hr.rfid.webstack"].create(
            {
                "name": "Hotel",
                "serial": "234599",
                "company_id": self.env.company.id,
                "available": "a",
                "tz": "Europe/Sofia",
            }
        )
        self.ctrl = self.env["hr.rfid.ctrl"].create(
            {
                "name": "Hotel floor",
                "ctrl_id": 7,
                "webstack_id": webstack.id,
                "hw_version": "10",
                "serial_number": "6107",
                "sw_version": "741",
                "mode": 4,
                "readers": 4,
            }
        )
        self.left, self.taken, self.free = (
            self._room(number) for number in (101, 102, 103)
        )
        for room in (self.left, self.taken):
            reservation = self.env["res.partner"].create(
                {"name": "Reservation %s" % room.number}
            )
            guest = self.env["res.partner"].create(
                {"name": "Guest of %s" % room.number, "parent_id": reservation.id}
            )
            self.env["hr.rfid.access.group.contact.rel"].create(
                {"access_group_id": room.access_group_id.id, "contact_id": guest.id}
            )

    def _room(self, number):
        door = self.env["hr.rfid.door"].create(
            {
                "name": "Door %s" % number,
                "number": number - 100,
                "controller_id": self.ctrl.id,
                "card_type": self.env.ref("hr_rfid.hr_rfid_card_type_def").id,
            }
        )
        group = self.env["hr.rfid.access.group"].create({"name": "Room %s" % number})
        return self.env["rfid_pms_base.room"].create(
            {
                "name": "Room %s" % number,
                "number": number,
                "door_id": door.id,
                "access_group_id": group.id,
            }
        )

    def test_only_free_rooms_are_offered(self):
        wizard = self.env["rfid_pms_base.room_move_wiz"].with_context(
            active_id=self.left.id
        )
        domain = wizard.fields_get(["room_to_id"])["room_to_id"]["domain"]

        # The screen takes the filter as a list or written as text.
        offered = self.env["rfid_pms_base.room"].search(literal_eval(str(domain)))

        self.assertIn(self.free, offered)
        self.assertNotIn(self.taken, offered)
        self.assertNotIn(self.left, offered)

    def test_the_guest_gets_the_new_room(self):
        guest = self.left.all_contact_ids.contact_id
        with Form(
            self.env["rfid_pms_base.room_move_wiz"].with_context(active_id=self.left.id)
        ) as form:
            form.room_to_id = self.free
        form.save().move_customers()

        access = self.env["hr.rfid.access.group.contact.rel"].search(
            [("contact_id", "=", guest.id)]
        )
        self.assertEqual(access.access_group_id, self.free.access_group_id)

    def test_the_window_for_a_card_shows_what_its_button_needs(self):
        encode = self.env["rfid_pms_base.card_encode_wiz"]
        # A new reservation is for the room it was opened from, with its dates.
        new = Form(encode.with_context(active_id=self.free.id, new=True))
        self.assertEqual(new.room_id, self.free)
        new.card_number = "1234512345"
        new.checkin_date = new.checkin_date
        # Only reading a card: there is no room, and none is asked for.
        read = Form(encode)
        self.assertFalse(read.room_id)
        read.card_number = "1234512345"
        read.save()
