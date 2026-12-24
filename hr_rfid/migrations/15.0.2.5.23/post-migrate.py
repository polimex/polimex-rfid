# Copyright 2026 Polimex Holding Ltd..
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
"""Inputs 8 and up were always read as "active when open", whatever the
controller said, and so were the inputs of a board attached to a relay
controller. Written back with the next change of any input, that turned the
emergency input over and the doors stayed open. Those controllers are asked
again, and nothing is written to them before they answer.

And a card given to another person took doors from access of theirs that had
expired, was used up or had not started: those doors are taken away."""

import logging

from odoo import SUPERUSER_ID, api

_logger = logging.getLogger(__name__)


def migrate(cr, version):
    if not version:
        return
    env = api.Environment(cr, SUPERUSER_ID, {"rfid_only_queue": True})
    _ask_for_the_inputs_again(env)
    _take_away_doors_of_idle_access(env)


def _ask_for_the_inputs_again(env):
    read = (
        env["hr.rfid.ctrl"]
        .with_context(active_test=False, from_controller=True)
        .search([("input_mask_ids", "!=", False)])
    )
    read_wrong = read.filtered(lambda c: c.inputs > 7 or c.is_relay_ctrl())
    (read - read_wrong).write({"inputs_known": True})

    read_wrong._hold_back_inputs()
    read_wrong.filtered("webstack_id.active").read_input_masks_cmd()


def _take_away_doors_of_idle_access(env):
    taken = env["hr.rfid.card.door.rel"]
    for model, holder in (
        ("hr.rfid.access.group.employee.rel", "employee_id"),
        ("hr.rfid.access.group.contact.rel", "contact_id"),
    ):
        idle = env[model].search([])._filter_inactive()
        for person in idle.mapped(holder):
            memberships = idle.filtered(
                lambda rel, person=person, holder=holder: rel[holder] == person
            )
            active = person.hr_rfid_access_group_ids._filter_active()
            doors = (
                memberships.access_group_id.all_door_ids.door_id
                - active.access_group_id.all_door_ids.door_id
            )
            taken |= taken.search(
                [(f"card_id.{holder}", "=", person.id), ("door_id", "in", doors.ids)]
            )
    if taken:
        _logger.info(
            "RFID: %s doors taken from cards whose holder has no access now", len(taken)
        )
        taken.unlink()
