from datetime import datetime

from odoo import _, api, fields, models
from odoo.exceptions import ValidationError


class SchEncoderRoom(models.Model):
    _name = 'rfid_pms_base.room'
    _description = 'Rooms'
    # The AI connector may find rooms by their name.
    _mcp_search_by_name = True
    _order = 'number'

    name = fields.Char(
        required=True,
        help="Friendly label for the room shown to the receptionist (e.g. 'Suite 101' or 'Twin Sea View'). The internal number below is the technical identifier used by the controller.",
    )
    group = fields.Char(
        default='Ungrouped',
        help="Optional grouping label used to split the kanban into columns (e.g. floor or wing). Rooms with the same group appear side by side.",
    )
    number = fields.Integer(
        string='Internal number',
        required=True,
        help="Numeric identifier the controller uses to address this room's door. Must be unique across the whole hotel; valid range 1–65535.",
    )
    company_id = fields.Many2one(
        'res.company',
        string='Company',
        default=lambda self: self.env.company,
        help="Company that owns the room. Hotel data is isolated per company; users only see rooms of their allowed companies.",
    )
    door_id = fields.Many2one(
        'hr.rfid.door',
        string='Room door',
        required=True,
        help="The controller door wired to this room's lock. The DND, Clean and Card-present flags shown on the kanban card mirror this door's hotel-mode state.",
    )
    access_group_id = fields.Many2one(
        'hr.rfid.access.group',
        string='Guest Group',
        required=True,
        help="Access group the issued guest cards are added to. Defines which doors a card can open (typically the room + common areas) and on what schedule.",
    )
    all_employee_ids = fields.Many2many(
        'hr.rfid.access.group.employee.rel',
        string='All employees',
        help='All employees that use this access group, including the ones from the inheritors',
        related='access_group_id.all_employee_ids',
    )

    all_contact_ids = fields.Many2many(
        'hr.rfid.access.group.contact.rel',
        string='All contacts',
        help='All contacts that use this access group, including the ones from the inheritors',
        related='access_group_id.all_contact_ids',
    )
    reservation = fields.Many2one(
        'res.partner',
        string='Reservation',
        compute='_compute_reservation',
        help="Parent partner that groups every guest card currently issued for this room. Empty when the room is free; populated automatically when the first card is encoded.",
    )

    hb_dnd = fields.Boolean(
        string='DND button pressed',
        related='door_id.hb_dnd',
        help="True when the guest pressed Do Not Disturb on the in-room console. Staff cards still open the door; cleaning carts visiting the room will see the DND flag on the kanban card.",
    )
    hb_clean = fields.Boolean(
        string='Clean button pressed',
        related='door_id.hb_clean',
        help="True when the guest requested cleaning from the in-room console. Visible to housekeeping on the kanban so they know which rooms to prioritise.",
    )
    hb_card_present = fields.Boolean(
        string='Present card in reader',
        related='door_id.hb_card_present',
        help="True while a card is inserted in the room's energy-saver reader. Used by the kanban to switch the guest icon between present / absent and to gate the Last Insert Card label.",
    )

    last_temperature = fields.Float(
        string='Temperature',
        compute='_compute_temperature',
        help="Room temperature reported by the BMS sensor. Currently a stub value until a BMS sensor module is connected.",
    )
    last_humidity = fields.Float(
        string='Humidity',
        compute='_compute_temperature',
        help="Room humidity reported by the BMS sensor. Currently a stub value until a BMS sensor module is connected.",
    )
    last_occupancy = fields.Char(
        string='Occupancy',
        compute='_compute_temperature',
        help="Occupancy state reported by the BMS sensor. Currently a stub value until a BMS sensor module is connected.",
    )
    last_insert_name = fields.Char(
        string='Last Insert Card',
        compute='_compute_last_insert_name',
        help="Name of the employee or guest whose card was last inserted at the room's energy-saver reader. Shown only while a card is currently in the reader.",
    )

    has_hotel_buttons = fields.Boolean(
        string='Has Do Not Disturb and Clean Buttons',
        compute='_compute_has_hotel_buttons',
        help="Whether the controller of the room has the Do Not Disturb and Clean buttons. Some hotel controllers have card readers only; the two buttons are then not shown on the room card.",
    )

    @api.depends('door_id.controller_id.hw_version')
    def _compute_has_hotel_buttons(self):
        for room in self:
            room.has_hotel_buttons = room.door_id.controller_id._has_hotel_buttons()

    @api.depends('hb_card_present')
    def _compute_last_insert_name(self):
        # Batched: one query for all rooms in self instead of N+1 — important
        # because the kanban renders this field on every card refresh.
        door_ids = self.mapped('door_id').ids
        last_event_per_door = {}
        if door_ids:
            grouped = self.env['hr.rfid.event.user']._read_group(
                domain=[('door_id', 'in', door_ids), ('event_action', 'in', ('7', '8', '9'))],
                groupby=['door_id'],
                aggregates=['id:max'],
            )
            event_ids = [event_id for __, event_id in grouped if event_id]
            events_by_id = {e.id: e for e in self.env['hr.rfid.event.user'].browse(event_ids)}
            last_event_per_door = {
                door.id: events_by_id[event_id]
                for door, event_id in grouped if event_id and event_id in events_by_id
            }
        for r in self:
            event = last_event_per_door.get(r.door_id.id)
            if event and event.event_action == '9':
                event = None  # taken out, so the card inside is not known here
            r.last_insert_name = (
                event and (event.employee_id.name or event.contact_id.name) or 'Unknown'
            )

    def _stays(self):
        """The accesses of the guests of these rooms, also of those who come later.

        A stay is an access to the group of the room itself, and has an end.
        The cleaners, whose group only includes it, and the maintenance, whose
        access has no end, are no guests.
        """
        # Whoever works at the reception need not see every contact and card.
        return self.sudo().access_group_id.contact_ids.filtered('expiration')

    def _current_stays(self):
        """The accesses of the reservation the room shows: who is in, and with
        nobody in, who comes first."""
        self.ensure_one()
        shown = self._stays_not_over() or self._stays()
        return shown.filtered(lambda rel: rel.contact_id.parent_id == shown[:1].contact_id.parent_id)

    def _stays_not_over(self):
        """Who is in and who comes later, in the order they come."""
        return self._stays()._goes_on().sorted(lambda rel: rel.activate_on or datetime.min)

    @api.depends('access_group_id.contact_ids.activate_on',
                 'access_group_id.contact_ids.expiration')
    def _compute_reservation(self):
        for r in self:
            r.reservation = r._current_stays()[:1].contact_id.parent_id

    def user_events_act(self):
        self.ensure_one()
        return self.with_context(res_model='hr.rfid.event.user').door_id.button_act_window()

    def toggle_hotel(self):
        self.ensure_one()
        self.check_access('read')
        button = self.env.context.get('btn', '')
        # On the door itself the buttons ask for the right to open and close it.
        # The reception switches them from the room, with the rights it always
        # needed for it, and opens no door with them.
        self.door_id.check_access('write')
        self.door_id.controller_id.check_access('write')
        door = self.door_id.sudo()
        if button == 'dnd':
            door.hb_dnd = not self.hb_dnd
        elif button == 'clean':
            door.hb_clean = not self.hb_clean
        elif button == 'guests':
            pass

    def _compute_temperature(self):
        # Stub values until a BMS sensor module supplies live data.
        for r in self:
            r.last_humidity = 45.7
            r.last_occupancy = 1
            r.last_temperature = 21.5

    @api.constrains('number')
    def _check_number(self):
        for record in self:
            if record.number < 1 or record.number > 65535:
                raise ValidationError(_('Room number have to be between 1 and 65535'))

    _unique_room_number = models.Constraint('unique(number)', "Duplicate room number.")
