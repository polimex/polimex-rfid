# -*- coding: utf-8 -*-
import logging
import time

from odoo import _
from odoo.exceptions import UserError
from .base_importer import BaseImporter, IMPORT_CONTEXT
from .phase import PhaseImporter

_logger = logging.getLogger(__name__)


#: What a service is sold as. Every name exists on both sides - asserted by a
#: test. False and zero are answers too: an archived service stays archived.
SERVICE_SETTINGS = [
    'active', 'color', 'service_type', 'visits', 'time_interval_number',
    'time_interval_type', 'time_interval_start', 'time_interval_end',
    'fixed_time', 'generate_barcode_card',
]


class ServiceImporter(PhaseImporter):
    """Phase 6c: Service data.

    Steps: rfid.service.tags, rfid.service, rfid.service.sale
    """

    PHASE_ID = 'Phase 6c'
    NAME = 'Service'
    REQUIRES_SOURCE = ('rfid_service_base',)
    REQUIRES_TARGET = ('rfid.service', 'rfid.service.sale')
    OPTION = 'import_service'
    WEIGHT = 6

    def run(self, wizard):
        """Execute Phase 6c."""
        self.steps(self._import_service_tags, self._import_services,
                   self._import_service_sales)
        return self.results

    def _import_service_tags(self):
        """Step 38: rfid.service.tags - ORM create."""
        start = time.time()
        model = 'rfid.service.tags'
        if not self.b._has_model(model):
            self.results.append(self.b._make_result(model, 0, 0, status='skipped'))
            return
        # Tags carry their own company; a global read created every tenant's
        # tag inside the operator's company (the target default) and then
        # matched them back by name across tenants.
        source_records = self.b._search_read(
            model, self.b._company_domain(), ['name', 'color', 'company_id'])
        imported = 0
        linked = 0
        skipped = 0
        prefix = model.replace('.', '_')

        for rec in source_records:
            target_company_id = self.b._map_company(rec.get('company_id'))
            if not target_company_id:
                skipped += 1
                continue
            # Идентичност САМО по source id (external ID). Текстът е втора
            # проверка на вече намерения запис, не ключ за търсене.
            existing = self.b.find_by_external_id(model, rec['id'], rec.get('name'))
            if existing:
                self.b.link_existing(model, rec['id'], existing.id)
                linked += 1
            else:
                vals = {'name': rec['name'], 'company_id': target_company_id}
                if rec.get('color'):
                    vals['color'] = rec['color']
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
            model, len(source_records), imported, linked, skipped,
            duration=time.time() - start,
        ))

    def _import_services(self):
        """Step 39: rfid.service - depends on AG, zone, partner, card_type, tags."""
        start = time.time()
        model = 'rfid.service'
        if not self.b._has_model(model):
            self.results.append(self.b._make_result(model, 0, 0, status='skipped'))
            return

        source_fields_info = self.b._get_source_fields(model)
        # Real columns only - a non-stored field in a raw INSERT is an
        # UndefinedColumn that kills the whole step.
        target_fields = self.b._target_columns(model)

        fields_to_read = ['name', 'tag_ids', 'access_group_id', 'zone_id',
                          'card_type', 'company_id']
        for f in ['mail_template_id', 'print_template_id', 'parent_id',
                  *SERVICE_SETTINGS]:
            if f in source_fields_info and f in target_fields:
                fields_to_read.append(f)

        co_domain = self.b._company_domain()
        source_records = self.b._search_read(model, co_domain, fields_to_read)
        imported = 0
        standard_templates = 0
        prefix = model.replace('.', '_')

        for rec in source_records:
            target_company_id = self.b._map_company(rec.get('company_id'))
            if not target_company_id:
                continue

            vals = {
                'name': rec['name'],
                'company_id': target_company_id,
            }

            # M2M tags
            if rec.get('tag_ids'):
                vals['tag_ids'] = self.b._map_m2m('rfid.service.tags', rec['tag_ids'])

            # M2O fields
            if rec.get('access_group_id'):
                ag_target = self.b._map_m2o(
                    'hr.rfid.access.group', rec['access_group_id']
                )
                if ag_target:
                    vals['access_group_id'] = ag_target
                else:
                    _logger.warning(
                        "Skipping service %s: access_group_id %s not found in target",
                        rec['name'], rec['access_group_id'],
                    )
                    continue
            if rec.get('zone_id'):
                zone_target = self.b._map_m2o('hr.rfid.zone', rec['zone_id'])
                if zone_target:
                    vals['zone_id'] = zone_target
            if rec.get('card_type'):
                ct_target = self.b._map_m2o('hr.rfid.card.type', rec['card_type'])
                if ct_target:
                    vals['card_type'] = ct_target

            # mail_template_id / print_template_id - match by xml_id
            for template_field in ['mail_template_id', 'print_template_id']:
                if rec.get(template_field):
                    template_target = self._resolve_template_by_xmlid(
                        rec[template_field],
                        'mail.template' if 'mail' in template_field else 'ir.actions.report',
                    )
                    if template_target:
                        vals[template_field] = template_target
                    else:
                        standard_templates += 1

            # One that did not come leaves what somebody has chosen here.
            parent_id = self.b.linked_here('res.partner', rec.get('parent_id'))
            if parent_id:
                vals['parent_id'] = parent_id

            for f in SERVICE_SETTINGS:
                # An empty choice has no value to give; the default stays.
                empty_choice = rec.get(f) is False and \
                    self.env[model]._fields[f].type == 'selection'
                if f in fields_to_read and f in rec and not empty_choice:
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
            model, len(source_records), imported,
            duration=time.time() - start,
            status='partial' if standard_templates else 'done',
        ))

    def _resolve_template_by_xmlid(self, source_val, model):
        """The template here with the external ID of the one there.

        One that somebody made there has none: the service gets the standard
        template, and the line of the step says so.
        """
        source_id = self.b._m2o_id(source_val)
        if not source_id:
            return False
        try:
            imd_records = self.b._search_read(
                'ir.model.data',
                [('model', '=', model), ('res_id', '=', source_id)],
                ['module', 'name'],
            )
            if imd_records:
                xml_id = f"{imd_records[0]['module']}.{imd_records[0]['name']}"
                target_rec = self.env.ref(xml_id, raise_if_not_found=False)
                if target_rec:
                    return target_rec.id
        except Exception:
            # An RPC/auth failure must not read like "the template is simply
            # not there" - keep the traceback so the two can be told apart.
            _logger.warning(
                "Lookup of %s template ID %s failed on the source; the "
                "service gets the standard one", model, source_val, exc_info=True)
            self.b.note_skip_reason(self.env._(
                "has the standard letter or print template: which one it has in the "
                "other system could not be read there, check the rights of the account"))
            return False
        self.b.note_skip_reason(self.env._(
            "has the standard letter or print template: the one in the other "
            "system was made there and has to be made here too"))
        return False

    def _import_service_sales(self):
        """Step 40: rfid.service.sale - Direct SQL batch."""
        start = time.time()
        model = 'rfid.service.sale'
        table = 'rfid_service_sale'

        if not self.b._has_model(model):
            self.results.append(self.b._make_result(model, 0, 0, status='skipped'))
            return

        source_fields_info = self.b._get_source_fields(model)
        # Real columns only - a non-stored field in a raw INSERT is an
        # UndefinedColumn that kills the whole step.
        target_fields = self.b._target_columns(model)

        # `access_group_contact_rel` (no _id suffix) is the real column in both
        # versions; the old probe never matched, so the link that drives the
        # visit counter and cancellation was dropped on every sale. `name` is
        # the human sale reference - the bulk path bypasses its ir.sequence
        # default, so it has to be carried over explicitly.
        fields_to_read = ['service_id', 'partner_id', 'card_id', 'create_date']
        for f in ['name', 'state', 'start_date', 'end_date',
                  'access_group_contact_rel']:
            if f in source_fields_info and f in target_fields:
                fields_to_read.append(f)

        # A sale belongs to the company that owns its service.
        cursor_key = 'service:%s' % model
        source_records = self.b._read_all(
            model, self.b._scoped_domain('service_id'), fields_to_read,
            cursor_key, batch_size=2000)
        imported = 0
        already = 0
        rejected = 0
        skipped = 0

        columns = ['service_id', 'partner_id', 'card_id', 'create_date']
        for f in ['name', 'state', 'start_date', 'end_date',
                  'access_group_contact_rel']:
            if f in fields_to_read:
                columns.append(f)

        rows = []
        src_ids = []
        for rec in source_records:
            service_target = self.b._map_m2o('rfid.service', rec.get('service_id'))
            if not service_target:
                skipped += 1
                continue
            partner_target = self.b._map_m2o('res.partner', rec.get('partner_id'))
            card_target = self.b._map_m2o('hr.rfid.card', rec.get('card_id'))

            row = [
                service_target,
                partner_target or None,
                card_target or None,
                rec.get('create_date'),
            ]
            for f in columns[4:]:
                if f == 'access_group_contact_rel':
                    rel_target = self.b._map_m2o(
                        'hr.rfid.access.group.contact.rel', rec.get(f)
                    )
                    row.append(rel_target or None)
                else:
                    row.append(rec.get(f) if rec.get(f) is not False else None)

            rows.append(tuple(row))
            src_ids.append(rec['id'])

        if rows:
            try:
                with self.env.cr.savepoint():
                    imported, already, rejected = self.b._direct_sql_insert_tracked(
                        table, columns, rows, model, src_ids)
            except Exception as e:
                _logger.error("Failed to insert service sales: %s", e, exc_info=True)
                self.b.rewind_cursors(cursor_key)
                self.results.append(self.b._make_result(
                    model, len(source_records), 0, 0, len(source_records),
                    duration=time.time() - start,
                    status='error', error=str(e)[:500],
                ))
                return

        self.results.append(self.b.accumulated_result(
            cursor_key, model, len(source_records), imported, already, skipped,
            duration=time.time() - start, rejected_count=rejected,
        ))
