"""The registry of barcode validators.

A code scanned by a module with a barcode reader is handed to the validators in
the order of their sequence; the first one that claims it decides. The shape
follows the barcode rules of core (``barcodes/models/barcode_rule.py``: a
sequence, a pattern, a type that other modules extend with ``selection_add``;
``barcodes/models/barcode_nomenclature.py``: the rules are tried in order and
the first match wins): the order and the switching off of a validator are
settings of the record, not the load order of modules.

A module that brings its own kind of code (a receipt, a ticket) adds a value to
``validator_type`` and a method ``_bc_decide_<value>(scan)`` that returns a
:class:`BarcodeVerdict`; the reasons it refuses for are values it adds to
``hr.rfid.barcode.scan.reason`` in the same way.
"""

import logging
import re
from dataclasses import dataclass

from odoo import api, fields, models
from odoo.exceptions import ValidationError

from .barcode_pattern import (
    PATTERN_CODE_MAX_CHARS,
    PatternNotCounted,
    PatternTooSlow,
    check_pattern,
)

_logger = logging.getLogger(__name__)

# What a card prints as its QR / barcode: the card number as 8 hexadecimal
# digits (hr.rfid.card.barcode_number).
CARD_CODE = re.compile(r"[0-9A-Fa-f]{8}")

GRANTED = "granted"
DENIED = "denied"
NOT_MINE = "not_mine"


@dataclass
class BarcodeVerdict:
    """What a validator says about a scanned code."""

    decision: str = NOT_MINE
    #: the person the code belongs to: an employee or a contact record, or None
    person: object = None
    #: the access card the code stands for, when it is one
    card: object = None
    #: why the code was refused: a value of ``hr.rfid.barcode.scan.reason``, shown to
    #: everybody in his own language
    reason: str = ""


class HrRfidBarcodeValidator(models.Model):
    _name = "hr.rfid.barcode.validator"
    _description = "Barcode Validator"
    _order = "sequence, id"

    name = fields.Char(
        required=True,
        translate=True,
        help='What this validator checks, for example "Access cards".',
    )
    sequence = fields.Integer(
        default=10,
        help="The validators are tried in this order; the first one that "
        "recognises the scanned code decides. The smaller number is tried first.",
    )
    active = fields.Boolean(
        default=True,
        help="Switch off to stop checking this kind of code without deleting the validator.",
    )
    company_id = fields.Many2one(
        "res.company",
        default=lambda self: self.env.company,
        help="The validator checks codes scanned on the modules of this company "
        "(and the companies they are shared with). A validator with no company "
        "checks the codes of every company; only the system administrator can "
        "add or change one.",
    )
    can_be_changed = fields.Boolean(
        compute="_compute_can_be_changed",
        help="Whether you may change this validator. One with no company decides for "
        "every company, so only the system administrator may. Computed from the "
        "company and from who is asking.",
    )
    door_ids = fields.Many2many(
        "hr.rfid.door",
        "hr_rfid_barcode_validator_door_rel",
        "validator_id",
        "door_id",
        string="Doors",
        # No doors means every door: a copy never loses them without a word.
        copy=True,
        help="The barcode doors this validator checks. Leave empty to check "
        "the codes scanned at every barcode door.",
    )
    pattern = fields.Char(
        string="Code pattern",
        help="A regular expression the whole scanned code must match for this "
        "validator to look at it, for example [0-9A-F]{8}. Leave empty to "
        "let the validator look at every code. With a pattern, codes longer "
        "than 1024 characters are not looked at.",
    )
    validator_type = fields.Selection(
        selection=[("card", "Access card")],
        string="Kind of code",
        required=True,
        default="card",
        help="What the code stands for. Access card: the 8 characters printed "
        "on a barcode or QR card, checked against the access rights of its holder.",
    )

    @api.depends("company_id")
    @api.depends_context("uid")
    def _compute_can_be_changed(self):
        # The company as saved: emptied on the screen, it can still be put back.
        administrator = self.env.user.has_group("base.group_system")
        for validator in self:
            saved = validator._origin
            validator.can_be_changed = administrator or not saved or saved.company_id

    @api.constrains("pattern")
    def _check_pattern(self):
        for validator in self.filtered("pattern"):
            try:
                check_pattern(validator.pattern)
            except PatternNotCounted as e:
                raise ValidationError(
                    self.env._(
                        "How long comparing a code with the pattern %(pattern)s could "
                        "take cannot be told in advance. Write it without conditions on "
                        "a group, without settings of one group such as %(setting)s and, "
                        "in the parts that repeat, without looking ahead or behind "
                        "%(look)s. To take capital and small letters alike, begin the "
                        "whole pattern with (?i).",
                        pattern=validator.pattern,
                        setting="(?i:...)",
                        look="(?=...)",
                    )
                ) from e
            except PatternTooSlow as e:
                raise ValidationError(
                    self.env._(
                        "Comparing a code with the pattern %(pattern)s could take too "
                        "long, because parts of it that repeat can take the same "
                        "characters. Say exactly which characters may repeat, for "
                        "example %(example)s and not %(wrong)s, or write how many at "
                        "most, such as %(limit)s in place of + or *, and put no "
                        "repeated part inside another one.",
                        pattern=validator.pattern,
                        example="[^-]+-[^-]+-[0-9]+",
                        wrong=".+-.+-[0-9]+",
                        limit="{1,9}",
                    )
                ) from e
            except (re.error, OverflowError, RecursionError) as e:
                raise ValidationError(
                    self.env._(
                        "The code pattern %(pattern)s cannot be read. Correct it, for "
                        "example %(example)s for 8 digits or letters from A to F, or "
                        "leave it empty to check every code.",
                        pattern=validator.pattern,
                        example="[0-9A-F]{8}",
                    )
                ) from e

    def write(self, vals):
        # The ORM checks the record rule before the change only: without this,
        # the manager of one company could empty the company of his validator
        # and have it decide at the doors of all the others.
        res = super().write(vals)
        if "company_id" in vals:
            self.check_access("write")
        return res

    # ------------------------------------------------------------------
    # Dispatcher
    # ------------------------------------------------------------------
    def _bc_claims(self, scan):
        """Whether this validator looks at the scanned code at all: the doors
        and the pattern (the company is asked by the search of ``_bc_decide``).
        A cheap test before the validator does any lookup. A code longer than
        any ticket has is not compared: a stranger chooses it, and the time of
        the comparison grows with it (see ``barcode_pattern``)."""
        self.ensure_one()
        if self.door_ids and scan.door_id not in self.door_ids:
            return False
        if not self.pattern:
            return True
        code = scan.code or ""
        return len(code) <= PATTERN_CODE_MAX_CHARS and bool(
            re.fullmatch(self.pattern, code)
        )

    @api.model
    def _bc_decide(self, scan):
        """Ask the validators, in order, about the scan.

        :return: ``(validator, verdict)`` of the first validator that claims
            the code; ``(empty record, None)`` when nobody does (an unknown
            code).
        """
        companies = scan.webstack_id._companies_served()
        for validator in self.search([("company_id", "in", [False, *companies.ids])]):
            if not validator._bc_claims(scan):
                continue
            decide = getattr(
                validator, "_bc_decide_%s" % validator.validator_type, None
            )
            if decide is None:
                _logger.warning(
                    "Barcode validator %s has the kind %r but no method to decide it.",
                    validator.id,
                    validator.validator_type,
                )
                continue
            verdict = decide(scan)
            if verdict is not None and verdict.decision != NOT_MINE:
                return validator, verdict
        return self.browse(), None

    # ------------------------------------------------------------------
    # The built-in validator: access cards
    # ------------------------------------------------------------------
    @api.model
    def _bc_find_card(self, webstack, code, door=None):
        """The access card a scanned code stands for, or an empty record.

        Found the way the controllers' reports find it: the card of the
        module's company or of a company the module is shared with; when
        several of them hold the same number, the one granted for this door.
        """
        cards = self.env["hr.rfid.card"]
        if not CARD_CODE.fullmatch(code or ""):
            return cards
        return webstack._find_card_by_number(
            cards.hex_to_w34(code),
            lambda card: bool(door) and door in card.door_rel_ids.door_id,
        )

    def _bc_decide_card(self, scan):
        """The rights of an access card scanned as a barcode or QR code.

        The same question the controllers with an external database ask when a
        card is presented (event 64): is the card ready, is its type the one of
        the door, is its holder's membership of an access group active with
        visits left, does the time schedule let it in now, has the minimum time
        between two passes gone by (``hr.rfid.card._doors_it_opens_now``). One
        source of truth for cards and barcodes.
        """
        card = self._bc_find_card(scan.webstack_id, scan.code, scan.door_id)
        if not card:
            return BarcodeVerdict(NOT_MINE)
        person = card.get_owner()
        if not person:
            return BarcodeVerdict(DENIED, card=card, reason="no_holder")
        opened = card._doors_it_opens_now(scan.door_id, scan.webstack_id._local_now())
        if scan.door_id and scan.door_id in opened:
            return BarcodeVerdict(GRANTED, person=person, card=card)
        return BarcodeVerdict(DENIED, person=person, card=card, reason="no_access_now")
