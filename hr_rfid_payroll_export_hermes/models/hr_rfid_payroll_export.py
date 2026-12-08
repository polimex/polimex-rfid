from odoo import api, fields, models
from odoo.exceptions import ValidationError

# The HeRMeS import sheet "Data for entries and exits from the access control
# system": a text file of this name, replaced on every export.
HERMES_FILENAME = "IMP_PA_CHECKINS.TXT"
# Column 5, "device code": a constant in the sheet.
HERMES_DEVICE = "AUTO"
HERMES_DIRECTION = {"in": "IN", "out": "OUT"}
# Lines end with CR LF - an assumption: the sheet does not say which line end
# HeRMeS reads; to be confirmed with its vendor (README, "Known issues").
HERMES_LINE_END = "\r\n"


class HrRfidPayrollExport(models.Model):
    _inherit = "hr.rfid.payroll.export"

    target = fields.Selection(
        selection_add=[("hermes", "HeRMeS")],
        ondelete={"hermes": "cascade"},
    )
    hermes_org_code = fields.Char(
        string="Organisation code",
        tracking=True,
        help="The code of your organisation in HeRMeS - the first column of "
        "every line of the file. Ask the HeRMeS administrator for it; Latin "
        "letters, digits and signs only.",
    )

    @api.constrains("target", "hermes_org_code")
    def _check_hermes_org_code(self):
        for profile in self.filtered(lambda p: p.target == "hermes"):
            code = (profile.hermes_org_code or "").strip()
            if not code:
                raise ValidationError(
                    self.env._(
                        "Fill in the HeRMeS organisation code (export %s).",
                        profile.name,
                    )
                )
            if not (code.isascii() and code.isprintable()) or ";" in code:
                raise ValidationError(
                    self.env._(
                        "The HeRMeS organisation code may hold only Latin "
                        "letters, digits and signs, without ';' (export %s).",
                        profile.name,
                    )
                )

    def _allowed_sources(self):
        if self.target == "hermes":
            return ["passes"]
        return super()._allowed_sources()

    def _identifier_problem(self, value):
        problem = super()._identifier_problem(value)
        if problem or self.target != "hermes":
            return problem
        if not (value.isascii() and value.isdigit()):
            return self.env._(
                "%(identifier)s '%(value)s' is not a number, and HeRMeS takes "
                "numbers only",
                identifier=self._identifier_label(),
                value=value,
            )
        return False

    def _build_file(self, rows):
        """IMP_PA_CHECKINS.TXT: org code; local time; person; IN/OUT; AUTO."""
        if self.target != "hermes":
            return super()._build_file(rows)
        code = self.hermes_org_code.strip()
        lines = (
            ";".join(
                (
                    code,
                    row["time"].strftime("%Y-%m-%d %H:%M:%S"),
                    row["identifier"],
                    HERMES_DIRECTION[row["direction"]],
                    HERMES_DEVICE,
                )
            )
            + HERMES_LINE_END
            for row in rows
        )
        return "".join(lines).encode("ascii"), HERMES_FILENAME
