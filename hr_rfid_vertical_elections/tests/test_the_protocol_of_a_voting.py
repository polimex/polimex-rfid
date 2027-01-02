# Copyright 2027 Polimex Holding Ltd.
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
"""The organiser prints the protocol: whose voting it was, and who voted how."""

from lxml import html

from odoo.tests import TransactionCase, new_test_user, tagged


@tagged("post_install", "-at_install", "rfid_voting")
class TestTheProtocolOfAVoting(TransactionCase):
    def test_it_carries_the_company_of_the_voting_and_every_vote(self):
        """Printed by one who works in two companies, now in the other one."""
        holder = self.env["res.company"].create({"name": "Voting Holder"})
        organiser = new_test_user(
            self.env,
            "protocol_organiser",
            "base.group_user,hr_rfid_vertical_elections.group_manager",
            lang="en_US",
            company_id=self.env.company.id,
            company_ids=[(6, 0, (self.env.company | holder).ids)],
        )
        owner = {"company_id": holder.id}
        item = self.env["voting.item"].create({"name": "New roof", **owner})
        session = self.env["voting.session"].create(
            {
                "name": "Spring meeting",
                "display_id": self.env["voting.display"]
                .create({"name": "Hall", **owner})
                .id,
                "participant_group_id": self.env["voting.participants"]
                .create({"name": "Board", **owner})
                .id,
                "item_ids": [(6, 0, item.ids)],
                **owner,
            }
        )
        session.button_open_voting_session()
        members = self.env["res.partner"].create(
            [{"name": "First Member"}, {"name": "Second Member"}]
        )
        self.env["voting.vote"].create(
            [
                {
                    "voting_item_id": item.id,
                    "voting_session_id": session.id,
                    "voter_id": member.id,
                    "vote": vote,
                }
                for member, vote in zip(members, ("yes", "no"), strict=True)
            ]
        )

        printed = (
            self.env["ir.actions.report"]
            .with_user(organiser)
            .with_context(allowed_company_ids=(self.env.company | holder).ids)
            ._render_qweb_html("hr_rfid_vertical_elections.report_voting", session.ids)[
                0
            ]
        )

        page = html.fromstring(printed)
        self.assertTrue(
            page.xpath(f"//*[contains(@class, 'o_company_{holder.id}_layout')]"),
            "the letterhead is of who held the voting",
        )
        rows = [
            [" ".join(cell.text_content().split()) for cell in row.iter("td")][:3]
            for row in page.xpath(
                "//table[contains(@class, 'table-bordered')]/tbody/tr"
            )
        ]
        self.assertEqual(
            rows, [["1", "First Member", "Yes"], ["2", "Second Member", "No"]]
        )
