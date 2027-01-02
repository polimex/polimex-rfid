# -*- coding: utf-8 -*-
"""A passage that changes no attendance has to say why.

Three customers wrote in with the same complaint, in their own words: people
walk through the door, the event list says "No Info", and nobody can tell
whether that is normal or whether something is set up wrong. Measured on one of
those installations: of 1420 granted entries with no attendance behind them,
1417 happened while the person already had an open record - ordinary, harmless,
and completely invisible as such.

So every decision NOT to touch attendance now leaves the reason on the passage,
in words the operator reads. And the two machines that make attendance - the
live one that runs as people walk through, and the rebuild that replays the
same doors afterwards - must give the same answer about the same passage.
"""
from datetime import timedelta

from odoo import Command, fields
from odoo.tests.common import TransactionCase, tagged

from odoo.addons.hr_rfid.tests.hardware import run_post_migration

from .common import one_door, passage, set_core_extra_hours_aside


class AZoneThatCountsAttendance(TransactionCase):
    """One door with an entry and an exit reader, in a zone that counts."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        set_core_extra_hours_aside(cls.env)
        cls.company = cls.env.company
        # One door with an entry and an exit reader, in a zone that counts
        # towards attendance. Same shape as test_recalc_background.
        cls.door, cls.reader_in, cls.reader_out = one_door(cls.env, 'Reason', 8845, 11)
        # The customer's setting exactly: the zone counts attendance and keeps
        # the first entry of the day (it does not move the check-in when
        # somebody badges again).
        cls.zone = cls.env['hr.rfid.zone'].create({
            'name': 'Reason Zone', 'company_id': cls.company.id,
            'attendance': True,
            'overwrite_check_in': False,
            'overwrite_check_out': False,
            'door_ids': [Command.link(cls.door.id)]})
        cls.employee = cls.env['hr.employee'].create({
            'name': 'Reason Employee', 'company_id': cls.company.id})

        cls.yesterday = fields.Datetime.now() - timedelta(days=1)
        cls.morning = cls.yesterday.replace(hour=6, minute=0, second=0,
                                            microsecond=0)
        cls.period_start = fields.Date.to_date(cls.yesterday) - timedelta(days=1)
        cls.period_end = fields.Date.today()

    # ── helpers ───────────────────────────────────────────────

    def _passage(self, reader, moment, employee=None):
        return passage(employee or self.employee, self.door, reader, moment)

    def _attendance_of(self, employee=None):
        return self.env['hr.attendance'].search([
            ('employee_id', '=', (employee or self.employee).id)])

    def _rebuild(self, employee=None):
        (employee or self.employee).recalc_attendance(
            self.period_start, self.period_end)



@tagged('post_install', '-at_install', 'rfid_attendance_reason')
class TestWhyAPassageWasNotCounted(AZoneThatCountsAttendance):

    # ── the live machinery ────────────────────────────────────

    def test_a_second_badge_while_already_inside_says_so(self):
        """The complaint, in one test.

        The person is already checked in and badges at the entry again - going
        out for a smoke, letting a colleague through, whatever people do. The
        attendance rightly does not move. What was wrong is that the passage
        then stood in the list as an unexplained blank; it now says the person
        was already inside.
        """
        self._passage(self.reader_in, self.morning)
        second = self._passage(self.reader_in, self.morning + timedelta(hours=1))

        self.assertEqual(len(self._attendance_of()), 1,
                         "the second entry must not open a second attendance")
        self.assertEqual(self._attendance_of().check_in, self.morning,
                         "and it must not move the check-in either - this zone "
                         "keeps the first entry of the day")
        self.assertEqual(second.no_attendance_reason, 'already_inside',
                         "the passage must say why it counted for nothing")

    def test_an_exit_with_nothing_open_says_so(self):
        """Somebody badges out of a stay the system never saw begin.

        Their entry was lost - a card not read, a reader offline, a period
        rebuilt without it. The exit cannot close anything and this zone does
        not reopen the previous stay, so nothing happens; the operator must
        still be able to see that this is what happened.
        """
        leaving = self._passage(self.reader_out, self.morning + timedelta(hours=8))

        self.assertFalse(self._attendance_of(),
                         "an exit alone cannot make an attendance")
        self.assertEqual(leaving.no_attendance_reason, 'nothing_to_close')

    def test_a_zone_that_does_not_follow_this_person_says_so(self):
        """The zone follows one department; this person is in another.

        Sales walking through the workshop door is not the workshop's
        attendance. The passage is not counted - and now it says which of the
        two settings on the zone form decided that.
        """
        workshop = self.env['hr.department'].create({
            'name': 'Reason Workshop', 'company_id': self.company.id})
        self.zone.permitted_department_ids = [Command.set(workshop.ids)]
        outsider = self.env['hr.employee'].create({
            'name': 'Reason Outsider', 'company_id': self.company.id})

        arriving = self._passage(self.reader_in, self.morning, employee=outsider)

        self.assertFalse(self._attendance_of(outsider),
                         "a zone limited to a department must not open "
                         "attendance for somebody outside it")
        self.assertEqual(arriving.no_attendance_reason, 'not_tracked_here')

    def test_a_stay_ends_after_a_change_of_department(self):
        """The person goes to another department while they are inside.

        The exit ends the stay that the zone began. After it the zone does not
        follow them any more.
        """
        workshop, office = self.env['hr.department'].create([
            {'name': 'Reason Workshop 5', 'company_id': self.company.id},
            {'name': 'Reason Office 5', 'company_id': self.company.id},
        ])
        self.zone.permitted_department_ids = [Command.set(workshop.ids)]
        self.employee.department_id = workshop
        self._passage(self.reader_in, self.morning)
        self.env.flush_all()
        self.employee.department_id = office
        # The exit comes in a request of its own.
        self.env.flush_all()
        self.env.invalidate_all()

        out_at = self.morning + timedelta(hours=8)
        leaving = self._passage(self.reader_out, out_at)
        again = self._passage(self.reader_out, out_at + timedelta(minutes=5))

        self.assertEqual(self._attendance_of().check_out, out_at)
        self.assertFalse(leaving.no_attendance_reason)
        self.assertEqual(again.no_attendance_reason, 'not_tracked_here')

        self._rebuild()

        stay = self._attendance_of()
        self.assertEqual((stay.check_in, stay.check_out), (self.morning, out_at),
                         "worked out again, the day is the same")
        self.assertEqual(again.no_attendance_reason, 'not_tracked_here')

    def _moved_while_inside(self):
        workshop, office = self.env['hr.department'].create([
            {'name': 'Reason Workshop 6', 'company_id': self.company.id},
            {'name': 'Reason Office 6', 'company_id': self.company.id},
        ])
        self.zone.permitted_department_ids = [Command.set(workshop.ids)]
        self.employee.department_id = workshop
        self._passage(self.reader_in, self.morning)
        self.env.flush_all()
        self.employee.department_id = office
        self.env.flush_all()
        self.env.invalidate_all()

    def test_emptying_the_zone_ends_a_stay_after_a_change_of_department(self):
        self._moved_while_inside()
        self.assertFalse(self._attendance_of().check_out)

        self.zone.clear_employees()

        self.assertTrue(self._attendance_of().check_out)

    def test_an_exit_of_a_zone_leaves_the_stay_of_another_one(self):
        """The person is counted by the building; the workshop does not follow them."""
        self._moved_while_inside()
        stay = self._attendance_of()
        door, _entry, way_out = one_door(self.env, 'Reason other', 8846, 12)
        self.env['hr.rfid.zone'].create({
            'name': 'Reason Other', 'company_id': self.company.id, 'attendance': True,
            'permitted_department_ids': [Command.set(self.zone.permitted_department_ids.ids)],
            'door_ids': [Command.set(door.ids)],
        })

        leaving = passage(self.employee, door, way_out, self.morning + timedelta(hours=1))

        self.assertFalse(stay.check_out)
        self.assertEqual(leaving.no_attendance_reason, 'not_tracked_here')

    def _moves_today_from(self, department):
        """To another department, from today on."""
        self.employee.version_id.date_version = self.period_start - timedelta(days=30)
        self.employee.department_id = department
        self.employee.create_version({
            'date_version': fields.Date.today(),
            'department_id': self.env['hr.department'].create({
                'name': 'Reason Next', 'company_id': self.company.id}).id,
        })
        self.env.flush_all()
        self.env.invalidate_all()
        self.assertEqual(self.employee.department_id.name, 'Reason Next')

    def test_a_day_reported_after_a_change_of_department_is_counted(self):
        """The module was off line; the person has moved in the meantime."""
        workshop = self.env['hr.department'].create({
            'name': 'Reason Workshop 7', 'company_id': self.company.id})
        self.zone.permitted_department_ids = [Command.set(workshop.ids)]
        self._moves_today_from(workshop)
        out_at = self.morning + timedelta(hours=8)

        arriving = self._passage(self.reader_in, self.morning)
        leaving = self._passage(self.reader_out, out_at)
        # In the wrong order too: the exit of the break is told last.
        back = self._passage(self.reader_in, self.morning + timedelta(hours=5))
        break_ = self._passage(self.reader_out, self.morning + timedelta(hours=4))

        self.assertEqual(
            [(stay.check_in, stay.check_out) for stay in self._attendance_of().sorted('check_in')],
            [(self.morning, break_.event_time), (back.event_time, out_at)])
        for event in arriving, leaving, back, break_:
            self.assertFalse(event.no_attendance_reason)
        # What the person passes now is not followed.
        now = self._passage(self.reader_in, fields.Datetime.now())
        self.assertEqual(now.no_attendance_reason, 'not_tracked_here')

    def _a_day_with_a_visit_to_the_workshop(self):
        """Somebody of the office, whose zone follows the office only, passes
        through the zone of the workshop for an hour."""
        workshop, office = self.env['hr.department'].create([
            {'name': 'Reason Workshop 9', 'company_id': self.company.id},
            {'name': 'Reason Office 9', 'company_id': self.company.id},
        ])
        self.employee.department_id = office
        self.zone.permitted_department_ids = [Command.set(office.ids)]
        door, entry, leaving = one_door(self.env, 'Reason workshop', 8849, 15)
        self.env['hr.rfid.zone'].create({
            'name': 'Reason Workshop Zone', 'company_id': self.company.id, 'attendance': True,
            'permitted_department_ids': [Command.set(workshop.ids)],
            'door_ids': [Command.set(door.ids)],
        })
        self._passage(self.reader_in, self.morning)
        there = [passage(self.employee, door, reader, self.morning + timedelta(hours=hours))
                 for reader, hours in ((entry, 2), (leaving, 3))]
        self._passage(self.reader_out, self.morning + timedelta(hours=9))
        self._assert_the_whole_day()
        self.assertEqual({event.no_attendance_reason for event in there}, {'not_tracked_here'})
        return workshop

    def _assert_the_whole_day(self):
        stay = self._attendance_of()
        self.assertEqual(
            [(stay.check_in, stay.check_out)],
            [(self.morning, self.morning + timedelta(hours=9))])

    def test_the_new_department_does_not_change_the_days_before_it(self):
        """The person goes to the workshop. Its zone neither ends the stay of
        that day at the office nor makes one of the visit."""
        workshop = self._a_day_with_a_visit_to_the_workshop()
        self.employee.department_id = workshop

        self._rebuild()
        self._assert_the_whole_day()

        # The same when nobody asks for it: one more passage is told late.
        self._passage(self.reader_in, self.morning + timedelta(hours=1))
        self._assert_the_whole_day()

    def test_a_department_put_right_counts_the_days_of_nobody(self):
        """No zone followed the person in the wrong department."""
        workshop, wrong = self.env['hr.department'].create([
            {'name': 'Reason Workshop 10', 'company_id': self.company.id},
            {'name': 'Reason Wrong 10', 'company_id': self.company.id},
        ])
        self.employee.version_id.date_version = self.period_start - timedelta(days=30)
        self.employee.department_id = wrong
        self.zone.permitted_department_ids = [Command.set(workshop.ids)]
        self._passage(self.reader_in, self.morning)
        self._passage(self.reader_out, self.morning + timedelta(hours=9))
        self.assertFalse(self._attendance_of())

        self.employee.department_id = workshop
        # Of everybody, and the person was not there.
        elsewhere = one_door(self.env, 'Reason elsewhere', 8851, 17)[0]
        self.env['hr.rfid.zone'].create({
            'name': 'Reason Elsewhere Zone', 'company_id': self.company.id, 'attendance': True,
            'door_ids': [Command.set(elsewhere.ids)],
        })
        self._rebuild()

        self._assert_the_whole_day()

    def test_an_archived_department_keeps_its_days(self):
        old, new = self.env['hr.department'].create([
            {'name': 'Reason Old', 'company_id': self.company.id},
            {'name': 'Reason New', 'company_id': self.company.id},
        ])
        self.zone.permitted_department_ids = [Command.set((old | new).ids)]
        self._moves_today_from(old)
        self._passage(self.reader_in, self.morning)
        self._passage(self.reader_out, self.morning + timedelta(hours=9))
        self._assert_the_whole_day()
        old.active = False

        self._rebuild()

        self._assert_the_whole_day()

    def test_a_tag_given_later_does_not_change_the_days_before_it(self):
        """The visit to the workshop was not counted then, and does not end the
        stay now, when a passage told late works the day out again."""
        self._a_day_with_a_visit_to_the_workshop()
        tag = self.env['hr.employee.category'].create({'name': 'Reason Tag 2'})
        self.env['hr.rfid.zone'].search([('name', '=', 'Reason Workshop Zone')]).write({
            'permitted_department_ids': [Command.clear()],
            'permitted_employee_category_ids': [Command.set(tag.ids)],
        })
        self.employee.category_ids = [Command.link(tag.id)]

        self._passage(self.reader_in, self.morning + timedelta(hours=1))

        self._assert_the_whole_day()

    def _two_visits_told_as_one(self):
        """In at 0h, in again at 5h, out at 9h; the exit at 4h is told last."""
        self._passage(self.reader_in, self.morning)
        back = self._passage(self.reader_in, self.morning + timedelta(hours=5))
        self.assertEqual(back.no_attendance_reason, 'already_inside')
        self._passage(self.reader_out, self.morning + timedelta(hours=9))

    def _assert_two_visits(self):
        self.assertEqual(
            [(stay.check_in, stay.check_out) for stay in self._attendance_of().sorted('check_in')],
            [(self.morning, self.morning + timedelta(hours=4)),
             (self.morning + timedelta(hours=5), self.morning + timedelta(hours=9))])

    def _a_second_zone_of_the_door(self, **limits):
        return self.env['hr.rfid.zone'].create({
            'name': 'Reason Others Zone', 'company_id': self.company.id, 'attendance': True,
            'door_ids': [Command.set(self.door.ids)], **limits,
        })

    def _a_zone_of_others(self):
        others = self.env['hr.department'].create({
            'name': 'Reason Others', 'company_id': self.company.id})
        return self._a_second_zone_of_the_door(permitted_department_ids=[Command.set(others.ids)])

    def test_a_door_in_two_zones_keeps_the_reason_of_the_one_that_follows(self):
        self._a_zone_of_others()
        self._two_visits_told_as_one()

        self._passage(self.reader_out, self.morning + timedelta(hours=4))

        self._assert_two_visits()

    def test_what_a_door_in_two_zones_said_before_is_judged_anew(self):
        self._a_zone_of_others()
        self._two_visits_told_as_one()
        # As it was written before: the word of the zone asked last.
        self.env['hr.rfid.event.user'].search([
            ('employee_id', '=', self.employee.id), ('no_attendance_reason', '=', 'already_inside'),
        ])._rewrite_no_attendance('not_tracked_here')
        run_post_migration(
            self.env, '19.0.1.6.12', '19.0.1.6.11', module='hr_attendance_multi_rfid')

        self._passage(self.reader_out, self.morning + timedelta(hours=4))

        self._assert_two_visits()

    def test_a_tag_given_later_counts_no_day_before_it_at_a_door_in_two_zones(self):
        tag = self.env['hr.employee.category'].create({'name': 'Reason Tag 4'})
        followed = [Command.set(tag.ids)]
        self.zone.permitted_employee_category_ids = followed
        self._a_second_zone_of_the_door(permitted_employee_category_ids=followed)
        self._passage(self.reader_in, self.morning)
        self._passage(self.reader_out, self.morning + timedelta(hours=4))
        self.assertFalse(self._attendance_of())
        self.employee.category_ids = [Command.link(tag.id)]
        self._passage(self.reader_in, self.morning + timedelta(hours=6))

        self._passage(self.reader_in, self.morning + timedelta(hours=5))

        self.assertEqual(self._attendance_of().mapped('check_in'), [self.morning + timedelta(hours=5)])

    def test_a_stay_at_a_door_that_counts_no_more_is_not_lost(self):
        gate, gate_entry, _exit = one_door(self.env, 'Reason gate 3', 8853, 19)
        self.env['hr.rfid.zone'].create({
            'name': 'Reason Gate Zone 3', 'company_id': self.company.id, 'attendance': True,
            'door_ids': [Command.set(gate.ids)],
        })
        self._passage(self.reader_in, self.morning)
        self._passage(self.reader_out, self.morning + timedelta(hours=4))
        self.zone.door_ids = [Command.clear()]
        passage(self.employee, gate, gate_entry, self.morning + timedelta(hours=6))

        passage(self.employee, gate, gate_entry, self.morning - timedelta(minutes=10))

        self.assertIn(
            (self.morning, self.morning + timedelta(hours=4)),
            [(stay.check_in, stay.check_out) for stay in self._attendance_of()])

    def test_a_second_entry_stays_after_a_tag_is_taken_away(self):
        tag = self.env['hr.employee.category'].create({'name': 'Reason Tag 3'})
        self.employee.category_ids = [Command.link(tag.id)]
        self.zone.permitted_employee_category_ids = [Command.set(tag.ids)]
        gate, _entry, gate_exit = one_door(self.env, 'Reason gate 2', 8852, 18)
        self.env['hr.rfid.zone'].create({
            'name': 'Reason Gate Zone 2', 'company_id': self.company.id, 'attendance': True,
            'door_ids': [Command.set(gate.ids)],
        })
        self._two_visits_told_as_one()
        self.employee.category_ids = [Command.clear()]

        passage(self.employee, gate, gate_exit, self.morning + timedelta(hours=4))

        self._assert_two_visits()

    def test_a_tag_taken_away_does_not_take_the_days_before_it(self):
        """A passage told late works the day out again by itself; the hours
        already counted in it stay."""
        tag = self.env['hr.employee.category'].create({'name': 'Reason Tag'})
        self.employee.category_ids = [Command.link(tag.id)]
        self.zone.permitted_employee_category_ids = [Command.set(tag.ids)]
        gate, _entry, exit_reader = one_door(self.env, 'Reason gate', 8850, 16)
        self.env['hr.rfid.zone'].create({
            'name': 'Reason Gate Zone', 'company_id': self.company.id, 'attendance': True,
            'door_ids': [Command.set(gate.ids)],
        })
        self._passage(self.reader_in, self.morning)
        self._passage(self.reader_out, self.morning + timedelta(hours=9))
        self._assert_the_whole_day()
        self.employee.category_ids = [Command.clear()]

        passage(self.employee, gate, exit_reader, self.morning - timedelta(minutes=30))

        self._assert_the_whole_day()

    def test_the_rebuild_puts_the_stay_in_the_zone_that_follows_the_person(self):
        """The first zone of the door follows other people only, and another
        door of it ends no stay of this one."""
        workshop, office = self.env['hr.department'].create([
            {'name': 'Reason Workshop 8', 'company_id': self.company.id},
            {'name': 'Reason Office 8', 'company_id': self.company.id},
        ])
        self.employee.department_id = office
        side_door, _entry, side_exit = one_door(self.env, 'Reason side', 8847, 13)
        self.zone.write({
            'permitted_department_ids': [Command.set(workshop.ids)],
            'door_ids': [Command.link(side_door.id)],
        })
        self.env['hr.rfid.zone'].create({
            'name': 'Reason Office Zone', 'company_id': self.company.id, 'attendance': True,
            'permitted_department_ids': [Command.set(office.ids)],
            'door_ids': [Command.set(self.door.ids)],
        })
        out_at = self.morning + timedelta(hours=9)
        self._passage(self.reader_in, self.morning)
        passage(self.employee, side_door, side_exit, self.morning + timedelta(hours=2))
        self._passage(self.reader_out, out_at)
        self.assertEqual(self._attendance_of().check_out, out_at)

        self._rebuild()

        self.assertEqual(self._attendance_of().check_out, out_at)

    def test_a_passage_that_counts_carries_no_reason(self):
        """The negative half: the column must stay empty when it should.

        A reason on a passage that DID make attendance would turn the new
        column into noise the operator learns to ignore - which is exactly
        what the blank "No Info" already was.
        """
        arriving = self._passage(self.reader_in, self.morning)
        leaving = self._passage(self.reader_out, self.morning + timedelta(hours=8))

        self.assertEqual(arriving.in_or_out, 'in')
        self.assertFalse(arriving.no_attendance_reason,
                         "an entry that opened attendance has nothing to explain")
        self.assertEqual(leaving.in_or_out, 'out')
        self.assertFalse(leaving.no_attendance_reason,
                         "nor has the exit that closed it")

    def test_a_door_in_two_zones_keeps_the_zone_that_counted(self):
        """One door, two zones: the workshop zone follows only the workshop,
        the building zone follows everybody. A sales visitor walking through
        is counted by the building - and the workshop's refusal must not
        take that away, whichever of the two is answered first.
        """
        workshop = self.env['hr.department'].create({
            'name': 'Reason Workshop 3', 'company_id': self.company.id})
        self.zone.permitted_department_ids = [Command.set(workshop.ids)]
        building = self.env['hr.rfid.zone'].create({
            'name': 'Reason Building Zone', 'company_id': self.company.id,
            'attendance': True,
            'door_ids': [Command.link(self.door.id)]})
        self.assertIn(building, self.door.zone_ids)

        arriving = self._passage(self.reader_in, self.morning)
        self._passage(self.reader_out, self.morning + timedelta(hours=8))

        self.assertEqual(len(self._attendance_of()), 1,
                         "the zone that does follow this person counted it")
        self.assertEqual(arriving.in_or_out, 'in')
        self.assertFalse(
            arriving.no_attendance_reason,
            "the other zone's refusal must not overwrite a counted passage")

        # And the same day survives a rebuild. Asking both zones at once for
        # one setting raised "Expected singleton", which the background worker
        # reported as "Something went wrong" for EVERY person in the rebuild -
        # one shared door was enough to lose the whole job.
        self._rebuild()

        attendance = self._attendance_of()
        self.assertEqual(len(attendance), 1,
                         "the day is rebuilt once, not once per zone")
        self.assertEqual((attendance.check_in, attendance.check_out),
                         (self.morning, self.morning + timedelta(hours=8)))

    # ── the rebuild ───────────────────────────────────────────

    def test_the_rebuild_does_not_hand_out_attendance_the_door_never_gave(self):
        """The two machines must tell the same story about the same day.

        A zone limited to one department ignores everybody else as they walk
        through. The rebuild replayed the very same passages without ever
        asking that question, so pressing Recalculate CREATED the attendance
        the door had refused to create - the same day meant one thing on
        Monday and another after a rebuild on Tuesday.
        """
        workshop = self.env['hr.department'].create({
            'name': 'Reason Workshop 2', 'company_id': self.company.id})
        outsider = self.env['hr.employee'].create({
            'name': 'Reason Outsider 2', 'company_id': self.company.id})
        # The passages happen while the zone still follows everybody, so the
        # attendance below is the one the machine really made. Restricting
        # afterwards is what a real installation does - and it means the
        # assertions measure the REBUILD, not the live pass that came first.
        arriving = self._passage(self.reader_in, self.morning, employee=outsider)
        leaving = self._passage(self.reader_out, self.morning + timedelta(hours=8),
                                employee=outsider)
        self.assertTrue(self._attendance_of(outsider),
                        "the premise: the day was counted before the zone "
                        "was narrowed")
        self.zone.permitted_department_ids = [Command.set(workshop.ids)]

        self._rebuild(outsider)

        self.assertFalse(
            self._attendance_of(outsider),
            "a zone that no longer follows this person must not keep giving "
            "them attendance - and the rebuild is how that correction lands")
        self.assertEqual(arriving.no_attendance_reason, 'not_tracked_here')
        self.assertEqual(leaving.no_attendance_reason, 'not_tracked_here')

    def test_the_rebuild_still_gives_the_permitted_person_their_day(self):
        """The other half, and the one that matters most.

        Narrowing a zone to a department must take attendance away from
        nobody who IS in it. Without this, a rebuild that refused everybody
        would make every other test in this file greener, not redder.
        """
        workshop = self.env['hr.department'].create({
            'name': 'Reason Workshop 4', 'company_id': self.company.id})
        insider = self.env['hr.employee'].create({
            'name': 'Reason Insider', 'company_id': self.company.id,
            'department_id': workshop.id})
        self.zone.permitted_department_ids = [Command.set(workshop.ids)]
        arriving = self._passage(self.reader_in, self.morning, employee=insider)
        self._passage(self.reader_out, self.morning + timedelta(hours=8),
                      employee=insider)

        self._rebuild(insider)

        attendance = self._attendance_of(insider)
        self.assertEqual(len(attendance), 1,
                         "the workshop's own person keeps their workshop day")
        self.assertEqual((attendance.check_in, attendance.check_out),
                         (self.morning, self.morning + timedelta(hours=8)))
        self.assertFalse(arriving.no_attendance_reason,
                         "and their passages carry nothing to explain")

    def test_a_second_entry_replaces_the_first_where_the_zone_says_so(self):
        """A zone set to keep the LATER entry does exactly that.

        The morning badge stops standing for anything once the person badges
        again, so it says it was replaced - otherwise the list shows two
        check-ins for one attendance and neither of them says which is which.
        """
        self.zone.overwrite_check_in = True
        first = self._passage(self.reader_in, self.morning)
        second = self._passage(self.reader_in, self.morning + timedelta(hours=1))
        self._passage(self.reader_out, self.morning + timedelta(hours=8))

        self._rebuild()

        attendance = self._attendance_of()
        self.assertEqual(len(attendance), 1)
        self.assertEqual(attendance.check_in, self.morning + timedelta(hours=1),
                         "the zone keeps the later entry")
        self.assertEqual(first.no_attendance_reason, 'superseded')
        self.assertEqual(second.in_or_out, 'in')
        self.assertFalse(second.no_attendance_reason)

    def test_a_zone_that_keeps_the_later_entry_does_not_invent_one(self):
        """Same zone, live this time, and nothing to move.

        The person is already inside and there is no later record saying they
        started too early, so the check-in stays where it is. The passage must
        say the person was already inside rather than report a check-in that
        never happened - measured before this: the event read "Check In" while
        the attendance had not moved a second.
        """
        self.zone.overwrite_check_in = True
        self._passage(self.reader_in, self.morning)
        again = self._passage(self.reader_in, self.morning + timedelta(hours=1))

        attendance = self._attendance_of()
        self.assertEqual(len(attendance), 1)
        self.assertEqual(attendance.check_in, self.morning,
                         "nothing moved the check-in")
        self.assertEqual(again.no_attendance_reason, 'already_inside')
        self.assertNotEqual(again.in_or_out, 'in',
                            "a passage that moved nothing must not read as a "
                            "check-in")

    def test_a_day_the_operator_wrote_down_by_hand_says_so(self):
        """The operator's word stands, and the passages under it say why.

        Somebody forgot to badge, the operator typed the day in. The rebuild
        leaves that record alone - it always did - but the door events falling
        inside it used to end up as blanks, indistinguishable from a fault.
        """
        arriving = self._passage(self.reader_in, self.morning)
        leaving = self._passage(self.reader_out, self.morning + timedelta(hours=8))
        # The operator judges the machine's version of the day wrong, throws
        # it away and types in the hours themselves - the ordinary correction.
        self._attendance_of().unlink()
        by_hand = self.env['hr.attendance'].create({
            'employee_id': self.employee.id,
            'check_in': self.morning - timedelta(hours=1),
            'check_out': self.morning + timedelta(hours=10),
        })

        self._rebuild()

        self.assertTrue(by_hand.exists(), "what a person typed in is never replayed away")
        self.assertEqual(self._attendance_of(), by_hand,
                         "and no machine record may be built beside it")
        self.assertEqual(arriving.no_attendance_reason, 'manual_record')
        self.assertEqual(leaving.no_attendance_reason, 'manual_record')

    def test_the_reason_goes_when_the_passage_starts_to_count(self):
        """A stale reason next to a real check-out would be worse than a blank.

        These controllers deliver events out of order: the exit can arrive
        before the entry it belongs to. Live, that exit closed nothing and said
        so. Once the entry turns up and the day is rebuilt, the same passage IS
        the check-out - and must stop claiming otherwise.
        """
        leaving = self._passage(self.reader_out, self.morning + timedelta(hours=8))
        self.assertEqual(leaving.no_attendance_reason, 'nothing_to_close',
                         "the premise: on its own the exit explained itself")

        self._passage(self.reader_in, self.morning)
        self._rebuild()

        self.assertEqual(leaving.in_or_out, 'out')
        self.assertFalse(leaving.no_attendance_reason,
                         "the passage now closes a real attendance, so the old "
                         "explanation must be gone")
        attendance = self._attendance_of()
        self.assertEqual(len(attendance), 1)
        self.assertEqual((attendance.check_in, attendance.check_out),
                         (self.morning, self.morning + timedelta(hours=8)))


@tagged('post_install', '-at_install', 'rfid_attendance_reason')
class TestTheLastExitIsTheCheckOut(AZoneThatCountsAttendance):
    """A zone set to overwrite the check-out takes the last exit of the stay.

    Somebody badges out, comes back through the door without badging (held
    open for them), and badges out again half an hour later. Where the zone
    is set so, the day ends at the last exit - live, and again when the
    period is rebuilt.
    """

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.zone.overwrite_check_out = True

    def _day(self):
        self._passage(self.reader_in, self.morning)
        self._passage(self.reader_out, self.morning + timedelta(hours=8))
        return self._passage(
            self.reader_out, self.morning + timedelta(hours=8, minutes=30))

    def test_the_last_exit_moves_the_check_out(self):
        last = self._day()

        self.assertEqual(len(self._attendance_of()), 1)
        self.assertEqual(self._attendance_of().check_out, last.event_time)

    def test_a_rebuild_ends_the_day_at_the_same_exit(self):
        last = self._day()
        live = self._attendance_of().read(['check_in', 'check_out'])

        self._rebuild()

        self.assertEqual(self._attendance_of().read(['check_in', 'check_out'])[0]['check_out'],
                         last.event_time)
        self.assertEqual(len(self._attendance_of()), 1)
        self.assertEqual(live[0]['check_out'], last.event_time)

    def test_a_check_out_a_person_entered_is_not_moved(self):
        """An operator who typed the check-out stated a fact; a later exit
        of the same evening does not write over it."""
        self._passage(self.reader_in, self.morning)
        self._passage(self.reader_out, self.morning + timedelta(hours=8))
        typed = self.morning + timedelta(hours=8, minutes=10)
        self._attendance_of().write({'check_out': typed})
        self.assertEqual(self._attendance_of().in_mode, 'manual')

        self._passage(self.reader_out, self.morning + timedelta(hours=8, minutes=40))

        self.assertEqual(self._attendance_of().check_out, typed)

    def test_a_stay_typed_after_the_badge_is_not_run_over(self):
        """Its hours would be counted twice."""
        left = self._passage(self.reader_in, self.morning) and self._passage(
            self.reader_out, self.morning + timedelta(hours=4))
        self.env['hr.attendance'].create({
            'employee_id': self.employee.id,
            'check_in': self.morning + timedelta(hours=5),
            'check_out': self.morning + timedelta(hours=8),
        })

        self._passage(self.reader_out, self.morning + timedelta(hours=8, minutes=30))

        self.assertEqual(
            sorted(self._attendance_of().mapped('check_out')),
            [left.event_time, self.morning + timedelta(hours=8)])

    def test_nor_one_that_goes_on_after_the_exit(self):
        """Typed until the evening, or not finished yet."""
        for came, ends in (
            (self.morning - timedelta(days=1), self.morning - timedelta(hours=12)),
            (self.morning, False),
        ):
            with self.subTest(ends=ends):
                self._passage(self.reader_in, came)
                left = self._passage(self.reader_out, came + timedelta(hours=1))
                self.env['hr.attendance'].create({
                    'employee_id': self.employee.id,
                    'check_in': came + timedelta(hours=2),
                    'check_out': ends,
                })

                self._passage(self.reader_out, came + timedelta(hours=5))

                first = self._attendance_of().filtered(lambda stay, came=came: stay.check_in == came)
                self.assertEqual(first.check_out, left.event_time)


@tagged('post_install', '-at_install', 'rfid_attendance_reason')
class TestTheWorkCodeSaysWhichWay(AZoneThatCountsAttendance):
    """At a reader that asks for a work code, the code says in or out.

    The person badges and types why: coming to work, going to a break, or
    ending the last of these. The day followed the reader's type instead, so
    a break typed at the entry reader opened nothing and closed nothing.
    """

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.reader_in.mode = '03'
        Code = cls.env['hr.rfid.workcode']
        cls.start = Code.create({'name': 'Coming to work', 'workcode': '9101',
                                 'user_action': 'start'})
        cls.pause = Code.create({'name': 'Going to a break', 'workcode': '9102',
                                 'user_action': 'break'})
        cls.end = Code.create({'name': 'End last action', 'workcode': '9103',
                               'user_action': 'stop'})

    def _typed(self, code, moment):
        return self.env['hr.rfid.event.user'].create({
            'employee_id': self.employee.id,
            'door_id': self.door.id,
            'reader_id': self.reader_in.id,
            'event_time': moment,
            'event_action': '1',
            'workcode_id': code.id,
        })

    def _day(self):
        m = self.morning
        self._typed(self.start, m)
        self._typed(self.pause, m + timedelta(hours=3))
        self._typed(self.end, m + timedelta(hours=3, minutes=30))
        self._typed(self.end, m + timedelta(hours=8, minutes=30))

    def _times(self):
        return [(a.check_in, a.check_out)
                for a in self._attendance_of().sorted('check_in')]

    def test_the_codes_make_the_day_and_its_break(self):
        self._day()
        m = self.morning
        self.assertEqual(self._times(), [
            (m, m + timedelta(hours=3)),
            (m + timedelta(hours=3, minutes=30), m + timedelta(hours=8, minutes=30)),
        ])

    def test_a_rebuild_reads_the_codes_the_same_way(self):
        self._day()
        live = self._times()

        self._rebuild()

        self.assertEqual(self._times(), live)

    def test_an_end_with_nothing_to_end_counts_for_nothing_and_says_so(self):
        lone = self._typed(self.end, self.morning)

        self.assertFalse(self._attendance_of())
        self.assertEqual(lone.no_attendance_reason, 'direction_unknown')
