"""A passage reported late does not make the day count twice.

A module sends its passages in batches, and not always in the order they
happened: somebody who badged in at one door and, seconds later, at the next
one may have the second entry recorded first. The first one then found no
stay that began before it and opened another, so one visit became two stays,
overlapping to the second, and the day was counted twice.

So a passage told late is read as if it had been told in time. What is
promised:

- one day told in any order gives the same stays;
- a day told after the next one is a stay of its own;
- a stay typed by hand is not moved, and a guessed end stays;
- a door of two attendance zones opens one stay, left through either; and a
  zone can be duplicated;
- passages reported in order are read as they always were.
"""

from datetime import timedelta
from itertools import permutations

from odoo import fields
from odoo.tests.common import TransactionCase, tagged


@tagged("post_install", "-at_install", "rfid_late_passage")
class TestALatePassageOpensNoSecondStay(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        env = cls.env
        company = env.ref("base.main_company")
        module = env["hr.rfid.webstack"].create(
            {
                "name": "Late Passage Module",
                "serial": "234736",
                "key": "A1B2",
                "hw_version": "10.3",
                "version": "1.35",
                "active": True,
                "tz": "Europe/Sofia",
                "company_id": company.id,
            }
        )
        ctrl = env["hr.rfid.ctrl"].create(
            {
                "name": "Late Passage Ctrl",
                "ctrl_id": 35,
                "serial_number": "7735",
                "webstack_id": module.id,
                "hw_version": "12",
                "sw_version": "030",
                "mode": 1,
                "inputs": 1,
                "outputs": 1,
                "readers": 2,
            }
        )
        cls.door = env["hr.rfid.door"].create(
            {"name": "Late Passage Door", "number": 1, "controller_id": ctrl.id}
        )
        cls.reader_in, cls.reader_out = [
            env["hr.rfid.reader"].create(
                {
                    "name": "R%s" % number,
                    "number": number,
                    "reader_type": kind,
                    "mode": "01",
                    "controller_id": ctrl.id,
                    "door_id": cls.door.id,
                }
            )
            for number, kind in ((1, "0"), (2, "1"))
        ]
        cls.back_door = env["hr.rfid.door"].create(
            {"name": "Back Door", "number": 2, "controller_id": ctrl.id}
        )
        cls.back_in, cls.back_out = [
            env["hr.rfid.reader"].create(
                {
                    "name": "R%s" % number,
                    "number": number,
                    "reader_type": kind,
                    "mode": "01",
                    "controller_id": ctrl.id,
                    "door_id": cls.back_door.id,
                }
            )
            for number, kind in ((3, "0"), (4, "1"))
        ]
        cls.employee = env["hr.employee"].create(
            {"name": "Late Reporter", "company_id": company.id}
        )
        cls.zone = env["hr.rfid.zone"].create(
            {
                "name": "Late Passage Zone",
                "company_id": company.id,
                "attendance": True,
                "permitted_employee_category_ids": False,
                "door_ids": [(4, cls.door.id)],
            }
        )
        cls.day = (fields.Datetime.now() - timedelta(days=3)).replace(
            hour=0, minute=0, second=0, microsecond=0
        )

    def _at(self, hour, day=0):
        """That hour of the day, to the second, as the controllers report it."""
        return self.day + timedelta(days=day, seconds=round(hour * 3600))

    def _pass(self, reader, moment):
        return self.env["hr.rfid.event.user"].create(
            {
                "employee_id": self.employee.id,
                "door_id": reader.door_id.id,
                "reader_id": reader.id,
                "ctrl_addr": 35,
                "event_time": moment,
                "event_action": "1",
            }
        )

    def _in(self, moment):
        return self._pass(self.reader_in, moment)

    def _out(self, moment):
        return self._pass(self.reader_out, moment)

    def _out_at_the_back(self, moment):
        return self._pass(self.back_out, moment)

    def _second_zone(self, doors):
        return self.zone.create(
            {
                "name": "Second Zone",
                "company_id": self.zone.company_id.id,
                "attendance": True,
                "door_ids": [(6, 0, doors.ids)],
            }
        )

    def _spans(self):
        stays = self.env["hr.attendance"].search(
            [("employee_id", "=", self.employee.id)], order="check_in"
        )
        return [(stay.check_in, stay.check_out) for stay in stays]

    def test_two_entries_seconds_apart_reported_backwards_are_one_stay(self):
        later = self._in(self._at(8.001))
        earlier = self._in(self._at(8))

        self.assertEqual(self._spans(), [(self._at(8), False)])
        self.assertEqual(earlier.in_or_out, "in")
        self.assertNotEqual(later.in_or_out, "in")

        self._out(self._at(17))
        self.assertEqual(self._spans(), [(self._at(8), self._at(17))])

    def test_the_earlier_entry_comes_after_the_exit(self):
        self._in(self._at(8.001))
        self._out(self._at(17))
        self._in(self._at(8))

        self.assertEqual(self._spans(), [(self._at(8), self._at(17))])

    def test_an_entry_inside_a_closed_stay_opens_nothing(self):
        self._in(self._at(8))
        self._out(self._at(17))
        self._in(self._at(9))

        self.assertEqual(self._spans(), [(self._at(8), self._at(17))])

    def test_a_morning_reported_after_the_afternoon_began(self):
        self._in(self._at(13))
        self._out(self._at(12))
        self._in(self._at(8))

        self.assertEqual(
            self._spans(), [(self._at(8), self._at(12)), (self._at(13), False)]
        )

    def test_an_entry_of_the_day_before_does_not_stretch_today(self):
        self._in(self._at(8, day=1))
        self._in(self._at(8))

        spans = self._spans()
        self.assertEqual(len(spans), 2)
        self.assertEqual(spans[1], (self._at(8, day=1), False))

    def test_a_stay_entered_by_hand_is_not_moved(self):
        self.env["hr.attendance"].create(
            {
                "employee_id": self.employee.id,
                "check_in": self._at(9),
                "check_out": self._at(17),
            }
        )
        self._in(self._at(8))

        self._in(self._at(8.5))

        self.assertIn((self._at(9), self._at(17)), self._spans())

    def test_a_door_of_two_attendance_zones_opens_one_stay(self):
        second = self._second_zone(self.door + self.back_door)
        self.assertEqual(len(second), 1, "asked for one zone, got the old one too")
        self._in(self._at(8))

        self.assertEqual(self._spans(), [(self._at(8), False)])

        self._out_at_the_back(self._at(17))
        self.assertEqual(self._spans(), [(self._at(8), self._at(17))])

    def test_passages_in_order_are_read_as_before(self):
        self._in(self._at(8))
        self._in(self._at(8.001))
        self._out(self._at(12))
        self._in(self._at(13))
        self._out(self._at(17))

        self.assertEqual(
            self._spans(),
            [(self._at(8), self._at(12)), (self._at(13), self._at(17))],
        )

    def test_a_zone_is_duplicated(self):
        twin = self.zone.copy({"name": "Twin Zone"})

        self.assertEqual(len(twin), 1)
        self.assertNotEqual(twin, self.zone)

    def test_a_whole_morning_reported_after_the_afternoon_began(self):
        """The morning's module was out of touch and tells its entry and exit in order."""
        self._in(self._at(13))
        self._in(self._at(8))
        self._out(self._at(12))
        self._out(self._at(17))

        self.assertEqual(
            self._spans(),
            [(self._at(8), self._at(12)), (self._at(13), self._at(17))],
        )

    def test_a_whole_morning_reported_after_the_day_ended(self):
        self._in(self._at(13))
        self._out(self._at(17))
        self._in(self._at(8))
        self._out(self._at(12))

        self.assertEqual(
            self._spans(),
            [(self._at(8), self._at(12)), (self._at(13), self._at(17))],
        )

    def test_the_stay_moves_to_the_zone_of_the_earlier_entry(self):
        """Through the front door and, seconds later, an inner one, told backwards."""
        inner = self._second_zone(self.back_door)
        self._pass(self.back_in, self._at(8.001))
        self._in(self._at(8))

        stay = self.env["hr.attendance"].search(
            [("employee_id", "=", self.employee.id)]
        )
        self.assertEqual(len(stay), 1)
        self.assertEqual(stay.in_zone_id, self.zone)
        self.assertNotEqual(stay.in_zone_id, inner)

    def test_the_guessed_end_of_a_stay_stays(self):
        """Nobody badged out and the stay was closed by a guess: a second entry of
        the same visit, told late, neither opens a stay nor moves that end."""
        self._in(self._at(8.001))
        self.env["hr.attendance"].search(
            [("employee_id", "=", self.employee.id)]
        ).with_context(from_event=True).check_out = self._at(15)
        self._in(self._at(8, day=1))

        self._in(self._at(8.002))
        self._in(self._at(8))

        self.assertEqual(
            self._spans(),
            [(self._at(8), self._at(15)), (self._at(8, day=1), False)],
        )

    def test_a_whole_day_reported_after_the_next_one(self):
        self._in(self._at(8, day=1))
        self._in(self._at(8))
        self._out(self._at(17))
        self._out(self._at(17, day=1))

        self.assertEqual(
            self._spans(),
            [
                (self._at(8), self._at(17)),
                (self._at(8, day=1), self._at(17, day=1)),
            ],
        )

    def test_a_break_reported_after_the_day_ended(self):
        self._in(self._at(8))
        self._out(self._at(17))
        self._out(self._at(12))
        self._in(self._at(13))

        self.assertEqual(
            self._spans(),
            [(self._at(8), self._at(12)), (self._at(13), self._at(17))],
        )

    def test_whatever_the_order_the_day_is_the_same(self):
        """One day, told in every order there is, also in zones that overwrite."""
        day = [
            (self._in, 8),
            (self._in, 8.001),
            (self._out, 12),
            (self._in, 13),
            (self._out, 17),
        ]
        for overwrite in (False, True):
            self.zone.write(
                {"overwrite_check_in": overwrite, "overwrite_check_out": overwrite}
            )
            for order in permutations(day):
                with self.subTest(
                    overwrite=overwrite, order=[hour for _tell, hour in order]
                ):
                    self.env["hr.rfid.event.user"].search(
                        [("employee_id", "=", self.employee.id)]
                    ).unlink()
                    self.env["hr.attendance"].search(
                        [("employee_id", "=", self.employee.id)]
                    ).unlink()
                    for tell, hour in order:
                        tell(self._at(hour))
                    self.assertEqual(
                        self._spans(),
                        [
                            (self._at(8), self._at(12)),
                            (self._at(13), self._at(17)),
                        ],
                    )

    def _stays(self):
        return self.env["hr.attendance"].search(
            [("employee_id", "=", self.employee.id)], order="check_in"
        )

    def _set(self, stay, **vals):
        """What a person or the automatic closing writes on a stay."""
        stay.with_context(no_validity_check=True).write(vals)

    def test_a_corrected_beginning_is_not_counted_again(self):
        self._in(self._at(8.01, day=1))
        self._out(self._at(17, day=1))
        self._set(self._stays(), check_in=self._at(7.75, day=1))

        self._in(self._at(8))
        self._out(self._at(17))

        self.assertEqual(
            self._spans(),
            [
                (self._at(8), self._at(17)),
                (self._at(7.75, day=1), self._at(17, day=1)),
            ],
        )

    def test_a_morning_before_a_stay_closed_by_a_guess(self):
        self._in(self._at(13))
        self._set(self._stays(), check_out=self._at(20))

        self._in(self._at(8))
        self._out(self._at(12))

        self.assertEqual(
            self._spans(),
            [(self._at(8), self._at(12)), (self._at(13), self._at(20))],
        )

    def test_two_stays_never_share_one_exit(self):
        self._in(self._at(10))
        self._in(self._at(18.5))
        self._out(self._at(20))

        self._in(self._at(6))

        self.assertEqual(
            self._spans(),
            [(self._at(6), False), (self._at(18.5), self._at(20))],
        )
        self.assertEqual(self._stays()[0].in_zone_id, self.zone)

    def test_the_exit_of_the_next_day_ends_no_stay_of_this_one(self):
        self._out(self._at(17, day=1))

        self._in(self._at(8))

        self.assertEqual(self._spans(), [(self._at(8), False)])

    def test_an_exit_through_a_zone_of_other_people_ends_nothing(self):
        """The back door counts only for another department."""
        category = self.env["hr.employee.category"].create({"name": "Late back door"})
        self.env["hr.rfid.zone"].create(
            {
                "name": "Late back zone",
                "company_id": self.zone.company_id.id,
                "attendance": True,
                "permitted_employee_category_ids": [(4, category.id)],
                "door_ids": [(4, self.door.id), (4, self.back_door.id)],
            }
        )
        self._in(self._at(8))
        self._out_at_the_back(self._at(12))
        self._out(self._at(17))

        self._in(self._at(7.9))

        self.assertEqual(self._spans(), [(self._at(7.9), self._at(17))])

    def test_an_end_moved_to_a_later_exit_stays_there(self):
        """Recalculating a zone that overwrites the check-out moves it so."""
        self.zone.overwrite_check_out = True
        self._in(self._at(8))
        self._out(self._at(12))
        self._out(self._at(17))
        self._set(self._stays(), check_out=self._at(17))

        self._in(self._at(9))

        self.assertEqual(self._spans(), [(self._at(8), self._at(17))])

    def test_the_last_exit_moves_the_end_when_the_zone_says_so(self):
        self.zone.overwrite_check_out = True
        self._in(self._at(8))
        self._out(self._at(12))
        self._out(self._at(12.5))
        last = self._out(self._at(17))

        self.assertEqual(self._spans(), [(self._at(8), self._at(17))])
        self.assertEqual(last.in_or_out, "out")

    def test_a_second_exit_moves_nothing_in_an_ordinary_zone(self):
        self._in(self._at(8))
        self._out(self._at(12))
        self._out(self._at(12.5))

        self.assertEqual(self._spans(), [(self._at(8), self._at(12))])

    def test_an_exit_much_later_moves_nothing(self):
        self.zone.overwrite_check_out = True
        self._in(self._at(8))
        self._out(self._at(12))
        late = self._out(self._at(20.5))

        self.assertEqual(self._spans(), [(self._at(8), self._at(12))])
        self.assertNotEqual(late.in_or_out, "out")

    def test_an_end_a_person_typed_is_not_moved(self):
        self.zone.overwrite_check_out = True
        self._in(self._at(8))
        self._out(self._at(12))
        self.env["hr.attendance"].search(
            [("employee_id", "=", self.employee.id)]
        ).check_out = self._at(12.25)
        self._out(self._at(12.5))

        self.assertEqual(self._spans(), [(self._at(8), self._at(12.25))])

    def test_a_stay_typed_after_the_badge_is_not_run_over(self):
        """Moving the badge stay over the typed one would count its hours twice."""
        self.zone.overwrite_check_out = True
        self._in(self._at(8))
        self._out(self._at(12))
        self.env["hr.attendance"].create(
            {
                "employee_id": self.employee.id,
                "check_in": self._at(13),
                "check_out": self._at(17),
            }
        )
        self._out(self._at(17.5))

        self.assertEqual(
            self._spans(),
            [(self._at(8), self._at(12)), (self._at(13), self._at(17))],
        )

    def test_nor_by_an_exit_during_it(self):
        """Typed until the evening, or not finished yet."""
        self.zone.overwrite_check_out = True
        for day, ends in ((0, self._at(22)), (1, False)):
            with self.subTest(ends=ends):
                self._in(self._at(8, day=day))
                self._out(self._at(12, day=day))
                self.env["hr.attendance"].create(
                    {
                        "employee_id": self.employee.id,
                        "check_in": self._at(13, day=day),
                        "check_out": ends,
                    }
                )

                self._out(self._at(17.5, day=day))

                self.assertIn(
                    (self._at(8, day=day), self._at(12, day=day)), self._spans()
                )

    def test_closing_a_forgotten_stay_leaves_the_present_one_open(self):
        """The automatic closing ended the stay of today together with the old one."""
        self._in(self._at(8, day=1))
        self._in(self._at(8))

        self._stays()[0].write({"check_out": self._at(15)})

        self.assertEqual(
            self._spans(),
            [(self._at(8), self._at(15)), (self._at(8, day=1), False)],
        )
        self.assertIn(self.employee, self.zone.employee_ids)

    def test_a_forgotten_stay_takes_the_person_out_of_its_own_zone(self):
        """They are in another zone by now: the first one does not keep them."""
        other = self.env["hr.rfid.zone"].create(
            {"name": "Late Zone Two", "attendance": True}
        )
        self._in(self._at(8, day=1))
        self._stays().write({"in_zone_id": other.id})
        self._in(self._at(8))
        old = self._stays()[0]
        self.assertEqual(old.in_zone_id, self.zone)

        old.write({"check_out": self._at(15)})

        self.assertNotIn(self.employee, self.zone.employee_ids)
        self.assertEqual(
            self._spans(),
            [(self._at(8), self._at(15)), (self._at(8, day=1), False)],
        )

    def test_a_stay_is_closed_by_the_limit_of_its_own_zone(self):
        """Also when a late exit has taken the person out of that zone."""
        self.zone.write({"max_time_in_zone": 9, "auto_close_time_for_zone": 7})
        self._in(self._at(8, day=1))
        self._out(self._at(17))
        self.assertNotIn(self.employee, self.zone.employee_ids)

        self.assertEqual(self._stays()[-1]._get_zone_settings(), (9, 7))
