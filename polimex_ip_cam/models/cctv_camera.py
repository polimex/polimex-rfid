import hmac
import logging
import re
import secrets
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from odoo import Command, _, api, fields, models
from odoo.tools.date_utils import all_timezones

from odoo.addons.hr_rfid.models.hr_rfid_webstack import get_local_ip

from ..controllers.anpr_controller import (
    HEARTBEAT_CLOCK_DRIFT_TOLERANCE,
)
from ..helpers.camera_api import (
    HikvisionCamera,  # import our Hikvision-specific class
)
from .event_snapshots import snapshot_to_keep

_logger = logging.getLogger(__name__)

# Hikvision ISAPI ANPR `barrierGateCtrlType`. '1' = the camera drove the barrier
# open for an in-list plate. This is NOT a reliable allow/deny signal: on
# installations where the camera does not control the barrier the field is
# always '0', even for recognised whitelist plates (confirmed in production on
# DS-TCG406-E V5.4.4 - the push omits the list-match result entirely, listType
# arrives empty). The granted/denied decision for user events is therefore taken
# from this camera's own plate lists in Odoo (cctv.camera.rfid.rel), NOT from
# this field. The constant is kept only as a descriptive hint in the
# unknown-plate system-event text (see docs/SECURITY_AUDIT_2026-06.md, H5).
BARRIER_GATE_IN_LIST = '1'

# put POSIX 'Etc/*' entries at the end to avoid confusing users - see bug 1086728
_tzs = [(tz, tz) for tz in sorted(all_timezones, key=lambda tz: tz if not tz.startswith('Etc/') else '_')]
def _tz_get(self):
    return _tzs


EVENT_PATH = '/ipcam/anpr/event'
# This system's own event address in any form it was ever given out: alone,
# with the serial number of the camera, or with its key.
OWN_EVENT_ADDRESS = re.compile(re.escape(EVENT_PATH) + r'(?:/[^/?#]*)?(?=[?#]|$)')
KEY_NOT_SHOWN = '***'


#: How many plates travel in ONE queued command during a list sync. The
#: camera API takes a list natively (LicensePlateInfoList / VCLDataList);
#: one-command-per-plate turned a 600-plate reload into 600 round trips and
#: 600 protocol rows. A refused batch is split in two by the executor until
#: the culprit is isolated, so per-plate diagnosis survives batching.
PLATE_SYNC_BATCH = 50
#: How long a silent camera is left before it is asked again: as long as it has
#: been silent, within these limits. It is asked again soon after it is back,
#: and one that is off for a weekend is not called every minute.
SILENCE_PAUSE_MIN = timedelta(minutes=1)
SILENCE_PAUSE_MAX = timedelta(minutes=5)
#: Changes of plates that wait this long need a person, whatever keeps them.
WAITING_IS_TOLD_AFTER = timedelta(minutes=30)
#: With nobody to tell, how often that is written on the camera.
NOBODY_TOLD_IS_NOTED_EVERY = timedelta(days=1)
#: The activity type of the warning, apart from what people plan themselves.
PLATES_WARNING = 'polimex_ip_cam.mail_activity_plates_not_sent'


class CctvCamera(models.Model):
    _name = 'cctv.camera'
    _description = 'CCTV Camera Management'
    # The AI connector may find cameras by their name.
    _mcp_search_by_name = True
    _inherit = ['mail.thread', 'mail.activity.mixin', 'balloon.mixin']

    # Original fields (unchanged)
    name = fields.Char(string='Name', required=True, tracking=True,
                       help="Camera name for easy identification")
    active = fields.Boolean(
        string='Active',
        default=True,
        help="Uncheck to archive the camera. Inactive cameras no longer receive commands or accept push events; existing plate-list records remain for history.",
    )
    company_id = fields.Many2one(
        comodel_name='res.company',
        string='Company',
        default=lambda self: self.env.company,
        help="Company that owns the camera. Cameras are isolated per company; record rules prevent users seeing devices outside their allowed companies.",
    )
    tz = fields.Selection(
        selection=_tzs, string='Timezone',
        # The camera's timezone is a property of its physical location, so prefer
        # the company's timezone over the session user's (who may be elsewhere).
        default=lambda self: self.env.company.partner_id.tz or self.env.context.get('tz'),
        help="The timezone of the camera's location. The camera's on-screen clock "
             "(burned onto recordings) and the plate timestamps are set in this "
             "timezone; Odoo stores everything in UTC and converts."
    )

    tz_offset = fields.Char(
        compute='_compute_tz_offset',
        string='Timezone offset',
        help="UTC offset string derived from the timezone above. Sent to the camera when synchronising clocks.",
    )

    behind_nat = fields.Boolean(
        string='Behind NAT',
        help="Camera is behind a NAT (Network Address Translation) router",
        default=False,
    )
    ip_address = fields.Char(string='IP Address', required=True, tracking=True,
                             help="Camera IP address")
    port = fields.Integer(string='Port', default=80, tracking=True,
                          help="Camera port (usually 80 or 8000)")
    username = fields.Char(string='Username', default='admin', tracking=True,
                           help="Camera access username")
    password = fields.Char(
        string='Password',
        groups='polimex_ip_cam.group_cctv_manager',
        help="Camera access password. Restricted to CCTV managers - it is the "
             "credential an attacker would need; do not expose it to plain "
             "CCTV users or in shared exports.")
    brand = fields.Selection([
        ('hikvision', 'Hikvision'),
        ('dahua', 'Dahua'),
        ('onvif_generic', 'ONVIF (generic)'),
    ], string='Brand', required=True, default='hikvision', tracking=True,
        help="Camera brand. 'ONVIF (generic)' is set by network discovery for a "
             "non-Hikvision device that answered ONVIF - it supports the standard "
             "ONVIF surface (video, device info) but not the Hikvision-specific "
             "ANPR/plate-list features.")
    model = fields.Char(string='Model', tracking=True,
                        help="Camera model (obtained via ISAPI)", readonly=True, copy=False)
    serial_number = fields.Char(string='Serial Number', tracking=True,
                                help="Camera serial number", readonly=True, copy=False)
    sub_serial_number = fields.Char(
        string='Sub-Serial (Device UUID)', tracking=True, index=True, readonly=True, copy=False,
        help="Short device serial the camera reports as 'deviceUUID' in ANPR "
             "events (ISAPI subSerialNumber). A camera that has not used its own "
             "address yet is known by it; afterwards the key in the address says "
             "which camera sends. Filled automatically on Check Connection, or "
             "learned from the first event received from the camera's IP.")
    event_secret = fields.Char(
        string='Event Key', required=True, readonly=True, copy=False,
        default=lambda self: self._new_event_secret(),
        init_storage='_init_event_secret',
        groups='polimex_ip_cam.group_cctv_manager',
        help="The secret end of the address this camera sends its plates to. "
             "Made by the system, different for every camera.")
    event_address_key = fields.Selection(
        selection=[
            ('serial', "Old address"),
            ('secret', "Address with a key"),
        ],
        string='Sends To', readonly=True, copy=False,
        help="Which address the camera used last. Once it has used the one with "
             "a key, its serial number alone is no longer accepted.")
    old_address_refused_at = fields.Datetime(
        string='Refused Since', readonly=True, copy=False,
        help="When something sent with the serial number of this camera was "
             "first refused after the camera had used its address with a key. "
             "Cleared when the camera uses that address again.")
    firmware = fields.Char(string='Firmware', tracking=True,
                           help="Camera firmware version", readonly=True, copy=False)
    description = fields.Text(string='Description',
                              help="Additional camera information")
    server_setup = fields.Text(string="Server Setup",
                               help="Camera server setup configuration (param=value per line)")
    entrance_setup = fields.Text(string="Entrance Setup",
                               help="Camera entrance setup configuration (param=value per line)")
    snapshot = fields.Image(
        string="Snapshot", copy=False,
        help="Camera snapshot image (base64 encoded)",
        # default=''   # TODO - set a default image
    )

    # Integration type to separate logic (discovery, configuration, event processing)
    integration_type = fields.Selection(
        selection=[
            ('anpr', 'ANPR IP Camera'),
            ('cctv_cam', 'IP CCTV Camera'),
            ('cctv_nvr', 'IP CCTV Network Video Recorder'),
        ], string='Integration Type',
        default='anpr',
        help="Type of integration logic used for this camera")

    connection_status = fields.Selection(
        selection=[
        ('unknown', 'Not checked yet'),
        ('connected', 'Online'),
        ('unreachable', 'Not reachable'),
        ('auth_failed', 'Wrong credentials'),
        ('protocol_error', 'Unexpected response'),
        ('error', 'Error'),
        ('failed', 'Failed'),  # legacy value, re-classified on next check
    ],
        string='Connection Status',
        default='unknown', copy=False,
        tracking=True,
        help="Latest connection check result")
    connection_message = fields.Char(
        string='Connection Details',
        compute='_compute_connection_message',
        help="Plain-language explanation of the latest connection status and "
             "what to do about it.")
    last_seen = fields.Datetime(
        string='Last Seen Online',
        readonly=True, copy=False,
        help="When the camera last answered a connection check successfully.")
    connection_error_detail = fields.Text(
        string='Technical Details',
        readonly=True, copy=False,
        help="Raw error returned by the last failed connection check "
             "(for support/diagnostics).")
    last_heart_beat = fields.Datetime(
        string='Last Heartbeat',
        help="Last successful received HeartBeat from the camera",
        readonly=True, copy=False)
    reader_ids = fields.Many2many(
        comodel_name='hr.rfid.reader',
        string='Reader',
        help="RFID reader linked to this camera",
        ondelete='cascade',
        copy=False,
    )
    door_id = fields.One2many(
        comodel_name='hr.rfid.door',
        inverse_name='camera_id',
        help="RFID doors whose readers are wired to this camera. Card assignments on these doors are mirrored to the camera's plate whitelist automatically.",
    )
    # Intermediate relations to link RFID cards with a list category
    rfid_rel_ids = fields.One2many(
        comodel_name='cctv.camera.rfid.rel',
        inverse_name='camera_id',
        string='RFID Card Relations',
        help="Relations linking this camera with RFID cards and their list types"
    )
    # Computed Many2many field for easy access to all linked RFID cards
    rfid_card_ids = fields.Many2many(
        comodel_name='hr.rfid.card',
        compute='_compute_rfid_card_ids',
        string='RFID Cards',
        help="Flat view of every RFID card registered with this camera, across all list categories. Convenience field for searches and reports.",
    )
    rfid_whitelist_count = fields.Integer(
        string='Whitelist Count',
        compute='_compute_list_counts', store=True,
        help="Live count of plates classified as Whitelist (auto-grant). Used by the smart button on the form.",
    )
    rfid_blacklist_count = fields.Integer(
        string='Blacklist Count',
        compute='_compute_list_counts', store=True,
        help="Live count of plates classified as Blacklist (auto-deny). Used by the smart button on the form.",
    )
    plates_waiting_count = fields.Integer(
        string='Plates Not Sent Yet', compute='_compute_plates_waiting_count',
        help="Plates whose latest change has not reached the camera yet. Until "
             "then the camera goes by what it was told before. Computed from the "
             "Camera Commands that have a Waiting Since; it cannot be searched "
             "or summed.")
    plates_stopped_count = fields.Integer(
        string='Plates Not Sent Any More', compute='_compute_plates_waiting_count',
        help="Of the Plates Not Sent Yet, those the camera refused too many "
             "times: they wait for Send Now. Computed from the Camera Commands "
             "without a Next Try; it cannot be searched or summed.")
    plates_silent_since = fields.Datetime(
        string='Plates Not Answered Since', readonly=True, copy=False,
        help="Since when the camera does not answer when it is sent plates. "
             "Empty while it answers.")
    plates_next_try = fields.Datetime(
        readonly=True, copy=False,
        help="A camera that does not answer, or cannot be asked, is not sent plates "
             "before this.")
    plates_silence_told = fields.Boolean(
        string='Silence Told', readonly=True, copy=False,
        help="Somebody was already told that the camera does not answer when it is "
             "sent plates. Begins anew when it answers.")
    plates_failing_since = fields.Datetime(
        string='Sending Plates Fails Since', readonly=True, copy=False,
        help="Since when an error in the program stops the sending of plates to "
             "this camera, or its address cannot be used. Empty while they are sent.")
    plates_reason = fields.Char(
        string='Why Plates Are Not Sent', readonly=True, copy=False,
        help="What the camera answered instead of taking the plates because it is "
             "not ready, or why it could not be asked at all. Empty when it gives "
             "no answer, and when an error in the program stops the sending: that "
             "is in the server log.")
    plates_nobody_told_on = fields.Datetime(
        string='Nobody Told On', readonly=True, copy=False,
        help="When it was last written on the camera that it does not take its "
             "plates and that there is nobody to tell. Empty once somebody was told.")

    @api.depends('tz')
    def _compute_tz_offset(self):
        for cam in self:
            cam.tz_offset = datetime.now(ZoneInfo(cam.tz or 'GMT')).strftime('%z')

    @api.depends('connection_status')
    def _compute_connection_message(self):
        # Plain-language, actionable copy - what happened and what to do - kept
        # out of the server log (operators read the log; users read the form).
        messages = {
            'unknown': self.env._("Not checked yet. Use “Check Connection” to test."),
            'connected': self.env._("Online - the camera is reachable and responding."),
            'unreachable': self.env._(
                "Camera not reachable. Check that it is powered on, the network "
                "cable, and that the IP address is correct."),
            'auth_failed': self.env._(
                "Wrong username or password for the camera. Update the "
                "credentials and check again."),
            'protocol_error': self.env._(
                "The camera answered but in an unexpected format "
                "(wrong model or firmware?)."),
            'error': self.env._("Connection error - see the technical details below."),
            'failed': self.env._(
                "Connection failed. Run “Check Connection” for an updated diagnosis."),
        }
        for cam in self:
            cam.connection_message = messages.get(cam.connection_status, '')

    @api.depends('rfid_rel_ids.card_id')
    def _compute_rfid_card_ids(self):
        for rec in self:
            rec.rfid_card_ids = rec.rfid_rel_ids.mapped('card_id')

    @api.depends('rfid_rel_ids.list_category')
    def _compute_list_counts(self):
        for rec in self:
            rec.rfid_whitelist_count = len(rec.rfid_rel_ids.filtered(lambda r: r.list_category == 'whitelist'))
            rec.rfid_blacklist_count = len(rec.rfid_rel_ids.filtered(lambda r: r.list_category == 'blacklist'))

    def _compute_plates_waiting_count(self):
        waiting = self.env['cctv.camera.command'].search(
            [('camera_id', 'in', self.ids), ('waiting_since', '!=', False)]
        ).grouped('camera_id')
        for camera in self:
            stopped, going = set(), set()
            for command in waiting.get(camera, []):
                (going if command.retry_on else stopped).update(
                    entry.get('plateNum') for entry in command._plate_entries())
            camera.plates_waiting_count = len(stopped | going)
            camera.plates_stopped_count = len(stopped - going)

    @api.depends('model', 'name', 'brand')
    def _compute_display_name(self):
        for record in self:
            brand_dict = dict(record._fields['brand'].selection)
            brand_label = brand_dict.get(record.brand, record.brand)
            # The model is read from the camera; until then only the brand shows.
            details = f"{brand_label}/ {record.model}" if record.model else brand_label
            record.display_name = f"{record.name or ''} ({details})"

    def action_show_reader(self):
        reader_action = self.env['ir.actions.act_window']._for_xml_id('hr_rfid.hr_rfid_reader_action')
        reader_action['domain'] = [('camera_id', 'in', self.ids)]
        reader_action['context'] = {'create': False}
        reader_action['name'] = _('%s Readers', self.name)
        return reader_action

    @api.model_create_multi
    def create(self, vals_list):
        new_records = self.env['cctv.camera']
        for vals in vals_list:
            new_record = super().create(vals)
            if self.env.context.get('no_hardware_commands'):
                # A migrated camera gets its readers and door from the source,
                # each carrying its own origin. Manufacturing them here would
                # leave two sets in the target with no way to tell which one
                # the historical events belong to.
                new_records += new_record
                continue
            reader_in_id = self.env['hr.rfid.reader'].sudo().create([{
                'name': _('In Reader %s', new_record.name),
                'reader_type': '0', # In reader
                'mode': '01',
                'number': 1,
                'camera_id': new_record.id,
            }])
            reader_out_id = self.env['hr.rfid.reader'].sudo().create([{
                'name': _('Out Reader %s', new_record.name),
                'reader_type': '1', # Out reader
                'mode': '01',
                'number': 2,
                'camera_id': new_record.id,
            }])
            door_id = self.env['hr.rfid.door'].sudo().create([{  # Create a door for the reader
                'name': _('Door %s', new_record.name),
                'reader_ids': [Command.link(reader_in_id.id),Command.link(reader_out_id.id)],
                'card_type': self.env.ref('hr_rfid.hr_rfid_card_type_8').id,
                'number': 1,
            }])
            new_record.reader_ids = [Command.link(reader_in_id.id),Command.link(reader_out_id.id)]
            new_records += new_record
        return new_records

    lp_record_shape = fields.Selection(
        [('full', "Full record"),
         ('no_card', "Without the linked card number"),
         ('no_times', "Without validity times")],
        default='full', required=True, copy=False,
        help="What a plate record sent to this camera may contain. Filled in "
             "automatically: when the camera refuses a detail (some firmware "
             "versions do), the record is retried without it and the accepted "
             "form is remembered here, so every later plate goes straight "
             "through. Entry and exit decisions are unaffected - they are "
             "taken by the lists in this system, not by these details.",
    )

    def get_api(self):
        # Always connect to the admin-configured endpoint. The ANPR webhook
        # must never feed an IP from the (unauthenticated) event body into
        # this credentialed client - see anpr_controller for the SSRF context.
        self.ensure_one()
        return HikvisionCamera(self.ip_address, self.port, self.username, self.password,
                               tz=self.tz, record_shape=self.lp_record_shape)

    # ── The address a camera sends its events to ──────────────

    @api.model
    def _new_event_secret(self):
        return secrets.token_urlsafe(16)

    def _init_event_secret(self):
        """The cameras from before the update get a key each.

        Odoo fills a new column with one value for all rows, and that would
        be one key for all cameras.
        """
        self.env.cr.execute("SELECT id FROM cctv_camera WHERE event_secret IS NULL")
        for (camera_id,) in self.env.cr.fetchall():
            self.env.cr.execute(
                "UPDATE cctv_camera SET event_secret = %s WHERE id = %s",
                [self._new_event_secret(), camera_id])

    def _event_address(self, setup_url=None):
        """The address for this camera, with its key.

        :param setup_url: the ``url`` of its Server Setup. An address of this
            system in it, read back from the camera with the serial number, gets
            the key; any other address is the administrator's own and stays.
        """
        self.ensure_one()
        address = '%s/%s' % (EVENT_PATH, self.event_secret)
        if not setup_url:
            return address
        return OWN_EVENT_ADDRESS.sub(lambda _found: address, setup_url)

    def _without_event_secret(self, value):
        """The text of ``value`` as it may be shown and stored: the database
        takes no zero byte."""
        self.ensure_one()
        return str(value).replace(self.event_secret, KEY_NOT_SHOWN).replace('\0', '')

    @api.model
    def _camera_of_event_address(self, key):
        """The camera whose address ends with ``key``, or an empty recordset.

        The serial number, printed on the camera, is accepted only until the
        camera has used its own key once.
        """
        cameras = self.sudo()
        if not key:
            return cameras.browse()
        # Compared here and not in the search: how long it takes says nothing
        # about how much of a guessed key is right.
        given = key.encode()
        for camera in cameras.search([('event_secret', '!=', False)]):
            if hmac.compare_digest(camera.event_secret.encode(), given):
                return camera
        return cameras.search([
            ('sub_serial_number', '=', key), ('event_address_key', '!=', 'secret'),
        ], limit=1)

    def _note_event_address(self, key):
        """Remember that the camera has sent something to the address with ``key``."""
        self.ensure_one()
        used = 'secret' if key and hmac.compare_digest(self.event_secret.encode(), key.encode()) else 'serial'
        # Never back to the serial number: whoever knows it would undo the key.
        if self.event_address_key not in (used, 'secret'):
            self.event_address_key = used
        if used == 'secret' and self.old_address_refused_at:
            self.old_address_refused_at = False

    def _note_old_address_refused(self):
        """Something sent for this camera without its key was refused: the form
        says so. Once, not for every plate, until the key is used again."""
        for camera in self:
            if camera.event_address_key == 'secret' and not camera.old_address_refused_at:
                camera.old_address_refused_at = fields.Datetime.now()

    @api.model
    def _resolve_anpr_camera(self, device_uuid, src_ip, source_verify_on):
        """Map an ANPR webhook event to its cctv.camera.

        The camera reports its ISAPI ``subSerialNumber`` as the event
        ``deviceUUID`` (e.g. ``GN9163457``), which differs from the full
        ``serialNumber`` (e.g. ``DS-TCG406-E 20260120AIGN9163457``). Match in
        order:
          1. stored ``sub_serial_number`` == deviceUUID (canonical);
          2. ``serial_number`` == deviceUUID (firmwares that report the full
             serial as deviceUUID);
          3. only when the source IP is trusted (source verification on), the
             request IP - and learn/store the deviceUUID on that camera so
             subsequent events match directly.

        ``device_uuid`` comes from the unauthenticated event body, so it is only
        ever used to look up an existing record, never to create one; the IP
        fallback is the trusted anchor. Returns an (empty) cctv.camera recordset.
        """
        Camera = self.sudo()

        def _single(domain):
            # Never guess: an identity matching >1 camera is a duplicate
            # serial/sub-serial/IP misconfiguration - booking the event against
            # whichever row the DB returns first could attribute it to the wrong
            # camera/company. Refuse and log loudly so the duplicate gets fixed.
            recs = Camera.search(domain)
            if len(recs) > 1:
                _logger.error(
                    "ANPR identity matched %s cameras for %s (ids %s); refusing "
                    "to guess - fix the duplicate serial/sub-serial/IP.",
                    len(recs), domain, recs.ids)
                return Camera.browse()
            return recs

        camera = Camera.browse()
        if device_uuid:
            camera = _single([('sub_serial_number', '=', device_uuid)])
            if not camera:
                camera = _single([('serial_number', '=', device_uuid)])
        if not camera and source_verify_on and src_ip:
            by_ip = _single([('ip_address', '=', src_ip)])
            if by_ip:
                if device_uuid and not by_ip.sub_serial_number:
                    by_ip.sub_serial_number = device_uuid
                    _logger.info(
                        "Learned ANPR deviceUUID %s for camera %s (id %s).",
                        device_uuid, by_ip.name, by_ip.id)
                camera = by_ip
        return camera

    def action_check_connection(self):
        """
        When the camera brand is hikvision, instantiate the HikvisionCamera API class and use it.
        Update the record's connection_status and, if available, update the camera's model and serial number.
        Also, check the HTTP host configuration and time configuration.
        """
        address_refused = ''
        for rec in self:
            if rec.brand == 'hikvision':
                with HikvisionCamera(rec.ip_address, rec.port, rec.username, rec.password) as cam_api:
                    result = cam_api.check_connection()
                rec._apply_connection_result(result)
                if result.get("status") == "connected":
                    rec.model = result.get("model")
                    rec.serial_number = result.get("serial")
                    rec.sub_serial_number = result.get("subserial")
                    rec.firmware = result.get("firmware")
                    address_refused = rec._send_http_host()
                    rec.action_set_entrance_param()
                    rec.action_get_snapshot()
            else:
                rec._apply_connection_result({
                    "status": "unknown",
                    "error": _("No camera API for brand '%s'.", rec.brand),
                })
        # Feedback for the button click (single record): green when online,
        # otherwise the plain-language reason - never a raw stack/telemetry dump.
        if len(self) == 1:
            if self.connection_status == 'connected' and address_refused:
                return self.balloon_warning_sticky(
                    title=self.env._("Connection check"),
                    message=self.env._(
                        "The camera is online but did not accept the address it sends its "
                        "plates to: %(reason)s. Check that its user may change settings, then "
                        "press \"Set Push Server Information\".",
                        reason=address_refused))
            if self.connection_status == 'connected':
                return self.balloon_success(
                    title=_("Camera online"), message=self.connection_message)
            return self.balloon_warning_sticky(
                title=_("Connection check"), message=self.connection_message)
        return True

    def _apply_connection_result(self, result):
        """Store a classified connection result: status + raw detail + last-seen.

        Logs at WARNING only when the state *changes*, so a permanently
        unreachable/misconfigured camera does not spam the operator log on
        every poll (the previous code logged ERROR on each call). The
        user-facing explanation lives in the computed ``connection_message``.
        """
        self.ensure_one()
        status = result.get("status", "error")
        raw = result.get("error") or ""
        previous = self.connection_status
        vals = {
            "connection_status": status,
            "connection_error_detail": raw if status != 'connected' else False,
        }
        if status == 'connected':
            vals["last_seen"] = fields.Datetime.now()
        self.write(vals)
        if status != previous:
            if status == 'connected':
                _logger.info("Camera %s is back online.", self.name)
            else:
                _logger.warning("Camera %s connection %s: %s",
                                self.name, status, raw or "no detail")
        return True

    def action_get_http_host(self):
        """
        Retrieve the camera's HTTP host configuration, store it in server_setup as param=value lines,
        and display a user-friendly balloon message with bullet points.
        """
        for rec in self:
            if rec.brand == 'hikvision':
                with HikvisionCamera(rec.ip_address, rec.port, rec.username, rec.password) as cam_api:
                    result = cam_api.get_http_host()
                    if result.get("status") == "success":
                        config_dict = result.get("response", {})

                        # 1) Flatten nested dict keys: ANPR.detectionUpLoadPicturesType -> 'all'
                        def flatten_dict(d, parent_key='', sep='.'):
                            items = []
                            for k, v in d.items():
                                new_key = f"{parent_key}{sep}{k}" if parent_key else k
                                if isinstance(v, dict):
                                    items.extend(flatten_dict(v, new_key, sep=sep).items())
                                else:
                                    items.append((new_key, v))
                            return dict(items)

                        flattened = flatten_dict(config_dict)

                        # 2) Convert flattened dict to param=value lines for server_setup
                        param_value_lines = []
                        for k, v in flattened.items():
                            param_value_lines.append(f"{k}={rec._without_event_secret(v)}")
                        rec.server_setup = "\n".join(param_value_lines)

                        # 3) Build a user-friendly balloon message (bullet‐point style)
                        #    e.g. "• ipAddress: 192.168.48.2"
                        lines = [_("HTTP Host Configuration:")]
                        for k, v in flattened.items():
                            lines.append(f"• {k}: {rec._without_event_secret(v)}")
                        balloon_msg = "\n".join(lines)

                        # 4) Return a success balloon with the formatted message
                        # return self.balloon_success_sticky(
                        #     title=_("HTTP Host Configuration Read"),
                        #     message=balloon_msg
                        # )
                    else:
                        # On failure, return a danger balloon with the error
                        error_msg = _("Failed to read HTTP host configuration: %s") % result.get("error")
                        return self.balloon_danger_sticky(
                            title=_("HTTP Host Configuration Read Failed"),
                            message=error_msg
                        )
            else:
                rec.message_post(body="HTTP host configuration read not implemented for brand " + rec.brand)
        return True

    def _send_http_host(self):
        """
        Задава HTTP host конфигурация на камерата, като използва стойностите от server_setup.
        server_setup трябва да бъде във формат "param=value" на отделни редове.
        Ключовете с точкова нотация се преобразуват в вложени структури.

        :return: why the camera did not accept it, without its key; empty when it did
        """
        self.ensure_one()

        def parse_server_setup(setup_text):
            """
            Преобразува конфигурационния текст от server_setup във вложен речников формат.
            Ако ключът съдържа точка ('.'), той се разбива и създава вложена структура.
            """
            config = {}
            for line in setup_text.splitlines():
                if '=' in line:
                    key, value = line.split('=', 1)
                    key = key.strip()
                    value = value.strip()
                    if '.' in key:
                        parts = key.split('.')
                        d = config
                        for part in parts[:-1]:
                            if part not in d:
                                d[part] = {}
                            d = d[part]
                        d[parts[-1]] = value
                    else:
                        config[key] = value
            return config

        # Парсиране на self.server_setup във вложен речников формат.
        config = {}
        if self.server_setup:
            config = parse_server_setup(self.server_setup)

        # Приложете дефолтни стойности за липсващи ключове.
        config.setdefault('id', '1')
        # The address ends with the camera's own key, so every
        # notification - ANPR event AND heartbeat - says which camera
        # sends it. This holds behind NAT, where the source and body IPs
        # do not, and nobody else can guess it.
        config['url'] = self._event_address(config.get('url'))
        config.setdefault('protocolType', 'HTTP')
        config.setdefault('parameterFormatType', 'XML')
        config.setdefault('addressingFormatType', 'ipaddress')
        config.setdefault('ipAddress', get_local_ip())
        config.setdefault('portNo', '80')
        config.setdefault('userName', '')
        config.setdefault('httpAuthenticationMethod', 'none')

        # Process nested ANPR block.
        if not isinstance(config.get('ANPR'), dict):
            config['ANPR'] = {}
        config['ANPR'].setdefault('detectionUpLoadPicturesType', 'all')

        # Process nested SubscribeEvent block.
        if not isinstance(config.get('SubscribeEvent'), dict):
            config['SubscribeEvent'] = {}
        # Keep the default within typical ISAPI limits. The HTTP-host
        # capabilities advertise a max (180 on the DS-TCG406-E); the API
        # layer clamps this to the camera's real range before sending.
        config['SubscribeEvent'].setdefault('heartbeat', '30')
        config['SubscribeEvent'].setdefault('eventMode', 'all')

        config.setdefault('enabled', 'true' if self.active else 'false')

        with HikvisionCamera(self.ip_address, self.port, self.username, self.password) as cam_api:
            result = cam_api.set_http_host(config)
        if result.get("status") == "success":
            return ''
        reason = self._without_event_secret(result.get("error") or result.get("status"))
        _logger.warning("Camera %s (id %s) did not accept the address for its events: %s", self.name, self.id, reason)
        return reason

    def action_set_http_host(self):
        for rec in self:
            if rec.brand == 'hikvision':
                refused = rec._send_http_host()
                if refused:
                    return self.balloon_danger_sticky(
                        title=self.env._("HTTP Host Configuration Set Failed"),
                        message=self.env._("Failed to set HTTP host configuration: %s", refused)
                    )
                return self.balloon_success(
                    title=self.env._("HTTP Host Configuration Set"),
                    message=self.env._("HTTP host configuration set successfully.")
                )
            else:
                rec.message_post(body="HTTP host configuration not implemented for brand " + rec.brand)
        return True

    def action_get_entrance_param(self):
        """
        Извлича entrance параметрите от камерата и ги записва във rec.entrance_setup във формат 'param=value'.
        При това вложената структура се представя с точкова нотация.
        """

        def flatten_dict(d, parent_key='', sep='.'):
            """
            Преобразува вложен речник/списък в плосък речник с ключове във формат 'a.b.0.c'
            """
            items = []
            if isinstance(d, list):
                for index, item in enumerate(d):
                    new_key = f"{parent_key}{sep}{index}" if parent_key else str(index)
                    if isinstance(item, (dict, list)):
                        items.extend(flatten_dict(item, new_key, sep=sep).items())
                    else:
                        items.append((new_key, item))
            elif isinstance(d, dict):
                for k, v in d.items():
                    new_key = f"{parent_key}{sep}{k}" if parent_key else k
                    if isinstance(v, (dict, list)):
                        items.extend(flatten_dict(v, new_key, sep=sep).items())
                    else:
                        items.append((new_key, v))
            else:
                items.append((parent_key, d))
            return dict(items)
        for rec in self:
            if rec.brand == 'hikvision':
                with HikvisionCamera(rec.ip_address, rec.port, rec.username, rec.password) as cam_api:
                    result = cam_api.get_entrance_param()
                    if result.get("status") == "success":
                        # Плоско представяне на получената вложена структура
                        flattened = flatten_dict(result.get("response", {}))
                        # Преобразуване във формат "ключ=стойност" на отделни редове
                        param_value_lines = [f"{k}={v}" for k, v in flattened.items()]
                        rec.entrance_setup = "\n".join(param_value_lines)

                        # Показване на конфигурацията със bullet points
                        lines = [_("Entrance Configuration:")]
                        for k, v in flattened.items():
                            lines.append(f"• {k}: {v}")
                        rec.message_post(body="\n".join(lines))
                    else:
                        return self.balloon_danger_sticky(
                            title=_("Entrance Configuration Retrieval Failed"),
                            message=_("Failed to retrieve entrance configuration: %s") % result.get("error")
                        )
            else:
                rec.message_post(body="Entrance configuration retrieval not implemented for brand " + rec.brand)
        return True

    def action_set_entrance_param(self):
        """
        Задава entrance параметрите на камерата чрез API, като прочита конфигурацията от
        rec.entrance_setup (форматирана като "param=value" на редове), възстановява вложената структура
        с unflatten_dict и задава дефолтни стойности, ако липсват данни.
        """

        def unflatten_dict(flat_dict, sep='.'):
            """
            Възстановява вложена структура от плосък речник с ключове във формат 'a.b.0.c'
            """
            output = {}
            for composite_key, value in flat_dict.items():
                keys = composite_key.split(sep)
                current = output
                for i, key in enumerate(keys):
                    if key.isdigit():
                        key = int(key)
                    if i == len(keys) - 1:
                        if isinstance(current, list):
                            while len(current) <= key:
                                current.append(None)
                            current[key] = value
                        else:
                            current[key] = value
                    else:
                        next_key = keys[i + 1]
                        if isinstance(current, list):
                            # Ако текущият контейнер е списък, гарантираме че има елемент на позиция key
                            while len(current) <= key:
                                current.append({} if not next_key.isdigit() else [])
                            if not ((next_key.isdigit() and isinstance(current[key], list)) or
                                    (not next_key.isdigit() and isinstance(current[key], dict))):
                                current[key] = {} if not next_key.isdigit() else []
                            current = current[key]
                        else:
                            # Текущият контейнер е речник
                            if next_key.isdigit():
                                if key not in current or not isinstance(current.get(key), list):
                                    current[key] = []
                            else:
                                if key not in current or not isinstance(current.get(key), dict):
                                    current[key] = {}
                            current = current[key]
            return output

        def parse_entrance_setup(setup_text):
            """
            Преобразува текста от rec.entrance_setup във flat речник (ключ=стойност на редове)
            """
            flat_config = {}
            for line in setup_text.splitlines():
                if '=' in line:
                    key, value = line.split('=', 1)
                    flat_config[key.strip()] = value.strip()
            return flat_config

        for rec in self:
            if rec.brand == 'hikvision':
                # Прочитаме flat конфигурацията от rec.entrance_setup, ако има такава
                flat_config = {}
                if rec.entrance_setup:
                    flat_config = parse_entrance_setup(rec.entrance_setup)
                nested_config = unflatten_dict(flat_config)

                # Основни параметри
                nested_config.setdefault('laneNum', '1')
                nested_config.setdefault('bEnable', 'true')
                nested_config.setdefault('ctrlMode', '2')
                nested_config.setdefault('relateTriggerMode', '0')

                # vehControlMeasure
                if not isinstance(nested_config.get('vehControlMeasure'), dict):
                    nested_config['vehControlMeasure'] = {}
                nested_config['vehControlMeasure'].setdefault('plateNumFuzzyEnabled', 'false')
                nested_config['vehControlMeasure'].setdefault('plateNumOnlyEnable', 'true')
                nested_config['vehControlMeasure'].setdefault('plateNumColorEnable', 'false')
                nested_config['vehControlMeasure'].setdefault('personVerificationType', 'plateAssociatedFace')

                # vehInfoManagList - очакваме списък с 4 елемента
                default_info = [
                    {'vehInfoManagNum': '0', 'barrierGateOper': '0', 'relayOutAlarmEnable': 'false',
                     'upAlarmEnable': 'false', 'hostUpAlarmEnable': 'false', 'emailAlarmEnable': 'false'},
                    {'vehInfoManagNum': '1', 'barrierGateOper': '0', 'relayOutAlarmEnable': 'false',
                     'upAlarmEnable': 'false', 'hostUpAlarmEnable': 'false', 'emailAlarmEnable': 'false'},
                    {'vehInfoManagNum': '2', 'barrierGateOper': '1', 'relayOutAlarmEnable': 'false',
                     'upAlarmEnable': 'false', 'hostUpAlarmEnable': 'false', 'emailAlarmEnable': 'false'},
                    {'vehInfoManagNum': '3', 'barrierGateOper': '0', 'relayOutAlarmEnable': 'false',
                     'upAlarmEnable': 'false', 'hostUpAlarmEnable': 'false', 'emailAlarmEnable': 'false'}
                ]
                if 'vehInfoManagList' not in nested_config or not isinstance(nested_config['vehInfoManagList'], list):
                    nested_config['vehInfoManagList'] = default_info
                else:
                    for i, default_entry in enumerate(default_info):
                        if i < len(nested_config['vehInfoManagList']):
                            for key, val in default_entry.items():
                                nested_config['vehInfoManagList'][i].setdefault(key, val)
                        else:
                            nested_config['vehInfoManagList'].append(default_entry)

                # relayList - очакваме списък с 2 елемента
                default_relay = [
                    {'relayNum': '1', 'relayFunction': '1', 'relayOutTime': '350'},
                    {'relayNum': '2', 'relayFunction': '2', 'relayOutTime': '350'}
                ]
                if 'relayList' not in nested_config or not isinstance(nested_config['relayList'], list):
                    nested_config['relayList'] = default_relay
                else:
                    for i, default_entry in enumerate(default_relay):
                        if i < len(nested_config['relayList']):
                            for key, val in default_entry.items():
                                nested_config['relayList'][i].setdefault(key, val)
                        else:
                            nested_config['relayList'].append(default_entry)

                # IOAlarmList - очакваме списък с 3 елемента
                default_io = [
                    {'IOAlarmNum': '1', 'IOAlarmType': '0'},
                    {'IOAlarmNum': '2', 'IOAlarmType': '0'},
                    {'IOAlarmNum': '3', 'IOAlarmType': '0'}
                ]
                if 'IOAlarmList' not in nested_config or not isinstance(nested_config['IOAlarmList'], list):
                    nested_config['IOAlarmList'] = default_io
                else:
                    for i, default_entry in enumerate(default_io):
                        if i < len(nested_config['IOAlarmList']):
                            for key, val in default_entry.items():
                                nested_config['IOAlarmList'][i].setdefault(key, val)
                        else:
                            nested_config['IOAlarmList'].append(default_entry)

                # Останали параметри
                nested_config.setdefault('notCloseCarFollow', 'true')

                if not isinstance(nested_config.get('bigCarKeepOpen'), dict):
                    nested_config['bigCarKeepOpen'] = {}
                nested_config['bigCarKeepOpen'].setdefault('enabled', 'false')
                nested_config['bigCarKeepOpen'].setdefault('duration', '3')

                if not isinstance(nested_config.get('ParkingDetection'), dict):
                    nested_config['ParkingDetection'] = {}
                nested_config['ParkingDetection'].setdefault('enabled', 'false')
                nested_config['ParkingDetection'].setdefault('judgeTime', '5')

                if not isinstance(nested_config.get('MasterSlaveMode'), dict):
                    nested_config['MasterSlaveMode'] = {}
                nested_config['MasterSlaveMode'].setdefault('enabled', 'false')
                nested_config['MasterSlaveMode'].setdefault('Ipv4Address', '0.0.0.0')
                nested_config['MasterSlaveMode'].setdefault('portNo', '80')
                nested_config['MasterSlaveMode'].setdefault('username', 'admin')
                nested_config['MasterSlaveMode'].setdefault('uploadMode', 'mutilUpload')
                nested_config['MasterSlaveMode'].setdefault('uploadWaitTime', '500')
                nested_config['MasterSlaveMode'].setdefault('plateNumTolerantEnabled', 'false')
                nested_config['MasterSlaveMode'].setdefault('triggerSnapEnabled', 'false')
                nested_config['MasterSlaveMode'].setdefault('password', 'None')

                with HikvisionCamera(rec.ip_address, rec.port, rec.username, rec.password) as cam_api:
                    result = cam_api.set_entrance_param(nested_config)
                    if result.get("status") == "success":
                        return self.balloon_success(
                            title=_("Entrance Configuration Set"),
                            message=_("Entrance configuration set successfully.")
                        )
                    else:
                        return self.balloon_danger_sticky(
                            title=_("Entrance Configuration Set Failed"),
                            message=_("Failed to set entrance configuration: %s") % result.get("error")
                        )
            else:
                rec.message_post(body="Entrance configuration setting not implemented for brand " + rec.brand)
        return True

    def action_get_snapshot(self):
        """
        Get a snapshot from the camera (base64 encoded) and store it in the snapshot field.
        """
        for rec in self:
            if rec.brand == 'hikvision':
                with HikvisionCamera(rec.ip_address, rec.port, rec.username, rec.password) as cam_api:
                    result = cam_api.get_snapshot()
                    if result.get("status") == "success":
                        rec.snapshot = result.get("snapshot_b64")
                        rec.balloon_success(
                            title=_("Snapshot Retrieved"),
                            message=_("Snapshot retrieved and stored successfully.")
                        )
                    else:
                        rec.balloon_danger(
                            title=_("Snapshot Retrieval Failed"),
                            message=_("Snapshot retrieval failed: %s") % result.get("error")
                        )
            else:
                rec.message_post(body="Snapshot retrieval not implemented for brand " + rec.brand)
        return True

    def action_control_barrier(self, operation, gate_num):
        """
        Control the camera's barrier gate by sending an open/close command.
        :param
        operation: Стрингово описание на операцията(напр.'on', 'off', 'stop', 'locked')
        :param
        gate_num: Номер на бариерата
        """
        for rec in self:
            if rec.brand == 'hikvision':
                with HikvisionCamera(rec.ip_address, rec.port, rec.username, rec.password) as cam_api:
                    result = cam_api.barrier_gate_control(operation, gate_num)
                    rec.message_post(body="Barrier control result: " + str(result))
            else:
                rec.message_post(body="Barrier control не е имплементиран за марката " + rec.brand)
        return True

    def update_plate_in_list(self, plate_number, new_list_type):
        """
        Change the type in the list for a given registration number.
        """
        delete_result = self.delete_plate_from_list(plate_number)
        if delete_result.get("status") == "success":
            add_result = self.add_plate_to_list(plate_number, new_list_type)
            return add_result
        else:
            return {"status": "failed", "error": "Failed to delete plate before updating."}

    def notify_by_discuss(self, recipients, msg, attachments=None):
        self.env["hr.rfid.notification"]._tell_in_chat(recipients, msg, attachments)

    def parse_event(self, files_data):
        """
        Parse the event data received from the camera.
        {'ANPR': {'ADRNo': 'unknown', 'CRIndex': '26', 'alarmDataType': '0', 'barrierGateCtrlType': '0',
                  'confidenceLevel': '100', 'country': '26', 'dangmark': 'unknown', 'decoration': 'unknown',
                  'detectDir': '8', 'detectType': '2', 'direction': 'forward', 'dwIllegalTime': '0',
                  'envprosign': 'unknown', 'featurePicFileName': '1', 'frontChild': 'unknown', 'helmet': 'unknown',
                  'illegalInfo': {'illegalCode': '0', 'illegalDescription': None, 'illegalName': 'Normal'},
                  'label': 'unknown', 'licenseBright': '104', 'licensePlate': 'CA8605CB', 'line': '1', 'listType': None,
                  'nonMotorManned': 'unknown', 'nonMotorShedUmbrella': 'unknown', 'originalLicensePlate': 'CA8605CB',
                  'pdvs': 'unknown', 'pendant': 'unknown', 'perfumeBox': 'unknown', 'pictureInfoList': {
                'pictureInfo': {'PilotRect': {'height': '0', 'width': '0', 'x': '0', 'y': '0'},
                                'VehicelWindowRect': {'height': '0', 'width': '0', 'x': '0', 'y': '0'},
                                'VicepilotRect': {'height': '0', 'width': '0', 'x': '0', 'y': '0'},
                                'absTime': '20250321131430417', 'capturePicSecurityCode': None, 'dataType': '0',
                                'fileName': 'detectionPicture.jpg', 'pId': 'FA99518774373121944546',
                                'plateRect': {'X': '426', 'Y': '560', 'height': '184', 'width': '252'},
                                'type': 'detectionPicture',
                                'vehicelRect': {'X': '48', 'Y': '0', 'height': '138', 'width': '950'}}},
                  'pilotmask': 'unknown', 'pilotsafebelt': 'unknown', 'pilotsunvisor': 'unknown',
                  'plateCharBelieve': '99,99,99,99,99,99,99,99', 'plateColor': 'unknown', 'plateType': 'unknown',
                  'playMobilePhone': 'unknown', 'relaLaneDirectionType': '0', 'smoking': 'unknown', 'speedLimit': '0',
                  'tissueBox': 'unknown', 'uphone': 'unknown', 'vehicleInfo': {
                'CarBodyFeature': {'rack': 'unknown', 'reflectiveStripe': 'unknown', 'sparetire': 'unknown',
                                   'sunRoof': 'unknown', 'words': 'unknown'},
                'CarWindowFeature': {'carCard': 'unknown', 'passCard': 'unknown', 'tempPlate': 'unknown'},
                'color': 'unknown', 'colorDepth': '0', 'index': '43', 'length': '0', 'speed': '0',
                'vehicleLogoRecog': '0', 'vehicleType': '0', 'vehicleUseType': 'unknown', 'vehileModel': '0',
                'vehileSubLogoRecog': '0'}, 'vehicleType': 'unknown', 'vicepilotMask': 'unknown',
                  'vicepilotsafebelt': 'unknown', 'vicepilotsunvisor': 'unknown'},
         'DeviceGPSInfo': {'Latitude': {'degree': '0', 'minute': '0', 'sec': '0.000000'},
                           'Longitude': {'degree': '0', 'minute': '0', 'sec': '0.000000'}, 'latitudeType': 'S',
                           'longitudeType': 'E'}, 'UUID': '6caa1332-1dd2-11b2-8bae-d3def3c1e05a',
         'VehicleGATInfo': {'colorByGAT': 'K', 'palteTypeByGAT': '42', 'plateColorByGAT': '5',
                            'vehicleTypeByGAT': 'X99'}, 'activePostCount': '12', 'carDirectionType': '0',
         'channelID': '1', 'channelName': 'IP CAPTURE CAMERA', 'dateTime': '2025-03-21T13:14:30.417+01:00',
         'detectionBackgroundImageResolution': {'height': '1552', 'width': '2688'}, 'deviceID': None,
         'deviceUUID': 'DS-TCG406-E 20240308AIFA9951877', 'dynChannelID': '1', 'eventDescription': 'ANPR',
         'eventState': 'active', 'eventType': 'ANPR', 'ipAddress': '192.168.10.64', 'ipv6Address': '::',
         'macAddress': 'bc:5e:33:4e:a4:10', 'monitorDescription': None, 'monitoringSiteID': None, 'picNum': '2',
         'protocol': 'HTTP'}
        """

        self.ensure_one()
        anpr_data = files_data.get('anpr', {})
        if anpr_data:
            event_info = anpr_data.get('ANPR', {})
            event_type = files_data.get('eventType', 'ANPR')

            date_str = anpr_data.get('dateTime')
            event_datetime = False
            if date_str:
                try:
                    dt_with_tz = datetime.fromisoformat(date_str)
                    dt_utc = dt_with_tz.astimezone(timezone.utc)
                    event_datetime = dt_utc.replace(tzinfo=None)
                except (ValueError, TypeError):
                    _logger.warning("Camera %s sent an unparseable dateTime %r; "
                                    "using server time.", self.name, date_str)
            # hr.rfid.event.system.timestamp / event.user.event_time are NOT
            # NULL; a missing/odd dateTime must fall back to now() or the
            # (public, unauthenticated) webhook 500s on the unknown-plate path.
            if not event_datetime:
                event_datetime = fields.Datetime.now()

            if event_type == 'ANPR':
                plate_number = event_info.get('licensePlate', '')
                confidenceLevel = event_info.get('confidenceLevel', 0)
                country = event_info.get('country', '')
                detectType = event_info.get('detectType', '')
                vehicleLogoRecog = event_info.get('vehicleLogoRecog', '')

                file_name = event_info.get('pictureInfoList', {}) \
                    .get('pictureInfo', {}) \
                    .get('fileName', '')

                activePostCount = anpr_data.get('activePostCount', 0)
                event_state = anpr_data.get('eventState', '')
                ipaddress = anpr_data.get('ipAddress', '')
                macAddress = anpr_data.get('macAddress', '')
                barrierGateCtrlType = event_info.get('barrierGateCtrlType', '9') #granted/denied
                # Direction lives INSIDE the <ANPR> block (event_info), not at the
                # top level - reading it from anpr_data always yielded the default
                # 'forward'. The companion raw fields (detectDir / carDirectionType /
                # relaLaneDirectionType) are recorded for diagnosis: firmware may
                # encode the real travel direction in one of those rather than in
                # <direction>.  R1 In (forward) vs R2 Out (reverse).
                direction = event_info.get('direction', 'forward')
                detect_dir = event_info.get('detectDir', '')
                rela_lane_dir = event_info.get('relaLaneDirectionType', '')
                car_dir_type = anpr_data.get('carDirectionType', '')

                # A reader (and its door) is mandatory to record either event
                # type. They are auto-created with the camera, but a manager can
                # detach/delete one - guard the index access so a live event on
                # the public webhook can't IndexError into a 500.
                if not self._ensure_reader_links():
                    _logger.warning(
                        "Camera %s has no readers configured; cannot record the "
                        "ANPR event for plate %s.", self.name, plate_number)
                    return
                reader_in = self.reader_ids[0]
                reader_out = self.reader_ids[1] if len(self.reader_ids) > 1 else reader_in

                # търсене на собственик на регистрационния номер
                card_id = self.env['hr.rfid.card'].with_context(active_test=False).sudo().search([
                    ('number', '=', plate_number),
                    ('company_id', '=', self.company_id.id)
                ])
                snapshot_b64 = files_data.get('detectionPicture.jpg', False)
                if snapshot_b64 and snapshot_b64.startswith('data:'):
                    snapshot_b64 = snapshot_b64.split(',', 1)[1]
                if plate_number != 'unknown':
                    # Of an unknown one nothing is recorded.
                    snapshot_b64 = snapshot_to_keep(
                        self, snapshot_b64, plate_number, event_datetime)

                if plate_number == 'unknown': # fix camera bug
                    _logger.warning('Plate number is unknown for camera %s', self.name)
                elif not card_id: # Make system event
                    # msg = _('Plate number not found in database (%s)', plate_number)
                    # attachments = [('detectionPicture.jpg', snapshot_b64)] if snapshot_b64 else []
                    # self.notify_by_discuss(self.message_partner_ids, msg, attachments)
                    ed = _('Plate number not found in database (%s), ', plate_number)
                    ed+= _('but exist in the camera memory. ') if barrierGateCtrlType == BARRIER_GATE_IN_LIST else _('nor in camera memory. ')
                    # Raw camera telemetry appended for integrator diagnosis. This is
                    # NOT user-facing copy: it is a verbatim Hikvision field dump, so
                    # it is deliberately left out of the translatable corpus -
                    # translating identifiers such as detectDir would be meaningless
                    # and the field names must stay exactly as the camera reports them.
                    ed+= (
                        "Direction: %s (detectDir: %s, carDirectionType: %s, "
                        "relaLaneDirectionType: %s), DetectType: %s, ActivePostCount: %s, "
                        "EventState: %s, IPAddress: %s, MACAddress: %s, "
                        "BarrierGateCtrlType: %s."
                    ) % (direction, detect_dir, car_dir_type, rela_lane_dir, detectType,
                         activePostCount, event_state, ipaddress, macAddress, barrierGateCtrlType)
                    sys_event_vals= {
                        'timestamp': event_datetime,
                        'event_action': '39',
                        'license_plate': plate_number,
                        'card_number': plate_number,
                        'error_description': ed,
                        'camera_id': self.id,
                        'door_id': reader_in.door_id.id,
                        'anpr_confidence': confidenceLevel,
                        'snapshot': snapshot_b64
                    }
                    new_sys_event = self.env['hr.rfid.event.system'].sudo().create([sys_event_vals])
                else: # Make User event
                    # The camera push does NOT report the allow/deny result of
                    # its local plate-list match (barrierGateCtrlType reflects
                    # physical barrier control and is '0' when the camera does
                    # not drive a barrier - see BARRIER_GATE_IN_LIST note above).
                    # Decide granted/denied from THIS camera's plate lists in
                    # Odoo instead: a plate whose card is on the camera whitelist
                    # is granted; blacklist - or no relation for this camera -
                    # is denied. card_id is a search result that may hold more
                    # than one card for the same plate number, so collapse to a
                    # single record before use. There is no unique constraint on
                    # (camera, card), so a card may carry several relations;
                    # fail safe - any blacklist relation denies, even if a
                    # whitelist one also exists.
                    card = card_id[:1]
                    rels = self.rfid_rel_ids.filtered(
                        lambda r: r.card_id.id == card.id)
                    access_granted = bool(rels) and all(
                        r.list_category == 'whitelist' for r in rels)
                    event_vals = {
                        'event_time': event_datetime,
                        'event_action': '1' if access_granted else '2',
                        'license_plate': plate_number,
                        'more_json': str(event_info),
                        'camera_id': self.id,
                        'reader_id': reader_in.id if direction == 'forward' else reader_out.id,
                        'card_id': card.id if card else False,
                        'anpr_confidence': confidenceLevel,
                        'snapshot': snapshot_b64
                    }
                    new_event = self.env['hr.rfid.event.user'].sudo().create([event_vals])

                # Only write when the value actually changes - parse_event runs
                # on every car passage and the camera is a mail.thread; an
                # unconditional write here amplified into a tracking/recompute
                # write per event on a hot path.
                behind_nat = not (ipaddress and ipaddress == self.ip_address)
                if self.behind_nat != behind_nat:
                    self.behind_nat = behind_nat

            elif event_type == 'illaccess':
                _logger.warning("Illegal access detected for camera %s", self.name)
            else:
                _logger.warning("Unknown event type: %s for camera %s", event_type, self.name)
        return True

    def _expected_push_target(self):
        """Where THIS system expects the camera to send its notifications.

        Exactly what Set Push Server Information would write: the operator's server_setup
        values with the module defaults on top, and the address with the key
        of the camera. The self-test compares the
        camera's live configuration against this, so a stale destination
        (an old server, the legacy identity-less path) is a named problem
        instead of a quietly ageing heartbeat.
        """
        self.ensure_one()
        values = {}
        for line in (self.server_setup or '').splitlines():
            if '=' in line:
                key, value = line.split('=', 1)
                values[key.strip()] = value.strip()
        return {
            'ipAddress': values.get('ipAddress') or get_local_ip(),
            'portNo': values.get('portNo') or '80',
            'url': self._event_address(values.get('url')),
            # The address THIS server actually runs on - the third leg of
            # the check. A migrated server_setup faithfully carries the OLD
            # server's address, and a setup pressed in that state would aim
            # the camera at the old machine again.
            'local_ip': get_local_ip(),
        }

    def _ensure_reader_links(self):
        """The reader list the event handler depends on, self-repaired.

        ``reader_ids`` is a separate many2many that only the module's own
        setup flow fills; a camera that arrived through a data transfer has
        its readers correctly wired by ``camera_id`` while this list is
        empty - and every live recognition was dropped for it. Real cars at
        a live site went unrecorded for hours over a link the module itself
        wires. Repair it from the camera's own wiring instead of losing the
        event; a camera with genuinely no readers still returns empty.
        """
        self.ensure_one()
        if self.reader_ids:
            return self.reader_ids
        # In before Out - the handler picks [0] for entry and [1] for exit.
        wired = self.env['hr.rfid.reader'].sudo().with_context(
            active_test=False).search(
            [('camera_id', '=', self.id)], order='number, id')
        if wired:
            # sudo: the ANPR webhook is unauthenticated; the write is scoped
            # to linking this camera's own readers - the exact link setup
            # would have created.
            self.sudo().write(
                {'reader_ids': [Command.link(r.id) for r in wired]})
            _logger.info(
                "Camera %s: reader list was empty while %s reader(s) are "
                "wired to it - linked them so events are recorded.",
                self.name, len(wired))
        return self.reader_ids

    def add_plate_to_cam(self, plate_number, list_type):
        """
        Add a plate number to the camera's list.
        """
        for rec in self:
            if rec.brand == 'hikvision':
                with HikvisionCamera(rec.ip_address, rec.port, rec.username, rec.password) as cam_api:
                    result = cam_api.add_plate_to_list(plate_number, list_type)
                    if result.get("status") == "success":
                        return self.balloon_success_sticky(
                            title=_("Plate Added to List"),
                            message=_("Plate number added to list successfully.")
                        )
                    else:
                        return self.balloon_danger_sticky(
                            title=_("Plate Add to List Failed"),
                            message=_("Failed to add plate number to list: %s") % result.get("error")
                        )
            else:
                rec.message_post(body="Plate add to list not implemented for brand " + rec.brand)
        return True

    def remove_plate_from_cam(self, plate_number):
        """
        Remove a plate number from the camera's list.
        """
        for rec in self:
            if rec.brand == 'hikvision':
                with HikvisionCamera(rec.ip_address, rec.port, rec.username, rec.password) as cam_api:
                    result = cam_api.remove_plate_from_list(plate_number)
                    if result.get("status") == "success":
                        return self.balloon_success_sticky(
                            title=_("Plate Removed from List"),
                            message=_("Plate number removed from list successfully.")
                        )
                    else:
                        return self.balloon_danger_sticky(
                            title=_("Plate Removal from List Failed"),
                            message=_("Failed to remove plate number from list: %s") % result.get("error")
                        )
            else:
                rec.message_post(body="Plate removal from list not implemented for brand " + rec.brand)
        return True

    def add_card_id_to_list(self, card_id=None):
        """
        Add a card id to the camera's list.
        """
        card_id = card_id if isinstance(card_id, int) else card_id.id
        for cam in self:
            if card_id not in cam.rfid_rel_ids.card_id.ids:
                cam.rfid_rel_ids = [Command.create({
                    'card_id': card_id,
                    'list_category': 'whitelist'
                })]
    def remove_card_id_from_list(self, card_id=None):
        """
        Remove a card id from the camera's list. The black list row of a card
        that is stopped stays: the plate is refused again when it comes back.
        """
        card_id = card_id if isinstance(card_id, int) else card_id.id
        for cam in self:
            # Not through rfid_card_ids: it leaves out an archived card, and
            # the card that was just stopped is the one to take off.
            cam.rfid_rel_ids.filtered(
                lambda r: r.card_id.id == card_id
                and (r.list_category == 'whitelist' or r.card_id.active)).unlink()

    # ── What the camera has to hold ───────────────────────────

    def _plates_to_hold(self, numbers=None, without=None, also_over=False):
        """What this camera has to hold for these plates as things stand now.

        A plate on both lists is refused. A plate on the white list is there
        only while its card is in use and its term is not over.

        :param numbers: the plates asked about; all of the camera by default
        :param without: relations to be left out
        :param also_over: a term that has ended counts as well - the camera
            still holds the plate until it is told otherwise
        :return: {plate number: request data}, only the plates it has to hold
        """
        self.ensure_one()
        domain = [('camera_id', '=', self.id)]
        if numbers is not None:
            domain.append(('card_id.number', 'in', list(numbers)))
        rels = self.env['cctv.camera.rfid.rel'].sudo().search(domain, order='id')
        now = fields.Datetime.now()
        hold = {}
        for rel in rels - (without or rels.browse()):
            card, black = rel.card_id, rel.list_category == 'blacklist'
            over = card.deactivate_on and card.deactivate_on <= now and not also_over
            if not black and (over or not card.active):
                continue
            data = rel._hv_get_request_data()
            if data and (black or card.number not in hold):
                hold[card.number] = data
        return hold

    def _plates_told_wrong(self):
        """The plates this camera was told of in a way that lets them in when
        they should not be: before 19.0.1.21.0 a stopped card was not taken
        off, and a term was sent only with both its ends."""
        self.ensure_one()
        now = fields.Datetime.now()
        cards = self.env['cctv.camera.rfid.rel'].sudo().search(
            [('camera_id', '=', self.id)]).card_id
        return set(cards.filtered(
            lambda card: not card.active
            or card.deactivate_on and (not card.activate_on or card.deactivate_on <= now)
            or not card.deactivate_on and card.activate_on and card.activate_on > now
        ).mapped('number'))

    # ── A camera that does not answer ─────────────────────────

    def _note_plates_outcome(self, outcome, reason=False, shape=False):
        """What sending one plate command showed of this camera.

        :param outcome: 'answered', 'silent' or 'failing'
        :param reason: the words of a camera that is not ready, or why it could
            not be asked
        :param shape: the form of the record it took
        """
        if outcome == 'silent':
            self._note_plates_silence(reason)
        elif outcome == 'failing':
            self._note_plates_failure(reason)
        else:
            self._note_plates_answer()
        if shape:
            self._note_record_shape(shape)

    @staticmethod
    def _plates_pause(since, now):
        """When a camera whose plates do not go since ``since`` is tried again:
        the longer it lasts, the more seldom."""
        return now + min(max(now - since, SILENCE_PAUSE_MIN), SILENCE_PAUSE_MAX)

    def _note_plates_silence(self, reason=False):
        """The camera did not answer when it was sent plates.

        :param reason: what it said, when it did, but only that it is not ready
        """
        self.ensure_one()
        now = fields.Datetime.now()
        since = self.plates_silent_since or now
        self.write({
            'plates_silent_since': since,
            'plates_next_try': self._plates_pause(since, now),
            'plates_reason': reason,
            'plates_failing_since': False,
        })

    def _note_plates_answer(self):
        """The camera answered, whatever it said."""
        self.ensure_one()
        if self.plates_silent_since:
            self.write({'plates_silent_since': False, 'plates_next_try': False,
                        'plates_silence_told': False, 'plates_reason': False})

    def _note_plates_failure(self, reason=False):
        """The plates could not be sent, and the camera has no part in it.

        :param reason: why no request could be made; without it, it is an error
            in the program
        """
        self.ensure_one()
        now = fields.Datetime.now()
        since = self.plates_failing_since or now
        self.write({
            'plates_failing_since': since,
            'plates_next_try': self._plates_pause(since, now),
            'plates_reason': reason,
        })

    def _note_plates_go(self):
        """Nothing here stands in the way of the plates."""
        self.ensure_one()
        if self.plates_failing_since:
            self.write({'plates_failing_since': False, 'plates_next_try': False,
                        'plates_reason': False})

    def _note_record_shape(self, shape):
        """The camera refused a detail of the plate record and took it without:
        kept, so the other plates go straight through instead of re-earning the
        same refusals."""
        self.ensure_one()
        if shape == self.lp_record_shape:
            return
        self.lp_record_shape = shape
        self.message_post(body=self.env._(
            "The camera refused part of the plate record and the "
            "record was sent again without it. From now on plates "
            "go to this camera as: %(shape)s. Entry and exit "
            "decisions are unaffected.",
            shape=dict(self._fields['lp_record_shape']
                       .get_description(self.env)['selection'])[shape]))

    def _silence_in_words(self):
        if self.plates_reason:
            return self.env._(
                "The camera is not ready and answers \"%(answer)s\", so the latest "
                "changes of its plates have not reached it: a stopped plate may "
                "still open, and a plate with access may not be let in. If this "
                "goes on, restart the camera; the changes are sent by themselves "
                "when it is ready.", answer=self.plates_reason)
        return self.env._(
            "The camera does not answer, so the latest changes of its plates have "
            "not reached it: a stopped plate may still open, and a plate with "
            "access may not be let in. Check its power, network and address; the "
            "changes are sent by themselves when it answers.")

    def _refusal_in_words(self):
        return self.env._(
            "The camera answers, but refuses the latest changes of its plates: a "
            "stopped plate may still open, and a plate with access may not be let "
            "in. Press Show Plates on the camera to read what it answered, put it "
            "right and press Send Now. By itself a refused plate is sent only a "
            "few times more.")

    def _failure_in_words(self):
        if self.plates_reason:
            return self.env._(
                "The latest changes of the plates cannot be sent, because the camera "
                "cannot be asked: %(reason)s. A stopped plate may still open, and a "
                "plate with access may not be let in. Check its address and port; "
                "the changes are sent by themselves once they are right.",
                reason=self.plates_reason)
        return self.env._(
            "The latest changes of the plates cannot be sent to the camera because "
            "of an error in the program: a stopped plate may still open, and a "
            "plate with access may not be let in. Tell your administrator; the "
            "error is in the server log. The changes are tried again every few "
            "minutes.")

    def _tell_of_the_plates(self, in_words):
        """A warning for the users who follow the camera, as hr_rfid does for a
        module that went silent; without any, for the managers of the cameras.
        Only for who may open the camera. A warning that somebody still has is
        brought up to date; what else he has to do there does not matter.

        :param in_words: the method that says what happened, asked in the
            language of each user
        :return: whether anybody was told
        """
        self.ensure_one()

        def may_look(user):
            return user.active and not user.share and self.with_user(user).has_access('read')

        users = self.message_partner_ids.user_ids.filtered(may_look)
        if not users:
            managers = self.env.ref('polimex_ip_cam.group_cctv_manager').all_user_ids
            users = (managers - self.env.ref('base.user_root')).filtered(may_look)
        for user in users:
            camera = self.with_context(lang=user.lang or 'en_US')
            warning = {
                'summary': camera.env._("The camera does not take its plates"),
                'note': in_words.__func__(camera)}
            given = camera.activity_search([PLATES_WARNING], user_id=user.id)
            if given:
                given.write(warning)
            else:
                camera.activity_schedule(PLATES_WARNING, user_id=user.id, **warning)
        if users:
            self.plates_nobody_told_on = False
        else:
            self._note_that_nobody_was_told(in_words)
        return bool(users)

    def _note_that_nobody_was_told(self, in_words):
        """On the camera and in the log, once in a while and not every minute."""
        now = fields.Datetime.now()
        noted = self.plates_nobody_told_on
        if noted and now - noted < NOBODY_TOLD_IS_NOTED_EVERY:
            return
        self.plates_nobody_told_on = now
        _logger.warning(
            "Camera %s does not take its plates and there is nobody to tell: no "
            "user follows it and no CCTV manager may open it.", self.id)
        self.message_post(body=in_words() + ' ' + self.env._(
            "Of this nobody could be told: no user follows the camera and no CCTV "
            "manager may open it. Add a follower."))

    def action_send_waiting_plates(self):
        """Send now what has not reached the camera, the refused included."""
        self.check_access('write')
        self.env['cctv.camera.command'].search([
            ('camera_id', 'in', self.ids), ('waiting_since', '!=', False)]).action_send_again()

    def action_show_waiting_plates(self):
        self.ensure_one()
        action = self.env['ir.actions.act_window']._for_xml_id(
            'polimex_ip_cam.action_cctv_camera_command')
        action.update({
            'domain': [('camera_id', '=', self.id), ('waiting_since', '!=', False)],
            'context': {},
        })
        return action

    def _read_camera_plates(self, cam_api):
        """Every plate currently stored on the camera, across all pages.

        :return: a set of plate strings, or None unless all of the list was
            read: every page, with as many plates as the camera says it holds.
            The caller must then leave removals alone rather than guess; what
            the camera answered, when it refused to show the list
        """
        plates = set()
        position = 0
        total = None
        while total is None or position < total:
            page = cam_api.search_lp_audit(max_results=100, position=position)
            if page.get('status') != 'success' and not page.get('unreachable'):
                return None, self._without_event_secret(page.get('error'))
            if page.get('total') is None:
                return None, None
            if total is None:
                total = page['total']
            if page['total'] != total or total and not page.get('records'):
                return None, None
            plates.update(page.get('plates') or [])
            position += len(page.get('records') or [])
        return plates if len(plates) == total else None, None

    def action_reload_whitelist(self):
        """Make the camera's list EQUAL to the list kept here.

        The owner's policy, verbatim: a camera under our management holds
        only our lists - what is already recorded on it is of no interest,
        the list here leads. So the reload both sends every plate of this
        system and REMOVES from the camera every plate this system does not
        keep (leftovers of the previous installation included).

        The camera is ASKED first. Reloading a 600-plate list against a
        camera that was simply off queued 600 commands and produced 600
        errors for one communication problem.
        """
        cmd_env = self.env['cctv.camera.command'].sudo()
        unreachable, not_read, not_shown, not_queued = [], [], [], []
        queued = removed = 0

        def queue(cam, command_type, entries):
            """How many plates were queued; a mistake at one camera is its own."""
            try:
                with self.env.cr.savepoint():
                    cmd_env._create_for_plates(cam, {command_type: entries})
                return len(entries)
            except Exception:
                _logger.exception(
                    "Camera %s: its %s commands were not created.", cam.name, command_type)
                not_queued.append(cam.name)
                return 0

        for cam in self:
            if cam.brand != 'hikvision':
                continue
            with cam.get_api() as cam_api:
                if cam_api.check_connection().get('status') != 'connected':
                    unreachable.append(cam.name)
                    continue
                on_camera, refusal = cam._read_camera_plates(cam_api)
            ours = {number.strip(): data for number, data in cam._plates_to_hold().items()}
            queued += queue(
                cam, 'add_plate', [cmd_env._parse_request_data(data) for data in ours.values()])
            if on_camera is None:
                _logger.warning(
                    "Camera %s: its stored plate list could not be read - "
                    "our plates were sent, foreign ones were left in place.",
                    cam.name)
                if refusal:
                    not_shown.append("%s (%s)" % (cam.name, refusal))
                else:
                    not_read.append(cam.name)
                continue
            removed += queue(
                cam, 'remove_plate',
                [{'plateNum': plate} for plate in sorted(on_camera - set(ours))])
        warnings = []
        if unreachable:
            warnings.append(self.env._(
                "%(cameras)s did not answer, so nothing was sent there - "
                "try again when the connection is back. %(queued)s "
                "plate(s) were queued to the reachable cameras.",
                cameras=', '.join(unreachable), queued=queued))
        if not_read:
            warnings.append(self.env._(
                "The plate list of %(cameras)s could not be read to its end. "
                "The plates kept here are being sent, but others may be left "
                "in the camera and still open - reload the list again later.",
                cameras=', '.join(not_read)))
        if not_shown:
            warnings.append(self.env._(
                "These cameras do not show their plate list: %(cameras)s. The "
                "plates kept here are being sent, but others may be left in the "
                "camera and still open - look at the list in the camera itself and "
                "take off what is not kept here.",
                cameras=', '.join(not_shown)))
        if not_queued:
            warnings.append(self.env._(
                "Because of an error in the program not all plates of %(cameras)s "
                "are being sent. Tell your administrator; the error is in the "
                "server log.",
                cameras=', '.join(dict.fromkeys(not_queued))))
        if warnings:
            said = self.balloon_warning_sticky(
                title=self.env._("Camera not reachable") if unreachable else self.env._("Plate list sync"),
                message=' '.join(warnings))
        else:
            said = self.balloon_success(
                title=self.env._("Plate list sync"),
                message=self.env._(
                    "%(queued)s plate(s) queued for sending; %(removed)s foreign "
                    "plate(s) queued for removal - the camera will hold exactly "
                    "the list kept here.", queued=queued, removed=removed))
        # The numbers on the screen are read anew; a full reload of the page
        # would take the message away before it is read.
        said['params']['next'] = {'type': 'ir.actions.client', 'tag': 'soft_reload'}
        return said

    # ── Self-test ──────────────────────────────────────────────
    #
    # The map of everything this module uses from the camera, exercised in one
    # go. Read-only except for one round-trip with a marked test plate, so a
    # WORKING camera is never disturbed:
    #
    #   used by the module                  | tested how
    #   ------------------------------------+----------------------------------
    #   identity (System/deviceInfo)        | read + serial compared to record
    #   snapshot (Streaming picture)        | read
    #   clock (System/time)                 | read + drift vs Odoo (never set)
    #   event push (Event/httpHosts)        | read + is it aimed at this Odoo
    #   plate list, read (LP-audit search)  | read + count vs the list here
    #   plate list, schema (fileType=xml)   | read - the camera's own export
    #   plate list, legacy VCL capabilities | read - the routing probe, verbatim
    #   plate list, write                   | one test plate added then removed
    #   barrier (Entrance/barrierGateCtrl)  | NOT tested - it would move the gate
    #   camera -> Odoo events               | read from our own records
    DIAG_TEST_PLATE = 'TEST0001'

    def action_camera_diagnostics(self):
        """Full self-test: every problem first, every detail below it."""
        self.ensure_one()
        if self.brand != 'hikvision':
            return self.balloon_danger_sticky(
                title=self.env._("Camera self-test"),
                message=self.env._("The self-test currently supports Hikvision cameras only."))
        problems, details = self._run_camera_diagnostics()
        lines = []
        if problems:
            lines.append(self.env._("PROBLEMS FOUND (%(count)s):", count=len(problems)))
            lines += ['  ! %s' % p for p in problems]
        else:
            lines.append(self.env._("No problems found - everything the module needs answered correctly."))
        lines.append('')
        lines += details
        text = '\n'.join(lines)
        # Deliberately NOT posted to the chatter - the owner's words: the
        # chatter is for conversation, not for logs. The dialog is the report.
        wizard = self.env['cctv.camera.diagnostic'].create({
            'camera_id': self.id, 'report': text,
        })
        return {
            'type': 'ir.actions.act_window',
            'name': self.env._("Camera self-test"),
            'res_model': 'cctv.camera.diagnostic',
            'res_id': wizard.id,
            'view_mode': 'form',
            'target': 'new',
        }

    def _run_camera_diagnostics(self):
        """Run every check; a check that blows up becomes a problem line,
        never an aborted test. Returns (problems, detail_lines)."""
        self.ensure_one()
        problems, details = [], []

        def section(title, fn):
            details.append(title)
            try:
                fn()
            except Exception as e:  # noqa: BLE001 - a diagnostic must survive anything
                problems.append('%s: %s' % (title, e))
                details.append('  %s' % self.env._("check failed: %(error)s", error=e))
            details.append('')

        with self.get_api() as cam:
            def identity():
                info = cam.check_connection()
                if info.get('status') != 'connected':
                    problems.append(self.env._(
                        "The camera did not answer as expected: %(status)s %(error)s",
                        status=info.get('status'), error=info.get('error', '')))
                    details.append('  %s' % info)
                    return
                for key in ('name', 'model', 'serial', 'subserial',
                            'firmware', 'firmwaredate', 'hardware'):
                    details.append('  %s: %s' % (key, info.get(key) or '-'))
                stored = (self.serial_number or '').strip()
                answered = (info.get('serial') or '').strip()
                if stored and answered and stored not in (answered, info.get('subserial') or ''):
                    problems.append(self.env._(
                        "A DIFFERENT device answers at this address: it reports "
                        "serial %(got)s, this record says %(want)s.",
                        got=answered, want=stored))
                sub_stored = (self.sub_serial_number or '').strip()
                if sub_stored and (info.get('subserial') or '').strip() not in ('', sub_stored):
                    problems.append(self.env._(
                        "The short serial differs: the camera reports %(got)s, "
                        "this record says %(want)s.",
                        got=info.get('subserial'), want=sub_stored))

            def snapshot():
                result = cam.get_snapshot()
                encoded = (result or {}).get('snapshot_b64') or ''
                if not isinstance(result, dict) or result.get('status') != 'success':
                    problems.append(self.env._(
                        "No picture: %(error)s",
                        error=(result or {}).get('error')))
                    details.append('  %s' % result)
                elif not encoded:
                    problems.append(self.env._(
                        "The camera answered the picture request with an "
                        "empty image."))
                else:
                    details.append('  %s' % self.env._(
                        "picture received (about %(size)s bytes)",
                        size=len(encoded) * 3 // 4))

            def clock():
                result = cam.get_time_config()
                if result.get('status') != 'success':
                    problems.append(self.env._(
                        "The clock cannot be read: %(error)s", error=result.get('error')))
                    return
                details.append('  timeMode: %s' % (result.get('timeMode') or '-'))
                details.append('  timeZone: %s' % (result.get('timeZone') or '-'))
                details.append('  localTime: %s' % (result.get('localTime') or '-'))
                local_time = result.get('localTime')
                if local_time:
                    try:
                        reported = datetime.fromisoformat(local_time)
                        # The offset the camera CLAIMS is the documented trap:
                        # Hikvision's inverted timeZone convention misstates it
                        # (a UTC+3 camera claims +02:00 or -03:00), and trusting
                        # it once produced an endless set_time loop - and, in
                        # this very report, a false "3599 seconds off" alarm on
                        # a camera that was 5 seconds true. The heartbeat canon
                        # (anpr_controller: drop the offset, re-anchor the wall
                        # clock in camera.tz) is mirrored here exactly.
                        if reported.tzinfo is not None:
                            details.append('  %s' % self.env._(
                                "the offset the camera claims is ignored - "
                                "these firmwares misstate it; the wall clock "
                                "is compared in the camera's own time zone"))
                            reported = reported.replace(tzinfo=None)
                        cam_tz = ZoneInfo(self.tz) if self.tz else timezone.utc
                        reported = reported.replace(tzinfo=cam_tz)
                        drift = abs((reported.astimezone(timezone.utc)
                                     - datetime.now(timezone.utc)).total_seconds())
                        details.append('  %s' % self.env._(
                            "difference from the server clock: about %(sec)s second(s)",
                            sec=int(drift)))
                        if drift > HEARTBEAT_CLOCK_DRIFT_TOLERANCE:
                            problems.append(self.env._(
                                "The camera clock is off by about %(sec)s seconds - "
                                "recognitions will carry the wrong time.", sec=int(drift)))
                    except (ValueError, OSError, ZoneInfoNotFoundError):
                        details.append('  %s' % self.env._(
                            "the reported time could not be compared"))

            def event_push():
                result = cam.get_http_host()
                if result.get('status') != 'success':
                    problems.append(self.env._(
                        "The event destination cannot be read: %(error)s",
                        error=result.get('error')))
                    return
                host = result.get('response') or {}
                for key in ('ipAddress', 'hostName', 'portNo', 'url',
                            'protocolType', 'heartbeat'):
                    if host.get(key) not in (None, ''):
                        details.append('  %s: %s' % (key, self._without_event_secret(host.get(key))))
                got_host = host.get('ipAddress') or host.get('hostName')
                if not got_host:
                    problems.append(self.env._(
                        "The camera has NO event destination configured - "
                        "recognitions never reach this system. Run the camera "
                        "setup again."))
                    return
                # VALIDATED against what Set Push Server Information would write, not just
                # displayed: on a live park one camera pointed at one old
                # address, two at another, with the legacy identity-less
                # path - and the only visible sign was a quietly ageing
                # heartbeat.
                expected = self._expected_push_target()
                local_ip = expected['local_ip']
                details.append('  %s' % self.env._(
                    "expected by this system: %(host)s:%(port)s %(url)s",
                    host=expected['ipAddress'], port=expected['portNo'],
                    url=self._without_event_secret(expected['url'])))
                details.append('  %s' % self.env._(
                    "this server runs on: %(local)s", local=local_ip))
                # Three-way check: the camera's live target, the stored
                # setup, and the address this diagnosis runs FROM. A
                # migrated setup faithfully carries the OLD server's
                # address - the most dangerous case is a camera already
                # aimed HERE that a well-meaning setup press would aim
                # back at the old machine.
                if expected['ipAddress'] != local_ip:
                    if got_host == local_ip:
                        problems.append(self.env._(
                            "The camera correctly sends to this server "
                            "(%(local)s), but the stored setup says "
                            "%(cfg)s - pressing Set Push Server Information would aim it "
                            "BACK at the old address. Fix the address in "
                            "the camera's Server Setup first (or remove "
                            "its ipAddress line to use this server's own).",
                            local=local_ip, cfg=expected['ipAddress']))
                    else:
                        problems.append(self.env._(
                            "The stored setup points to %(cfg)s while this "
                            "server runs on %(local)s - an address "
                            "inherited from the old server. Fix the "
                            "camera's Server Setup (or remove its "
                            "ipAddress line) before pressing Set Push Server Information.",
                            cfg=expected['ipAddress'], local=local_ip))
                if (got_host not in (expected['ipAddress'], local_ip)
                        or (got_host == expected['ipAddress']
                            and str(host.get('portNo') or '80') != expected['portNo'])):
                    problems.append(self.env._(
                        "The camera sends its events to %(got)s:%(got_port)s "
                        "while this system expects %(want)s:%(want_port)s - "
                        "press Set Push Server Information on the camera again.",
                        got=got_host, got_port=host.get('portNo') or '80',
                        want=expected['ipAddress'],
                        want_port=expected['portNo']))
                if (host.get('url') or '') != expected['url']:
                    problems.append(self.env._(
                        "The event address is \"%(got)s\" while this system "
                        "expects \"%(want)s\" (it ends with the camera's own "
                        "secret key, shown here as ***). Press Set Push Server "
                        "Information on the camera again.",
                        got=self._without_event_secret(host.get('url') or ''),
                        want=self._without_event_secret(expected['url'])))
                if self.last_seen:
                    silent_for = (fields.Datetime.now()
                                  - self.last_seen).total_seconds()
                    if silent_for > 600:
                        problems.append(self.env._(
                            "The camera is reachable, yet its last sign of "
                            "life here is %(minutes)s minute(s) old - its "
                            "notifications are not arriving (they go to "
                            "%(got)s).", minutes=int(silent_for // 60),
                            got=got_host))

            def list_read():
                result = cam.search_lp_audit(max_results=5)
                if result.get('status') != 'success':
                    problems.append(self.env._(
                        "The plate list on the camera cannot be read: %(error)s",
                        error=result.get('error')))
                    return
                on_camera = result.get('total')
                if on_camera is None:
                    problems.append(self.env._(
                        "The plate list on the camera cannot be read: %(error)s",
                        error=self.env._("the answer does not say how many plates it holds")))
                    return
                here = len(self._plates_to_hold())
                details.append('  %s' % self.env._(
                    "plates on the camera: %(cam)s / recorded here: %(odoo)s",
                    cam=on_camera, odoo=here))
                if result.get('records'):
                    details.append('  %s' % self.env._("first record as the camera stores it:"))
                    details.append('    %s' % result['records'][0])
                if on_camera != here:
                    problems.append(self.env._(
                        "The camera holds %(cam)s plate(s) while this system "
                        "records %(odoo)s - refresh the plate list once the "
                        "write path works.", cam=on_camera, odoo=here))

            def list_schema():
                vcl = cam.probe_vcl_capabilities()
                details.append('  VCL capabilities: HTTP %s' % vcl.get('status_code', vcl.get('error')))
                export = cam.export_lp_list_xml()
                code = export.get('status_code')
                details.append('  list export (fileType=xml): HTTP %s' % (code or export.get('error')))
                if code == 200 and export.get('body'):
                    details.append('  %s' % self.env._(
                        "beginning of the camera's own export (its exact import format):"))
                    details.append('    %s' % export['body'][:600].replace('\n', '\n    '))

            def entrance_mode():
                # The entrance/list-mode document is what the setup flow
                # writes (bEnable, ctrlMode, vehControlMeasure) - a camera
                # whose list feature is off or reconfigured (a firmware
                # update wipes it) refuses every record write while an
                # identically-shaped write passes on its sibling. Comparing
                # this section between a working and a refusing camera shows
                # the delta verbatim.
                result = cam.get_entrance_param()
                if result.get('status') != 'success':
                    problems.append(self.env._(
                        "The entrance/list configuration cannot be read: "
                        "%(error)s - if plate writes are refused, this is "
                        "the first place to look.", error=result.get('error')))
                    return
                config = result.get('response') or {}
                for key in sorted(config):
                    details.append('  %s: %s' % (key, config[key]))
                enabled = str(config.get('bEnable', '')).lower()
                if enabled and enabled != 'true':
                    problems.append(self.env._(
                        "The entrance control of this camera is switched OFF "
                        "(bEnable=%(value)s) - run the camera setup again.",
                        value=config.get('bEnable')))

            def try_write(label, entry):
                """One write attempt with the test plate, cleaned up on
                success. Returns True when the camera accepted it."""
                added = cam.add_plate_to_list([entry])
                shape = ', '.join(sorted(k for k in entry if k != 'plateNum')) or 'plateNum'
                if added.get('status') != 'success':
                    details.append('  %s' % self.env._(
                        "%(label)s (fields: %(shape)s): REFUSED - %(error)s",
                        label=label, shape=shape, error=added.get('error')))
                    return False
                details.append('  %s' % self.env._(
                    "%(label)s (fields: %(shape)s): accepted",
                    label=label, shape=shape))
                removed = cam.delete_plate_from_list([entry])
                if removed.get('status') != 'success':
                    problems.append(self.env._(
                        "The test plate %(plate)s could not be removed afterwards: "
                        "%(error)s - remove it from the camera's white list by hand.",
                        plate=self.DIAG_TEST_PLATE, error=removed.get('error')))
                return True

            def list_write():
                minimal = {'plateNum': self.DIAG_TEST_PLATE, 'listType': '0'}
                first = cam.add_plate_to_list([minimal])
                minimal_ok = first.get('status') == 'success'
                if minimal_ok:
                    details.append('  %s' % self.env._(
                        "minimal record (fields: listType): accepted"))
                    # A SECOND write of the same plate, before the cleanup:
                    # this site's cameras keep the lists the previous system
                    # loaded, so on a live reload every real plate is a write
                    # onto an EXISTING record - a clean test plate alone
                    # proves nothing about that case.
                    again = cam.add_plate_to_list([minimal])
                    if again.get('status') != 'success':
                        problems.append(self.env._(
                            "A write onto a plate the camera already holds "
                            "FAILS even with the replace step: %(error)s",
                            error=again.get('error')))
                    elif again.get('replaced'):
                        details.append('  %s' % self.env._(
                            "a repeated write onto the existing test plate "
                            "needed the replace step (withdraw, then write) - "
                            "this firmware refuses direct overwrites"))
                    else:
                        details.append('  %s' % self.env._(
                            "a repeated write onto the existing test plate is "
                            "accepted directly"))
                    removed = cam.delete_plate_from_list([minimal])
                    if removed.get('status') != 'success':
                        problems.append(self.env._(
                            "The test plate %(plate)s could not be removed "
                            "afterwards: %(error)s - remove it from the "
                            "camera's white list by hand.",
                            plate=self.DIAG_TEST_PLATE,
                            error=removed.get('error')))
                else:
                    details.append('  %s' % self.env._(
                        "%(label)s (fields: %(shape)s): REFUSED - %(error)s",
                        label=self.env._("minimal record"), shape='listType',
                        error=first.get('error')))
                if not minimal_ok:
                    problems.append(self.env._(
                        "Writing to the plate list FAILS even for a minimal "
                        "record - the write mechanism itself is refused. The "
                        "camera's exact answer is in the details."))

                # Now the shape the REAL records travel in: the first
                # whitelist entry's own request data, with only the plate
                # swapped for the test one. This is what a lab test never
                # covers - the lab has no linked cards and no validity dates.
                rel = self.rfid_rel_ids.filtered(
                    lambda r: r.list_category == 'whitelist')[:1]
                real_data = rel and rel._hv_get_request_data()
                if not real_data:
                    return
                real = self.env['cctv.camera.command']._parse_request_data(real_data)
                real['plateNum'] = self.DIAG_TEST_PLATE
                if set(real) == set(minimal):
                    details.append('  %s' % self.env._(
                        "your real records carry the same fields as the "
                        "minimal one - nothing further to compare"))
                    return
                if try_write(self.env._("record shaped like your real data"), real):
                    return
                if not minimal_ok:
                    return
                # Minimal passes, the real shape fails: bisect which part the
                # camera objects to, one aspect at a time.
                problems.append(self.env._(
                    "The camera accepts a minimal record but REFUSES one "
                    "shaped like your real data - the verdict below names "
                    "the part it objects to."))
                variants = []
                if 'cardNo' in real:
                    without = dict(real)
                    without.pop('cardNo', None)
                    variants.append((self.env._("without the linked card number"), without))
                if any(str(real.get(k, '')).endswith('Z') for k in ('startTime', 'endTime')):
                    unz = dict(real)
                    for k in ('startTime', 'endTime'):
                        if str(unz.get(k, '')).endswith('Z'):
                            unz[k] = str(unz[k])[:-1]
                    variants.append((self.env._("with the validity times not marked as UTC (no 'Z')"), unz))
                if 'startTime' in real or 'endTime' in real:
                    undated = {k: v for k, v in real.items()
                               if k not in ('startTime', 'endTime')}
                    variants.append((self.env._("without validity times"), undated))
                for label, variant in variants:
                    if try_write(label, variant):
                        problems.append(self.env._(
                            "VERDICT: the record passes %(label)s. That part of "
                            "the data is what this firmware refuses.", label=label))
                        return
                problems.append(self.env._(
                    "None of the simplified variants passed either - send this "
                    "report to support."))

            section(self.env._("[1] Identity (who answers at %(ip)s)", ip=self.ip_address), identity)
            section(self.env._("[2] Picture"), snapshot)
            section(self.env._("[3] Clock"), clock)
            section(self.env._("[4] Where the camera sends its events"), event_push)
            section(self.env._("[5] Plate list - reading"), list_read)
            section(self.env._("[6] Plate list - what the camera itself speaks"), list_schema)
            section(self.env._("[6b] Entrance / list mode configuration"), entrance_mode)
            section(self.env._("[7] Plate list - writing (one test plate, removed after)"), list_write)

        details.append(self.env._("[8] Barrier - deliberately NOT tested (it would move the gate)"))
        details.append('')
        details.append(self.env._("[9] Events arriving FROM the camera"))
        last_event = self.env['hr.rfid.event.user'].search(
            [('camera_id', '=', self.id)], order='event_time desc', limit=1)
        details.append('  %s' % self.env._(
            "last recognition recorded here: %(when)s",
            when=last_event.event_time or self.env._("never")))
        details.append('  %s' % self.env._(
            "last sign of life (heartbeat): %(when)s", when=self.last_seen or self.env._("never")))
        return problems, details





