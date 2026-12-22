from contextlib import contextmanager

from odoo import _, api, exceptions, fields, models


class HrRfidReader(models.Model):
    _name = 'hr.rfid.reader'
    _inherit = ['mail.thread']
    _description = 'Reader'
    # The AI connector may find readers by their name.
    _mcp_search_by_name = True

    reader_types = [
        ('0', 'In'),
        ('1', 'Out'),
    ]

    reader_modes = [
        ('00', 'Unknown'),
        ('01', 'Card Only'),
        ('02', 'Card and Pin'),
        ('03', 'Card and Workcode'),
        ('04', 'Card or Pin'),
    ]

    name = fields.Char(
        string='Reader name',
        help='Give this reader a descriptive name to easily identify it. '
             'For example: "Main Entrance Reader" or "Server Room Exit".',
        default='Reader',
        tracking=True,
    )

    number = fields.Integer(
        string='Number',
        help='The physical reader number on the controller device (1-4). '
             'This corresponds to the terminal connection on the controller hardware.',
        index=True,
    )

    # TODO Rename to just 'type'
    reader_type = fields.Selection(
        selection=reader_types,
        string='Reader type',
        help='Defines the direction of access:\n'
             '• In: Entry reader - used when entering an area\n'
             '• Out: Exit reader - used when leaving an area\n'
             'This affects access logs and presence tracking.',
        # No default on purpose. It used to be '00', which is not one of the
        # choices: a reader made without a direction died on "wrong value".
        # A direction guessed for it would be worse - an exit counted as an
        # entry - so whoever makes a reader says which way it faces.
        required=True,
    )

    mode = fields.Selection(
        selection=reader_modes,
        string='Reader mode',
        help='Defines the authentication method required:\n'
             '• Card Only: Just scan your RFID card\n'
             '• Card and Pin: Scan card then enter PIN code\n'
             '• Card and Workcode: Scan card then enter work/project code\n'
             '• Card or Pin: Either scan card OR enter PIN (flexible)\n'
             'Note: Once set, Unknown mode cannot be selected again.',
        default='01',
        required=True,
    )

    # Bytes 2-3 of the reader in the controller's reader mode (commands F6
    # and D6): the mode the reader switches to by a time schedule and the
    # number of that schedule. They are set on the controller's own web page,
    # so the system keeps them as the controller reported them and sends them
    # back unchanged with every reader mode it sends.
    schedule_setting = fields.Char(
        string='Reader schedule setting',
        help='How the reader works by a time schedule, as the controller '
             'reported it: the mode it switches to and the number of the '
             'schedule. It is set on the controller itself and is kept when '
             'the reader mode is changed here.',
        readonly=True,
        copy=False,
    )
    mode_waits_to_be_sent = fields.Boolean(
        string='Mode waits to be sent',
        help='The reader mode was changed here before the controller reported '
             'its reader schedule setting. The mode is sent as soon as the '
             'controller reports it, so that the schedule set on the '
             'controller is kept.',
        readonly=True,
        copy=False,
    )

    controller_id = fields.Many2one(
        'hr.rfid.ctrl',
        string='Controller',
        help='The access control device that manages this reader. '
             'Controllers handle communication between readers and the system.',
        ondelete='cascade',
    )
    webstack_id = fields.Many2one(
        comodel_name='hr.rfid.webstack',
        string='Module',
        related='controller_id.webstack_id',
        help='The network module (webstack) that connects this reader\'s controller to the system. '
             'This is automatically determined by the controller.',
    )
    barcode_webstack_id = fields.Many2one(
        comodel_name='hr.rfid.webstack',
        string='Barcode module',
        help='The module whose barcode reader this is. Such a reader is not '
             'wired to a controller: it is the reader port of the module '
             'itself, and it is created when the module first tells about it: '
             'with a scan, when it connects, or when its settings are read. '
             'Number 1 is the entry reader, number 2 the exit reader. '
             'Set by the system only: it says whose scans the reader brings.',
        ondelete='cascade',
        index='btree_not_null',
        copy=False,
    )
    user_event_ids = fields.One2many(
        'hr.rfid.event.user',
        'reader_id',
        string='Events',
        help='History of all access events (card scans, entries, exits) '
             'that occurred at this reader. Useful for auditing and troubleshooting.',
    )

    door_ids = fields.Many2many(
        'hr.rfid.door',
        'hr_rfid_reader_door_rel',
        'reader_id',
        'door_id',
        string='Doors',
        help='Select which doors this reader can control. '
             'When access is granted, these doors will be unlocked. '
             'A reader can control multiple doors (e.g., main door + emergency exit).',
        ondelete='cascade',
    )

    door_id = fields.Many2one(
        'hr.rfid.door',
        string='Door',
        compute='_compute_reader_door',
        inverse='_inverse_reader_door',
        help='The primary door controlled by this reader. '
             'This field is shown when the reader controls exactly one door.',
    )

    door_count = fields.Char(
        compute='_compute_counts',
        string='Door Count',
        help='Number of doors controlled by this reader.',
    )
    user_event_count = fields.Char(
        compute='_compute_counts',
        string='Event Count',
        help='Total number of access events recorded by this reader.',
    )

    _barcode_reader_number_uniq = models.Constraint(
        'UNIQUE(barcode_webstack_id, number)',
        'A module has only one barcode reader with this number.',
    )

    @api.depends('door_ids', 'user_event_ids')
    def _compute_counts(self):
        for r in self:
            r.door_count = len(r.door_ids)
            r.user_event_count = len(r.user_event_ids)

    @api.depends('door_id.name')
    def _compute_reader_name(self):
        for record in self:
            record.name = record.door_id.name + ' ' + \
                          self.reader_types[int(record.reader_type)][1] + \
                          ' Reader'

    @api.depends('door_ids')
    def _compute_reader_door(self):
        for reader in self:
            if not reader.controller_id.is_relay_ctrl() and len(reader.door_ids) == 1:
                reader.door_id = reader.door_ids

    def _inverse_reader_door(self):
        for reader in self:
            reader.door_ids = reader.door_id

    def _bc_links(self):
        """The module and the doors of those of the readers that belong to a
        barcode module."""
        return {
            reader.id: (reader.barcode_webstack_id.id, frozenset(reader.door_ids.ids))
            for reader in self.sudo().filtered('barcode_webstack_id')
        }

    @contextmanager
    def _bc_links_kept(self, readers=None):
        """Nobody but the system says which module a barcode reader is of and
        which door it opens: whoever could, would let his people in at the door
        of another company, or take the reader its module is about to make. What
        is compared is the outcome, so every way to change it is covered.

        :param readers: a function that gives the readers to look at, asked
            before and after the change; these ones when it is not given
        """
        if self.env.su:
            yield
            return
        readers = readers or (lambda: self)
        before = readers()._bc_links()
        yield
        if readers()._bc_links() != before:
            raise exceptions.AccessError(
                self.env._(
                    'The barcode reader of a module and its door are set by the '
                    'system: they are made when the module first tells about '
                    'its reader. To move them to a new module, replace the old '
                    'module with it.'
                )
            )

    @api.model
    def _bc_refuse_added_by_hand(self, readers):
        """No barcode reader among those of a record somebody has just added."""
        if not self.env.su and readers._bc_links():
            raise exceptions.AccessError(
                self.env._(
                    'A barcode reader cannot be added by hand. It is made when '
                    'the module first tells about its reader.'
                )
            )

    @api.model_create_multi
    def create(self, vals_list):
        readers = super().create(vals_list)
        self._bc_refuse_added_by_hand(readers)
        return readers

    def write(self, vals):
        if not {'barcode_webstack_id', 'door_ids', 'door_id'} & vals.keys():
            return self._write_and_send(vals)
        with self._bc_links_kept():
            return self._write_and_send(vals)

    def _write_and_send(self, vals):
        for r in self:
            if ('mode' in vals and r.mode != '00' and vals.get('mode') == '00'):
                raise exceptions.ValidationError(
                    _("You can not change the reader mode to this value!")
                )
        if 'mode' not in vals or ('no_d6_cmd' in vals and vals['no_d6_cmd'] is True):
            if 'no_d6_cmd' in vals:
                vals.pop('no_d6_cmd')
            super(HrRfidReader, self).write(vals)
            return

        for reader in self:
            if 'no_d6_cmd' in vals:
                vals.pop('no_d6_cmd')
            old_mode = reader.mode
            super(HrRfidReader, reader).write(vals)
            new_mode = reader.mode

            if old_mode != new_mode and reader.controller_id:
                reader.controller_id._send_readers_mode()

    def unlink(self):
        # The door of a module's barcode readers is made with them and is
        # nothing without them.
        doors = self.sudo().filtered('barcode_webstack_id').door_ids
        res = super().unlink()
        doors._bc_unlink_without_readers()
        return res

    def button_door_list(self):
        self.ensure_one()
        return {
            'name': _('Doors using {}').format(self.name),
            'view_mode': 'list,form',
            'res_model': 'hr.rfid.door',
            'domain': [('id', 'in', [d.id for d in self.door_ids])],
            'type': 'ir.actions.act_window',
            # 'help': _('''<p class="o_view_nocontent">
            #         No events for this employee.
            #     </p>'''),
        }

    def button_event_list(self):
        self.ensure_one()
        return {
            'name': _('Events from {}').format(self.name),
            'view_mode': 'list,form',
            'res_model': 'hr.rfid.event.user',
            'domain': [('reader_id', '=', self.id)],
            'type': 'ir.actions.act_window',
            # 'help': _('''<p class="o_view_nocontent">
            #         No events for this employee.
            #     </p>'''),
        }
