"""Which access group builds on which, shown as a tree.

A group may inherit several groups. The tree gives every group a place under
each group it inherits, so a group that inherits two stands in two places.
Nothing is stored for it: the tree is read from the groups as they are.

What is promised:

- a group that inherits nothing stands at the top;
- a group stands under the group it inherits, and a chain is a chain;
- a group that inherits two groups stands under each of them;
- the tree follows the groups: a new inheritance is there at the next look;
- a place says how many doors the group opens in all and how many are its own;
- a place opens its access group;
- the tree cannot be written to;
- the groups of a company one may not see are not in one's tree.
"""

from odoo.exceptions import AccessError
from odoo.tests.common import TransactionCase, new_test_user, tagged


@tagged("post_install", "-at_install", "rfid", "rfid_access_group", "rfid_group_tree")
class TestTheInheritanceOfGroupsIsATreeToLookAt(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env = cls.env(context=dict(cls.env.context, no_hardware_commands=True))
        cls.Tree = cls.env["hr.rfid.access.group.tree"]
        Group = cls.env["hr.rfid.access.group"]
        company = cls.env.company
        cls.staff, cls.store = (
            Group.create({"name": name, "company_id": company.id})
            for name in ("Tree Staff", "Tree Store")
        )
        cls.office = Group.create(
            {
                "name": "Tree Office",
                "company_id": company.id,
                "inherited_ids": [(6, 0, cls.staff.ids)],
            }
        )
        cls.managers = Group.create(
            {
                "name": "Tree Managers",
                "company_id": company.id,
                "inherited_ids": [(6, 0, (cls.office | cls.store).ids)],
            }
        )
        cls.env.flush_all()

    def _places(self, group):
        self.env.flush_all()
        self.Tree.invalidate_model()
        return self.Tree.search([("group_id", "=", group.id)])

    def test_a_group_that_inherits_nothing_stands_at_the_top(self):
        places = self._places(self.staff) | self._places(self.store)

        self.assertEqual(len(places), 2)
        self.assertFalse(places.parent_id)

    def test_a_chain_is_a_chain(self):
        office = self._places(self.office)

        self.assertEqual(office.parent_id.group_id, self.staff)
        self.assertIn(
            self.office, self._places(self.managers).parent_id.mapped("group_id")
        )
        self.assertEqual(office.child_ids.group_id, self.managers)

    def test_a_group_that_inherits_two_stands_under_each(self):
        managers = self._places(self.managers)

        self.assertEqual(len(managers), 2)
        self.assertEqual(
            managers.parent_id.mapped("group_id"), self.office | self.store
        )
        self.assertEqual(set(managers.mapped("place_count")), {2})

    def test_the_tree_follows_the_groups(self):
        self.store.inherited_ids = [(4, self.staff.id)]

        store = self._places(self.store)

        self.assertEqual(store.parent_id.group_id, self.staff)
        self.assertEqual(len(self._places(self.managers)), 2)

    def test_a_place_counts_the_doors_of_the_group(self):
        module = self.env["hr.rfid.webstack"].create(
            {
                "name": "Tree Module",
                "serial": "234751",
                "key": "0000",
                "hw_version": "10.3",
                "version": "1.35",
                "active": True,
                "tz": "Europe/Sofia",
                "company_id": self.env.company.id,
            }
        )
        ctrl = self.env["hr.rfid.ctrl"].create(
            {
                "name": "Tree Ctrl",
                "ctrl_id": 51,
                "serial_number": "7751",
                "webstack_id": module.id,
                "hw_version": "12",
                "sw_version": "030",
                "mode": 1,
                "inputs": 1,
                "outputs": 1,
                "readers": 1,
            }
        )
        front, back = (
            self.env["hr.rfid.door"].create(
                {
                    "name": name,
                    "number": number,
                    "controller_id": ctrl.id,
                    "company_id": self.env.company.id,
                }
            )
            for number, name in enumerate(("Tree Front", "Tree Back"), start=1)
        )
        self.staff.add_doors(front)
        self.office.add_doors(back)

        office = self._places(self.office)

        self.assertEqual(office.own_door_count, 1)
        self.assertEqual(office.door_count, 2)
        self.assertEqual(self.office.door_count, 2)

    def test_a_group_that_stands_alone_is_told_apart(self):
        """The screen opens on the groups that take part in an inheritance."""
        alone = self.env["hr.rfid.access.group"].create(
            {"name": "Tree Alone", "company_id": self.env.company.id}
        )

        self.assertFalse(self._places(alone).in_inheritance)
        self.assertTrue(self._places(self.staff).in_inheritance)
        self.assertEqual(
            set(self._places(self.managers).mapped("in_inheritance")), {True}
        )

    def test_a_place_opens_its_access_group(self):
        action = self._places(self.office).action_open_group()

        self.assertEqual(action["res_model"], "hr.rfid.access.group")
        self.assertEqual(action["res_id"], self.office.id)

    def test_the_tree_cannot_be_written_to(self):
        """NEGATIVE: it is a picture of the groups, changed only through them."""
        manager = new_test_user(
            self.env, login="tree_manager", groups="hr_rfid.hr_rfid_group_manager"
        )
        place = self._places(self.office).with_user(manager)

        self.assertEqual(place.name, "Tree Office")
        with self.assertRaises(AccessError):
            place.write({"name": "Renamed"})

    def test_another_companys_groups_are_not_in_ones_tree(self):
        """NEGATIVE: the tree shows the groups one may see, and no others."""
        elsewhere = self.env["res.company"].create({"name": "Tree Elsewhere"})
        foreign = self.env["hr.rfid.access.group"].create(
            {"name": "Tree Foreign", "company_id": elsewhere.id}
        )
        manager = new_test_user(
            self.env, login="tree_manager_2", groups="hr_rfid.hr_rfid_group_manager"
        )
        self.env.flush_all()
        self.Tree.invalidate_model()
        seen = self.Tree.with_user(manager).search(
            [("group_id", "in", (foreign | self.staff).ids)]
        )

        self.assertEqual(seen.group_id, self.staff)
