"""The barcode side of a module (``hr.rfid.webstack``): its barcode readers and
their door, and what the module tells about its barcode mode.

A module with barcode readers has no controller behind them: the reader port
of the module itself is the reader. So nothing here creates a controller (that
would send commands to a bus address that does not exist); the readers and
their door are created from the first sign of barcode traffic - a scan, the
module's own report of its capabilities, or its configuration page - and never
for a module that has none.
"""

import logging

from odoo import Command, api, fields, models
from odoo.exceptions import ValidationError
from odoo.tools import SQL
from odoo.tools.misc import get_lang

_logger = logging.getLogger(__name__)

# The reader port of the module behind a UART number of its configuration page
# (``/config.json`` -> ``uartConfig[].port``): UART0 is reader 1, UART2 reader 2.
BARCODE_READER_OF_UART = {0: 1, 2: 2}
# ``Uart::Usages::BARCODE`` of the firmware: the usage of a UART used for barcode.
UART_USAGE_BARCODE = 2


class HrRfidWebstackBarcode(models.Model):
    _inherit = "hr.rfid.webstack"

    barcode_reader_ids = fields.One2many(
        "hr.rfid.reader",
        "barcode_webstack_id",
        string="Barcode readers",
        help="The barcode readers of this module: number 1 is the entry reader, "
        "number 2 the exit reader. They are created when the module first tells "
        "about them: with a scan, when it connects, or when its settings are read.",
    )
    barcode_door_id = fields.Many2one(
        "hr.rfid.door",
        string="Barcode door",
        compute="_compute_barcode_door_id",
        help="The door the barcode readers of this module belong to. Put it in an "
        "access group to say who may pass with a barcode or QR code. Computed from "
        "the barcode readers of the module.",
    )
    barcode_cloud_use = fields.Boolean(
        string="Barcode checked by Odoo",
        readonly=True,
        copy=False,
        help="The module asks Odoo about the codes it does not know itself, as "
        "the module reports it.",
    )
    barcode_cloud_validation = fields.Boolean(
        string="Barcode decided by Odoo",
        readonly=True,
        copy=False,
        help="The module waits for the answer of Odoo before it opens the door, as "
        "the module reports it.",
    )
    barcode_local_fiscal = fields.Boolean(
        string="Fiscal receipt mode on the module",
        readonly=True,
        copy=False,
        help="The module checks fiscal receipts itself, as the module reports it. "
        "Codes of receipts are then handled by the module and not by Odoo.",
    )
    barcode_scan_count = fields.Integer(
        string="Barcode scans",
        compute="_compute_barcode_scan_count",
        help="How many barcode scans of this module are recorded. Computed from the "
        "barcode scans.",
    )

    @api.depends("barcode_reader_ids.door_ids")
    def _compute_barcode_door_id(self):
        for webstack in self:
            webstack.barcode_door_id = webstack.barcode_reader_ids.door_ids[:1]

    def _compute_barcode_scan_count(self):
        counts = {}
        if self.ids:
            groups = self.env["hr.rfid.barcode.scan"]._read_group(
                [("webstack_id", "in", self.ids)], ["webstack_id"], ["__count"]
            )
            counts = {webstack.id: count for webstack, count in groups}
        for webstack in self:
            webstack.barcode_scan_count = counts.get(webstack.id, 0)

    def action_open_barcode_scans(self):
        self.ensure_one()
        action = self.env["ir.actions.act_window"]._for_xml_id(
            "hr_rfid.hr_rfid_barcode_scan_action"
        )
        action["domain"] = [("webstack_id", "=", self.id)]
        action["context"] = {"search_default_webstack_id": self.id}
        return action

    def _bc_in_company_lang(self):
        """This module in the language of its company. What is written because of what
        it sent is for everybody who looks after it, so it is in that language and
        not in the one of whoever handles a request again."""
        self.ensure_one()
        company_lang = self.sudo().company_id.partner_id.lang
        return self.with_context(lang=get_lang(self.env, company_lang).code)

    def _bc_tell(self, description, payload, **vals):
        """A system event about what the module itself sent: its barcode requests,
        its own inputs and outputs, a report that was refused. The same one within a few minutes only counts
        up, unless the caller asks for a row for each (``sys_ev_own_row`` in the
        context). The action is named, because the search for the same event
        compares it and without one nothing is ever found to be the same."""
        self.ensure_one()
        return self.report_sys_ev(
            description, post_data=payload, sys_ev_dict={"event_action": "99", **vals}
        )

    # ------------------------------------------------------------------
    # Readers and door
    # ------------------------------------------------------------------
    def _bc_reader(self, number=1):
        """The module's barcode reader with this number (1 in, 2 out), made
        together with the door of the barcode readers when it is not there yet.

        Both readers belong to ONE door: a person who scans at either of them
        passes the same door, in or out. The door's company is the module's.
        """
        self.ensure_one()
        in_company_lang = self._bc_in_company_lang().env
        Reader = self.env["hr.rfid.reader"].sudo()
        readers = Reader.search([("barcode_webstack_id", "=", self.id)])
        reader = readers.filtered(lambda r: r.number == number)
        if reader.door_ids:
            return reader
        # Two first requests at once, one from each reader, do not see each other and
        # would make a door each. Both change the module, so the second one is run
        # again by Odoo and finds what the first one made.
        self.env.cr.execute(
            SQL(
                "UPDATE hr_rfid_webstack SET write_date = write_date WHERE id = %s",
                self.id,
            )
        )
        reader = reader or Reader.create(
            {
                "name": in_company_lang._("Barcode reader In")
                if number == 1
                else in_company_lang._("Barcode reader Out"),
                "number": number,
                "reader_type": "0" if number == 1 else "1",
                "mode": "01",
                "barcode_webstack_id": self.id,
            }
        )
        door = readers.door_ids[:1]
        if door:
            door.reader_ids = [Command.link(reader.id)]
        else:
            # The first reader, or somebody deleted the door: a door cannot be
            # added by hand, and without one every code would be refused.
            door = (
                self.env["hr.rfid.door"]
                .sudo()
                .create(
                    {
                        "name": in_company_lang._("Barcode %s", self.name),
                        "number": 1,
                        "card_type": self.env.ref(
                            "hr_rfid.hr_rfid_card_type_barcode"
                        ).id,
                        "reader_ids": [Command.link(reader.id)],
                    }
                )
            )
        return reader

    def _bc_take_over(self, source, replace_existing=False):
        """This module takes the place of ``source``: its barcode readers and
        their door come here with their access groups, schedules and history,
        as its controllers do. Without that the site would start with a new
        door nobody has access to.

        A module already connected may have made its own readers and door by
        its first scan. Those give way: what they recorded goes to the readers
        that come.

        :param replace_existing: the operator agreed to lose what is set on
            this module
        :return: the door that came, empty when there is none to bring
        """
        self.ensure_one()
        readers = source.sudo().barcode_reader_ids
        if not readers:
            return self.env["hr.rfid.door"]
        (source | self).check_access("write")
        own_readers = self.sudo().barcode_reader_ids
        own_door = own_readers.door_ids[:1]
        door = readers.door_ids[:1] or own_door
        given_up = own_door - door
        if given_up.access_group_ids and not replace_existing:
            raise ValidationError(
                self.env._(
                    "The new module already has a barcode door with access groups: "
                    "%s. Tick Replace Existing to give its place to the door of the "
                    "old module, or remove the door from its access groups first.",
                    given_up.name,
                )
            )
        if door:
            (readers | own_readers).door_ids = door
        env = self.sudo().env
        if given_up:
            for model in (
                "hr.rfid.barcode.scan",
                "hr.rfid.event.user",
                "hr.rfid.event.system",
            ):
                env[model].search([("door_id", "=", given_up.id)]).door_id = door
            env["hr.rfid.barcode.validator"].with_context(active_test=False).search(
                [("door_ids", "in", given_up.ids)]
            ).door_ids = [Command.unlink(given_up.id), Command.link(door.id)]
        for reader in own_readers:
            twin = readers.filtered(lambda r, number=reader.number: r.number == number)
            if twin:
                for model in ("hr.rfid.barcode.scan", "hr.rfid.event.user"):
                    env[model].search([("reader_id", "=", reader.id)]).reader_id = twin
                # Before the twin comes: a module has one reader of a number.
                reader.unlink()
        given_up._bc_unlink_without_readers()
        readers.barcode_webstack_id = self
        return door.with_env(self.env)

    def _bc_on_capabilities(self, cap, hello=False):
        """The module tells in its hello (and again in its heartbeat when it
        changes) how its barcode readers are set: ``cap.bc``.

        ``r`` lists the reader ports in barcode mode; ``cu`` and ``cv`` the two
        cloud flags; ``fq`` the local fiscal receipt mode. The readers are
        created for the listed ports; the flags are written only when they
        changed, as a heartbeat comes every few seconds.

        A hello without the block says the module has no reader port left (its
        flags are then off; the readers stay, their history hangs on them). A
        heartbeat without it says nothing has changed.
        """
        self.ensure_one()
        bc = cap.get("bc") if isinstance(cap, dict) else None
        if not isinstance(bc, dict):
            if not hello:
                return
            bc = {}
        ports = bc.get("r")
        for number in ports if isinstance(ports, list) else []:
            if number in (1, 2):
                self._bc_reader(number)
        flags = {
            "barcode_cloud_use": bool(bc.get("cu")),
            "barcode_cloud_validation": bool(bc.get("cv")),
            "barcode_local_fiscal": bool(bc.get("fq")),
        }
        changed = {name: value for name, value in flags.items() if self[name] != value}
        if changed:
            self.write(changed)

    def _bc_on_config(self, config):
        """The configuration page of the module (``/config.json``) says which of
        its UART ports are set to barcode: create their readers."""
        self.ensure_one()
        uarts = config.get("uartConfig") if isinstance(config, dict) else None
        for uart in uarts if isinstance(uarts, list) else []:
            if isinstance(uart, dict) and uart.get("usage") == UART_USAGE_BARCODE:
                number = BARCODE_READER_OF_UART.get(uart.get("port"))
                if number:
                    self._bc_reader(number)
