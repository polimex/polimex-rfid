# Part of Polimex Modules. See LICENSE file for full copyright and licensing details.
"""A passage at a voting terminal is a vote, when the controller reports it.

The RFID manager adds passages by hand as well and has nothing to do with the
voting: the passage stays, and nobody votes with it for others.
"""

from odoo import fields
from odoo.tests.common import TransactionCase, new_test_user, tagged


@tagged("post_install", "-at_install", "rfid_voting")
class TestPassagesAddedByHand(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.voter = cls.env["res.partner"].create({"name": "Board Member"})
        module = cls.env["hr.rfid.webstack"].create(
            {"name": "771301", "serial": "771301"}
        )
        ctrl = cls.env["hr.rfid.ctrl"].create(
            {"name": "Voting Terminal", "ctrl_id": 1, "webstack_id": module.id}
        )
        cls.door = cls.env["hr.rfid.door"].create(
            {"name": "Terminal", "number": 1, "controller_id": ctrl.id}
        )
        cls.reader = cls.env["hr.rfid.reader"].create(
            {
                "name": "Terminal",
                "number": 1,
                "reader_type": "0",
                "controller_id": ctrl.id,
                "door_ids": [(6, 0, cls.door.ids)],
            }
        )
        cls.yes = cls.env["hr.rfid.workcode"].create(
            {"name": "In Favour", "workcode": "7713", "user_action": "yes"}
        )
        group = cls.env["voting.participants"].create(
            {
                "name": "Board",
                "participant_ids": [(6, 0, cls.voter.ids)],
                "terminal_ids": [(6, 0, cls.door.ids)],
            }
        )
        cls.session = cls.env["voting.session"].create(
            {
                "name": "Budget",
                "state": "open",
                "start_datetime": fields.Datetime.subtract(
                    fields.Datetime.now(), minutes=5
                ),
                "participant_group_id": group.id,
                "display_id": cls.env["voting.display"].create({"name": "Hall"}).id,
                "item_ids": [(0, 0, {"name": "Budget"})],
            }
        )

    def _passage(self, env, **changed):
        return env["hr.rfid.event.user"].create(
            {
                "event_time": fields.Datetime.now(),
                "event_action": "1",
                "ctrl_addr": 1,
                "door_id": self.door.id,
                "reader_id": self.reader.id,
                "contact_id": self.voter.id,
                "workcode_id": self.yes.id,
                **changed,
            }
        )

    def _voting_on_another_screen(self, minutes_ago):
        """The same people at the same terminal, asked something else."""
        return self.session.copy(
            {
                "name": "New roof",
                "state": "open",
                "start_datetime": fields.Datetime.subtract(
                    fields.Datetime.now(), minutes=minutes_ago
                ),
                "display_id": self.env["voting.display"].create({"name": "Room"}).id,
            }
        )

    def test_what_the_controller_reports_is_a_vote(self):
        self._passage(self.env)
        self.assertEqual(self.session.vote_ids.mapped("vote"), ["yes"])
        self.assertEqual(self.session.vote_ids.voter_id, self.voter)

    def test_who_votes_twice_is_counted_once(self):
        """The second passage is recorded like any other, the first vote stands."""
        self._passage(self.env)
        self.yes.user_action = "no"
        again = self._passage(self.env)

        self.assertTrue(again.exists())
        self.assertEqual(self.session.vote_ids.mapped("vote"), ["yes"])

    def test_a_voting_with_nothing_to_vote_for_keeps_the_passage(self):
        self.session.item_ids.unlink()
        passage = self._passage(self.env)

        self.assertTrue(passage.exists())
        self.assertFalse(self.session.vote_ids)

    def test_of_two_votings_the_vote_is_for_the_one_opened_last(self):
        for minutes_ago, last_is_the_other in ((9, False), (1, True)):
            other = self._voting_on_another_screen(minutes_ago)
            asked, left = (
                (other, self.session) if last_is_the_other else (self.session, other)
            )
            with self.subTest(asked=asked.name):
                self._passage(self.env)
                self.assertEqual(asked.vote_ids.voter_id, self.voter)
                # The second one is no answer to the other question.
                self._passage(self.env)
                self.assertEqual(len(asked.vote_ids), 1)
                self.assertFalse(left.vote_ids)
            (self.session | other).vote_ids.unlink()
            other.unlink()

    def test_a_newer_voting_with_nothing_to_vote_for_takes_no_vote(self):
        self._voting_on_another_screen(1).item_ids = False
        self._passage(self.env)
        self.assertEqual(self.session.vote_ids.voter_id, self.voter)

    def test_a_passage_counted_later_goes_to_the_voting_open_at_its_time(self):
        passage = self._passage(
            self.env,
            workcode_id=False,
            event_time=fields.Datetime.subtract(fields.Datetime.now(), minutes=3),
        )
        newer = self._voting_on_another_screen(1)
        passage.workcode_id = self.yes
        passage.re_vote_event()
        self.assertEqual(self.session.vote_ids.voter_id, self.voter)
        self.assertFalse(newer.vote_ids)

    def _minutes_ago(self, minutes):
        return fields.Datetime.subtract(fields.Datetime.now(), minutes=minutes)

    def test_a_passage_of_a_voting_already_closed_is_no_answer_in_another(self):
        """Reported late, counted later, or the voting was held again since."""
        older = self._voting_on_another_screen(9)
        self._passage(self.env, contact_id=self._another_voter().id)
        self.session.button_close_voting_session()
        passage = self._passage(self.env, event_time=self._minutes_ago(3))
        self.assertFalse(older.vote_ids)

        self.assertFalse(passage.re_vote_event())
        self.session.button_re_voting_session()
        self.session.new_session_id.button_open_voting_session()
        self.assertFalse(passage.re_vote_event())
        self.assertFalse(older.vote_ids | self.session.new_session_id.vote_ids)

    def test_a_voting_closed_since_does_not_stop_the_one_opened_after_it(self):
        self._passage(self.env, contact_id=self._another_voter().id)
        newer = self._voting_on_another_screen(4)
        self.session.button_close_voting_session()
        self._passage(self.env, event_time=self._minutes_ago(3))
        self.assertEqual(newer.vote_ids.voter_id, self.voter)

    def _another_voter(self):
        other = self.env["res.partner"].create({"name": "Another Member"})
        self.session.participant_group_id.participant_ids += other
        return other

    def test_closing_two_votings_at_once_keeps_the_outcome_of_the_one_with_votes(self):
        nobody_voted = self._voting_on_another_screen(9)
        self._passage(self.env)
        (self.session | nobody_voted).button_close_voting_session()
        self.assertEqual(self.session.state, "closed")
        self.assertEqual(nobody_voted.state, "draft")

    def test_the_card_of_an_employee_votes_as_well(self):
        employee = self.env["hr.employee"].create(
            {"name": "Board Member", "work_contact_id": self.voter.id}
        )
        self._passage(self.env, contact_id=False, employee_id=employee.id)
        self.assertEqual(self.session.vote_ids.voter_id, self.voter)

    def test_what_is_no_vote_is_only_a_passage(self):
        stranger = self.env["res.partner"].create({"name": "Guest"})
        early = fields.Datetime.subtract(self.session.start_datetime, minutes=1)
        elsewhere = self.door.copy({"name": "Entrance", "number": 2})
        for why, changed in {
            "not in the group": {"contact_id": stranger.id},
            "nobody known": {"contact_id": False},
            "before the opening": {"event_time": early},
            "another terminal": {"door_id": elsewhere.id},
            "no answer": {"workcode_id": False},
        }.items():
            with self.subTest(why):
                self.assertTrue(self._passage(self.env, **changed).exists())
                self.assertFalse(self.session.vote_ids)

    def test_a_passage_before_the_opening_is_counted_when_asked_for(self):
        early = fields.Datetime.subtract(self.session.start_datetime, minutes=1)
        vote = self._passage(self.env, event_time=early).re_vote_event()
        self.assertEqual(vote, self.session.vote_ids)
        self.assertEqual(vote.vote, "yes")

    def test_two_votings_at_one_terminal_each_with_its_people(self):
        """The voter is in the group of the second one only."""
        other = self.session.copy(
            {
                "state": "open",
                "start_datetime": self.session.start_datetime,
                "display_id": self.env["voting.display"].create({"name": "Room"}).id,
                "participant_group_id": self.session.participant_group_id.copy().id,
            }
        )
        for mine, theirs in ((self.session, other), (other, self.session)):
            with self.subTest(voting=mine.name):
                self.env["voting.vote"].search(
                    [("voting_session_id", "in", (mine | theirs).ids)]
                ).unlink()
                mine.participant_group_id.participant_ids = self.voter
                theirs.participant_group_id.participant_ids = (
                    self.env.company.partner_id
                )
                self._passage(self.env)
                self.assertEqual(mine.vote_ids.voter_id, self.voter)
                self.assertFalse(theirs.vote_ids)

    def test_the_rfid_manager_adds_a_passage_and_no_vote(self):
        manager = new_test_user(
            self.env,
            login="adds_passages",
            groups="base.group_user,hr_rfid.hr_rfid_group_manager",
        )
        passage = self._passage(self.env(user=manager))
        self.assertTrue(passage.exists())
        self.assertFalse(self.session.vote_ids)
