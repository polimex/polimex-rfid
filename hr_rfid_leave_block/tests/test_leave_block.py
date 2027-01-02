# Part of Polimex Modules. See LICENSE file for full copyright and licensing details.
"""The cards of a person on time off stop while the time off goes on.

They stop when the leave begins - not when it is approved: a leave approved
today for next month leaves the person working until then. They come back
when the leave is over, refused or cancelled. Exactly the cards that were
working are stopped and given back: one the person had switched off before
stays off.
"""

from datetime import date, timedelta

from freezegun import freeze_time

from odoo import fields
from odoo.tests import Form, TransactionCase, tagged

from odoo.addons.hr_rfid.tests.hardware import one_door, run_post_migration

# Tuesday 1 December 2026, 12:00 in Sofia: a working day in progress.
NOW = "2026-12-01 10:00:00"
TODAY = date(2026, 12, 1)


@tagged("post_install", "-at_install", "rfid_leave_block")
class TestRfidLeaveBlock(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env.company
        cls.employee = cls.env["hr.employee"].create(
            {
                "name": "Leave Block Guard",
                "company_id": cls.company.id,
                "tz": "Europe/Sofia",
            }
        )
        cls.card_type = cls.env.ref("hr_rfid.hr_rfid_card_type_def")
        # A type without allocation is the simplest to approve in a test.
        cls.leave_type = cls.env["hr.work.entry.type"].search(
            [("requires_allocation", "=", False), ("count_as", "=", "absence")], limit=1
        )
        cls.Card = cls.env["hr.rfid.card"]
        cls.Block = cls.env["hr.rfid.leave.block"]

    def _card(self, number, active=True, **values):
        return self.Card.create(
            {
                "number": number,
                "card_type": self.card_type.id,
                "employee_id": self.employee.id,
                "company_id": self.company.id,
                "active": active,
                **values,
            }
        )

    def _leave(self, days_from_today=0, length=3):
        start = TODAY + timedelta(days=days_from_today)
        return self.env["hr.leave"].create(
            {
                "employee_id": self.employee.id,
                "work_entry_type_id": self.leave_type.id,
                "request_date_from": start,
                "request_date_to": start + timedelta(days=length),
            }
        )

    def _approve(self, leave):
        leave.write({"state": "validate"})

    @freeze_time(NOW)
    def test_a_leave_next_month_leaves_the_cards_working_today(self):
        card = self._card("0000000071")
        leave = self._leave(days_from_today=30)
        self._approve(leave)

        self.assertTrue(card.active)
        self.assertFalse(leave.rfid_block_ids)
        self.Block._cron_follow_the_leaves()
        self.assertTrue(card.active, "the leave has not begun")

    def test_the_cards_stop_when_the_leave_begins(self):
        card = self._card("0000000072")
        with freeze_time(NOW):
            leave = self._leave(days_from_today=7)
            self._approve(leave)
        with freeze_time(leave.date_from + timedelta(minutes=10)):
            self.Block._cron_follow_the_leaves()

        self.assertFalse(card.active)
        self.assertEqual(leave.rfid_block_ids.state, "active")
        self.assertEqual(leave.rfid_block_ids.blocked_card_ids, card)
        # The title of its screen and the row in a list of blocks.
        self.assertEqual(leave.rfid_block_ids.display_name, self.employee.name)

    def test_a_person_archived_during_the_leave_gets_no_cards_at_its_end(self):
        card = self._card("0000000073")
        with freeze_time(NOW):
            leave = self._leave()
            self._approve(leave)
        self.assertFalse(card.active)
        self.employee.active = False
        with freeze_time(leave.date_to + timedelta(minutes=10)):
            self.Block._cron_follow_the_leaves()

        self.assertEqual(leave.rfid_block_ids.state, "restored")
        self.assertFalse(card.active)
        self.employee.active = True
        self.assertTrue(card.active)

    @freeze_time(NOW)
    def test_a_leave_already_begun_stops_the_cards_at_once(self):
        """Headline: 2 working cards and 1 switched off - only the 2 stop."""
        c1 = self._card("0000000001")
        c2 = self._card("0000000002")
        c3 = self._card("0000000003", active=False)
        leave = self._leave()
        self.assertLessEqual(leave.date_from, fields.Datetime.now())
        self._approve(leave)

        block = leave.rfid_block_ids
        self.assertEqual(len(block), 1)
        self.assertEqual(block.state, "active")
        self.assertEqual(block.blocked_card_ids, c1 | c2)
        self.assertFalse(c1.active)
        self.assertFalse(c2.active)
        self.assertFalse(c3.active)

    def test_the_cards_come_back_when_the_leave_is_over(self):
        card = self._card("0000000041")
        with freeze_time(NOW):
            leave = self._leave()
            self._approve(leave)
            self.assertFalse(card.active)
            self.Block._cron_follow_the_leaves()
            self.assertFalse(card.active, "the leave goes on")
        with freeze_time(leave.date_to + timedelta(minutes=10)):
            self.Block._cron_follow_the_leaves()

        self.assertTrue(card.active)
        self.assertEqual(leave.rfid_block_ids.state, "restored")

    def _begins_during_the_leave(self, *working):
        """A second card, made before the leave to begin in the middle of it."""
        with freeze_time(NOW):
            leave = self._leave()
            begins = leave.date_from + timedelta(days=1)
            card = self._card("0000000044", active=False)
            card.write({"activate_on": begins, "active": False})
            self.assertFalse(card.stopped_by)
            self._approve(leave)
            self.assertEqual(
                leave.rfid_block_ids.blocked_card_ids, self.Card.union(working)
            )
        with freeze_time(begins + timedelta(minutes=1)):
            self.Card.do_cron_jobs()
        self.assertFalse(card.active, "The person is away")

        with freeze_time(leave.date_to + timedelta(minutes=10)):
            self.Block._cron_follow_the_leaves()
            self.Card.do_cron_jobs()
        self.assertTrue(card.active)

    def test_a_card_that_begins_during_the_leave_waits_for_its_end(self):
        self._begins_during_the_leave(self._card("0000000043"))

    def test_the_first_card_of_a_person_on_leave_waits_too(self):
        self._begins_during_the_leave()

    def test_a_start_taken_away_during_the_leave_does_not_start_the_card(self):
        with freeze_time(NOW):
            leave = self._leave()
            card = self._card(
                "0000000047",
                active=False,
                activate_on=leave.date_to + timedelta(days=9),
            )
            self._approve(leave)
            with Form(card) as form:
                form.activate_on = False
            self.Card.do_cron_jobs()
            self.assertFalse(card.active, "The person is away")
            self.assertFalse(card.stopped_by)

        with freeze_time(leave.date_to + timedelta(minutes=10)):
            self.Block._cron_follow_the_leaves()
            self.Card.do_cron_jobs()
        self.assertTrue(card.active)

    def test_a_card_already_on_gets_its_doors_after_the_leave(self):
        """Entered from a list during the leave: on, to begin in the middle of it."""
        door = one_door(self.env, "Office", 7181, 12)[0]
        group = self.env["hr.rfid.access.group"].create({"name": "Office"})
        group.add_doors(door)
        with freeze_time(NOW):
            self.employee.department_id = self.env["hr.department"].create(
                {
                    "name": "Office",
                    "hr_rfid_allowed_access_groups": group.ids,
                    "hr_rfid_default_access_group": group.id,
                }
            )
            self.assertEqual(self._card("0000000045").door_rel_ids.door_id, door)
            leave = self._leave()
            self._approve(leave)
            begins = leave.date_from + timedelta(days=1)
            card = self._card("0000000046", activate_on=begins)
            self.assertTrue(card.active)
        with freeze_time(begins + timedelta(minutes=1)):
            self.Card.do_cron_jobs()
        self.assertFalse(card.door_rel_ids, "The person is away")
        self.assertFalse(card.active, "It waits, so nothing else lets it in")
        self.assertFalse(card.stopped_by)

        with freeze_time(leave.date_to + timedelta(minutes=10)):
            self.Block._cron_follow_the_leaves()
            self.Card.do_cron_jobs()
        self.assertEqual(card.door_rel_ids.door_id, door)

    @freeze_time(NOW)
    def test_a_leave_approved_after_it_ended_stops_nothing(self):
        card = self._card("0000000042")
        leave = self._leave(days_from_today=-10, length=3)
        self._approve(leave)
        self.Block._cron_follow_the_leaves()

        self.assertTrue(card.active)
        self.assertFalse(leave.rfid_block_ids)

    @freeze_time(NOW)
    def test_refused_gives_back_only_the_cards_it_stopped(self):
        c1 = self._card("0000000011")
        c2 = self._card("0000000012")
        c3 = self._card("0000000013", active=False)
        leave = self._leave()
        self._approve(leave)
        leave.write({"state": "refuse"})

        self.assertEqual(leave.rfid_block_ids.state, "restored")
        self.assertTrue(c1.active)
        self.assertTrue(c2.active)
        self.assertFalse(c3.active)

    @freeze_time(NOW)
    def test_cancel_restores_access(self):
        card = self._card("0000000021")
        leave = self._leave()
        self._approve(leave)
        self.assertFalse(card.active)
        leave.write({"state": "cancel"})
        self.assertTrue(card.active)

    def test_a_leave_cancelled_before_it_began_never_stops_the_cards(self):
        card = self._card("0000000022")
        with freeze_time(NOW):
            leave = self._leave(days_from_today=7)
            self._approve(leave)
            leave.write({"state": "cancel"})
        with freeze_time(leave.date_from + timedelta(minutes=10)):
            self.Block._cron_follow_the_leaves()

        self.assertTrue(card.active)
        self.assertFalse(leave.rfid_block_ids)

    @freeze_time(NOW)
    def test_idempotent_revalidate(self):
        """Approving again does not stop the cards twice."""
        card = self._card("0000000031")
        leave = self._leave()
        self._approve(leave)
        leave.write({"state": "confirm"})
        card.active = True
        self._card("0000000032")
        self._approve(leave)
        self.Block._cron_follow_the_leaves()
        active_blocks = leave.rfid_block_ids.filtered(lambda b: b.state == "active")
        self.assertEqual(len(active_blocks), 1)

    @freeze_time(NOW)
    def test_no_active_cards_no_block(self):
        self._card("0000000051", active=False)
        leave = self._leave()
        self._approve(leave)
        self.assertFalse(leave.rfid_block_ids)

    @freeze_time(NOW)
    def test_cards_stopped_ahead_of_time_are_given_back_on_upgrade(self):
        """Before this version approval stopped the cards at once; the upgrade
        gives back the cards of a leave that has not begun."""
        card = self._card("0000000081")
        leave = self._leave(days_from_today=7)
        self._approve(leave)
        self.Block.create(
            {"leave_id": leave.id, "blocked_card_ids": [(6, 0, card.ids)]}
        )
        card.active = False
        cron = self._cron_as_before_the_upgrade()

        self._run_upgrade("19.0.1.0.2", "19.0.1.0.1")
        self._run_upgrade("19.0.1.0.3", "19.0.1.0.1")

        self.assertTrue(card.active)
        self.assertEqual(leave.rfid_block_ids.state, "restored")
        self.assertEqual(cron.code, "model._cron_follow_the_leaves()")
        self.assertEqual((cron.interval_number, cron.interval_type), (15, "minutes"))
        self._assert_cron_shows_its_name_and_runs_now(cron)

    def test_an_upgraded_action_shows_its_new_name_and_runs_now(self):
        """A database already on 19.0.1.0.2 kept the old name in the list of
        scheduled actions and the next run of the old daily pace; the repair
        upgrade gives it both."""
        cron = self._cron_as_before_the_upgrade()
        self._run_upgrade("19.0.1.0.2", "19.0.1.0.1")
        self.assertEqual(cron.cron_name, "RFID: Restore access after leave ends")

        self._run_upgrade("19.0.1.0.3", "19.0.1.0.2")

        self._assert_cron_shows_its_name_and_runs_now(cron)

    def _cron_as_before_the_upgrade(self):
        cron = self.env.ref("hr_rfid_leave_block.ir_cron_restore_expired_leave_blocks")
        cron.write(
            {
                "name": "RFID: Restore access after leave ends",
                "code": "model._cron_restore_expired_blocks()",
                "interval_number": 1,
                "interval_type": "days",
                "nextcall": fields.Datetime.add(fields.Datetime.now(), hours=16),
            }
        )
        self.env.flush_all()
        return cron

    def _run_upgrade(self, version, from_version):
        run_post_migration(
            self.env, version, from_version, module="hr_rfid_leave_block"
        )

    def _assert_cron_shows_its_name_and_runs_now(self, cron):
        name = "RFID: Follow time off (stop and give back access)"
        self.assertEqual(cron.name, name)
        # The list of scheduled actions shows the stored copy, read as stored.
        self.env.invalidate_all()
        self.env.cr.execute("SELECT cron_name FROM ir_cron WHERE id = %s", [cron.id])
        self.assertEqual(self.env.cr.fetchone()[0], name)
        self.assertLessEqual(cron.nextcall, fields.Datetime.now())

    @freeze_time(NOW)
    def test_gc_restored_blocks(self):
        """Autovacuum drops old restored rows, keeps fresh and active ones."""
        self._card("0000000061")
        leave = self._leave()
        self._approve(leave)
        leave.write({"state": "refuse"})
        block = leave.rfid_block_ids
        block.write(
            {"restored_at": fields.Datetime.subtract(fields.Datetime.now(), days=400)}
        )
        done, has_more = self.Block._gc_restored_blocks()
        self.assertGreaterEqual(done, 1)
        self.assertFalse(has_more)
