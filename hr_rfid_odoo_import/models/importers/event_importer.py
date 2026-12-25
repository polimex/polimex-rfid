# -*- coding: utf-8 -*-
import logging
import time

from odoo.tools import SQL

from .base_importer import BaseImporter
from .phase import PhaseImporter

_logger = logging.getLogger(__name__)


# How far back events are carried. The steps that read them and the last
# check that counts them (reconcile_importer) ask the same functions: a check
# that counted more than the steps were set to bring called a finished
# transfer failed.


def events_from_domain(options, field='event_time'):
    """The "Events from date" limit, as a source domain."""
    date_from = options.get('event_date_from')
    return [(field, '>=', date_from)] if date_from else []


def module_only_events_from_domain(options, time_field='timestamp'):
    """The "Module-only events from date" limit of the system events.

    Every event that names a controller, and the module-only ones from the
    date onwards.
    """
    cutoff = options.get('orphan_event_cutoff')
    if not cutoff:
        return []
    return ['|', ('controller_id', '!=', False), (time_field, '>=', cutoff)]


def system_event_time_field(source_fields):
    """What the other system calls the time of a system event."""
    if 'timestamp' not in source_fields and 'event_time' in source_fields:
        return 'event_time'
    return 'timestamp'


class EventImporter(PhaseImporter):
    """Phase 5: Events - Direct SQL batch for performance.

    Steps: event.user, event.system, th.log
    All via Direct SQL INSERT (bypass ORM - historical data without side effects).
    command_id = NULL (commands are not migrated).

    Every read here is scoped to the companies being imported, through the
    Many2one chain that owns the record (see BaseImporter._scoped_domain).
    Relying on a per-row ``continue`` instead would ship the whole source
    table over XML-RPC on every per-company run, and would report the GLOBAL
    row count as this company's source count.
    """

    PHASE_ID = 'Phase 5'
    NAME = 'Events'
    REQUIRES_SOURCE = ('hr_rfid',)
    REQUIRES_TARGET = ('hr.rfid.event.user', 'hr.rfid.event.system')
    OPTION = ''
    OPTION_ANY = ('import_user_events', 'import_system_events', 'import_th_logs')
    WEIGHT = 15

    def run(self, wizard):
        """Execute Phase 5."""
        if self.b.options.get('import_user_events'):
            self._import_user_events()
        if self.b.options.get('import_system_events'):
            self._import_system_events()
        if self.b.options.get('import_th_logs'):
            self._import_th_logs()
        return self.results

    def _event_date_domain(self, field='event_time'):
        """Build date filter domain for events."""
        return events_from_domain(self.b.options, field)

    def _read_both_legs(self, model, module_domain, fields_to_read,
                        cursor_prefix, date_field='event_time'):
        """Two plain reads - one per attribution leg - merged by id.

        The single OR-domain read looked clever and failed silently on a live
        source: the count probe saw 20 851 camera events, the OR read matched
        ZERO of them, and no error anywhere said why. Rather than keep
        divining what that source's domain compiler does to the OR shape, the
        read is split into two straight-line queries - equipment leg and
        camera leg - each with its own resume cursor. The external IDs make
        any overlap harmless, and a dict merge drops it here anyway.
        """
        date_domain = self._event_date_domain(date_field)
        by_id = {}
        for rec in self.b._read_all(
                model, module_domain + date_domain, fields_to_read,
                batch_size=2000, cursor_key='%s:module' % cursor_prefix):
            by_id[rec['id']] = rec
        # A leg that exhausted the pass's time already set stopped_early;
        # starting the second leg then would blow past the worker's limit.
        # The next pass picks it up from its own cursor.
        if not self.b.stopped_early and self.b._has_field(model, 'camera_id'):
            for rec in self.b._read_all(
                    model,
                    [('camera_id', '!=', False)]
                    + self.b._scoped_domain('camera_id') + date_domain,
                    fields_to_read,
                    batch_size=2000, cursor_key='%s:camera' % cursor_prefix):
                by_id[rec['id']] = rec
        return list(by_id.values())

    def _with_camera_branch(self, model, domain):
        """Add the camera-side events to a controller-scoped domain.

        A camera's events hang off the camera, not off a controller: its
        readers have no controller_id and its system events have no webstack.
        A dotted domain compiles to EXISTS, so the controller-scoped read
        cannot see a single one of them - and the only visible sign is a
        smaller number, which reads exactly like "this customer has no
        cameras". Every recognised plate in the history was lost this way.
        """
        if not self.b._has_field(model, 'camera_id'):
            return domain
        return ['|'] + domain + self.b._scoped_domain('camera_id')

    def _camera_event_fields(self, model, source_fields, target_fields):
        """The camera columns worth carrying over, when both sides have them.

        ``snapshot`` is deliberately absent: it is an attachment field with no
        column of its own, and naming it in a raw INSERT takes the whole step
        down with UndefinedColumn.
        """
        return [f for f in ('camera_id', 'license_plate', 'anpr_confidence')
                if f in source_fields and f in target_fields
                and self.b._has_stored_field(model, f)]

    def _camera_expected(self, model, date_domain=None):
        """How many camera events the source holds for this run's scope.

        The reconciliation must count what THIS run was asked to bring:
        against a live protocol it flagged "20 851 did not come across" in
        red when the operator had deliberately left the events out, and
        counted plate events from before the chosen date against a read
        that honoured it. A deliberate choice is never an error.

        Deliberately a separate call so the step can take the count BEFORE
        its insert: it is an RPC to the other system, and a count that
        fails AFTER a successful insert would roll the whole step back over
        a reporting question.
        """
        if not self.b._has_field(model, 'camera_id'):
            return None
        return self.b._search_count(
            model, [('camera_id', '!=', False)] + (list(date_domain or []))
            + self.b._scoped_domain('camera_id'))

    def _report_camera_events(self, model, camera_rows, expected, wanted=True):
        """Say in the protocol how the camera events fared, against ``expected``.

        Without a count taken from the other side, "no plates arrived" cannot
        be told apart from "there were none to begin with" - which is how this
        went unnoticed.

        Takes the number of CAMERA rows that landed, not the total for the
        model: comparing a few thousand camera events against a few hundred
        thousand events of every kind is always favourable, and the check
        would be a permanent green light.
        """
        if expected is None:
            return
        if self.b.stopped_early:
            # Only part of the source was read; a shortfall here is expected
            # and flagging it would train the operator to ignore red rows.
            return
        if not expected:
            return
        if not wanted:
            self.results.append(self.b._make_result(
                '%s (cameras)' % model, expected, 0,
                skipped_count=expected,
                status='skipped',
                error=self.env._(
                    "%(missing)s recognised plate event(s) stayed behind "
                    "because events were left out of this transfer. Run it "
                    "again with events switched on to bring them.",
                    missing=expected,
                ),
            ))
            return
        if 'cctv.camera' not in self.env:
            # The target has no camera capability AT ALL, so these events are
            # not lost - they are waiting, exactly like the Cameras phase row
            # above them says. Reporting them as an error turned a deliberate,
            # explained gap into a failed transfer: a live migration could not
            # go green before the operator was ready to install the camera
            # module. Deliberate = skipped; error stays reserved for records
            # that SHOULD have come across and did not.
            self.results.append(self.b._make_result(
                '%s (cameras)' % model, expected, camera_rows,
                skipped_count=expected,
                status='skipped',
                error=self.env._(
                    "%(missing)s recognised plate event(s) are waiting for the "
                    "camera capability. Add it here, then run the transfer "
                    "again.", missing=expected,
                ),
            ))
            return
        self.results.append(self.b._make_result(
            '%s (cameras)' % model, expected, camera_rows,
            skipped_count=max(expected - camera_rows, 0),
            status='done' if camera_rows >= expected else 'error',
            error='' if camera_rows >= expected else self.env._(
                "%(missing)s recognised plate event(s) did not come across.",
                missing=expected - camera_rows,
            ),
        ))

    def _import_user_events(self):
        """Step 26: hr.rfid.event.user - Direct SQL batch."""
        start = time.time()
        model = 'hr.rfid.event.user'
        table = 'hr_rfid_event_user'

        # Scope on reader_id: it is required=True on the model, whereas door_id
        # is nullable (the source writes it as False for alarm-line actions).
        # A dotted domain is an EXISTS, so a nullable link would silently drop
        # rows. Both chains yield the same 292685 rows on this source, but only
        # this one is guaranteed by a constraint rather than by luck.
        source_fields_info = self.b._get_source_fields(model)
        # Real columns only - a non-stored field in a raw INSERT is an
        # UndefinedColumn that kills the whole step.
        target_fields = self.b._target_columns(model)

        domain = self._with_camera_branch(
            model, self.b._scoped_domain('reader_id.controller_id.webstack_id'),
        ) + self._event_date_domain()

        camera_fields = self._camera_event_fields(
            model, source_fields_info, target_fields)

        # Required fields
        fields_to_read = ['event_time']
        # Optional fields (check source availability)
        # Stored fields only. fields_get also lists computed fields that were
        # never stored, and asking the source to read one of those raises
        # UndefinedColumn there, taking the whole step down. Measured against a
        # live Odoo 15: hr.rfid.event.user advertises department_id and cannot
        # select it.
        fields_to_read += self.b._readable_fields(model, [
            'event_action', 'door_id', 'reader_id', 'card_id',
            'employee_id', 'contact_id', 'controller_id', 'input_js',
            'card_number', 'department_id', 'alarm_line_id',
            'in_or_out', 'ctrl_addr'] + camera_fields)

        source_records = self._read_both_legs(
            model, self.b._scoped_domain('reader_id.controller_id.webstack_id'),
            fields_to_read, 'events:%s' % model)
        imported = 0
        already = 0
        rejected = 0
        skipped = 0
        camera_rows = 0

        # Target columns for SQL INSERT - only include columns available in target
        columns = ['event_time']
        for f in ['event_action', 'door_id', 'reader_id', 'card_id',
                  'employee_id', 'contact_id', 'controller_id',
                  'department_id', 'alarm_line_id', 'input_js',
                  'card_number', 'in_or_out', 'ctrl_addr'] + camera_fields:
            if f in target_fields and f in fields_to_read:
                columns.append(f)

        # M2O field → (model, skip_if_unmapped)
        # Events may reference doors/controllers/readers from other companies - soft skip
        m2o_models = {
            'door_id': ('hr.rfid.door', True),
            'reader_id': ('hr.rfid.reader', True),
            'controller_id': ('hr.rfid.ctrl', False),
            'card_id': ('hr.rfid.card', False),
            'employee_id': ('hr.employee', False),
            'contact_id': ('res.partner', False),
            'department_id': ('hr.department', False),
            'alarm_line_id': ('hr.rfid.ctrl.alarm', False),
            # Soft: an event whose camera is out of scope keeps its plate and
            # its timestamp; losing the whole event would be worse than losing
            # the link back to a camera this run is not moving.
            'camera_id': ('cctv.camera', False),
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
                        target = self.b._map_m2o(model_name, rec[col])
                        if not target and skip_if_unmapped:
                            skip_row = True
                            break
                        row.append(target or None)
                    else:
                        row.append(None)
                else:
                    row.append(self._plain_event_value(rec, col))
            if skip_row:
                skipped += 1
                continue
            rows.append(tuple(row))
            src_ids.append(rec['id'])
            if rec.get('camera_id'):
                camera_rows += 1

        # An RPC to the other system, taken BEFORE the insert on purpose -
        # see _camera_expected.
        expected_cameras = self._camera_expected(
            model, self._event_date_domain())

        completed = 0
        if rows:
            try:
                with self.env.cr.savepoint():
                    imported, already, rejected = self.b._direct_sql_insert_tracked(
                        table, columns, rows, model, src_ids)
                    completed = self._complete_user_events(
                        columns, rows, src_ids if already else [])
            except Exception as e:
                _logger.error("Failed to insert user events: %s", e, exc_info=True)
                self.b.rewind_cursors('events:%s:module' % model,
                                      'events:%s:camera' % model)
                self.results.append(self.b._make_result(
                    model, len(source_records), 0, 0, len(source_records),
                    duration=time.time() - start,
                    status='error', error=str(e)[:500],
                ))
                return

        totals = self.b.accumulate(
            'events:%s' % model, source=len(source_records),
            imported=imported, linked=already, skipped=skipped,
            rejected=rejected, camera=camera_rows, completed=completed)
        self.b.keep_notes('events:%s' % model)
        if not totals.get('source') and not self.b.stopped_early:
            # The RUN - not just this pass - has read NOTHING, while the
            # reconciliation below knows the source holds thousands. Ask the
            # source which leg of the filter is empty, so the protocol names
            # the cause instead of the number. Gated on the run's totals: a
            # resumed run whose earlier passes did the work reads zero on its
            # final pass by DESIGN, and this note would cry wolf over it.
            leg_module = self.b._search_count(
                model, self.b._scoped_domain('reader_id.controller_id.webstack_id')
                + self._event_date_domain())
            leg_camera = 0
            if self.b._has_field(model, 'camera_id'):
                leg_camera = self.b._search_count(
                    model, self.b._scoped_domain('camera_id')
                    + self._event_date_domain())
            total = self.b._search_count(model, self._event_date_domain())
            if total:
                self.b.note_skip_reason(self.env._(
                    "the other system holds %(total)s event(s) in the chosen "
                    "period, but the transfer's filter matched none of them: "
                    "%(module)s reach it through a communication module and "
                    "%(camera)s through a camera. Numbers that do not add up "
                    "mean the events hang off equipment outside the selected "
                    "companies - send this protocol to support.",
                    total=total, module=leg_module, camera=leg_camera,
                ))
                _logger.warning(
                    "%s: read matched 0; total=%s module-leg=%s camera-leg=%s "
                    "domain=%r", model, total, leg_module, leg_camera, domain)

        self.results.append(self.b._make_result(
            model, totals.get('source', 0), totals.get('imported', 0),
            totals.get('linked', 0), totals.get('skipped', 0),
            duration=time.time() - start,
            rejected_count=totals.get('rejected', 0),
            error=self._completed_events_note(totals['completed']),
        ))
        self._report_camera_events(
            model, totals.get('camera', 0), expected_cameras)

    @staticmethod
    def _plain_event_value(rec, col):
        """A value of an event that is not a link, as the database takes it.

        A number that was never filled in over there is read as zero, so zero
        is nothing too.
        """
        value = rec.get(col)
        if col == 'in_or_out':
            # Past the model there is no default: say "no info" here.
            return value or 'no_info'
        return value or None

    def _completed_events_note(self, count):
        if not count:
            return ''
        return self.env._(
            "%(count)s event(s) that were here already got the direction "
            "or the controller number they have over there.", count=count)

    def _complete_user_events(self, columns, rows, src_ids, batch_size=5000):
        """Direction and controller number of events that are here without them.

        Only what is empty. An event this system has judged itself keeps the
        judgement: a direction, or a reason why it counts for nobody
        (hr_attendance_multi_rfid, _write_no_attendance).

        :return: how many events got something that says something - "no info"
                 in place of nothing is written, and is no news
        """
        if not src_ids:
            return 0
        model = 'hr.rfid.event.user'
        table = SQL.identifier(self.env[model]._table)
        # The reason comes with the direction, from the same module.
        empty = {
            'ctrl_addr': SQL("e.ctrl_addr IS NULL AND v.value IS NOT NULL"),
            'in_or_out': SQL(
                "e.no_attendance_reason IS NULL AND (e.in_or_out IS NULL "
                "OR (e.in_or_out = 'no_info' AND v.value != 'no_info'))"),
        }
        names = [name for name in empty if name in columns]
        completed = set()
        for name in names:
            at = columns.index(name)
            kind = SQL('integer') if name == 'ctrl_addr' else SQL('varchar')
            values = [
                (target, row[at]) for row, sid in zip(rows, src_ids, strict=True)
                if (target := self.b._get_target_id(model, sid))]
            for start in range(0, len(values), batch_size):
                batch = values[start:start + batch_size]
                self.env.cr.execute(SQL(
                    """
                    UPDATE %(table)s e SET %(column)s = v.value
                      FROM unnest(%(ids)s::int[], %(values)s::%(kind)s[]) AS v(id, value)
                     WHERE e.id = v.id AND %(condition)s
                 RETURNING e.id, v.value
                    """,
                    table=table, column=SQL.identifier(name), kind=kind,
                    ids=[target for target, _value in batch],
                    values=[value for _target, value in batch],
                    condition=empty[name]))
                completed.update(
                    event_id for event_id, value in self.env.cr.fetchall()
                    if value != 'no_info')
        self.env[model].invalidate_model(names)
        return len(completed)

    def _import_system_events(self):
        """Step 27: hr.rfid.event.system - Direct SQL batch.

        Two things make this step different from the user-event one:

        1. The owning link is the WEBSTACK, not the door. A large share of
           system events name no controller at all (module power-on, module
           connected), so scoping through ``controller_id`` - which is what
           the source instance's own record rule does - hides them entirely.
        2. Because that class of event is mostly noise yet dominates the
           table, ``orphan_event_cutoff`` limits how far back the
           controller-less ones are carried. Events that DO name a
           controller are always imported in full.
        """
        start = time.time()
        model = 'hr.rfid.event.system'
        table = 'hr_rfid_event_system'

        source_fields_info = self.b._get_source_fields(model)
        # Real columns only - a non-stored field in a raw INSERT is an
        # UndefinedColumn that kills the whole step.
        target_fields = self.b._target_columns(model)

        # Detect time field name in source and target
        # System events use 'timestamp' in both v15 and v19
        source_time_field = system_event_time_field(source_fields_info)
        target_time_field = 'timestamp'
        if 'timestamp' not in target_fields:
            target_time_field = 'event_time'

        # A camera's system events name no webstack at all, so the scope above
        # cannot reach them - an unrecognised plate, a camera going offline,
        # every one of them was dropped without a trace.
        module_domain = self.b._scoped_domain('webstack_id')
        # Keep every controller-bound event; take the module-only ones
        # from the cutoff onwards. Applies to the EQUIPMENT leg only -
        # a camera's events are neither module-only noise nor
        # controller-bound, so the cutoff has no business there.
        module_domain = module_domain + module_only_events_from_domain(
            self.b.options, source_time_field)

        camera_fields = self._camera_event_fields(
            model, source_fields_info, target_fields)

        fields_to_read = [source_time_field, 'webstack_id']
        fields_to_read += self.b._readable_fields(model, [
            'event_action', 'door_id', 'controller_id', 'alarm_line_id',
            'error_description', 'input_js', 'card_number', 'siren',
            'occurrences', 'last_occurrence'] + camera_fields)

        source_records = self._read_both_legs(
            model, module_domain, fields_to_read, 'events:%s' % model,
            date_field=source_time_field)
        imported = 0
        already = 0
        rejected = 0
        skipped = 0
        camera_rows = 0

        columns = [target_time_field]
        # webstack_id carries the company attribution - without it every row
        # lands unattributable and multi-company reporting cannot place it.
        for f in ['webstack_id', 'event_action', 'door_id', 'controller_id',
                  'alarm_line_id', 'error_description']:
            if f in target_fields and f in fields_to_read:
                columns.append(f)
        for f in ['input_js', 'card_number', 'siren', 'occurrences',
                  'last_occurrence'] + camera_fields:
            if f in target_fields and f in fields_to_read:
                columns.append(f)

        m2o_models = {
            # Soft, not hard: a camera's system event names no webstack at all,
            # and dropping every row without one is precisely what made the
            # camera history disappear. Rows that name neither a webstack nor a
            # camera are still skipped, just below.
            'webstack_id': ('hr.rfid.webstack', False),
            'door_id': ('hr.rfid.door', False),
            'controller_id': ('hr.rfid.ctrl', False),
            'alarm_line_id': ('hr.rfid.ctrl.alarm', False),
            'camera_id': ('cctv.camera', False),
        }
        # Bulk SQL bypasses the ORM, so Python-side field defaults never run.
        # Anything the model declares a default for must be supplied here, or
        # the column lands NULL where the application expects a value.
        sql_defaults = {'occurrences': 1, 'siren': False}

        rows = []
        src_ids = []
        for rec in source_records:
            row = []
            skip_row = False
            for col in columns:
                if col == target_time_field:
                    row.append(rec[source_time_field])
                elif col in m2o_models:
                    model_name, skip_if_unmapped = m2o_models[col]
                    if rec.get(col):
                        target = self.b._map_m2o(model_name, rec[col])
                        if not target and skip_if_unmapped:
                            skip_row = True
                            break
                        row.append(target or None)
                    elif skip_if_unmapped:
                        # No owning module in the source => not attributable.
                        skip_row = True
                        break
                    else:
                        row.append(None)
                elif col in sql_defaults:
                    value = rec.get(col)
                    row.append(sql_defaults[col] if value in (False, None) else value)
                else:
                    row.append(rec.get(col, '') or None)
            if not skip_row and not rec.get('webstack_id') and not rec.get('camera_id'):
                # Belongs to neither a module nor a camera, so there is nothing
                # to attribute it to. This replaces the blanket "no webstack =
                # drop it", which also threw away every camera event.
                skip_row = True
                self.b.note_skip_reason(self.env._(
                    "the event names neither a communication module nor a "
                    "camera, so there is nothing here to attach it to"))
            if skip_row:
                skipped += 1
                continue
            rows.append(tuple(row))
            src_ids.append(rec['id'])
            if rec.get('camera_id'):
                camera_rows += 1

        # An RPC to the other system, taken BEFORE the insert on purpose -
        # see _camera_expected.
        expected_cameras = self._camera_expected(
            model, self._event_date_domain(source_time_field))

        if rows:
            try:
                with self.env.cr.savepoint():
                    imported, already, rejected = self.b._direct_sql_insert_tracked(
                        table, columns, rows, model, src_ids)
            except Exception as e:
                _logger.error("Failed to insert system events: %s", e, exc_info=True)
                self.b.rewind_cursors('events:%s:module' % model,
                                      'events:%s:camera' % model)
                self.results.append(self.b._make_result(
                    model, len(source_records), 0, 0, len(source_records),
                    duration=time.time() - start,
                    status='error', error=str(e)[:500],
                ))
                return

        totals = self.b.accumulate(
            'events:%s' % model, source=len(source_records),
            imported=imported, linked=already, skipped=skipped,
            rejected=rejected, camera=camera_rows)
        self.b.keep_notes('events:%s' % model)
        self.results.append(self.b._make_result(
            model, totals.get('source', 0), totals.get('imported', 0),
            totals.get('linked', 0), totals.get('skipped', 0),
            duration=time.time() - start,
            rejected_count=totals.get('rejected', 0),
        ))
        self._report_camera_events(
            model, totals.get('camera', 0), expected_cameras)

    def _import_th_logs(self):
        """Step 28: hr.rfid.ctrl.th.log - Direct SQL batch."""
        start = time.time()
        model = 'hr.rfid.ctrl.th.log'
        table = 'hr_rfid_ctrl_th_log'

        source_fields_info = self.b._get_source_fields(model)
        # Real columns only - a non-stored field in a raw INSERT is an
        # UndefinedColumn that kills the whole step.
        target_fields = self.b._target_columns(model)

        # TH logs may use 'event_time' or 'log_date' for the reading time.
        source_time_field = 'event_time' if 'event_time' in source_fields_info else 'log_date'
        domain = (self.b._scoped_domain('th_id.controller_id.webstack_id')
                  + self._event_date_domain(source_time_field))

        fields_to_read = ['th_id', 'temperature', 'humidity', source_time_field]

        cursor_key = 'events:%s' % model
        source_records = self.b._read_all(model, domain, fields_to_read,
                                          cursor_key, batch_size=5000)
        imported = 0
        already = 0
        rejected = 0
        skipped = 0
        camera_rows = 0

        # Determine time column name in target
        time_col = 'event_time' if 'event_time' in target_fields else 'log_date'
        columns = [time_col, 'th_id', 'temperature', 'humidity']

        rows = []
        src_ids = []
        for rec in source_records:
            th_target = False
            if rec.get('th_id'):
                th_target = self.b._map_m2o('hr.rfid.ctrl.th', rec['th_id'])
            if not th_target:
                skipped += 1
                continue

            row = (
                rec.get(source_time_field),
                th_target,
                rec.get('temperature', 0.0),
                rec.get('humidity', 0.0),
            )
            rows.append(row)
            src_ids.append(rec['id'])

        if rows:
            try:
                with self.env.cr.savepoint():
                    imported, already, rejected = self.b._direct_sql_insert_tracked(
                        table, columns, rows, model, src_ids)
            except Exception as e:
                _logger.error("Failed to insert TH logs: %s", e, exc_info=True)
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
