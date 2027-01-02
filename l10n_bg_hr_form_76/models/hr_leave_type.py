import re

from odoo import api, fields, models

# The legend of form 76 is Cyrillic: a Latin letter that looks the same, typed
# on a Latin keyboard, prints alike but the sheet counts it in no column. The
# same letters the Bulgarian time-off catalog turns into Cyrillic in its own
# field (l10n_bg_hr_holidays, L10N_BG_FORM76_LATIN_TO_CYRILLIC), so a type
# shows one letter whichever field holds it.
LATIN_TO_CYRILLIC = str.maketrans("AaBCcEeHKMOoPpTXxy", "АаВСсЕеНКМОоРрТХху")
# The letter field of the Bulgarian time-off catalog, when it is installed;
# the sheet prints that one and falls back to this module's own when it is
# empty (reports/report_form_76_bg.py).
CATALOG_CODE = "l10n_bg_form76_code"
LATIN_LETTER = re.compile("[A-Za-z]")


def form76_code_in_cyrillic(code):
    """``code`` with its Latin look-alikes made Cyrillic, when that leaves it
    all Cyrillic; a code that also holds a Latin letter without a Cyrillic
    twin ("NA", the type without a letter) stays as it was typed, rather than
    becoming a mix of the two alphabets."""
    cyrillic = code.translate(LATIN_TO_CYRILLIC)
    return code if LATIN_LETTER.search(cyrillic) else cyrillic


class HolidaysType(models.Model):
    _inherit = "hr.work.entry.type"

    form76_code = fields.Char(
        "Form 76 Code",
        default="NA",
        help="The letter Form 76 marks the days of this time off with, in Cyrillic: "
        "О - annual leave, М - maternity leave, Б - sick leave, Д - public duties, "
        "А - with the permission of the management. "
        "The days are counted in the column of the letter.",
    )
    form76_code_from_catalog = fields.Boolean(
        compute="_compute_form76_code_from_catalog",
        help="The Bulgarian time-off catalog holds this type's Form 76 letter, "
        "so the sheet prints that one.",
    )
    form76_law_reason = fields.Char(
        "Legal Grounds",
        default="чл. 155, ал. 1 от Кодекса на труда /КТ/",
        help="The article of the Bulgarian Labour Code, or of another act, that gives "
        "this time off. Printed on the time-off request.",
    )
    form76_description = fields.Text(
        "Form 76 Note",
        help="When this type of time off is used, for your own reference. "
        "It is not printed.",
    )

    @api.depends(lambda self: [CATALOG_CODE] if CATALOG_CODE in self._fields else [])
    def _compute_form76_code_from_catalog(self):
        has_catalog = CATALOG_CODE in self._fields
        for leave_type in self:
            leave_type.form76_code_from_catalog = bool(
                has_catalog and leave_type[CATALOG_CODE]
            )

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            self._form76_code_in_cyrillic(vals)
        return super().create(vals_list)

    def write(self, vals):
        self._form76_code_in_cyrillic(vals)
        return super().write(vals)

    @api.model
    def _form76_code_in_cyrillic(self, vals):
        """The Form 76 letter in ``vals`` with its Latin look-alikes made
        Cyrillic, as the legend of the sheet writes them."""
        if vals.get("form76_code"):
            vals["form76_code"] = form76_code_in_cyrillic(vals["form76_code"])
