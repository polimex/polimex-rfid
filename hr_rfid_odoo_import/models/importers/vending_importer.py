# -*- coding: utf-8 -*-
import logging
import time

from odoo import _
from odoo.exceptions import UserError

from .base_importer import NAMED_PEOPLE
from .event_importer import events_from_domain
from .phase import PhaseImporter

_logger = logging.getLogger(__name__)


#: The vending profile of a person: the money, the limits and the permissions.
#: Every name exists on the target model - asserted by a test. The previous
#: list named seven that exist in NEITHER version ('..._auto_refill_amount',
#: '..._limit_type', '..._pin', '..._negbal' among them) and left out five that
#: do, so everybody arrived with a balance and none of the rules that govern
#: spending it. Computed ones are deliberately absent: the current balance and
#: today's spend are worked out from these.
EMPLOYEE_VENDING_FIELDS = [
    'hr_rfid_vending_in_attendance', 'hr_rfid_vending_limit',
    'hr_rfid_vending_balance', 'hr_rfid_vending_auto_refill',
    'hr_rfid_vending_refill_amount', 'hr_rfid_vending_refill_type',
    'hr_rfid_vending_refill_max', 'hr_rfid_vending_negative_balance',
    'hr_rfid_vending_daily_limit', 'hr_rfid_vending_recharge_balance',
]

#: The money among them. The rest are the rules the person spends it by.
EMPLOYEE_VENDING_BALANCE = 'hr_rfid_vending_balance'
EMPLOYEE_VENDING_PRIVATE = 'hr_rfid_vending_recharge_balance'
EMPLOYEE_VENDING_MONEY = (EMPLOYEE_VENDING_BALANCE, EMPLOYEE_VENDING_PRIVATE)

#: The protocol line of the step that brings them. Earlier transfers are asked
#: by it whether they brought any.
EMPLOYEE_VENDING_LINE = 'hr.employee (vending fields)'

#: What a transfer remembers of it (BaseImporter.brought): {field: value} of
#: every person, None for somebody who arrived and whose vending has not come.
VENDING_BROUGHT = 'vending'

#: What a refill RUN is: when it happened and how much money it moved. The
#: total is REQUIRED on the record, and the step used to ask for 'amount' and
#: 'period' - names in neither version - so every run was refused by the
#: database and every balance entry pointing at one lost its link.
AUTO_REFILL_OPTIONAL_FIELDS = ['auto_refill_total', 'create_date']


#: The four slots of a row of a machine; each says which product is in it.
ROW_PRODUCTS = ('item1', 'item2', 'item3', 'item4')


class VendingImporter(PhaseImporter):
    """Phase 6a: Vending data.

    Steps: product.template, vending.row, vending.settings,
           auto.refill, vending.event, balance.history,
           employee vending fields.
    """

    PHASE_ID = 'Phase 6a'
    NAME = 'Vending'
    REQUIRES_SOURCE = ('hr_rfid_vending',)
    REQUIRES_TARGET = ('hr.rfid.vending.event', 'hr.rfid.ctrl.vending.row')
    OPTION = 'import_vending'
    WEIGHT = 10

    def run(self, wizard):
        """Execute Phase 6a: Vending."""
        self._import_products()
        self._import_vending_rows()
        self._import_vending_settings()
        self._import_auto_refill()
        self._import_vending_events()
        self._import_balance_history()
        self._update_employee_vending_fields()
        return self.results

    def _import_products(self):
        """Step 29: product.template - match by default_code, fallback name."""
        start = time.time()
        model = 'product.template'

        # What the machines offer today - AND what was sold from a slot since
        # re-stocked, or the vending report cannot say what was bought.
        referenced = []
        for source_model, names, scope in (
            ('hr.rfid.ctrl.vending.row', ROW_PRODUCTS, 'controller_id.webstack_id'),
            ('hr.rfid.vending.event', ('item_sold_id',),
             'reader_id.controller_id.webstack_id'),
        ):
            known = self.b._get_source_fields(source_model)
            for name in names:
                if name in known:
                    referenced += [
                        rec[name] for rec in self.b._search_read(
                            source_model,
                            self.b._scoped_domain(scope) + [(name, '!=', False)],
                            [name])]
        product_ids = list({self.b._m2o_id(value)
                            for value in referenced if value})
        if not product_ids:
            self.results.append(self.b._make_result(
                model, 0, 0, duration=time.time() - start))
            return

        source_records = self.b._search_read(
            model,
            [('id', 'in', product_ids)],
            ['name', 'default_code', 'list_price', 'type', 'active', 'company_id'],
        )
        types_here = dict(self.env[model]._fields['type'].selection)
        imported = 0
        linked = 0
        prefix = model.replace('.', '_')

        for rec in source_records:
            # Identity comes ONLY from the source id, through its external
            # ID. The text is a second check on the record already found, not
            # a key to search by.
            existing = self.b.find_by_external_id(model, rec['id'], rec.get('name'))

            if existing:
                self.b.link_existing(model, rec['id'], existing.id)
                linked += 1
            else:
                vals = {
                    'name': rec['name'],
                    'list_price': rec.get('list_price', 0.0),
                    # 'product' of the older versions is goods here.
                    'type': rec['type'] if rec.get('type') in types_here else 'consu',
                    'active': rec.get('active', True),
                    # Shared there, shared here. Of a company that is not
                    # part of this transfer: shared too, or nobody sees it.
                    'company_id': self.b.company_map.get(
                        self.b._m2o_id(rec.get('company_id')), False),
                }
                if rec.get('default_code'):
                    vals['default_code'] = rec['default_code']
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

    def _import_vending_rows(self):
        """Step 30: hr.rfid.ctrl.vending.row - depends on ctrl + product."""
        start = time.time()
        model = 'hr.rfid.ctrl.vending.row'
        source_fields_info = self.b._get_source_fields(model)
        # Real columns only - a non-stored field in a raw INSERT is an
        # UndefinedColumn that kills the whole step.
        target_fields = self.b._target_columns(model)
        fields_to_read = ['controller_id']
        # row_number (v15) or row_num (v19) - detect source field name
        for f in ['name', *ROW_PRODUCTS, 'row_number', 'row_num', 'price']:
            if f in source_fields_info:
                fields_to_read.append(f)
        source_records = self.b._search_read(
            model, self.b._scoped_domain('controller_id.webstack_id'), fields_to_read,
        )
        imported = 0
        skipped = 0
        prefix = model.replace('.', '_')

        for rec in source_records:
            ctrl_target = self.b._map_m2o('hr.rfid.ctrl', rec.get('controller_id'))
            if not ctrl_target:
                skipped += 1
                continue
            vals = {
                'controller_id': ctrl_target,
            }
            if rec.get('name') and 'name' in target_fields:
                vals['name'] = rec['name']
            # Map row_number (source v15) → row_num (target v19)
            row_val = rec.get('row_num') or rec.get('row_number')
            if row_val is not None and 'row_num' in target_fields:
                vals['row_num'] = row_val
            elif row_val is not None and 'row_number' in target_fields:
                vals['row_number'] = row_val
            if rec.get('price') is not None and 'price' in target_fields:
                vals['price'] = rec.get('price', 0.0)
            for f in ROW_PRODUCTS:
                if f in fields_to_read and f in target_fields:
                    vals[f] = self.b.linked_here('product.template', rec.get(f))

            # A machine that has answered here already has its rows, made empty
            # (hr_rfid_vending, hr.rfid.ctrl.write). Two rows for one number
            # stop every purchase from it.
            if row_val and not self.b._resolve_from_imd(model, rec['id']):
                twin = self.env[model].sudo().search([
                    ('controller_id', '=', ctrl_target),
                    ('row_num', '=', row_val),
                ], limit=1)
                if twin and not self.b.adopt_existing(model, rec['id'], twin):
                    skipped += 1
                    continue

            data_list = [{
                'xml_id': self.b._xml_id(prefix, rec['id']),
                'values': vals,
                'noupdate': True,
            }]
            created = self.b._try_load_records(model, data_list)
            if created:
                self.b._set_target_id(model, rec['id'], created.id)
                imported += 1

        self.results.append(self.b._make_result(
            model, len(source_records), imported, 0, skipped,
            duration=time.time() - start,
        ))

    def _import_vending_settings(self):
        """Step 31: hr.rfid.ctrl.vending.settings - depends on ctrl."""
        start = time.time()
        model = 'hr.rfid.ctrl.vending.settings'
        if not self.b._has_model(model):
            self.results.append(self.b._make_result(model, 0, 0, status='skipped'))
            return
        source_records = self.b._search_read(
            model, self.b._scoped_domain('controller_id.webstack_id'),
            ['name', 'controller_id', 'vending_row_ids'],
        )
        imported = 0
        skipped = 0
        prefix = model.replace('.', '_')

        for rec in source_records:
            ctrl_target = self.b._map_m2o('hr.rfid.ctrl', rec.get('controller_id'))
            if not ctrl_target:
                skipped += 1
                continue
            vals = {
                'name': rec.get('name', ''),
                'controller_id': ctrl_target,
            }
            if rec.get('vending_row_ids'):
                vals['vending_row_ids'] = self.b._map_m2m(
                    'hr.rfid.ctrl.vending.row', rec['vending_row_ids']
                )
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
            model, len(source_records), imported, 0, skipped,
            duration=time.time() - start,
        ))

    def _import_auto_refill(self):
        """Step 32: hr.rfid.vending.auto.refill - company-level."""
        start = time.time()
        model = 'hr.rfid.vending.auto.refill'
        if not self.b._has_model(model):
            self.results.append(self.b._make_result(model, 0, 0, status='skipped'))
            return
        co_domain = self.b._company_domain()
        source_fields_info = self.b._get_source_fields(model)
        # Real columns only - a non-stored field in a raw INSERT is an
        # UndefinedColumn that kills the whole step.
        target_fields = self.b._target_columns(model)

        # What a refill RUN is: when it happened and how much money it put on
        # people's balances. The total is required on the record, and it was
        # never read at all - the step asked for 'amount' and 'period', which
        # exist in neither version - so all 3 546 runs of the cloud were
        # refused by the database ("null value in column auto_refill_total")
        # and every balance entry that pointed at one lost the link.
        fields_to_read = ['name', 'company_id']
        for f in AUTO_REFILL_OPTIONAL_FIELDS:
            if f in source_fields_info:
                fields_to_read.append(f)

        source_records = self.b._search_read(
            model, co_domain, fields_to_read,
        )
        imported = 0
        prefix = model.replace('.', '_')

        for rec in source_records:
            target_company_id = self.b._map_company(rec.get('company_id'))
            if not target_company_id:
                continue
            vals = {
                'name': rec.get('name', ''),
                'company_id': target_company_id,
            }
            for f in AUTO_REFILL_OPTIONAL_FIELDS:
                if f in fields_to_read and f in target_fields \
                        and rec.get(f) not in (None, False):
                    vals[f] = rec[f]
            if 'auto_refill_total' in target_fields:
                # Required on the record: a run that says nothing about how
                # much it moved is refused outright, and with it goes the
                # link from every balance entry it produced.
                vals.setdefault('auto_refill_total', 0.0)
            data_list = [{
                'xml_id': self.b._xml_id(prefix, rec['id']),
                'values': vals,
                'noupdate': True,
            }]
            created = self.b._try_load_records(model, data_list)
            if created:
                self.b._set_target_id(model, rec['id'], created.id)
                imported += 1

        self.results.append(self.b._make_result(
            model, len(source_records), imported,
            duration=time.time() - start,
        ))

    def _import_vending_events(self):
        """Step 33: hr.rfid.vending.event - Direct SQL batch (separate table)."""
        start = time.time()
        model = 'hr.rfid.vending.event'
        table = 'hr_rfid_vending_event'

        domain = events_from_domain(self.b.options)

        source_fields_info = self.b._get_source_fields(model)
        # Real columns only - a non-stored field in a raw INSERT is an
        # UndefinedColumn that kills the whole step.
        target_fields = self.b._target_columns(model)
        fields_to_read = ['event_time']
        for f in ['event_action', 'door_id', 'reader_id', 'card_id',
                  'employee_id', 'contact_id', 'controller_id', 'department_id',
                  'transaction_price', 'item_sold', 'item_sold_id']:
            if f in source_fields_info:
                fields_to_read.append(f)
        cursor_key = 'vending:%s' % model
        source_records = self.b._read_all(
            # Scope on reader_id, NOT door_id: the source leaves door_id NULL on
            # every vending event (32046/32046), and a dotted domain compiles to
            # EXISTS - a NULL link never matches, so scoping there would drop the
            # whole vending history while reporting "this client has none".
            # reader_id is required=True on the model and NOT NULL in the target.
            model, self.b._scoped_domain('reader_id.controller_id.webstack_id') + domain,
            fields_to_read, cursor_key, batch_size=2000,
        )
        imported = 0
        already = 0
        rejected = 0
        skipped = 0

        columns = ['event_time']
        for f in ['event_action', 'door_id', 'reader_id', 'card_id',
                  'employee_id', 'contact_id', 'controller_id', 'department_id',
                  'transaction_price', 'item_sold', 'item_sold_id']:
            if f in target_fields and f in fields_to_read:
                columns.append(f)

        # M2O field → (model, skip_if_unmapped)
        m2o_models = {
            'door_id': ('hr.rfid.door', True),
            'reader_id': ('hr.rfid.reader', True),
            'card_id': ('hr.rfid.card', False),
            'employee_id': ('hr.employee', False),
            'contact_id': ('res.partner', False),
            'controller_id': ('hr.rfid.ctrl', False),
            'department_id': ('hr.department', False),
            'item_sold_id': ('product.template', False),
        }

        rows = []
        src_ids = []
        for rec in source_records:
            row = []
            skip_row = False
            for col in columns:
                if col == 'event_time':
                    row.append(rec['event_time'])
                elif col in m2o_models:
                    model_name, skip_if_unmapped = m2o_models[col]
                    if rec.get(col):
                        # Without the first two there is no sale to bring; the
                        # rest are links it may come without.
                        find = self.b._map_m2o if skip_if_unmapped else self.b.linked_here
                        target = find(model_name, rec[col])
                        if not target and skip_if_unmapped:
                            skip_row = True
                            break
                        row.append(target or None)
                    else:
                        row.append(None)
                else:
                    row.append(rec.get(col) if rec.get(col) is not False else None)
            if skip_row:
                skipped += 1
                continue
            rows.append(tuple(row))
            src_ids.append(rec['id'])

        if rows:
            try:
                with self.env.cr.savepoint():
                    imported, already, rejected = self.b._direct_sql_insert_tracked(
                        table, columns, rows, model, src_ids)
            except Exception as e:
                _logger.error("Failed to insert vending events: %s", e, exc_info=True)
                self.b.rewind_cursors(cursor_key)
                self.results.append(self.b._make_result(
                    model, len(source_records), 0, 0, len(source_records),
                    duration=time.time() - start,
                    status='error', error=str(e)[:500],
                ))
                return

        self.results.append(self.b.accumulated_result(
            cursor_key, model, len(source_records), imported, already,
            skipped, duration=time.time() - start,
            rejected_count=rejected,
        ))

    def _import_balance_history(self):
        """Step 34: hr.rfid.vending.balance.history - Direct SQL batch."""
        start = time.time()
        model = 'hr.rfid.vending.balance.history'
        table = 'hr_rfid_vending_balance_history'

        if not self.b._has_model(model):
            self.results.append(self.b._make_result(model, 0, 0, status='skipped'))
            return

        source_fields_info = self.b._get_source_fields(model)
        # Real columns only - a non-stored field in a raw INSERT is an
        # UndefinedColumn that kills the whole step.
        target_fields = self.b._target_columns(model)

        # Required fields
        fields_to_read = ['employee_id']
        # Optional - check source availability
        for f in ['balance_change', 'balance_result', 'vending_event_id',
                  'auto_refill_id', 'item_id', 'department_id',
                  'person_responsible', 'create_date']:
            if f in source_fields_info:
                fields_to_read.append(f)

        cursor_key = 'vending:%s' % model
        source_records = self.b._read_all(
            model, self.b._scoped_domain('employee_id'), fields_to_read,
            cursor_key, batch_size=5000)
        imported = 0
        already = 0
        rejected = 0
        skipped = 0

        # Build target columns
        columns = ['employee_id']
        for f in ['balance_change', 'balance_result', 'vending_event_id',
                  'auto_refill_id', 'item_id', 'department_id',
                  'person_responsible', 'create_date']:
            if f in target_fields and f in fields_to_read:
                columns.append(f)

        m2o_map = {
            'vending_event_id': 'hr.rfid.vending.event',
            'auto_refill_id': 'hr.rfid.vending.auto.refill',
            'item_id': 'product.template',
            'department_id': 'hr.department',
            'person_responsible': 'res.users',
        }

        rows = []
        src_ids = []
        for rec in source_records:
            emp_target = self.b._map_m2o('hr.employee', rec.get('employee_id'))
            if not emp_target:
                skipped += 1
                continue

            row = [emp_target]
            for col in columns[1:]:
                if (col == 'person_responsible' and rec.get(col)
                        and not self.b.options.get('import_users')):
                    # Nobody asked for the users, so this one is not a loss.
                    target = self.b._find_target(
                        'res.users', self.b._m2o_id(rec[col]))
                    if not target:
                        self.b.note_skip_reason(self.env._(
                            "came without who made the change, because "
                            "\"Create users\" was not ticked"))
                    row.append(target or None)
                elif col in m2o_map:
                    row.append(self.b.linked_here(m2o_map[col], rec.get(col)) or None)
                else:
                    val = rec.get(col)
                    row.append(val if val is not False else None)

            rows.append(tuple(row))
            src_ids.append(rec['id'])

        if rows:
            try:
                with self.env.cr.savepoint():
                    imported, already, rejected = self.b._direct_sql_insert_tracked(
                        table, columns, rows, model, src_ids)
            except Exception as e:
                _logger.error("Failed to insert balance history: %s", e, exc_info=True)
                self.b.rewind_cursors(cursor_key)
                self.results.append(self.b._make_result(
                    model, len(source_records), 0, 0, len(source_records),
                    duration=time.time() - start,
                    status='error', error=str(e)[:500],
                ))
                return

        self.results.append(self.b.accumulated_result(
            cursor_key, model, len(source_records), imported, already,
            skipped, duration=time.time() - start,
            rejected_count=rejected,
        ))

    def _update_employee_vending_fields(self):
        """Step 35: the vending money and rules of the people.

        A value here is changed only when nobody has touched it here since a
        transfer brought it. Zero, "no" and an emptied rule are answers like
        any other, so what is here is compared with what the last transfer of
        the same system brought (BaseImporter.brought_before):

        * a value that is still what was brought follows the other system;
        * a person a transfer brought without the vending gets what nobody has
          set here since: a value that is still as a new person has it;
        * any other value was decided here, came with a transfer that
          remembered nothing, or is of a person no transfer is known to have
          brought: it stays and the line names it. Where the two sides agree
          it is remembered from now on;
        * the company balance stays also when this system has an entry of its
          own in the history: a purchase made here would be given back.

        Always reports a line, even when there was nothing to set. Without one,
        "nobody over there has a vending balance" and "this step never ran"
        look exactly alike in the protocol - and the second is what happens
        when a later pass finds the map in memory empty.
        """
        start = time.time()
        label = EMPLOYEE_VENDING_LINE
        # sudo: the transfer is started by an administrator of the system, who
        # need not be an operator of the vending machines - and only an
        # operator changes this money by hand.
        Employee = self.env['hr.employee'].sudo()
        source_fields_info = self.b._get_source_fields('hr.employee')
        names = [f for f in EMPLOYEE_VENDING_FIELDS
                 if f in source_fields_info and f in Employee._fields]
        if not names:
            self.results.append(self.b._make_result(
                label, 0, 0, status='skipped',
                error=self.env._(
                    "The other system keeps no vending balances on its people, "
                    "so there was nothing to carry over."),
                duration=time.time() - start,
            ))
            return

        # Counted against the people who actually carry vending values, not
        # against everyone: someone with nothing to set is not a miss, while
        # someone who HAS a balance and did not get it is.
        records = [rec for rec in self.b._search_read(
            'hr.employee', self.b._company_domain(), ['id', *names])
            if any(rec.get(f) is not None and rec[f] is not False for f in names)]
        people = []
        for rec in records:
            # _map_m2o, not the in-memory map alone: a later pass builds a
            # fresh importer whose map starts empty, and the record of
            # finished steps stops the people step from filling it again. Read
            # straight from the map this found nobody and left every balance
            # behind, silently.
            target = self.b._map_m2o('hr.employee', rec['id'])
            if target:
                people.append((rec, Employee.browse(target)))

        moved_here = self.b.made_here(
            'hr.rfid.vending.balance.history', 'employee_id',
            [employee.id for _rec, employee in people])
        brought_before = self._vending_brought_before(
            [rec['id'] for rec, _employee in people])
        updated = 0
        money, rules = [], []
        for rec, employee in people:
            # Everything here is a plain value. "Gets topped up automatically"
            # is a yes/no box on the person, not a link to a refill run - read
            # as a link, the box was left unticked for everybody.
            vals = {f: self._vending_value(f, rec[f]) for f in names if f in rec}
            differs = self.b.what_differs(employee, vals)
            brought = brought_before[rec['id']]
            write = {
                f: value for f, value in differs.items()
                if self._follows_the_other_system(employee, f, brought)
                and not (f == EMPLOYEE_VENDING_BALANCE and employee.id in moved_here)}
            kept = {f: value for f, value in differs.items() if f not in write}
            if kept:
                # Named with what is here now, before anything is written.
                amounts = [f for f in EMPLOYEE_VENDING_MONEY if f in kept]
                if amounts:
                    money.append((employee, [
                        (f, employee[f], kept[f]) for f in amounts]))
                if len(amounts) != len(kept):
                    rules.append(employee)
            if self.b.write_what_differs(employee, write):
                updated += 1
            self.b.brought(VENDING_BROUGHT)[str(rec['id'])] = {
                **(brought or {}),
                **{f: value for f, value in vals.items() if f not in kept}}

        self.results.append(self.b._make_result(
            label, len(records), updated, len(people) - updated,
            skipped_count=len(records) - len(people),
            duration=time.time() - start,
            status='partial' if money else 'done',
            error=self._kept_vending_note(money, rules),
        ))

    def _vending_value(self, name, value):
        """A vending value as this system keeps it: nothing is a value too."""
        kind = self.env['hr.employee']._fields[name].type
        if kind == 'float':
            return value or 0.0
        return value or False

    def _follows_the_other_system(self, employee, name, brought):
        """Whether nobody has changed a value here since a transfer.

        :param brought: what transfers brought that person (_vending_brought_before)
        """
        if brought is None:
            return self.b._is_untouched(employee, name)
        return name in brought and not self.b.what_differs(
            employee, {name: brought[name]})

    def _vending_brought_before(self, source_ids):
        """What the last transfer of this system brought to each person.

        :return: {source id: {field: value}}; None for a person a transfer is
                 known to have brought without the vending. An empty dict when
                 nothing is known: the vending may have come with a transfer
                 that remembered nothing, or no transfer brought the person.
        """
        model = 'hr.employee'
        remembered = self.b.brought_before(VENDING_BROUGHT)
        forgetful = self.b.forgetful_transfers()
        without_it = set()
        if forgetful:
            without_it = self.b.arrived(
                model, source_ids, '>=', min(forgetful.mapped('create_date')),
            ) - self.b.may_have_been_brought(model, source_ids, EMPLOYEE_VENDING_LINE)
        return {
            source_id: remembered.get(
                str(source_id), None if source_id in without_it else {})
            for source_id in source_ids}

    def _kept_vending_note(self, money, rules):
        """Who keeps what they have here, with both amounts where it is money."""
        def amounts(entry):
            employee, values = entry
            return self.env._(
                "%(name)s (%(amounts)s)", name=employee.display_name,
                amounts=', '.join(
                    self.env._(
                        "company balance %(here).2f here, %(there).2f there",
                        here=here, there=there)
                    if name == EMPLOYEE_VENDING_BALANCE else self.env._(
                        "own money %(here).2f here, %(there).2f there",
                        here=here, there=there)
                    for name, here, there in values))

        parts = []
        if money:
            parts.append(self.env._(
                "%(count)s person(s) keep the vending money they have here, "
                "although the other system holds another amount: %(who)s. "
                "Where the other system is right, change it by hand on the "
                "person.", count=len(money),
                who=self.b.first_few(money, amounts, NAMED_PEOPLE)))
        if rules:
            parts.append(self.env._(
                "%(count)s person(s) keep the vending rules they have here, "
                "although the other system holds different ones: %(who)s.",
                count=len(rules), who=self.b.first_few(
                    rules, lambda employee: employee.display_name,
                    NAMED_PEOPLE, separator=', ')))
        return ' '.join(parts)
