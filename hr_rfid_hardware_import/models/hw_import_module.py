from odoo import api, fields, models
from odoo.exceptions import UserError, ValidationError

from ..helpers import allowlist

#: The TCP port range an address may carry.
PORT_RANGE = range(1, 65536)


class HwImportModule(models.Model):
    _name = "hr.rfid.hw.import.module"
    _description = "Surveyed Module"
    _order = "ip"

    run_id = fields.Many2one(
        "hr.rfid.hw.import.run",
        required=True,
        ondelete="cascade",
        index=True,
        help="The survey that found this module.",
    )
    source = fields.Selection(
        [
            ("broadcast", "Found on the network"),
            ("manual", "Added by address"),
        ],
        required=True,
        default="broadcast",
        help="How the module got into the survey: answered the network search, "
        "or was typed in by address (a module behind a router).",
    )
    ip = fields.Char(
        string="Address",
        required=True,
        help="Address the module is reached at, e.g. 192.168.1.50.",
    )
    port = fields.Integer(
        default=80,
        required=True,
        help="HTTP port of the module's local interface; 80 unless forwarded.",
    )
    hostname = fields.Char(string="Name", help="Name the module reports for itself.")
    mac = fields.Char(string="MAC address", help="Hardware address the module reports.")
    serial = fields.Char(
        string="Serial number",
        index=True,
        help="Serial number of the module; identifies it in this system.",
    )
    hw_version = fields.Char(
        string="Hardware version",
        help="Module generation as it reports it (10.3, 50.1, 100.1, 100.2).",
    )
    fw_version = fields.Char(
        string="Firmware", help="Firmware version the module reports."
    )
    bridge_port = fields.Integer(
        string="Bridge port",
        help="Port of the module's raw bridge, reported at discovery; not used.",
    )
    dev_found = fields.Integer(
        string="Controllers seen",
        help="How many controllers the module currently sees on its bus.",
    )
    server_url = fields.Char(
        string="Reports to today",
        help="Which server the module reports to today. Shown only so you know who "
        "owns it; the survey never changes it.",
    )
    status = fields.Selection(
        [
            ("new", "New"),
            ("known", "Already in this system"),
            ("unreachable", "Not reachable"),
        ],
        default="new",
        required=True,
        index=True,
        help="New: not registered here yet. Already in this system: a module with "
        "this serial exists here. Not reachable: it did not answer.",
    )
    existing_webstack_id = fields.Many2one(
        "hr.rfid.webstack",
        string="Already registered as",
        ondelete="set null",
        index="btree_not_null",
        help="The module record that already exists here with the same serial.",
    )
    include = fields.Boolean(
        default=True,
        help="Read this module's controllers and include it in the import. "
        "Modules already in this system are left out unless you tick them.",
    )
    waits_for_number = fields.Boolean(
        string="No serial number yet",
        readonly=True,
        help="The module answered that its serial number is not issued yet, so it is left out of the import. "
        "It is ticked again when it says its number before the controllers of the survey are read.",
    )
    module_username = fields.Selection(
        [("admin", "admin"), ("sdk", "sdk")],
        default="sdk",
        help="Account on the module, only needed when it requires a password for reads.",
    )
    module_password = fields.Char(
        groups="base.group_system",
        help="Password for that account. The survey clears it when it ends, and after a day without "
        "activity; a module you import carries it on its own record, as any module added by hand.",
    )
    config_json = fields.Text(
        string="Configuration read",
        help="The module configuration as read, with keys and passwords removed.",
    )
    read_state = fields.Selection(
        [
            ("pending", "Not read yet"),
            ("reading", "Reading"),
            ("done", "Read"),
            ("failed", "Failed"),
        ],
        default="pending",
        required=True,
        help="How far the reading of this module's controllers has got.",
    )
    read_error = fields.Text(
        string="Reading problem", help="Why reading this module failed, if it did."
    )
    ctrl_ids = fields.One2many(
        "hr.rfid.hw.import.ctrl",
        "module_id",
        string="Controllers",
        help="The controllers found on this module.",
    )
    ctrl_count = fields.Integer(
        string="Number of controllers",
        compute="_compute_counts",
        help="Controllers the module sees on its bus. Fewer than the site has means a controller is "
        "off or unplugged; check the module's list after Check again.",
    )
    webstack_id = fields.Many2one(
        "hr.rfid.webstack",
        string="Imported as",
        ondelete="set null",
        index="btree_not_null",
        help="The module record created or reused by the import.",
    )
    pointed_at = fields.Datetime(
        string="Pointed here on",
        help="When the module was told to report to this server.",
    )
    pointed_by_id = fields.Many2one(
        "res.users",
        string="Pointed here by",
        ondelete="set null",
        index="btree_not_null",
        help="Who told the module to report to this server.",
    )

    _ip_port_uniq = models.Constraint(
        "UNIQUE (run_id, ip, port)", "This address is already in the survey."
    )

    @api.constrains("serial", "run_id")
    def _check_serial_unique_in_run(self):
        for module in self.filtered("serial"):
            twin = self.search(
                [
                    ("run_id", "=", module.run_id.id),
                    ("serial", "=", module.serial),
                    ("id", "!=", module.id),
                ],
                limit=1,
            )
            if twin:
                raise ValidationError(
                    self.env._(
                        "Module %(serial)s is already in the survey at %(ip)s.",
                        serial=module.serial,
                        ip=twin.ip,
                    )
                )

    @api.constrains("ip", "port")
    def _check_address(self):
        # The address goes into the URL of every request; anything but a bare
        # address would reach a page outside the module's read-only interface.
        for module in self:
            try:
                allowlist.check_host(module.ip)
            except allowlist.ForbiddenHost as exc:
                if exc.reason == "bad_ip":
                    message = self.env._(
                        "'%(ip)s' is not a valid IP address; write it as four numbers from 0 to "
                        "255 without leading zeros, e.g. 192.168.1.50.",
                        ip=module.ip,
                    )
                elif exc.reason == "zone":
                    message = self.env._(
                        "'%(ip)s' carries a network zone (the part after %%); a module "
                        "address never needs it, remove it.",
                        ip=module.ip,
                    )
                else:
                    message = self.env._(
                        "'%(ip)s' is not a module address. Enter only the IP address or the name of the module, "
                        "e.g. 192.168.1.50, and the port in its own field.",
                        ip=module.ip,
                    )
                raise ValidationError(message) from None
            if module.port not in PORT_RANGE:
                raise ValidationError(
                    self.env._("The port must be a number from 1 to 65535.")
                )

    @api.depends("ctrl_ids")
    def _compute_counts(self):
        for module in self:
            module.ctrl_count = len(module.ctrl_ids)

    def _display_address(self):
        self.ensure_one()
        return (
            self.ip if self.port in (80, 0, False) else "%s:%s" % (self.ip, self.port)
        )

    def _auth(self):
        self.ensure_one()
        if self.sudo().module_password:
            return (self.module_username or "sdk", self.sudo().module_password)
        return None

    def action_probe(self):
        """Ask the module again who it is and what it sees (synchronous, quick)."""
        set_aside = self.filtered(
            lambda module: (
                not module.run_id._probe_module(module)
                and module.status != "unreachable"
            )
        )
        return set_aside._say_why_they_were_set_aside() or True

    def _why_it_was_set_aside(self):
        self.ensure_one()
        return self.env._(
            "The module at %(ip)s was set aside: %(reason)s",
            ip=self._display_address(),
            reason=self.read_error,
        )

    def _say_why_they_were_set_aside(self):
        """The message for the person who has just asked these modules."""
        if not self:
            return False
        return {
            "type": "ir.actions.client",
            "tag": "display_notification",
            "params": {
                "type": "warning",
                "message": " ".join(m._why_it_was_set_aside() for m in self),
                "sticky": True,
                "next": {"type": "ir.actions.act_window_close"},
            },
        }

    def action_point_to_server(self):
        """The only write to a device this module ever makes - on request.

        Reuses the standard module setup of the access control module, so the
        device is configured exactly as if it had been added there.
        """
        self.ensure_one()
        if not self.webstack_id:
            raise UserError(
                self.env._(
                    "Import the module first; then it can be pointed to this server."
                )
            )
        if self.existing_webstack_id:
            # Registered here before the survey: it already reports here, and
            # pointing it again would restart a working module for nothing.
            raise UserError(
                self.env._(
                    "Module %(ip)s was already registered in this system before the survey; it is not pointed again.",
                    ip=self._display_address(),
                )
            )
        if self.sudo().module_password and not self.webstack_id.module_password:
            self.webstack_id.sudo().write(
                {
                    "module_username": self.module_username,
                    "module_password": self.sudo().module_password,
                }
            )
        message, controllers_port_is_taken = (
            self.webstack_id._set_it_up_to_report_here()
        )
        self.write(
            {"pointed_at": fields.Datetime.now(), "pointed_by_id": self.env.user.id}
        )
        self.run_id.message_post(
            body=self.env._(
                "Module %(name)s at %(ip)s was told to report to this server.",
                name=self.webstack_id.name,
                ip=self._display_address(),
            )
        )
        if controllers_port_is_taken:
            self.run_id.message_post(
                body=self.env._(
                    "%(module)s: %(message)s",
                    module=self._display_address(),
                    message=message,
                )
            )
        return True

    def action_enable_module(self):
        """Switch the imported module on in this system (a database change only)."""
        self.ensure_one()
        if not self.webstack_id:
            raise UserError(
                self.env._("Import the module first; then it can be enabled.")
            )
        self.webstack_id.sudo().write({"active": True})
        self.run_id.message_post(
            body=self.env._(
                "Module %(name)s is now enabled in this system.",
                name=self.webstack_id.name,
            )
        )
        return True
