from odoo import api, fields, models, tools


class HrRfidAccessGroupTree(models.Model):
    """The inheritance of the access groups, laid out as a tree to look at.

    A group may inherit several groups, and the hierarchy view draws a tree:
    every card under one parent. So this is not the groups themselves but
    their PLACES in the tree - a group that inherits two groups has two
    places, one under each. Nothing is stored: the places are read from the
    groups and their inheritance each time the screen is opened.

    At the top stand the groups that inherit nothing; under each, the groups
    that build on it.
    """

    _name = "hr.rfid.access.group.tree"
    _description = "Access Group Inheritance"
    _auto = False
    _order = "name, id"
    _rec_name = "name"

    group_id = fields.Many2one(
        "hr.rfid.access.group",
        string="Access Group",
        readonly=True,
        help="The access group shown at this place of the tree. A group that "
        "inherits several groups appears once under each of them.",
    )
    name = fields.Char(
        string="Name",
        readonly=True,
        help='The name of the access group, e.g. "Office Staff".',
    )
    parent_id = fields.Many2one(
        "hr.rfid.access.group.tree",
        string="Inherits From",
        readonly=True,
        help="The group above this one: this group opens all of its doors and "
        "adds its own. Empty for a group that inherits nothing.",
    )
    child_ids = fields.One2many(
        "hr.rfid.access.group.tree",
        "parent_id",
        string="Inherited By",
        readonly=True,
        help="The groups that build on this one: each of them opens the doors "
        "of this group as well as its own.",
    )
    company_id = fields.Many2one(
        "res.company",
        string="Company",
        readonly=True,
        help="The company the access group belongs to.",
    )
    in_inheritance = fields.Boolean(
        string="Takes Part In Inheritance",
        readonly=True,
        help="Set when the group inherits another group or is inherited by "
        "one. A group that stands alone has nothing to show in the tree "
        "and is left out of it unless the filter is removed.",
    )
    own_door_count = fields.Integer(
        string="Own Doors",
        compute="_compute_counts",
        help="How many doors are listed in this group itself, e.g. 3.",
    )
    door_count = fields.Integer(
        string="Doors",
        compute="_compute_counts",
        help="How many doors the group opens in all: its own and those of the "
        "groups it inherits, e.g. 3 own + 5 inherited = 8.",
    )
    employee_count = fields.Integer(
        string="Employees",
        compute="_compute_counts",
        help="How many employees are given this group directly, e.g. 12.",
    )
    contact_count = fields.Integer(
        string="Contacts",
        compute="_compute_counts",
        help="How many contacts (visitors, contractors) are given this group "
        "directly, e.g. 4.",
    )
    place_count = fields.Integer(
        string="Places In The Tree",
        compute="_compute_counts",
        help="In how many places of the tree this group stands. More than 1 "
        "means it inherits several groups and is shown under each of them.",
    )

    @api.depends("group_id")
    def _compute_counts(self):
        places = dict(
            self._read_group(
                [("group_id", "in", self.group_id.ids)], ["group_id"], ["__count"]
            )
        )
        for place in self:
            group = place.group_id
            place.own_door_count = len(group.door_ids)
            place.door_count = len(group.all_door_ids.mapped("door_id"))
            place.employee_count = len(group.employee_ids.mapped("employee_id"))
            place.contact_count = len(group.contact_ids.mapped("contact_id"))
            place.place_count = places.get(group, 0)

    def init(self):
        tools.drop_view_if_exists(self.env.cr, self._table)
        # A place is a path from a group that inherits nothing down to the
        # group shown. The inheritance has no cycles (the groups refuse one),
        # and the path is checked all the same, so the walk always ends.
        self.env.cr.execute("""
            CREATE OR REPLACE VIEW hr_rfid_access_group_tree AS (
                WITH RECURSIVE walk(group_id, path) AS (
                    SELECT g.id, ARRAY[g.id]
                      FROM hr_rfid_access_group g
                     WHERE NOT EXISTS (
                               SELECT 1
                                 FROM access_group_inheritance r
                                WHERE r.inheritor = g.id)
                    UNION ALL
                    SELECT r.inheritor, walk.path || r.inheritor
                      FROM walk
                      JOIN access_group_inheritance r
                        ON r.inherited = walk.group_id
                     WHERE NOT r.inheritor = ANY(walk.path)
                ),
                place AS (
                    SELECT row_number() OVER (ORDER BY path) AS id,
                           group_id,
                           path
                      FROM walk
                )
                SELECT place.id,
                       place.group_id,
                       g.name,
                       g.company_id,
                       above.id AS parent_id,
                       EXISTS (
                           SELECT 1
                             FROM access_group_inheritance r
                            WHERE r.inheritor = g.id
                               OR r.inherited = g.id) AS in_inheritance
                  FROM place
                  JOIN hr_rfid_access_group g
                    ON g.id = place.group_id
                  LEFT JOIN place above
                    ON above.path = place.path[1:cardinality(place.path) - 1]
                   AND cardinality(place.path) > 1
            )
        """)

    def action_open_group(self):
        """Open the access group that stands at this place."""
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "res_model": "hr.rfid.access.group",
            "res_id": self.group_id.id,
            "views": [(False, "form")],
            "target": "current",
        }
