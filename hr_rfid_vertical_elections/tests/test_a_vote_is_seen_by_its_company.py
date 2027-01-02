# Copyright 2026 Polimex Holding Ltd.
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
"""The voting of one company is not seen, changed or deleted by another."""

from odoo import fields
from odoo.exceptions import AccessError, ValidationError
from odoo.tests import TransactionCase, new_test_user, tagged

RECORDS = ("display", "item", "participants", "session", "vote", "workcode", "event")


@tagged("post_install", "-at_install", "rfid_voting", "rfid_voting_company")
class TestAVoteIsSeenByItsCompany(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.ours = cls.env["res.company"].create({"name": "Voting Ours"})
        cls.theirs = cls.env["res.company"].create({"name": "Voting Theirs"})
        cls.our_vote = cls._vote_of(cls.ours, "911031")
        cls.their_vote = cls._vote_of(cls.theirs, "911032")
        cls.shared = cls._vote_of(cls.env["res.company"], "911033")
        cls.manager = cls._manager("vote_ours", cls.ours)
        cls.both = cls._manager("vote_both", cls.ours | cls.theirs)

    @classmethod
    def _manager(cls, login, companies):
        return new_test_user(
            cls.env,
            login=login,
            groups="hr_rfid.hr_rfid_group_manager,hr_rfid_vertical_elections.group_manager",
            company_id=companies[0].id,
            company_ids=[(6, 0, companies.ids)],
        )

    @classmethod
    def _vote_of(cls, company, serial):
        """One vote with everything it stands on; without a company, shared."""
        owner = {"company_id": company.id}
        module = cls.env["hr.rfid.webstack"].create(
            {"name": serial, "serial": serial, "tz": "Europe/Sofia", **owner}
        )
        controller = cls.env["hr.rfid.ctrl"].create(
            {"name": serial, "ctrl_id": 1, "webstack_id": module.id}
        )
        door = cls.env["hr.rfid.door"].create(
            {"name": serial, "number": 1, "controller_id": controller.id, **owner}
        )
        reader = cls.env["hr.rfid.reader"].create(
            {
                "name": serial,
                "number": 1,
                "reader_type": "0",
                "controller_id": controller.id,
                "door_ids": [(6, 0, door.ids)],
            }
        )
        voter = cls.env["res.partner"].create({"name": f"Voter {serial}", **owner})
        workcode = cls.env["hr.rfid.workcode"].create(
            {"name": serial, "workcode": serial[-4:], "user_action": "yes", **owner}
        )
        event = cls.env["hr.rfid.event.user"].create(
            {
                "event_action": "1",
                "event_time": fields.Datetime.now(),
                "contact_id": voter.id,
                "door_id": door.id,
                "reader_id": reader.id,
                "ctrl_addr": 1,
                "workcode_id": workcode.id,
            }
        )
        display = cls.env["voting.display"].create({"name": serial, **owner})
        item = cls.env["voting.item"].create({"name": serial, **owner})
        participants = cls.env["voting.participants"].create(
            {
                "name": serial,
                "participant_ids": [(6, 0, voter.ids)],
                "terminal_ids": [(6, 0, door.ids)],
                **owner,
            }
        )
        session = cls.env["voting.session"].create(
            {
                "name": serial,
                "display_id": display.id,
                "participant_group_id": participants.id,
                "item_ids": [(6, 0, item.ids)],
                **owner,
            }
        )
        vote = cls.env["voting.vote"].create(
            {
                "voting_item_id": item.id,
                "voting_session_id": session.id,
                "voter_id": voter.id,
                "vote": "yes",
                "vote_event_id": event.id,
            }
        )
        return dict(
            zip(
                RECORDS,
                (display, item, participants, session, vote, workcode, event),
                strict=True,
            )
        )

    def _seen(self, user, record):
        return bool(
            self.env[record._name]
            .with_user(user)
            .with_context(allowed_company_ids=user.company_ids.ids)
            .search([("id", "=", record.id)])
        )

    def test_each_company_sees_its_own_and_the_shared(self):
        for name in RECORDS:
            with self.subTest(record=name):
                self.assertTrue(self._seen(self.manager, self.our_vote[name]))
                self.assertTrue(self._seen(self.manager, self.shared[name]))
                self.assertFalse(self._seen(self.manager, self.their_vote[name]))
                self.assertTrue(
                    self._seen(self.both, self.their_vote[name]), "of both companies"
                )

    def test_the_voting_of_another_company_is_not_touched(self):
        for name in RECORDS:
            theirs = self.their_vote[name].with_user(self.manager)
            for action in ("read", "write", "unlink"):
                with self.subTest(record=name, action=action):
                    self.assertFalse(theirs.has_access(action))
        with self.assertRaises(AccessError):
            self.their_vote["session"].with_user(
                self.manager
            ).button_open_voting_session()

    def test_a_shared_display_shows_one_voting_whoever_opened_it(self):
        """The voting of the other company is not seen, but it is on the display."""
        display = self.shared["display"]
        for vote in (self.our_vote, self.their_vote):
            vote["session"].display_id = display
        self.their_vote["session"].state = "open"
        self.env.flush_all()
        ours = self.our_vote["session"].with_user(self.manager)
        with self.assertRaises(ValidationError) as caught:
            ours.write({"state": "open"})
        self.assertIn("Only one session can be open", str(caught.exception))
        self.assertNotIn(self.their_vote["session"].name, str(caught.exception))
        self.their_vote["session"].state = "closed"
        ours.write({"state": "open"})
        self.assertEqual(ours.state, "open")

    def test_nothing_is_added_to_another_company(self):
        for model in ("voting.display", "voting.item", "voting.participants"):
            with self.subTest(model=model), self.assertRaises(AccessError):
                self.env[model].with_user(self.manager).create(
                    {"name": "Slipped in", "company_id": self.theirs.id}
                )

    def test_every_model_of_the_voting_has_a_rule(self):
        """A model added later is not forgotten."""
        for model in self.env["ir.model"].search([("model", "=like", "voting.%")]):
            with self.subTest(model=model.model):
                self.assertTrue(
                    self.env["ir.access"].search_count(
                        [("model_id", "=", model.id), ("group_id", "=", False)]
                    )
                )
