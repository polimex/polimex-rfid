# -*- coding: utf-8 -*-
"""Cameras, their readers and doors, and the plates they hold.

The camera side of the topology hangs off the camera, not off a controller:
its readers have no ``controller_id`` and its doors have no webstack. Every
scope in the core phases walks the controller chain, so none of it is visible
to them - the cameras, their readers, their doors and their plate lists all
have to be brought across here.
"""
import logging
import time

from odoo.exceptions import UserError

from odoo.addons.hr_rfid.models.hr_rfid_webstack import get_local_ip

from .base_importer import BaseImporter
from .phase import PhaseImporter

_logger = logging.getLogger(__name__)

WITHOUT_NUMBER_KEY = 'cameras:without_number'

#: Only two buckets exist on the hardware. Older installations carried extra
#: values ('graylist', 'yellolist', 'otherlist'); the module itself resolves
#: them the safe way (migrations/19.0.1.5.0/post-migration.py), and so do we.
#: Mapping an unknown bucket to 'whitelist' would OPEN access that used to be
#: refused - the one mistake here that lets a vehicle through a barrier.
SAFE_LIST_CATEGORY = 'blacklist'
KNOWN_LIST_CATEGORIES = ('whitelist', 'blacklist')


class CameraImporter(PhaseImporter):
    """Phase 7: ANPR cameras, their topology and their plate lists."""

    PHASE_ID = 'Phase 7'
    NAME = 'Cameras'
    REQUIRES_SOURCE = ('polimex_ip_cam',)
    REQUIRES_TARGET = ('cctv.camera', 'cctv.camera.rfid.rel',
                       ('hr.rfid.reader', 'camera_id'))
    OPTION = 'import_cameras'
    WEIGHT = 5

    #: Settings that describe the camera itself.
    CONFIG_FIELDS = (
        'name', 'active', 'tz', 'behind_nat', 'ip_address', 'port',
        'username', 'password', 'brand', 'description', 'server_setup',
        'entrance_setup', 'integration_type',
    )
    #: How the camera is recognised. These look like metadata but are not:
    #: incoming plate events are matched to a camera by sub_serial_number,
    #: falling back to serial_number. Leave them behind and every camera
    #: stops accepting events after the move.
    IDENTITY_FIELDS = ('model', 'serial_number', 'sub_serial_number', 'firmware')

    def run(self, wizard):
        self._cameras_without_password = 0
        self._check_credentials_are_readable()
        self._import_cameras()
        self._import_camera_readers()
        self._import_camera_doors()
        self._link_camera_readers()
        self._import_plate_links()
        self._say_what_is_left_to_do()
        return self.results

    # ── Pre-flight ────────────────────────────────────────────

    def _check_credentials_are_readable(self):
        """Stop early if the other system will not hand over the passwords.

        The password field is restricted to camera managers on both sides. A
        user without that right reads it as empty, and the transfer would
        quietly produce cameras nobody can connect to - discovered only when
        someone opens one and presses Check Connection, long after the move.
        """
        total = self.b._search_count('cctv.camera', self.b._company_domain())
        if not total:
            return
        with_password = self.b._search_count(
            'cctv.camera', self.b._company_domain() + [('password', '!=', False)])
        if not with_password:
            raise UserError(self.env._(
                "The cameras cannot be brought across with their access "
                "details: the account used to read the other system is not "
                "allowed to see them. Give that account camera-manager rights "
                "there and start the transfer again."
            ))
        self._cameras_without_password = total - with_password

    # ── Cameras ───────────────────────────────────────────────

    @staticmethod
    def _retarget_server_setup(setup_text, local_ip):
        """The notification address, re-aimed at the server that now runs.

        ``server_setup`` travels verbatim, and its ``ipAddress=`` line
        faithfully names the OLD server - so every migrated camera park was
        configured to notify a machine that no longer answers, and the only
        visible sign was a quietly ageing heartbeat. Rewritten ONLY here, at
        creation from a foreign source, where the value is guaranteed to be
        the other machine's; an existing record's address may be a deliberate
        proxy and is never touched (the self-test flags those instead).
        Returns (new_text, changed).
        """
        lines, changed = [], False
        for line in (setup_text or '').splitlines():
            key = line.split('=', 1)[0].strip() if '=' in line else ''
            if key == 'ipAddress':
                old = line.split('=', 1)[1].strip()
                if old and old != local_ip:
                    lines.append('ipAddress=%s' % local_ip)
                    changed = True
                    continue
            lines.append(line)
        return '\n'.join(lines), changed

    def _import_cameras(self):
        start = time.time()
        model = 'cctv.camera'
        source_fields = self.b._get_source_fields(model)
        target_fields = self.b._target_columns(model)

        wanted = [f for f in self.CONFIG_FIELDS + self.IDENTITY_FIELDS
                  if f in source_fields and f in target_fields]
        fields_to_read = ['company_id'] + wanted
        cursor_key = 'cameras:%s' % model
        source_records = self.b._read_all(
            model, self.b._company_domain(), fields_to_read, cursor_key)

        imported = linked = skipped = retargeted = 0
        local_ip = get_local_ip()
        prefix = model.replace('.', '_')
        for rec in source_records:
            target_company_id = self.b._map_company(rec.get('company_id'))
            if not target_company_id:
                skipped += 1
                continue
            existing = self.b.find_by_external_id(model, rec['id'], rec.get('name'))
            if existing:
                self.b.link_existing(model, rec['id'], existing.id)
                linked += 1
                continue
            vals = {f: rec.get(f) for f in wanted if rec.get(f) not in (None, False)}
            vals['company_id'] = target_company_id
            if vals.get('server_setup'):
                vals['server_setup'], changed = self._retarget_server_setup(
                    vals['server_setup'], local_ip)
                retargeted += 1 if changed else 0
            # 'active' is meaningful even when False - an archived camera must
            # stay archived, and the loop above drops falsy values.
            if 'active' in wanted:
                vals['active'] = bool(rec.get('active'))
            created = self.b._load_records(model, [{
                'xml_id': self.b._xml_id(prefix, rec['id']),
                'values': vals,
                'noupdate': True,
            }])
            if created:
                self.b._set_target_id(model, rec['id'], created.id)
                imported += 1
            else:
                skipped += 1

        self.results.append(self.b._make_result(
            model, len(source_records), imported, linked, skipped,
            duration=time.time() - start,
            error='' if not retargeted else self.env._(
                "the notification address of %(count)s camera(s) was re-aimed "
                "from the old server to this one (%(local)s) - press Set HTTP "
                "Host on each camera to apply it",
                count=retargeted, local=local_ip),
        ))

    # ── Readers and doors that hang off a camera ──────────────

    def _import_camera_readers(self):
        """Readers bound to a camera rather than to a controller.

        The core hardware phase scopes readers by controller_id.webstack_id and
        skips whatever it cannot map, so these never arrive through it.
        """
        start = time.time()
        model = 'hr.rfid.reader'
        source_fields = self.b._get_source_fields(model)
        target_fields = self.b._target_columns(model)
        if 'camera_id' not in source_fields:
            self.results.append(self.b._make_result(model, 0, 0, status='skipped'))
            return

        wanted = [f for f in ('name', 'number', 'reader_type', 'mode', 'active')
                  if f in source_fields and f in target_fields]
        cursor_key = 'cameras:readers:%s' % model
        source_records = self.b._read_all(
            model,
            [('camera_id', '!=', False)] + self.b._scoped_domain('camera_id'),
            ['camera_id'] + wanted, cursor_key,
        )

        imported = linked = skipped = 0
        prefix = model.replace('.', '_')
        for rec in source_records:
            camera_id = self.b._map_m2o('cctv.camera', rec.get('camera_id'))
            if not camera_id:
                skipped += 1
                continue
            existing = self.b.find_by_external_id(model, rec['id'], rec.get('name'))
            if existing:
                self.b.link_existing(model, rec['id'], existing.id)
                linked += 1
                continue
            # Adopt the reader the camera module fabricated for its camera -
            # matched through the camera (the identity) and the device number.
            # Pass-through adoption - see the doors above.
            if not self.b._resolve_from_imd(model, rec['id']):
                twin = self.env[model].sudo().with_context(
                    active_test=False).search(
                    [('camera_id', '=', camera_id)]
                    + ([('number', '=', rec['number'])] if rec.get('number') else []),
                    limit=1)
                if twin and not self.b.adopt_existing(model, rec['id'], twin):
                    skipped += 1
                    continue
            vals = {f: rec.get(f) for f in wanted if rec.get(f) not in (None, False)}
            vals['camera_id'] = camera_id
            if 'active' in wanted:
                vals['active'] = bool(rec.get('active'))
            created = self.b._load_records(model, [{
                'xml_id': self.b._xml_id(prefix, rec['id']),
                'values': vals,
                'noupdate': True,
            }])
            if created:
                self.b._set_target_id(model, rec['id'], created.id)
                imported += 1
            else:
                skipped += 1

        self.results.append(self.b._make_result(
            model, len(source_records), imported, linked, skipped,
            duration=time.time() - start,
        ))

    def _import_camera_doors(self):
        """Doors whose readers belong to a camera."""
        start = time.time()
        model = 'hr.rfid.door'
        source_fields = self.b._get_source_fields(model)
        target_fields = self.b._target_columns(model)
        if 'camera_id' not in source_fields:
            self.results.append(self.b._make_result(model, 0, 0, status='skipped'))
            return

        wanted = [f for f in ('name', 'number', 'card_type', 'active')
                  if f in source_fields and f in target_fields]
        cursor_key = 'cameras:doors:%s' % model
        source_records = self.b._read_all(
            model,
            [('camera_id', '!=', False)] + self.b._scoped_domain('camera_id'),
            ['camera_id', 'reader_ids'] + wanted, cursor_key,
        )

        imported = linked = skipped = lost_card_type = 0
        prefix = model.replace('.', '_')
        for rec in source_records:
            cam_target = self.b._map_m2o('cctv.camera', rec.get('camera_id'))
            if not cam_target:
                skipped += 1
                continue
            existing = self.b.find_by_external_id(model, rec['id'], rec.get('name'))
            if existing:
                self.b.link_existing(model, rec['id'], existing.id)
                linked += 1
                continue
            # The camera module fabricates a door for its camera by itself.
            # The camera IS the identity here: its target twin's door is this
            # source door's counterpart - adopt it instead of planting a twin
            # (four live camera doors did exactly that; the access-group
            # permissions could then never find them).
            # Pass-through adoption: gain the identity, then continue down
            # the normal path so the refresh semantics still apply.
            if not self.b._resolve_from_imd(model, rec['id']):
                twin = self.env[model].sudo().with_context(
                    active_test=False).search(
                    [('camera_id', '=', cam_target)]
                    + ([('number', '=', rec['number'])] if rec.get('number') else []),
                    limit=1)
                if twin and not self.b.adopt_existing(model, rec['id'], twin):
                    skipped += 1
                    continue
            vals = {f: rec.get(f) for f in wanted if rec.get(f) not in (None, False)}
            if 'card_type' in wanted and rec.get('card_type'):
                vals['card_type'] = self.b._map_m2o(
                    'hr.rfid.card.type', rec['card_type']) or False
                if not vals['card_type']:
                    # Falls back to the default kind of card. On an ANPR
                    # barrier that is the difference between a plate and a
                    # badge, so it is reported rather than dropped quietly.
                    vals.pop('card_type')
                    lost_card_type += 1
            if 'active' in wanted:
                vals['active'] = bool(rec.get('active'))
            vals['reader_ids'] = self.b._map_m2m(
                'hr.rfid.reader', rec.get('reader_ids') or [])
            created = self.b._load_records(model, [{
                'xml_id': self.b._xml_id(prefix, rec['id']),
                'values': vals,
                'noupdate': True,
            }])
            if created:
                self.b._set_target_id(model, rec['id'], created.id)
                imported += 1
            else:
                skipped += 1

        note = ''
        if lost_card_type:
            note = self.env._(
                "%(count)s door(s) arrived without the kind of card they "
                "accept, because that kind is not here. Set it on each door "
                "before the barrier is used again.", count=lost_card_type)
        self.results.append(self.b._make_result(
            model, len(source_records), imported, linked, skipped,
            duration=time.time() - start, error=note,
        ))

    # ── Plate lists ───────────────────────────────────────────

    def _link_camera_readers(self):
        """The camera's own reader list - the field the event handler reads.

        ``cctv.camera.reader_ids`` is a SEPARATE many2many, not the mirror of
        ``hr.rfid.reader.camera_id``: the camera module fills it only in its
        own setup flow, which a transferred camera never went through. The
        readers arrived correctly linked by camera_id, the list stayed empty,
        and every live recognition was dropped with "has no readers
        configured" - measured at a live site, real cars unrecorded while
        their readers sat right there.

        Two faithful sources, merged add-only: the source camera's own list
        (identity by id) and the readers whose camera_id points here (the
        chain the module itself wires). Add-only also means a RE-RUN HEALS an
        installation transferred before this step existed.
        """
        start = time.time()
        model = 'cctv.camera'
        source_lists = {}
        if 'reader_ids' in self.b._get_source_fields(model):
            for rec in self.b._read_all(model, self.b._company_domain(),
                                        ['reader_ids'],
                                        'cameras:reader_lists:%s' % model):
                source_lists[rec['id']] = rec.get('reader_ids') or []

        Reader = self.env['hr.rfid.reader'].sudo().with_context(active_test=False)
        checked = healed = complete = 0
        for source_id, target_id in self.b.all_brought(
                model, self.b._company_domain()).items():
            camera = self.env[model].sudo().browse(target_id).exists()
            if not camera:
                continue
            checked += 1
            # _map_m2m returns the ORM command form [(6, 0, [ids])]; here the
            # bare ids are merged with the wired-by-camera_id ones instead.
            (_op, _zero, mapped_ids), = self.b._map_m2m(
                'hr.rfid.reader', source_lists.get(source_id, []), note=False)
            own = Reader.search([('camera_id', '=', camera.id)])
            listed = Reader.browse(mapped_ids)
            if own:
                of_others = (listed | camera.reader_ids).filtered(
                    lambda reader, camera=camera: reader.camera_id and reader.camera_id != camera)
                listed -= of_others
                self._let_go_of_the_first_camera(camera, of_others)
            wanted = set((own | listed).ids)
            missing = wanted - set(camera.reader_ids.ids)
            if missing:
                camera.write({'reader_ids': [(4, rid) for rid in sorted(missing)]})
                healed += 1
            else:
                complete += 1

        self.results.append(self.b._make_result(
            '%s (reader links)' % model, checked, healed, complete,
            duration=time.time() - start,
        ))

    def _let_go_of_the_first_camera(self, camera, of_others):
        """A camera duplicated in an older version lists the readers of the
        first one too and carries its serial number. With one number on two
        cameras in use the events of both are refused."""
        if of_others:
            _logger.info("Camera %s came with the readers of another camera, left out: %s",
                         camera.id, of_others.ids)
            # Linked by a pass that ran before its own readers arrived.
            camera.write({'reader_ids': [(3, reader.id) for reader in of_others & camera.reader_ids]})
        firsts = of_others.camera_id.filtered('active')
        shared = {name: False for name in ('serial_number', 'sub_serial_number')
                  if camera[name] and camera[name] in firsts.mapped(name)}
        if shared:
            camera.write(shared)
            # The protocol is written again by every pass, the number is seen once.
            self.b.step_totals.setdefault(WITHOUT_NUMBER_KEY, {})[str(camera.id)] = 1

    def _import_plate_links(self):
        """Which plate sits in which bucket on which camera."""
        start = time.time()
        model = 'cctv.camera.rfid.rel'
        cursor_key = 'cameras:%s' % model
        source_records = self.b._read_all(
            model, self.b._scoped_domain('camera_id'),
            ['camera_id', 'card_id', 'list_category'], cursor_key,
        )

        imported = linked = skipped = 0
        coerced = 0
        prefix = model.replace('.', '_')
        for rec in source_records:
            camera_id = self.b._map_m2o('cctv.camera', rec.get('camera_id'))
            card_id = self.b._map_m2o('hr.rfid.card', rec.get('card_id'))
            if not camera_id or not card_id:
                skipped += 1
                continue
            existing = self.b.find_by_external_id(model, rec['id'])
            if existing:
                self.b.link_existing(model, rec['id'], existing.id)
                linked += 1
                continue
            category = rec.get('list_category')
            if category not in KNOWN_LIST_CATEGORIES:
                category = SAFE_LIST_CATEGORY
                coerced += 1
            created = self.b._load_records(model, [{
                'xml_id': self.b._xml_id(prefix, rec['id']),
                'values': {
                    'camera_id': camera_id,
                    'card_id': card_id,
                    'list_category': category,
                },
                'noupdate': True,
            }])
            if created:
                self.b._set_target_id(model, rec['id'], created.id)
                imported += 1
            else:
                skipped += 1

        note = ''
        if coerced:
            # Reported, not just logged: the operator needs to know some plates
            # were moved to the deny bucket, because the alternative reading
            # would have granted them access.
            note = self.env._(
                "%(count)s plate(s) came from an unrecognised list and were "
                "placed in the deny list.", count=coerced,
            )
            _logger.warning("%s: %d plates coerced to %s",
                            model, coerced, SAFE_LIST_CATEGORY)

        self.results.append(self.b._make_result(
            model, len(source_records), imported, linked, skipped,
            duration=time.time() - start, error=note,
        ))

    def _say_what_is_left_to_do(self):
        """Tell the operator what the transfer deliberately did NOT do.

        Nothing was sent to the cameras while this ran, on purpose - the site
        stayed guarded throughout. The consequence is that each camera still
        holds the list it held before, which is not necessarily the list
        recorded here: plates from an unrecognised bucket were moved to the
        deny list on this side only, and anything the operator changes now
        exists only here until the camera is told. Nobody would find that out
        on their own until a vehicle was refused, or let through.
        """
        cameras = len(self.b.all_brought(
            'cctv.camera', self.b._company_domain()))
        if not cameras:
            return
        notes = [self.env._(
            "Nothing was sent to the cameras while the transfer ran, so the "
            "site stayed guarded. Each camera still holds the plate list it "
            "had before. Open the cameras and refresh their plate lists so "
            "they match what is recorded here."
        )]
        if self._cameras_without_password:
            notes.append(self.env._(
                "%(count)s camera(s) arrived without a password and cannot be "
                "reached until one is entered.",
                count=self._cameras_without_password,
            ))
        without_number = self.env['cctv.camera'].sudo().browse(
            int(camera_id) for camera_id in self.b.step_totals.get(WITHOUT_NUMBER_KEY, {})
        ).exists().filtered(lambda camera: not (camera.serial_number and camera.sub_serial_number))
        if without_number:
            notes.append(self.env._(
                "These cameras were duplicated from another one and came with "
                "its serial number, which was cleared: %(cameras)s. Set the IP "
                "address of each one and check its connection.",
                cameras=', '.join(without_number.mapped('name')),
            ))
        self.results.append(self.b._make_result(
            self.env._("Cameras - still to be done"), 0, 0,
            status='skipped', error=' '.join(notes),
        ))
