# -*- coding: utf-8 -*-
import logging
import time

from odoo import _
from odoo.exceptions import UserError

from odoo.addons.hr_rfid.controllers.polimex import NEW_CONTROLLER_NAME, NOT_MANAGED_HW_VERSIONS

from .base_importer import EXTERNAL_ID_MODULE, EXTERNAL_ID_PREFIX, IMPORT_CONTEXT, NAMED_PEOPLE
from .phase import PhaseImporter

_logger = logging.getLogger(__name__)


#: What a controller carries besides its name and address, asked for only when
#: BOTH sides have it. Every name here exists on the target model - asserted by
#: a test, because a name that exists in neither version is dropped by the
#: intersection WITHOUT A WORD. Two did: 'readers_count' and
#: 'time_schedules_count' (the real names are 'readers' and 'time_schedules'),
#: and since the output timings are validated against those capacities, all ten
#: of a live cloud's were refused with "Time Schedule number 2 not in range
#: from 1 to 0". 'inputs'/'outputs' are here for the same reason: the device
#: reports them on first contact, so a migrated controller has none until its
#: hardware is back on the network.
CTRL_OPTIONAL_FIELDS = [
    'serial_number', 'hw_version', 'sw_version', 'mode', 'external_db',
    'max_cards_count', 'max_events_count', 'readers', 'time_schedules',
    'io_table_lines', 'alarm_lines', 'temperature', 'humidity',
    'system_voltage', 'input_voltage', 'emergency_group_id',
    'inputs', 'outputs', 'inputs_mask', 'cash_contained', 'alarm_lines_setup',
]


#: The event of a card that asks Odoo whether it may pass. It is an event of a
#: person when the card is known and of the system when it is not.
ASKS_FOR_A_CARD = '64'
#: A passage refused because of anti-passback. In the older versions one
#: refused because another door is open was the same event.
REFUSED_FOR_ANTI_PASSBACK = '4'
REFUSED_FOR_AN_OPEN_DOOR = '16'
EVENT_SIDES = ('user_event', 'system_event')


#: What a department forgives in a day (hr_attendance_late). One setting: the
#: five are filled together or not at all.
DEPARTMENT_TOLERANCE_FIELDS = [
    'ignore_early_come_time', 'ignore_late_time', 'ignore_early_leave_time',
    'ignore_overtime', 'ignore_extra_time',
]


class CoreImporter(PhaseImporter):
    """Phase 1 + Phase 3: Foundation + Hardware.

    Phase 1: card_type, employee.category, department (two passes),
             workcode, time.schedule
    Phase 3: alarm.group (two passes), emergency.group, webstack, ctrl,
             door, reader, input.mask, output.ts, alarm, th, zone, notification
    """

    PHASE_ID = 'Phase 1+3'
    NAME = 'Core & Hardware'
    REQUIRES_SOURCE = ('hr_rfid',)
    REQUIRES_TARGET = ('hr.rfid.webstack', 'hr.rfid.ctrl', 'hr.rfid.door')
    OPTION = 'import_hardware'
    WEIGHT = 30

    def run(self, wizard):
        """Execute Phase 1 + Phase 3."""
        # Each step stands on its own: a model the other system refuses to
        # hand over must not take the rest of the hardware with it.
        steps = [
            self._import_card_types,
            self._import_employee_categories,
            self._import_departments,
            self._import_workcodes,
            self._import_time_schedules,
        ]
        if self.b.options.get('import_hardware'):
            steps += [
                self._import_alarm_groups,
                self._import_emergency_groups,
                self._import_webstacks,
                self._import_controllers,
                self._import_doors,
                self._import_readers,
                self._import_input_masks,
                self._import_output_ts,
                self._import_alarms,
                self._import_th_sensors,
            ]
        return self.steps(*steps)

    # ══════════════════════════════════════════════════════════
    # Phase 1: Foundation
    # ══════════════════════════════════════════════════════════

    def _import_card_types(self):
        """Step 1: hr.rfid.card.type - match by name."""
        start = time.time()
        model = 'hr.rfid.card.type'
        # Deliberately global: hr.rfid.card.type has no company_id in either
        # version - it is a shared lookup table, matched by name.
        source_records = self.b._search_read(model, [], ['name'])
        imported = 0
        linked = 0

        # Card types are shipped WITH the modules on both sides, each carrying
        # the same external id. Creating them again produces a second "License
        # Plate" that is not the one the application refers to - and
        # hr.rfid.card compares against the shipped one by external id, so a
        # plate number lands on a type the validation does not recognise as
        # plates and is refused for "digits must be from 0 to 9". Every plate
        # in the transfer was lost this way, and with them every link to a
        # camera. Shipped reference data is matched on its external id, not
        # created.
        shipped = self.b._match_by_external_id(model, [r['id'] for r in source_records])

        for rec in source_records:
            # Identity comes ONLY from the source id, through its external
            # ID. The text is a second check on the record already found, not
            # a key to search by.
            existing = self.b.find_by_external_id(model, rec['id'], rec.get('name'))
            if not existing and rec['id'] in shipped:
                existing = self.env[model].browse(shipped[rec['id']])
            if existing:
                self.b.link_existing(model, rec['id'], existing.id)
                linked += 1
            else:
                prefix = model.replace('.', '_')
                data_list = [{
                    'xml_id': self.b._xml_id(prefix, rec['id']),
                    'values': {
                        'name': rec['name'],
                    },
                    'noupdate': True,
                }]
                created = self.b._load_records(model, data_list)
                if created:
                    self.b._set_target_id(model, rec['id'], created.id)
                    imported += 1

        self.results.append(self.b._make_result(
            model, len(source_records), imported, linked,
            duration=time.time() - start,
        ))

    def _import_employee_categories(self):
        """Step 2: hr.employee.category - match by name."""
        start = time.time()
        model = 'hr.employee.category'
        # Deliberately global: hr.employee.category is core Odoo and carries
        # no company_id; the target enforces UNIQUE(name), so tenants share
        # one tag vocabulary by design.
        source_records = self.b._search_read(model, [], ['name', 'color'])
        imported = 0
        linked = 0

        for rec in source_records:
            # Identity comes ONLY from the source id, through its external
            # ID. The text is a second check on the record already found, not
            # a key to search by.
            existing = self.b.find_by_external_id(model, rec['id'], rec.get('name'))
            if existing:
                self.b.link_existing(model, rec['id'], existing.id)
                linked += 1
            else:
                vals = {'name': rec['name']}
                if rec.get('color'):
                    vals['color'] = rec['color']
                prefix = model.replace('.', '_')
                data_list = [{
                    'xml_id': self.b._xml_id(prefix, rec['id']),
                    'values': vals,
                    'noupdate': True,
                }]
                created = self.b._load_records(model, data_list)
                if created:
                    self.b._set_target_id(model, rec['id'], created.id)
                    imported += 1

        self.results.append(self.b._make_result(
            model, len(source_records), imported, linked,
            duration=time.time() - start,
        ))

    def _import_departments(self):
        """Step 3: hr.department - TWO PASSES (parent_id self-ref).

        Pass 1: Create all departments without parent_id.
        Pass 2: Update parent_id with mapped IDs.
        """
        start = time.time()
        model = 'hr.department'
        co_domain = self.b._company_domain()
        source_records = self.b._search_read(
            model, co_domain,
            ['name', 'parent_id', 'company_id', 'color', 'note']
            + self._department_tolerances(),
        )
        imported = 0
        linked = 0
        completed = 0
        kept = []

        # Pass 1: Create without parent_id
        for rec in source_records:
            target_company_id = self.b._map_company(rec['company_id'])
            if not target_company_id:
                continue

            # Identity comes ONLY from the source id, through its external
            # ID. The text is a second check on the record already found, not
            # a key to search by.
            existing = self.b.find_by_external_id(model, rec['id'], rec.get('name'))
            if existing:
                self.b.link_existing(model, rec['id'], existing.id)
                linked += 1
                tolerances = self._tolerances_of(rec)
                if self.b.fill_what_is_empty(existing, tolerances, as_one=True):
                    completed += 1
                elif self.b.what_differs(existing, tolerances):
                    kept.append(existing.name)
            else:
                vals = {
                    'name': rec['name'],
                    'company_id': target_company_id,
                    **self._tolerances_of(rec),
                }
                if rec.get('color'):
                    vals['color'] = rec['color']
                if rec.get('note'):
                    vals['note'] = rec['note']
                prefix = model.replace('.', '_')
                data_list = [{
                    'xml_id': self.b._xml_id(prefix, rec['id']),
                    'values': vals,
                    'noupdate': True,
                }]
                created = self.b._load_records(model, data_list)
                if created:
                    self.b._set_target_id(model, rec['id'], created.id)
                    imported += 1

        # Pass 2: Update parent_id
        for rec in source_records:
            if not rec.get('parent_id'):
                continue
            # _map_m2o, not the in-memory map alone: a later pass builds a
            # fresh importer whose map starts empty, and the record of
            # finished steps stops pass 1 from filling it again. Read
            # straight from the map it would find nothing and do nothing,
            # silently.
            target_id = self.b._map_m2o(model, rec['id'])
            if not target_id:
                continue
            parent_target_id = self.b._map_m2o(model, rec['parent_id'])
            if parent_target_id:
                self.env[model].browse(target_id).with_context(
                    **IMPORT_CONTEXT
                ).write({'parent_id': parent_target_id})

        self.results.append(self.b._make_result(
            model, len(source_records), imported, linked,
            duration=time.time() - start,
            error=' '.join(filter(None, [
                self.env._(
                    "%(count)s department(s) that were here already got the "
                    "lateness and overtime tolerances they have over there.",
                    count=completed) if completed else '',
                self.env._(
                    "%(count)s department(s) keep the lateness and overtime "
                    "tolerances set here, although the other system has "
                    "different ones: %(which)s.",
                    count=len(kept), which=self.b.first_few(
                        kept, str, NAMED_PEOPLE, separator=', '),
                ) if kept else '',
            ])),
        ))

    def _department_tolerances(self):
        """The tolerance fields of a department that both systems keep."""
        model = 'hr.department'
        return self.b._readable_fields(model, [
            f for f in DEPARTMENT_TOLERANCE_FIELDS
            if f in self.env[model]._fields])

    @staticmethod
    def _tolerances_of(rec):
        """Zero is an answer: a department that forgives nothing."""
        return {f: rec[f] for f in DEPARTMENT_TOLERANCE_FIELDS if f in rec}

    def _import_workcodes(self):
        """Step 4: hr.rfid.workcode - filtered by company."""
        start = time.time()
        model = 'hr.rfid.workcode'
        if not self.b._has_model(model):
            # Report it: a step that returns nothing at all is
            # indistinguishable from a step that never ran.
            self.results.append(self.b._make_result(model, 0, 0, status='skipped'))
            return
        co_domain = self.b._company_domain()
        source_records = self.b._search_read(
            model, co_domain,
            ['name', 'workcode', 'user_action', 'company_id'],
        )
        imported = 0
        linked = 0
        prefix = model.replace('.', '_')

        for rec in source_records:
            target_company_id = self.b._map_company(rec['company_id'])
            if not target_company_id:
                continue

            # Identity comes ONLY from the source id, through its external
            # ID. The text is a second check on the record already found, not
            # a key to search by.
            existing = self.b.find_by_external_id(model, rec['id'], rec.get('name'))
            if existing:
                self.b.link_existing(model, rec['id'], existing.id)
                linked += 1
            else:
                data_list = [{
                    'xml_id': self.b._xml_id(prefix, rec['id']),
                    'values': {
                        'name': rec['name'],
                        'workcode': rec['workcode'],
                        'user_action': rec['user_action'],
                        'company_id': target_company_id,
                    },
                    'noupdate': True,
                }]
                created = self.b._load_records(model, data_list)
                if created:
                    self.b._set_target_id(model, rec['id'], created.id)
                    imported += 1

        self.results.append(self.b._make_result(
            model, len(source_records), imported, linked,
            duration=time.time() - start,
        ))

    def _import_time_schedules(self):
        """Step 5: hr.rfid.time.schedule - match by number + company."""
        start = time.time()
        model = 'hr.rfid.time.schedule'
        co_domain = self.b._company_domain()
        fields_to_read = ['name', 'number', 'company_id', 'ts_data']
        if self.b._has_field(model, 'is_empty'):
            fields_to_read.append('is_empty')
        if self.b._has_field(model, 'use_holidays'):
            fields_to_read.append('use_holidays')
        source_records = self.b._search_read(model, co_domain, fields_to_read)
        imported = 0
        linked = 0
        prefix = model.replace('.', '_')

        for rec in source_records:
            target_company_id = self.b._map_company(rec['company_id'])
            if not target_company_id:
                continue

            # A schedule is a SLOT in the controller: sixteen of them, numbered,
            # and this system makes its own set for every company the moment
            # the company exists. Creating ours beside them gives each tenant
            # two records for slot 1 - measured on the 27-tenant cloud, 32 per
            # company where the hardware has 16 - and from then on it is a
            # guess which of the two a door permission points at. So the one
            # already sitting in that slot is ADOPTED, exactly as the
            # controllers and doors the automation builds are.
            if not self.b._resolve_from_imd(model, rec['id']):
                twin = self.env[model].sudo().with_context(
                    active_test=False).search([
                        ('company_id', '=', target_company_id),
                        ('number', '=', rec.get('number')),
                    ], limit=1)
                if twin and not self.b.adopt_existing(model, rec['id'], twin):
                    continue

            # Identity comes ONLY from the source id, through its external ID.
            # No name is offered for the second check here on purpose: the slot
            # this transfer adopts carries the name THIS system gave it (in its
            # own language), so a differing name is expected rather than
            # suspicious - and the cross-check would otherwise warn about all
            # 432 of them on every run.
            existing = self.b.find_by_external_id(model, rec['id'])
            if existing:
                # Update ts_data and name from source for linked records
                update_vals = {}
                if rec.get('ts_data') and rec['ts_data'] != existing.ts_data:
                    update_vals['ts_data'] = rec['ts_data']
                if 'use_holidays' in rec and rec['use_holidays'] != existing.use_holidays:
                    update_vals['use_holidays'] = rec['use_holidays']
                if rec.get('name') and rec['name'] != existing.name:
                    update_vals['name'] = rec['name']
                if update_vals:
                    existing.with_context(**IMPORT_CONTEXT).write(update_vals)
                self.b.link_existing(model, rec['id'], existing.id)
                linked += 1
            else:
                vals = {
                    'name': rec['name'],
                    'number': rec['number'],
                    'company_id': target_company_id,
                }
                if rec.get('ts_data'):
                    vals['ts_data'] = rec['ts_data']
                if rec.get('use_holidays'):
                    vals['use_holidays'] = True
                data_list = [{
                    'xml_id': self.b._xml_id(prefix, rec['id']),
                    'values': vals,
                    'noupdate': True,
                }]
                created = self.b._load_records(model, data_list)
                if created:
                    self.b._set_target_id(model, rec['id'], created.id)
                    imported += 1

        self.results.append(self.b._make_result(
            model, len(source_records), imported, linked,
            duration=time.time() - start,
        ))

    # ══════════════════════════════════════════════════════════
    # Phase 3: Hardware
    # ══════════════════════════════════════════════════════════

    def _import_alarm_groups(self):
        """Step 8: hr.rfid.ctrl.alarm.group - TWO PASSES (parent_id self-ref)."""
        start = time.time()
        model = 'hr.rfid.ctrl.alarm.group'
        if not self.b._has_model(model):
            # Report it: a step that returns nothing at all is
            # indistinguishable from a step that never ran.
            self.results.append(self.b._make_result(model, 0, 0, status='skipped'))
            return
        co_domain = self.b._company_domain()
        source_records = self.b._search_read(
            model, co_domain,
            ['name', 'parent_id', 'company_id'],
        )
        imported = 0
        linked = 0
        prefix = model.replace('.', '_')

        # Pass 1: Create without parent_id
        for rec in source_records:
            target_company_id = self.b._map_company(rec['company_id'])
            if not target_company_id:
                continue
            vals = {
                'name': rec['name'],
                'company_id': target_company_id,
            }
            data_list = [{
                'xml_id': self.b._xml_id(prefix, rec['id']),
                'values': vals,
                'noupdate': True,
            }]
            created = self.b._load_records(model, data_list)
            if created:
                self.b._set_target_id(model, rec['id'], created.id)
                imported += 1

        # Pass 2: Update parent_id
        for rec in source_records:
            if not rec.get('parent_id'):
                continue
            # Through _map_m2o so a later pass, whose in-memory map starts
            # empty, still finds the group by its external ID.
            target_id = self.b._map_m2o(model, rec['id'])
            parent_target_id = self.b._map_m2o(model, rec['parent_id'])
            if target_id and parent_target_id:
                self.env[model].browse(target_id).with_context(
                    **IMPORT_CONTEXT
                ).write({'parent_id': parent_target_id})

        self.results.append(self.b._make_result(
            model, len(source_records), imported, linked,
            duration=time.time() - start,
        ))

    def _import_emergency_groups(self):
        """Step 9: hr.rfid.ctrl.emergency.group - company-level."""
        start = time.time()
        model = 'hr.rfid.ctrl.emergency.group'
        if not self.b._has_model(model):
            # Report it: a step that returns nothing at all is
            # indistinguishable from a step that never ran.
            self.results.append(self.b._make_result(model, 0, 0, status='skipped'))
            return
        co_domain = self.b._company_domain()
        source_records = self.b._search_read(
            model, co_domain,
            ['name', 'company_id'],
        )
        imported = 0
        prefix = model.replace('.', '_')

        for rec in source_records:
            target_company_id = self.b._map_company(rec['company_id'])
            if not target_company_id:
                continue
            data_list = [{
                'xml_id': self.b._xml_id(prefix, rec['id']),
                'values': {
                    'name': rec['name'],
                    'company_id': target_company_id,
                },
                'noupdate': True,
            }]
            created = self.b._load_records(model, data_list)
            if created:
                self.b._set_target_id(model, rec['id'], created.id)
                imported += 1

        self.results.append(self.b._make_result(
            model, len(source_records), imported,
            duration=time.time() - start,
        ))

    def _import_webstacks(self):
        """Step 10: hr.rfid.webstack - filtered by company."""
        start = time.time()
        model = 'hr.rfid.webstack'
        co_domain = self.b._company_domain()

        # Get common fields between source and target
        source_fields_info = self.b._get_source_fields(model)
        target_fields = set(self.env[model]._fields.keys())

        # Key fields to import
        fields_to_read = ['name', 'serial', 'key', 'company_id', 'active',
                          'behind_nat', 'available']
        # Add optional fields that may exist
        for f in ['last_ip', 'updated_at', 'version', 'is_sdk',
                  'tz', 'tz_offset', 'time_format']:
            if f in source_fields_info and f in target_fields:
                fields_to_read.append(f)

        source_records = self.b._search_read(model, co_domain, fields_to_read)
        imported = 0
        linked = 0
        skipped = 0
        left_out = []
        prefix = model.replace('.', '_')

        for rec in source_records:
            # Check if already mapped (from conflict resolution)
            existing_target = self.b._get_target_id(model, rec['id'])
            if existing_target:
                linked += 1
                continue
            if existing_target is None:
                # Operator resolved this conflict as 'Skip'. Count it: the
                # downstream controllers/doors will report skips too, and
                # without this row the operator cannot see the root cause.
                skipped += 1
                left_out.append(rec)
                continue

            target_company_id = self.b._map_company(rec['company_id'])
            if not target_company_id:
                skipped += 1
                continue

            vals = {
                'name': rec['name'],
                'serial': rec['serial'],
                'key': rec['key'],
                'company_id': target_company_id,
                'active': rec.get('active', True),
                'behind_nat': rec.get('behind_nat', False),
                'available': rec.get('available', 'u'),
            }
            # Add optional fields
            for f in fields_to_read:
                if f not in vals and f in rec and f != 'company_id' and rec[f]:
                    vals[f] = rec[f]
            here = self.b.find_by_external_id(model, rec['id'])
            if not here:
                # A module without a timezone works in GMT there.
                vals.setdefault('tz', 'GMT')
            if here.company_id.id == target_company_id:
                # Written again it makes the sites bring their access groups
                # in line (hr_rfid_site_manager), and people would get back
                # doors that were taken from them here.
                del vals['company_id']

            data_list = [{
                'xml_id': self.b._xml_id(prefix, rec['id']),
                'values': vals,
                'noupdate': True,
            }]
            created = self.b._load_records(model, data_list)
            if created:
                self.b._set_target_id(model, rec['id'], created.id)
                imported += 1

        # Said on the step where the module stays out, not only in the final
        # check: "partial" with no reason sends the operator looking.
        error = ''
        if left_out:
            error = self.env._(
                "%(count)s left out by the operator's decision, and with them "
                "all that hangs on them - %(modules)s.",
                count=len(left_out),
                modules=self.b._modules_left_out_named(left_out))
        self.results.append(self.b._make_result(
            model, len(source_records), imported, linked, skipped,
            duration=time.time() - start, error=error,
        ))

    def _import_controllers(self):
        """Step 11: hr.rfid.ctrl - filtered by webstack."""
        start = time.time()
        model = 'hr.rfid.ctrl'
        source_fields_info = self.b._get_source_fields(model)
        target_fields = set(self.env[model]._fields.keys())

        # Required fields (must exist in all RFID versions)
        fields_to_read = ['name', 'ctrl_id', 'webstack_id']
        # Optional fields - only read if they exist in BOTH source and target
        for f in CTRL_OPTIONAL_FIELDS:
            if f in source_fields_info and f in target_fields:
                fields_to_read.append(f)

        source_records = self.b._search_read(
            model, self.b._scoped_domain('webstack_id'), fields_to_read)
        imported = 0
        linked = 0
        skipped = 0
        prefix = model.replace('.', '_')

        for rec in source_records:
            # Check if already mapped (conflict resolution)
            existing_target = self.b._get_target_id(model, rec['id'])
            if existing_target:
                linked += 1
                continue
            if existing_target is None:
                skipped += 1
                continue

            # Map webstack
            ws_target_id = self.b._map_m2o('hr.rfid.webstack', rec.get('webstack_id'))
            if not ws_target_id:
                skipped += 1
                continue

            # The target's own automation may have provisioned this controller
            # already (heartbeat / lazy onboard) - matched by the SAME device
            # key that automation uses, (webstack, ctrl_id). Creating our own
            # would trip UNIQUE(webstack_id, serial_number, hw_version) and orphan the
            # whole chain below it.
            # Adoption is PASS-THROUGH: the record gains the transfer
            # identity and then continues down the normal path, so the
            # owner's refresh semantics still apply to it. Stopping here
            # froze a renamed door on its local name - a test caught it.
            if not self.b._resolve_from_imd(model, rec['id']):
                twin = self.env['hr.rfid.ctrl'].sudo().with_context(
                    active_test=False).search([
                        ('webstack_id', '=', ws_target_id),
                        ('ctrl_id', '=', rec.get('ctrl_id')),
                ], limit=1)
                if twin and not self.b.adopt_existing(model, rec['id'], twin):
                    skipped += 1
                    continue

            vals = {
                'name': rec['name'],
                'ctrl_id': rec.get('ctrl_id', 0),
                'webstack_id': ws_target_id,
            }

            here = self.b.find_by_external_id(model, rec['id'])
            if here.not_managed and rec['name'] == NEW_CONTROLLER_NAME:
                # It was named here after what it said of itself.
                del vals['name']

            # M2O: emergency_group_id
            if rec.get('emergency_group_id') and 'emergency_group_id' in target_fields:
                eg_target = self.b._map_m2o(
                    'hr.rfid.ctrl.emergency.group', rec['emergency_group_id']
                )
                if eg_target:
                    vals['emergency_group_id'] = eg_target

            # Copy all other optional fields that were read
            skip_fields = {'name', 'ctrl_id', 'webstack_id', 'id',
                           'emergency_group_id'}
            for f in fields_to_read:
                if f in skip_fields or f in vals:
                    continue
                if f in rec and rec[f] is not False:
                    vals[f] = rec[f]

            data_list = [{
                'xml_id': self.b._xml_id(prefix, rec['id']),
                'values': vals,
                'noupdate': True,
            }]
            created = self.b._load_records(model, data_list)
            if created:
                self.b._set_target_id(model, rec['id'], created.id)
                imported += 1

        self.results.append(self.b._make_result(
            model, len(source_records), imported, linked, skipped,
            duration=time.time() - start,
        ))

    def _import_doors(self):
        """Step 12: hr.rfid.door - filtered by ctrl→ws→company chain."""
        start = time.time()
        model = 'hr.rfid.door'
        source_fields_info = self.b._get_source_fields(model)
        target_fields = set(self.env[model]._fields.keys())

        # Required fields
        fields_to_read = ['name', 'number', 'controller_id']
        # Optional fields
        for f in ['card_type', 'apb_mode', 'apb_time', 'active',
                  'lock_time_min', 'lock_time_max', 'close_time']:
            if f in source_fields_info and f in target_fields:
                fields_to_read.append(f)

        source_records = self.b._search_read(
            model, self.b._scoped_domain('controller_id.webstack_id'), fields_to_read)
        imported = 0
        linked = 0
        skipped = 0
        prefix = model.replace('.', '_')

        for rec in source_records:
            ctrl_target_id = self.b._map_m2o('hr.rfid.ctrl', rec.get('controller_id'))
            if not ctrl_target_id:
                skipped += 1
                continue

            # The F0 reply builds a controller's doors by itself, reusing rows
            # by POSITION under the controller - so a door made by the live
            # equipment carries no transfer identity and no unique constraint
            # protects against a twin. Adopt by the same key F0 uses.
            # Adoption is PASS-THROUGH: the record gains the transfer
            # identity and then continues down the normal path, so the
            # owner's refresh semantics still apply to it. Stopping here
            # froze a renamed door on its local name - a test caught it.
            if not self.b._resolve_from_imd(model, rec['id']):
                twin = self.env[model].sudo().with_context(
                    active_test=False).search([
                        ('controller_id', '=', ctrl_target_id),
                        ('number', '=', rec.get('number', 0)),
                ], limit=1)
                if twin and not self.b.adopt_existing(model, rec['id'], twin):
                    skipped += 1
                    continue

            card_type_target = False
            if rec.get('card_type'):
                card_type_target = self.b._map_m2o('hr.rfid.card.type', rec['card_type'])

            vals = {
                'name': rec['name'],
                'number': rec.get('number', 0),
                'controller_id': ctrl_target_id,
            }
            if card_type_target:
                vals['card_type'] = card_type_target
            for f in ['apb_mode', 'apb_time', 'active', 'lock_time_min',
                       'lock_time_max', 'close_time']:
                if f in rec and f in target_fields and rec[f] is not False:
                    vals[f] = rec[f]

            data_list = [{
                'xml_id': self.b._xml_id(prefix, rec['id']),
                'values': vals,
                'noupdate': True,
            }]
            created = self.b._load_records(model, data_list)
            if created:
                self.b._set_target_id(model, rec['id'], created.id)
                imported += 1

        self.results.append(self.b._make_result(
            model, len(source_records), imported, linked, skipped,
            duration=time.time() - start,
        ))

    def _import_readers(self):
        """Step 13: hr.rfid.reader - filtered by ctrl."""
        start = time.time()
        model = 'hr.rfid.reader'
        source_fields_info = self.b._get_source_fields(model)
        target_fields = set(self.env[model]._fields.keys())

        # Required fields
        fields_to_read = ['name', 'number', 'controller_id']
        # Optional fields
        for f in ['reader_type', 'door_ids', 'mode', 'active']:
            if f in source_fields_info and f in target_fields:
                fields_to_read.append(f)

        source_records = self.b._search_read(
            model, self.b._scoped_domain('controller_id.webstack_id'), fields_to_read)
        imported = 0
        linked = 0
        skipped = 0
        prefix = model.replace('.', '_')

        for rec in source_records:
            ctrl_target_id = self.b._map_m2o('hr.rfid.ctrl', rec.get('controller_id'))
            if not ctrl_target_id:
                skipped += 1
                continue

            # Same adoption as the doors: F0 builds readers positionally under
            # the controller, so (controller, number) is their device key.
            # Adoption is PASS-THROUGH: the record gains the transfer
            # identity and then continues down the normal path, so the
            # owner's refresh semantics still apply to it. Stopping here
            # froze a renamed door on its local name - a test caught it.
            if not self.b._resolve_from_imd(model, rec['id']):
                twin = self.env[model].sudo().with_context(
                    active_test=False).search([
                        ('controller_id', '=', ctrl_target_id),
                        ('number', '=', rec.get('number', 0)),
                ], limit=1)
                if twin and not self.b.adopt_existing(model, rec['id'], twin):
                    skipped += 1
                    continue

            vals = {
                'name': rec['name'],
                'number': rec.get('number', 0),
                'controller_id': ctrl_target_id,
            }
            if 'reader_type' in rec and 'reader_type' in target_fields:
                vals['reader_type'] = rec['reader_type']
            # Map door_ids M2M
            if rec.get('door_ids') and 'door_ids' in target_fields:
                vals['door_ids'] = self.b._map_m2m('hr.rfid.door', rec['door_ids'])
            for f in ['mode', 'active']:
                if f in rec and f in target_fields and rec[f] is not False:
                    vals[f] = rec[f]

            data_list = [{
                'xml_id': self.b._xml_id(prefix, rec['id']),
                'values': vals,
                'noupdate': True,
            }]
            created = self.b._load_records(model, data_list)
            if created:
                self.b._set_target_id(model, rec['id'], created.id)
                imported += 1

        self.results.append(self.b._make_result(
            model, len(source_records), imported, linked, skipped,
            duration=time.time() - start,
        ))

    def _import_input_masks(self):
        """Step 14: hr.rfid.ctrl.input.mask - per controller."""
        start = time.time()
        model = 'hr.rfid.ctrl.input.mask'
        if not self.b._has_model(model):
            # Report it: a step that returns nothing at all is
            # indistinguishable from a step that never ran.
            self.results.append(self.b._make_result(model, 0, 0, status='skipped'))
            return
        source_fields_info = self.b._get_source_fields(model)
        target_fields = set(self.env[model]._fields.keys())
        fields_to_read = ['controller_id']
        # i_number / i_mask - both NOT NULL in the target. The previous probe
        # used 'name'/'mask', which exist in neither version, so every row
        # failed validation and was swallowed as "skipped" (116 -> 0).
        for f in ['i_number', 'i_mask']:
            if f in source_fields_info and f in target_fields:
                fields_to_read.append(f)
        source_records = self.b._search_read(
            model, self.b._scoped_domain('controller_id.webstack_id'), fields_to_read)
        imported = 0
        skipped = 0
        prefix = model.replace('.', '_')

        for rec in source_records:
            ctrl_target_id = self.b._map_m2o('hr.rfid.ctrl', rec.get('controller_id'))
            if not ctrl_target_id:
                skipped += 1
                continue
            vals = {'controller_id': ctrl_target_id}
            for f in ['i_number', 'i_mask']:
                if f in rec and f in target_fields:
                    vals[f] = rec[f]
            data_list = [{
                'xml_id': self.b._xml_id(prefix, rec['id']),
                'values': vals,
                'noupdate': True,
            }]
            created = self.b._try_load_records(model, data_list)
            if created:
                self.b._set_target_id(model, rec['id'], created.id)
                imported += 1
            else:
                skipped += 1

        self.results.append(self.b._make_result(
            model, len(source_records), imported, 0, skipped,
            duration=time.time() - start,
        ))

    def _import_output_ts(self):
        """Step 15: hr.rfid.ctrl.output.ts - per controller."""
        start = time.time()
        model = 'hr.rfid.ctrl.output.ts'
        if not self.b._has_model(model):
            # Report it: a step that returns nothing at all is
            # indistinguishable from a step that never ran.
            self.results.append(self.b._make_result(model, 0, 0, status='skipped'))
            return
        source_fields_info = self.b._get_source_fields(model)
        target_fields = set(self.env[model]._fields.keys())
        fields_to_read = ['controller_id']
        for f in ['name', 'time_schedule_id', 'output_number']:
            if f in source_fields_info and f in target_fields:
                fields_to_read.append(f)
        source_records = self.b._search_read(
            model, self.b._scoped_domain('controller_id.webstack_id'), fields_to_read)
        imported = 0
        skipped = 0
        prefix = model.replace('.', '_')

        for rec in source_records:
            ctrl_target_id = self.b._map_m2o('hr.rfid.ctrl', rec.get('controller_id'))
            if not ctrl_target_id:
                skipped += 1
                continue
            ts_target_id = self.b._map_m2o(
                'hr.rfid.time.schedule', rec.get('time_schedule_id')
            )
            vals = {'controller_id': ctrl_target_id}
            for f in ['name', 'output_number']:
                if f in rec and f in target_fields:
                    vals[f] = rec[f]
            if ts_target_id and 'time_schedule_id' in target_fields:
                vals['time_schedule_id'] = ts_target_id
            data_list = [{
                'xml_id': self.b._xml_id(prefix, rec['id']),
                'values': vals,
                'noupdate': True,
            }]
            created = self.b._try_load_records(model, data_list)
            if created:
                self.b._set_target_id(model, rec['id'], created.id)
                imported += 1
            else:
                skipped += 1

        self.results.append(self.b._make_result(
            model, len(source_records), imported, 0, skipped,
            duration=time.time() - start,
        ))

    def _import_alarms(self):
        """Step 16: hr.rfid.ctrl.alarm - depends on ctrl + door + alarm_group."""
        start = time.time()
        model = 'hr.rfid.ctrl.alarm'
        if not self.b._has_model(model):
            # Report it: a step that returns nothing at all is
            # indistinguishable from a step that never ran.
            self.results.append(self.b._make_result(model, 0, 0, status='skipped'))
            return
        source_fields_info = self.b._get_source_fields(model)
        target_fields = set(self.env[model]._fields.keys())
        fields_to_read = ['controller_id']
        for f in ['name', 'alarm_group_id', 'time_schedule_id',
                  'control_output', 'line_number', 'armed', 'door_id']:
            if f in source_fields_info and f in target_fields:
                fields_to_read.append(f)
        source_records = self.b._search_read(
            model, self.b._scoped_domain('controller_id.webstack_id'), fields_to_read)
        imported = 0
        skipped = 0
        prefix = model.replace('.', '_')

        for rec in source_records:
            ctrl_target_id = self.b._map_m2o('hr.rfid.ctrl', rec.get('controller_id'))
            if not ctrl_target_id:
                skipped += 1
                continue
            vals = {'controller_id': ctrl_target_id}
            if 'name' in rec and 'name' in target_fields:
                vals['name'] = rec.get('name', '')
            # Simple scalar fields
            for sf in ['control_output', 'line_number', 'armed']:
                if sf in rec and sf in target_fields and rec[sf] is not False:
                    vals[sf] = rec[sf]
            if rec.get('door_id') and 'door_id' in target_fields:
                door_target = self.b._map_m2o('hr.rfid.door', rec['door_id'])
                if door_target:
                    vals['door_id'] = door_target
            if rec.get('alarm_group_id') and 'alarm_group_id' in target_fields:
                ag_target = self.b._map_m2o(
                    'hr.rfid.ctrl.alarm.group', rec['alarm_group_id']
                )
                if ag_target:
                    vals['alarm_group_id'] = ag_target
            if rec.get('time_schedule_id') and 'time_schedule_id' in target_fields:
                ts_target = self.b._map_m2o(
                    'hr.rfid.time.schedule', rec['time_schedule_id']
                )
                if ts_target:
                    vals['time_schedule_id'] = ts_target
            data_list = [{
                'xml_id': self.b._xml_id(prefix, rec['id']),
                'values': vals,
                'noupdate': True,
            }]
            created = self.b._try_load_records(model, data_list)
            if created:
                self.b._set_target_id(model, rec['id'], created.id)
                imported += 1
            else:
                skipped += 1

        self.results.append(self.b._make_result(
            model, len(source_records), imported, 0, skipped,
            duration=time.time() - start,
        ))

    def _import_th_sensors(self):
        """Step 17: hr.rfid.ctrl.th - depends on ctrl + door."""
        start = time.time()
        model = 'hr.rfid.ctrl.th'
        if not self.b._has_model(model):
            # Report it: a step that returns nothing at all is
            # indistinguishable from a step that never ran.
            self.results.append(self.b._make_result(model, 0, 0, status='skipped'))
            return
        source_fields_info = self.b._get_source_fields(model)
        target_fields = set(self.env[model]._fields.keys())
        fields_to_read = ['controller_id']
        # sensor_number is NOT NULL in the target; without it every sensor was
        # rejected and silently counted as skipped.
        for f in ['name', 'sensor_number', 'door_id', 'uid',
                  'internal_number', 'log_every_read', 'active']:
            if f in source_fields_info and f in target_fields:
                fields_to_read.append(f)
        source_records = self.b._search_read(
            model, self.b._scoped_domain('controller_id.webstack_id'), fields_to_read)
        imported = 0
        skipped = 0
        prefix = model.replace('.', '_')

        for rec in source_records:
            ctrl_target_id = self.b._map_m2o('hr.rfid.ctrl', rec.get('controller_id'))
            if not ctrl_target_id:
                skipped += 1
                continue
            vals = {'controller_id': ctrl_target_id}
            if 'name' in rec and 'name' in target_fields:
                vals['name'] = rec.get('name', '')
            for f in ['sensor_number', 'uid', 'internal_number']:
                if f in rec and f in target_fields and rec[f] is not False:
                    vals[f] = rec[f]
            for f in ['log_every_read', 'active']:
                # Booleans: copy False as well. Dropping it would let the
                # target default win and resurrect an archived sensor as active.
                if f in rec and f in target_fields:
                    vals[f] = bool(rec[f])
            if rec.get('door_id') and 'door_id' in target_fields:
                door_target = self.b._map_m2o('hr.rfid.door', rec['door_id'])
                if door_target:
                    vals['door_id'] = door_target
            data_list = [{
                'xml_id': self.b._xml_id(prefix, rec['id']),
                'values': vals,
                'noupdate': True,
            }]
            created = self.b._try_load_records(model, data_list)
            if created:
                self.b._set_target_id(model, rec['id'], created.id)
                imported += 1
            else:
                skipped += 1

        self.results.append(self.b._make_result(
            model, len(source_records), imported, 0, skipped,
            duration=time.time() - start,
        ))

    def _import_zones(self):
        """Step 18: hr.rfid.zone - M2M: door_ids, departments, categories, employees, contacts.

        A zone carries its own ``company_id``. Reading globally and creating
        without it let the target-side default (``env.company``) claim every
        other tenant's zone: a pilot that imported a client owning ZERO zones
        still created all nine zones of the other clients inside the
        operator's company.
        """
        start = time.time()
        model = 'hr.rfid.zone'
        source_fields_info = self.b._get_source_fields(model)
        target_fields = set(self.env[model]._fields.keys())
        fields_to_read = ['name', 'company_id']
        for f in ['door_ids', 'permitted_department_ids',
                  'permitted_employee_category_ids', 'employee_ids',
                  'contact_ids', 'anti_passback', 'anti_pass_back',
                  'attendance', 'overwrite_check_in',
                  'overwrite_check_out', 'log_out_on_exit']:
            if f in source_fields_info and f in target_fields:
                fields_to_read.append(f)
        # Read even though the target has no such field any more: it is not
        # copied, it is CONVERTED - see _carry_forgotten_badge_settings below.
        if 'max_time_in_zone' in source_fields_info:
            fields_to_read.append('max_time_in_zone')
        source_records = self.b._search_read(
            model, self.b._company_domain(), fields_to_read)
        imported = 0
        skipped = 0
        prefix = model.replace('.', '_')

        # M2M field → model mapping
        m2m_models = {
            'door_ids': 'hr.rfid.door',
            'permitted_department_ids': 'hr.department',
            'permitted_employee_category_ids': 'hr.employee.category',
            'employee_ids': 'hr.employee',
            'contact_ids': 'res.partner',
        }

        for rec in source_records:
            target_company_id = self.b._map_company(rec.get('company_id'))
            if not target_company_id:
                skipped += 1
                continue
            vals = {'name': rec['name'], 'company_id': target_company_id}
            # Add scalar fields that are in both source and target
            for sf in ['anti_passback', 'anti_pass_back', 'attendance',
                       'overwrite_check_in', 'overwrite_check_out',
                       'log_out_on_exit']:
                if sf in rec and sf in target_fields and rec[sf] is not False:
                    vals[sf] = rec[sf]
            # Map M2M fields (only if they were read and exist in target)
            for m2m_field, m2m_model in m2m_models.items():
                if rec.get(m2m_field) and m2m_field in target_fields:
                    # Who is in a zone and which doors it has may lie
                    # outside what was brought: people without cards, the
                    # doors of a module another company owns.
                    mapped = self.b._map_m2m(
                        m2m_model, rec[m2m_field], may_be_outside=True)
                    # Add, never replace - the same shape as the sites use
                    # (site_importer.py:225). A replace is a whole-list write,
                    # so a second run would remove everybody put into the zone
                    # here since the last one, and report it as a success.
                    vals[m2m_field] = [(4, tid) for tid in mapped[0][2]]

            data_list = [{
                'xml_id': self.b._xml_id(prefix, rec['id']),
                'values': vals,
                'noupdate': True,
            }]
            created = self.b._load_records(model, data_list)
            if created:
                self.b._set_target_id(model, rec['id'], created.id)
                imported += 1
            else:
                skipped += 1

        self._carry_forgotten_badge_settings(source_records)

        self.results.append(self.b._make_result(
            model, len(source_records), imported, 0, skipped,
            duration=time.time() - start,
        ))

    def _carry_forgotten_badge_settings(self, source_zones):
        """What the OLD zones said about forgotten badges, said here properly.

        Older versions kept two numbers on each attendance zone - Maximum
        Hours in Zone (when a forgotten stay is settled) and Auto-close Worked
        Hours (what it is credited). Both are gone from the target: they
        answered the same question as Settings -> Attendances -> Automatic
        Check-Out, which measures against the person's own schedule, and the
        two disagreed. Copying the zones alone would therefore drop the
        setting silently - the transfer would look complete and the new
        installation would settle nothing.

        So the answer travels: a company whose zones limited the stay wanted
        forgotten stays settled, and it gets Automatic Check-Out switched on
        with the tolerance that marks the same point in the day.

        A company that has already been given the setting by hand is left
        alone - the operator's word outranks a converted default.
        """
        limit_by_company = {}
        for rec in source_zones:
            if not rec.get('attendance'):
                continue
            limit = rec.get('max_time_in_zone') or 0.0
            if limit <= 0:
                continue
            target_company_id = self.b._map_company(rec.get('company_id'))
            if not target_company_id:
                continue
            limit_by_company[target_company_id] = max(
                limit_by_company.get(target_company_id, 0.0), limit)

        for company_id, limit in limit_by_company.items():
            company = self.env['res.company'].browse(company_id)
            if company.auto_check_out:
                continue
            hours_per_day = company.resource_calendar_id.hours_per_day or 0.0
            company.write({
                'auto_check_out': True,
                'auto_check_out_tolerance': max(0.0, limit - hours_per_day),
            })
            _logger.info(
                "%s: Automatic Check-Out switched on with a tolerance of "
                "%.2f hours, carried over from a zone that allowed %.2f "
                "against a working day of %.2f.",
                company.display_name, max(0.0, limit - hours_per_day),
                limit, hours_per_day)

    def _import_notifications(self):
        """Step 19: hr.rfid.notification - owned by its zone.

        The previous version was written against a model shape that exists in
        neither version: it wrote ``name`` (computed, no column) and probed
        ``user_event_ids`` / ``sys_event_ids`` while the real fields are the
        singular ``user_event`` / ``system_event``. Every row therefore
        violated the "must name an event" check constraint, and because the
        create ran without a savepoint one notification in the source was
        enough to roll back the whole phase.
        """
        start = time.time()
        model = 'hr.rfid.notification'
        if not self.b._has_model(model):
            self.results.append(self.b._make_result(model, 0, 0, status='skipped'))
            return
        source_fields_info = self.b._get_source_fields(model)
        target_fields = set(self.env[model]._fields.keys())

        # `name` and `company_id` are computed on both sides (no column) -
        # the notification belongs to whoever owns its zone.
        fields_to_read = ['zone_id']
        for f in ['notification_type', 'user_event', 'system_event',
                  'notify_followers', 'notify_partner_ids']:
            if f in source_fields_info and f in target_fields:
                fields_to_read.append(f)

        source_records = self.b._search_read(
            model, self.b._scoped_domain('zone_id'), fields_to_read)
        imported = 0
        skipped = 0
        needed = []  # the second notifications, made when all the first are here
        halves = 0  # without the second notification they need here
        # A version that has this field tells the events apart by itself.
        told_apart_there = self.b._has_field('hr.rfid.ctrl', 'not_managed')
        prefix = model.replace('.', '_')

        for rec in source_records:
            # zone_id is NOT NULL in the target and is the only company link.
            zone_target = self.b._map_m2o('hr.rfid.zone', rec.get('zone_id'))
            if not zone_target:
                skipped += 1
                continue
            # A side taken away there is taken away here too.
            vals = {'zone_id': zone_target, **{side: rec.get(side) or False for side in EVENT_SIDES}}
            if rec.get('notification_type'):
                vals['notification_type'] = rec['notification_type']
            if not told_apart_there and ASKS_FOR_A_CARD in (vals['user_event'], vals['system_event']):
                # There one of the two is told of known and of unknown cards.
                vals.update({side: vals[side] or ASKS_FOR_A_CARD for side in EVENT_SIDES})
            if 'notify_followers' in rec and 'notify_followers' in target_fields:
                # Boolean: copy False as well, do not fall back to the default.
                vals['notify_followers'] = bool(rec['notify_followers'])
            if 'notify_partner_ids' in rec and 'notify_partner_ids' in target_fields:
                # Whoever is told may be a contact nobody asked to bring:
                # only people with cards or in access groups come by default.
                vals['notify_partner_ids'] = self.b._map_m2m(
                    'res.partner', rec['notify_partner_ids'],
                    may_be_outside=True,
                )

            before = self.b.find_by_external_id(model, rec['id'])
            told_before = before and self._who_is_told(before)

            # Savepoint: a row the check constraint rejects must not take the
            # rest of the phase down with it.
            created = self.b._try_load_records(model, [{
                'xml_id': self.b._xml_id(prefix, rec['id']),
                'values': vals,
                'noupdate': True,
            }])
            if not created:
                skipped += 1
                continue
            self.b._set_target_id(model, rec['id'], created.id)
            imported += 1

            if told_apart_there:
                self._leave_the_second_one_to_the_other_system(rec['id'], created)
                continue
            events = {side: vals[side] for side in EVENT_SIDES}
            other = [side for side, event in events.items() if event != ASKS_FOR_A_CARD]
            beside = []
            if ASKS_FOR_A_CARD in events.values() and other:
                # The side it is told of too has an event of its own here.
                beside.append((f'{prefix}_beside', other[0], ASKS_FOR_A_CARD))
            if events['user_event'] == REFUSED_FOR_ANTI_PASSBACK:
                beside.append((f'{prefix}_beside_open_door', 'user_event', REFUSED_FOR_AN_OPEN_DOOR))
            self._remove_the_second_ones(rec['id'], but=[name for name, _side, _event in beside])
            needed.append([
                (self.b._xml_id(name, rec['id']), vals, created, told_before, side, event)
                for name, side, event in beside])

        for seconds in needed:
            halves += not all([self._put_beside(*second) for second in seconds])

        self.results.append(self.b._make_result(
            model, len(source_records), imported - halves, 0, skipped + halves,
            duration=time.time() - start,
        ))

    def _put_beside(self, xml_id, vals, notification, told_before, side, event):
        """A second notification beside this one, as the update of hr_rfid makes,
        which tells the same people of ``event``. A later transfer brings it up
        to date together with the first.

        :param told_before: whom the first one told until this transfer
        """
        values = {name: value for name, value in vals.items() if name not in EVENT_SIDES}
        values[side] = event
        second = self.env.ref(xml_id, raise_if_not_found=False)
        if not second:
            second = self._telling_of(self._who_is_told(notification), side, event)[:1]
            if second and self._names_from_the_transfer(second):
                return True
            second = second or (told_before and self._telling_of(told_before, side, event).filtered(
                lambda other: not self._names_from_the_transfer(other))[:1])
            if not second:
                return bool(self.b._try_load_records(notification._name, [{
                    'xml_id': xml_id, 'values': values, 'noupdate': True}]))
            self.env['ir.model.data'].sudo()._update_xmlids(
                [{'xml_id': xml_id, 'record': second, 'noupdate': True}])
        try:
            with self.env.cr.savepoint():
                second.write(values)
        except Exception as refusal:
            _logger.warning("Second notification %s not brought up to date", second.id, exc_info=True)
            self.b.note_refusal(second.display_name, refusal)
            return False
        return True

    def _leave_the_second_one_to_the_other_system(self, source_id, notification):
        """The other system was updated since the last transfer: it has made its
        own second notifications, and they come as all others. The one made
        beside this one goes, or the same people would be told twice."""
        self._remove_the_second_ones(source_id)
        # The one the update of hr_rfid made here bears no mark, and the first
        # of another may be there no more.
        told = self._who_is_told(notification)
        events = {side: notification[side] for side in EVENT_SIDES if notification[side]}
        if len(events) == 1:
            [(side, event)] = events.items()
            if event in (ASKS_FOR_A_CARD, REFUSED_FOR_AN_OPEN_DOOR):
                (self._telling_of(told, side, event) - notification).filtered(
                    lambda other: all('_beside_' in name for name in self._names_from_the_transfer(other))).unlink()

    def _remove_the_second_ones(self, source_id, but=()):
        for name in ('hr_rfid_notification_beside', 'hr_rfid_notification_beside_open_door'):
            second = name not in but and self.env.ref(self.b._xml_id(name, source_id), raise_if_not_found=False)
            if second:
                second.unlink()

    def _names_from_the_transfer(self, notification):
        start = f'{EXTERNAL_ID_MODULE}.{EXTERNAL_ID_PREFIX}'
        return [name for name in notification._get_external_ids()[notification.id] if name.startswith(start)]

    def _who_is_told(self, notification):
        return (
            notification.zone_id, notification.notification_type,
            notification.notify_followers, notification.notify_partner_ids)

    def _telling_of(self, told, side, event):
        """The notifications of ``event`` alone that tell the same people."""
        [other_side] = set(EVENT_SIDES) - {side}
        return told[0].notification_ids.filtered(
            lambda other: other[side] == event and not other[other_side] and self._who_is_told(other) == told)


class ZoneImporter(CoreImporter):
    """Phase 3b: zones + notifications, run AFTER People.

    Zones carry M2M links to employees and contacts, and notifications point
    at partners. Those target ids only exist once Phase 2 has run, so
    importing them alongside the hardware left every membership list silently
    empty. A later run does refresh what it already brought over, but it would
    have taken a second transfer to notice; running the step in the right
    order is what makes the lists right the first time.
    """

    # Overridden deliberately: this class inherits CoreImporter, so without
    # its own metadata it would carry the hardware phase's identity, weight
    # and log label into the registry.
    PHASE_ID = 'Phase 3b'
    NAME = 'Zones'
    REQUIRES_SOURCE = ('hr_rfid',)
    REQUIRES_TARGET = ('hr.rfid.zone',)
    OPTION = 'import_hardware'
    WEIGHT = 2

    def run(self, wizard):
        if self.b.options.get('import_hardware'):
            self._import_zones()
            self._import_notifications()
        return self.results


class IoTableImporter(PhaseImporter):
    """Ask the migrated controllers to send their IO table over.

    The table is not migrated, on purpose: the controller is the authority on
    what its own inputs and outputs do. The catch is that the controller only
    volunteers it when it is FIRST seen (hr_rfid_ctrl.py:1078 is reached from
    the "controller is new" branch), and a migrated controller is never new -
    it arrives already existing. So without this the table stays empty for
    good, and the operator sees a controller that appears to do nothing.

    A separate step because it is the only part of the transfer that needs the
    hardware to be reachable. It is safe to repeat: it asks, it does not write.
    """

    PHASE_ID = 'Phase 8'
    NAME = 'Controller IO tables'
    REQUIRES_SOURCE = ('hr_rfid',)
    REQUIRES_TARGET = (('hr.rfid.ctrl', 'io_table'),)
    OPTION = 'import_hardware'
    WEIGHT = 1

    def run(self, wizard):
        start = time.time()
        model = 'hr.rfid.ctrl'
        brought = self.b.all_brought(model, self.b._scoped_domain('webstack_id'))
        controllers = self.env[model].browse(brought.values()).exists()
        asked = 0
        asked_what_it_is = 0
        known = 0
        for ctrl in controllers:
            nameless = not (ctrl.serial_number or ctrl.hw_version or ctrl.door_ids)
            if ctrl.not_managed:
                # It has said here that it has no doors: there is no table.
                known += 1
                continue
            if nameless or (ctrl.hw_version in NOT_MANAGED_HW_VERSIONS and not ctrl.readers):
                # An older Odoo refused what a controller without readers says
                # of itself. Nothing else is asked until it has said it here.
                asked_what_it_is += self._ask(ctrl, 'read_controller_information_cmd')
                continue
            # An older Odoo read inputs 8 and up wrong, whatever it says.
            inputs_asked = ctrl.inputs_known or self._ask(ctrl, 'read_input_masks_cmd')
            if ctrl.io_table:
                # Already knows its table; nothing to ask for.
                known += inputs_asked
                continue
            asked += self._ask(ctrl, 'read_io_table_cmd')

        note = ''
        if asked:
            note = self.env._(
                "%(count)s controller(s) were asked to send their input/output "
                "table. It arrives when they next report in; run this again if "
                "any of them were switched off.", count=asked)
        if asked_what_it_is:
            note = ' '.join(filter(None, [note, self.env._(
                "%(count)s controller(s) were asked what they are, because the "
                "other system does not know their doors. One that has no doors "
                "is then only named here.", count=asked_what_it_is)]))
        asked += asked_what_it_is
        self.results.append(self.b._make_result(
            self.env._("Controller IO tables"), len(controllers), asked, known,
            skipped_count=len(controllers) - asked - known,
            duration=time.time() - start, error=note,
        ))
        return self.results

    def _ask(self, ctrl, question):
        """One unreachable controller must not stop the others. The step can
        simply be run again once it is back."""
        try:
            with self.env.cr.savepoint():
                getattr(ctrl, question)()
        except Exception as refusal:
            _logger.warning("Could not ask controller %s: %s", ctrl.id, question, exc_info=True)
            self.b.note_refusal(ctrl.name, refusal)
            return False
        return True
