# -*- coding: utf-8 -*-
import json
import logging
import time
import xmlrpc.client
from http.client import HTTPException

from psycopg2 import IntegrityError

from odoo import _
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tools import SQL, float_compare, mute_logger

_logger = logging.getLogger(__name__)

# ir.model.data module used for every imported record's external ID.
# Matches the standard Odoo import convention (odoo/orm/models.py load():
# context.get('module', '__import__')), so imports stay idempotent on re-run.
EXTERNAL_ID_MODULE = '__import__'

# Every external ID this transfer writes starts with this, followed by the
# source identity - see _xml_id_name(). Read by anything that has to recognise
# a record this transfer brought over.
EXTERNAL_ID_PREFIX = 'rfid_import_'

# How many rows refused by a database constraint are probed one-by-one to name
# the exact constraint in the protocol. Rejections are rare (a handful per
# run); the cap only guards against a pathological source.
MAX_REJECT_PROBES = 10

#: How many people one sentence of the summary names before "and N more".
NAMED_PEOPLE = 8

#: This system said no to a record. Anything else - a busy row, a lost
#: connection - is a problem of the moment and must not be written down as one.
REFUSALS = (UserError, ValidationError, AccessError, IntegrityError)

#: Where a step that takes several passes keeps, among its running totals,
#: what its line will have to say.
NOTES_KEY = 'notes'

#: What a transfer remembers under ``brought``: the records this transfer
#: leaves over there because a person took them away here (leave_out).
LEFT_OUT = 'left out'

#: The same, the site a transfer gave to a record of a model ("site of
#: hr.rfid.door"): the id of the record here, so that one deleted and brought
#: again counts as new.
SITE_OF = 'site of %s'

#: The same, whether a site got its access group back from a transfer: the id
#: of the site here; False for a site that had another group of its own.
OWN_GROUP = 'own group of hr.rfid.site'


#: {model of the other system: the model that keeps those records here}. Odoo
#: 20 keeps the kinds of leave with the time types. Everything that names a
#: record of the other system - what is read, the map of this transfer, the
#: NAME of the external ID - stays under the model of the other system, so a
#: transfer made before this system was upgraded is still recognised.
MODELS_HERE = {
    'hr.leave.type': 'hr.work.entry.type',
}

#: Records both systems get from Odoo itself whose external ID changed along
#: with the model: {over there: here}. Taken from the data of both versions
#: (19.0 hr_holidays/data/hr_leave_type_data.xml together with
#: hr_work_entry_holidays/data/hr_leave_type_data.xml, 20.0
#: hr_work_entry/data/hr_work_entry_type_data.xml).
SHIPPED_HERE = {
    'hr_holidays.leave_type_paid_time_off':
        'hr_work_entry.generic_work_entry_type_legal_leave',
    'hr_holidays.leave_type_sick_time_off':
        'hr_work_entry.generic_work_entry_type_sick_leave',
    'hr_holidays.leave_type_compensatory_days':
        'hr_work_entry.generic_work_entry_type_compensatory',
    'hr_holidays.leave_type_unpaid':
        'hr_work_entry.generic_work_entry_type_unpaid_leave',
}


def model_here(model):
    """The model of this system that keeps the records of that model."""
    return MODELS_HERE.get(model, model)


def normalise_source_slug(value):
    """The source identity as it appears inside an external ID.

    An external ID name may not carry dots, so the same rule has to be applied
    everywhere the identity is built or compared - otherwise a check answers
    about one spelling while the transfer writes another.
    """
    return (value or '').replace('-', '_').replace('.', '_')


# Context flags for suppressing side-effects during import
IMPORT_CONTEXT = {
    'no_hardware_commands': True,
    'tracking_disable': True,
    'mail_create_nolog': True,
    'mail_create_nosubscribe': True,
    'mail_activity_automation_skip': True,
    'no_reset_password': True,
}


class _SourceFields(dict):
    """The fields a model of the other system says it has.

    It says nothing of a field the account may not see (fields_get leaves it
    out), so a step that looks for one finds it missing as if it did not
    exist. What was looked for and not found is remembered, to be asked about
    outright (BaseImporter.find_what_was_refused).
    """

    def __init__(self, *args):
        super().__init__(*args)
        self.not_found = set()

    def __contains__(self, name):
        found = super().__contains__(name)
        if not found:
            self.not_found.add(name)
        return found


class BaseImporter:
    """Base class for all importers.

    Handles XML-RPC reading from source and ORM writing to target.
    Maintains a global id_map for cross-phase lookups.
    """

    def __init__(self, env, source_url, source_db, source_uid, source_password,
                 company_map, options, source_slug=None):
        self.env = env
        # XML-RPC connection (source - read only)
        self.source_url = source_url
        self.source_db = source_db
        # Identity of the SOURCE SYSTEM in the external IDs. Defaults to the
        # database name (right for a one-shot import); set explicitly when the
        # same source is read from more than one place - backup for the bulk,
        # live server for the delta - so both write the SAME external IDs.
        self.source_slug = normalise_source_slug(source_slug or source_db)
        self.source_uid = source_uid
        self.source_password = source_password
        self.rpc_models = xmlrpc.client.ServerProxy(
            f'{source_url}/xmlrpc/2/object',
            allow_none=True,
        )
        # Mapping
        self.company_map = company_map      # {source_co_id: target_co_id}
        self.id_map = {}                    # {model: {source_id: target_id}}
        self.options = options              # wizard options dict
        # Cache
        self._field_cache = {}             # {model: {field_name: field_info}}
        self._readable_cache = {}          # {(model, fields): proven-readable}
        #: Optional callable answering "is my time up?". Set by a background
        #: run so a long read can stop between pages instead of running past
        #: the worker's time limit and taking the server down with it.
        self.time_is_up = None
        #: True once a read stopped early. The phase is then incomplete, not
        #: finished, and the run knows to come back to it.
        self.stopped_early = False
        #: Where each paged read got to, so the next pass carries on rather
        #: than starting the same read from the beginning. Persisted by the
        #: run record between passes.
        self.read_cursors = {}
        #: Running totals per resumable step, kept for the whole RUN and
        #: persisted next to the cursors - the two only mean anything
        #: together. A resumed step reads only what its cursor has not
        #: covered yet, so the numbers of one pass are the numbers of one
        #: SLICE; the protocol line is rebuilt every pass, and built from
        #: the slice alone it reports the FINAL pass only. Measured at a
        #: live client: 20 851 plate events imported over several passes,
        #: and the last pass - nothing left to read - reported "0 imported,
        #: 20 851 did not come across" over a complete transfer.
        self.step_totals = {}
        #: {model: {field, ...}} the source refused to hand over (field-level
        #: groups= on the source side). Remembered so later pages skip the
        #: probing, and reported so nothing is left behind silently.
        self.refused_fields = {}
        #: Models the source refused to let this account read at all.
        self.refused_models = set()
        #: {model: fields} the source has been asked about outright already,
        #: so that a transfer of many passes asks once.
        self.asked_fields = {}
        #: {(model, source_id) | (None, text): count} - why rows were left
        #: behind since the last protocol line. Filled by the mapping
        #: chokepoints themselves, so every step reports its reasons without
        #: each of the fifty-nine skip sites having to remember to write them.
        #: Drained by _make_result into the line being written (owner's rule,
        #: 2026-08-15: the log carries the real picture, nobody guesses).
        self._pending_skips = {}

    # ── Source reading (XML-RPC) ──────────────────────────────

    #: Context for every source read. ``active_test=False`` is REQUIRED, not a
    #: nicety: the ``('active', 'in', [True, False])`` leaf below only covers the
    #: model being read, while a scoped domain walks a CHAIN
    #: (``controller_id.webstack_id.company_id``) and the ORM applies
    #: ``active_test`` to the INTERMEDIATE models. An archived device therefore
    #: hides everything hanging off it, silently and with no count to notice it
    #: by. Measured against the live source: company 1 returned 21 doors and 25
    #: readers with the leaf alone, 22 and 29 with this context - one door and
    #: four readers lived under two archived webstacks, and 143 of their events
    #: were dropped after them. Neither door nor reader even HAS an ``active``
    #: field, so no leaf could ever have saved them.
    SOURCE_READ_CONTEXT = {'active_test': False}

    def _search_read(self, model, domain, fields, order='id asc', limit=0,
                     include_archived=True):
        """Read records from source via XML-RPC, as ``search`` + ``read``.

        Includes archived records (the model's own and any along a chained
        domain) so the transfer is complete - see ``SOURCE_READ_CONTEXT``.

        The two calls are NOT a stylistic choice. The source's own record rule
        is ``[('webstack_id.company_id', 'in', company_ids)]``, and with
        ``active_test`` on, that dotted check cannot see a record whose webstack
        is archived - so the source DENIES a record that by its own data belongs
        to the company. A single ``search_read`` raises AccessError on it (the
        run died on two tenants); ``search`` then ``read``, both carrying the
        context, returns it. Verified against the live source: door id 1 of
        company 1, under an archived webstack.
        """
        read_domain = list(domain)
        context = {}
        if include_archived:
            context = dict(self.SOURCE_READ_CONTEXT)
            if self._has_field(model, 'active'):
                # Kept next to the context on purpose: it states the intent on
                # the model being read even if a caller passes its own context.
                if not any(d[0] == 'active' for d in read_domain if isinstance(d, (list, tuple)) and len(d) >= 1):
                    read_domain.append(('active', 'in', [True, False]))

        search_kwargs = {'order': order}
        if limit:
            search_kwargs['limit'] = limit
        if context:
            search_kwargs['context'] = dict(context)
        ids = self._search_dropping_refused_filters(
            model, read_domain, search_kwargs)
        if not ids:
            return []
        # ``_classic_write`` returns a Many2one as a bare id instead of
        # [id, display_name]. The names are of no use here - every mapping goes
        # through the id - and asking for them makes the SOURCE compute
        # display_name for each one. On a real Odoo 17 that raised outright:
        # reading hr.rfid.door failed because the controller's display_name
        # touches a field that database no longer has, and with the doors gone
        # every reader, every access right and all 44 756 events had nothing to
        # attach to. Not asking for what we do not need makes the read immune
        # to whatever the other system's display names depend on.
        read_kwargs = {'load': '_classic_write'}
        if context:
            read_kwargs['context'] = dict(context)
        records = self._read_dropping_refused_fields(
            model, ids, fields, read_kwargs)
        # `read()` does not promise the searched order, and `_read_all` paginates
        # on the LAST id it saw - an unordered page would skip or repeat rows.
        by_id = {r['id']: r for r in records}
        return [by_id[i] for i in ids if i in by_id]

    #: xmlrpc fault code the source raises for AccessError - the same constant
    #: on every version we read (odoo18 addons/base/controllers/rpc.py:28,
    #: RPC_FAULT_CODE_ACCESS_ERROR = 4; historically in service/wsgi_server.py).
    #: Matching the CODE, never the message: the message arrives in whatever
    #: language the source speaks.
    RPC_FAULT_ACCESS_ERROR = 4

    def _search_dropping_refused_filters(self, model, domain, search_kwargs):
        """Search, and when the source refuses a FIELD used in the filter,
        drop that filter - never the whole step.

        The read half of this pair was not enough: the live migration that
        forced it (company_id on the emergency-signal groups, readable only by
        the multi-company group) failed AGAIN on the re-run, because the step
        filters BY that same field - the refusal now came from the search call.
        Dropping the filter is sound where it matters: on a single-company
        source a company filter selects everything anyway, and the source's own
        record rules still bound what this account may see.
        """
        def _search(dom):
            return self.rpc_models.execute_kw(
                self.source_db, self.source_uid, self.source_password,
                model, 'search', [dom], search_kwargs,
            )

        try:
            return _search(domain)
        except xmlrpc.client.Fault as fault:
            if fault.faultCode != self.RPC_FAULT_ACCESS_ERROR:
                raise
        # Which filtered field is the refused one? Try the domain without each
        # in turn - domains here carry a handful of leaves at most.
        #
        # Two hard lessons are encoded here. The dropped leg is NOT remembered:
        # an early fault once marked camera_id refused for the whole run, every
        # later read silently lost the camera side of its OR-domain, and 20 851
        # recognised plates became invisible while the protocol read clean.
        # And the drop is SAID OUT LOUD in the protocol, because rows that a
        # dropped filter can no longer reach are rows left behind.
        for field in self._domain_fields(domain):
            try:
                ids = _search(self._domain_without_fields(domain, {field}))
            except xmlrpc.client.Fault as fault:
                if fault.faultCode != self.RPC_FAULT_ACCESS_ERROR:
                    raise
                continue
            _logger.warning(
                "%s: the source refuses filtering by %r - THIS read ran "
                "without that filter; records reachable only through it are "
                "not seen", model, field)
            self.note_skip_reason(self.env._(
                "the other system refused the part of the filter that goes "
                "through %(field)s - records reachable only that way were "
                "not read this time", field=field))
            return ids
        # No single field explains it (the rows themselves are refused, say):
        # the original failure stands and the step isolation records it.
        return _search(domain)

    @staticmethod
    def _domain_fields(domain):
        """Field names a domain filters by, dotted paths by their first hop."""
        seen = []
        for leaf in domain:
            if isinstance(leaf, (list, tuple)) and len(leaf) == 3:
                root = str(leaf[0]).split('.')[0]
                if root not in seen:
                    seen.append(root)
        return seen

    @staticmethod
    def _domain_without_fields(domain, fields_):
        """The same domain minus every leaf on the given fields.

        Operators ('|', '&', '!') are rebuilt by dropping one prefix operator
        per removed leaf - the shapes used in this module (plain AND lists and
        a leading OR pair) survive that; anything more exotic would need a real
        polish-notation rewrite and does not occur here.
        """
        kept = []
        removed = 0
        for leaf in domain:
            if (isinstance(leaf, (list, tuple)) and len(leaf) == 3
                    and str(leaf[0]).split('.')[0] in fields_):
                removed += 1
            else:
                kept.append(leaf)
        while removed and kept and kept[0] in ('|', '&'):
            kept.pop(0)
            removed -= 1
        return kept

    def _read_dropping_refused_fields(self, model, ids, fields, read_kwargs):
        """Read, and when the source refuses a FIELD, leave the field - never
        the records.

        A field can carry its own groups= restriction. hr_rfid ships exactly
        one that bites here: company_id on the emergency-signal groups is
        readable only by the multi-company group, and on a single-company
        source the admin account is not in it. The refusal of that one field
        took the whole hardware phase down at a live migration (192.168.0.99,
        2026-08-14) - no controllers, no doors, no cards, 20 851 events with
        nothing to attach to. On a single-company source the CONTENT of such a
        field is worthless anyway: which company records land in is decided by
        the operator's company mapping, not by the source.

        The refused fields are found by probing one field at a time against a
        single record - only after a refusal, so the happy path stays two RPC
        calls. Dropped fields are remembered per model and reported in the
        protocol, because data left behind silently is the defect this module
        exists to avoid.
        """
        known = self.refused_fields.get(model)
        if known:
            # Later pages of the same model skip both the doomed attempt and
            # the field-by-field probing - at 20 851 events that would be
            # thousands of pointless round trips.
            fields = [f for f in fields if f not in known]
        try:
            return self.rpc_models.execute_kw(
                self.source_db, self.source_uid, self.source_password,
                model, 'read', [ids, fields], read_kwargs,
            )
        except xmlrpc.client.Fault as fault:
            if fault.faultCode != self.RPC_FAULT_ACCESS_ERROR:
                raise
        refused = []
        for field in fields:
            try:
                self.rpc_models.execute_kw(
                    self.source_db, self.source_uid, self.source_password,
                    model, 'read', [ids[:1], [field]], read_kwargs,
                )
            except xmlrpc.client.Fault as fault:
                if fault.faultCode != self.RPC_FAULT_ACCESS_ERROR:
                    raise
                refused.append(field)
        if not refused:
            # The refusal was not about a field after all (a record rule that
            # denies the rows themselves, say) - nothing to drop, so the
            # original failure stands and the step's own isolation records it.
            return self.rpc_models.execute_kw(
                self.source_db, self.source_uid, self.source_password,
                model, 'read', [ids, fields], read_kwargs,
            )
        newly = set(refused) - self.refused_fields.setdefault(model, set())
        if newly:
            self.refused_fields[model].update(newly)
            _logger.warning(
                "%s: the source refuses to hand over field(s) %s - reading "
                "without them; records still come across in full otherwise",
                model, ', '.join(sorted(newly)))
        kept = [f for f in fields if f not in self.refused_fields[model]]
        return self.rpc_models.execute_kw(
            self.source_db, self.source_uid, self.source_password,
            model, 'read', [ids, kept], read_kwargs,
        )

    #: Marks a read that has reached the end of the source.
    CURSOR_FINISHED = -1

    def _read_all(self, model, domain, fields, cursor_key, batch_size=1000):
        """ID-based pagination for large datasets.

        Stops between pages when the caller's time is up, and REMEMBERS where
        it stopped. Without that memory the next pass starts from the first
        page again: on a real customer with 44 756 events, each pass re-read
        the same opening pages, ran out of time in the same place, and the
        transfer never advanced - measured, 29 passes that moved nothing.
        Skipping already-imported rows is not enough, because the cost is the
        reading, not the writing.

        ``cursor_key`` IS REQUIRED, and that is the guard rather than a
        convention: it was optional, the events were given one and eleven other
        reads were not, and the mechanism read as fixed while half of it was
        not. Measured on the 27-tenant cloud (6 176 employees, 200 004
        temperature readings, 280 046 vending rows): the People step read the
        same first 1 000 employees on every pass and the transfer sat at 1 001
        of them for good. A step that cannot name its cursor cannot be
        resumed, so it must not compile.

        The key must be unique to the STEP, not just the model: two steps
        reading the same model through different domains (the readers of a
        controller and the readers of a camera) would otherwise share one
        cursor and skip each other's rows.

        The cursor is kept by the caller (the run record) so it survives the
        process, and is set to CURSOR_FINISHED once the source is exhausted, so
        a completed read is not repeated at all.
        """
        if not cursor_key:
            raise ValueError(
                "_read_all(%s) needs a cursor key naming the step - without "
                "one the read starts over on every pass" % model)
        if self.read_cursors.get(cursor_key) == self.CURSOR_FINISHED:
            return []

        all_records = []
        last_id = self.read_cursors.get(cursor_key, 0)
        while True:
            batch_domain = [('id', '>', last_id)] + domain
            records = self._search_read(
                model, batch_domain, fields, order='id asc', limit=batch_size
            )
            if not records:
                self.read_cursors[cursor_key] = self.CURSOR_FINISHED
                break
            all_records.extend(records)
            last_id = records[-1]['id']
            self.read_cursors[cursor_key] = last_id
            if self.time_is_up and self.time_is_up():
                self.stopped_early = True
                _logger.info(
                    "%s: read %d records up to id %s - out of time for this "
                    "pass, will carry on from there",
                    model, len(all_records), last_id)
                break
        return all_records

    def accumulate(self, key, **counts):
        """Add this pass's slice to the step's running totals; return them.

        Call it only AFTER the pass's rows are safely written: the totals are
        persisted with the cursors, and counting rows a savepoint later threw
        away would overstate the transfer forever.
        """
        totals = self.step_totals.setdefault(key, {})
        for name, value in counts.items():
            totals[name] = int(totals.get(name, 0)) + int(value or 0)
        return totals

    def read_is_finished(self, cursor_key):
        """Whether that read has reached the end of the source.

        The signal a step needs before doing work that only makes sense over
        the WHOLE set - linking a contact to its parent contact, for instance,
        where the parent may sit in a later slice than the child.
        """
        return self.read_cursors.get(cursor_key) == self.CURSOR_FINISHED

    def accumulated_result(self, cursor_key, model, source_count,
                           imported_count, linked_count=0, skipped_count=0,
                           duration=0, status='done', error='',
                           rejected_count=0):
        """One protocol row for a RESUMABLE step - counting the whole transfer.

        A pass counts only the slice it read itself. Reported as it stands,
        the last pass of a finished step reads "0 of them came across" over a
        step that moved every record it was given - which is exactly the line
        an owner read on a live migration and had to ask about.

        Same key as the cursor on purpose: the totals travel with the cursor,
        so a step cannot advance its reading without advancing its count.
        """
        # On this pass's own slice, before it joins the totals: the totals
        # are kept from pass to pass, and must keep the right split.
        imported_count, linked_count = self._count_refreshed_as_matched(
            model, imported_count, linked_count)
        self.keep_notes(cursor_key)
        totals = self.accumulate(
            cursor_key,
            source=source_count, imported=imported_count,
            linked=linked_count, skipped=skipped_count,
            rejected=rejected_count,
        )
        return self._make_result(
            model, totals['source'], totals['imported'], totals['linked'],
            totals['skipped'], duration=duration, status=status, error=error,
            rejected_count=totals['rejected'],
        )

    def keep_notes(self, cursor_key):
        """What this pass has to say, joined to what the passes before it said.

        Reasons and lost links are gathered in memory and end with the pass,
        while the line is written again by every one of them: without this the
        summary would tell only what the last pass saw.
        """
        totals = self.step_totals.setdefault(cursor_key, {})
        kept = {(kind, model, ident): count
                for kind, model, ident, count in totals.get(NOTES_KEY, [])}
        for kind in ('_pending_skips', '_pending_lost_links',
                     '_pending_outside_links'):
            for (model, ident), count in getattr(self, kind, {}).items():
                key = (kind, model, ident)
                kept[key] = kept.get(key, 0) + count
        for kind in ('_pending_skips', '_pending_lost_links',
                     '_pending_outside_links'):
            setattr(self, kind, {
                (model, ident): count
                for (of, model, ident), count in kept.items() if of == kind})
        # A new list every time: the snapshot of the progress holds the old one.
        totals[NOTES_KEY] = [[*key, count] for key, count in kept.items()]

    def _count_refreshed_as_matched(self, model, imported_count, linked_count):
        """Move the records that were here already from "brought" to "matched".

        Steps that write through external IDs count every record they wrote
        as brought. The ones that were here already (noted by _load_records)
        are a second run finding its own work: counted as brought, a run over
        a finished transfer reads like a first one and a real newcomer among
        them cannot be seen.

        :return: (imported_count, linked_count) of the step, put right
        """
        refreshed = getattr(self, '_pending_refreshed', {}).pop(model, 0)
        refreshed = min(refreshed, imported_count)
        return imported_count - refreshed, linked_count + refreshed

    def progress_snapshot(self):
        """Where every read got to and what every step has counted, copied.

        Taken before a step runs and put back if the step's rows are undone.
        The two must move together with the ROWS: a cursor that advanced over
        rows a savepoint then threw away makes the next pass skip exactly the
        records that never landed, and totals counted over the same rows would
        report them as transferred for ever.

        What was brought goes with them, for the same reason: remembered over
        rows that were undone, it would say that somebody has it.
        """
        return (dict(self.read_cursors),
                {k: dict(v) for k, v in self.step_totals.items()},
                {kind: dict(v) for kind, v in self.everything_brought.items()})

    def restore_progress(self, snapshot):
        """Put the reading position and the counts back where they were."""
        cursors, totals, brought = snapshot
        self.read_cursors.clear()
        self.read_cursors.update(cursors)
        self.step_totals.clear()
        self.step_totals.update(totals)
        self.everything_brought.clear()
        self.everything_brought.update(brought)

    # ── What earlier transfers brought ────────────────────────

    @property
    def everything_brought(self):
        """{kind: {source id as text: value}} of this transfer (``brought``).

        Kept by the run (brought_json) and read by the transfers after it.
        """
        return self.__dict__.setdefault('_brought', {})

    def brought(self, kind):
        """What this transfer remembers of one kind: {source id as text: value}.

        For what a person may change here and the next transfer must then leave
        alone, although it looks as if it never came: a site that was emptied,
        an option that was switched off, money that is zero.
        """
        return self.everything_brought.setdefault(kind, {})

    def brought_before(self, kind):
        """The same from every transfer of this system, the newest first."""
        known = dict(self.brought(kind))
        for run in self.earlier_transfers():
            for source_id, value in json.loads(
                    run.brought_json or '{}').get(kind, {}).items():
                known.setdefault(source_id, value)
        return known

    def earlier_transfers(self):
        """The transfers from this system kept here, the newest first."""
        return self.env['hr.rfid.odoo.import.run'].sudo().search(
            [], order='id desc').filtered(
            lambda run: normalise_source_slug(
                run.source_slug or run.source_db) == self.source_slug)

    def forgetful_transfers(self):
        """Those made by a version that remembered nothing."""
        return self.earlier_transfers().filtered(lambda run: not run.brought_json)

    def may_have_been_brought(self, model, source_ids, line, that_brought=()):
        """The records a transfer that remembered nothing may have worked on.

        They had come across by the time it last finished the step with that
        protocol line. Whether it brought them the thing nobody can tell, so
        what is here is taken for a decision made here.

        :param that_brought: domain the protocol line must meet as well
        """
        last = self.env['hr.rfid.odoo.import.log'].sudo().search([
            ('run_id', 'in', self.forgetful_transfers().ids), ('model', '=', line),
            ('status', 'in', ('done', 'partial')), *that_brought,
        ], order='create_date desc', limit=1)
        return self.arrived(model, source_ids, '<=', last.create_date) if last else set()

    def arrived(self, model, source_ids, operator, moment):
        """Which of these records came across before (or after) a moment."""
        prefix = self.identity_prefix(model)
        identities = self.env['ir.model.data'].sudo().search([
            ('module', '=', EXTERNAL_ID_MODULE), ('model', '=', model_here(model)),
            ('name', 'in', [f'{prefix}{source_id}' for source_id in source_ids]),
            ('create_date', operator, moment)])
        return {int(identity.name[len(prefix):]) for identity in identities}

    def leave_out(self, model, source_id):
        """A record of the other system that a person took away here.

        Not brought again and accounted for, like one the operator chose to
        skip (ReconcileImporter._left_out_by_decision), until this transfer
        ends; the next one looks again.
        """
        self._set_target_id(model, source_id, None)
        self.brought(LEFT_OUT)[f'{model},{source_id}'] = True

    def recall_left_out(self):
        """What earlier passes of this transfer left out, into the memory."""
        for key in self.brought(LEFT_OUT):
            model, source_id = key.split(',')
            self._set_target_id(model, int(source_id), None)

    def link_to_the_site_that_made_it(self):
        """The field of an access group over there that names the site it belongs to.

        Before the source noted it (made_by_site_id), every group linked to a
        site with the option Make access group on followed its doors.
        """
        return ('made_by_site_id'
                if self._has_field('hr.rfid.access.group', 'made_by_site_id')
                else 'site_id')

    # ── The identity of what was brought ──────────────────────

    def identity_prefix(self, model):
        """How this transfer starts the identity name of a record of that model."""
        return self._xml_id_name(model.replace('.', '_'), '')

    def identities(self, model):
        """This transfer's identity rows for that model: [{'name', 'res_id'}].

        By the exact prefix the steps write (``_xml_id_name``), model included:
        the identity of one source alone is the start of another's when one
        name continues the other ("acme" and "acme_old"), and that other
        system's records were counted as this one's.
        """
        return self.env['ir.model.data'].sudo().search_read(
            [('model', '=', model_here(model)),
             ('module', '=', EXTERNAL_ID_MODULE),
             ('name', '=like', self.identity_prefix(model).replace('_', r'\_') + '%')],
            ['name', 'res_id'])

    def ids_brought_over(self, model):
        """The records here of that model that came from the other system."""
        return [row['res_id'] for row in self.identities(model)]

    def rewind_cursors(self, *cursor_keys):
        """Forget where the named reads got to, so they start over.

        For the step that reads pages and then fails to WRITE them: the
        savepoint takes the rows back, but the cursors have already moved
        past them - and the next pass would then skip exactly the records
        that never landed. Re-reading is safe (external IDs deduplicate);
        losing rows is not.
        """
        for key in cursor_keys:
            self.read_cursors.pop(key, None)

    def _search_count(self, model, domain):
        """Count records in source (including archived - see SOURCE_READ_CONTEXT).

        The preview count MUST use the same axis as the read that follows it,
        or the operator is shown a number the import will not deliver.
        """
        count_domain = list(domain)
        if self._has_field(model, 'active'):
            if not any(d[0] == 'active' for d in count_domain if isinstance(d, (list, tuple)) and len(d) >= 1):
                count_domain.append(('active', 'in', [True, False]))
        return self.rpc_models.execute_kw(
            self.source_db, self.source_uid, self.source_password,
            model, 'search_count', [count_domain],
            {'context': dict(self.SOURCE_READ_CONTEXT)},
        )

    def _has_field(self, model, field_name):
        """Check if field exists in source model via fields_get()."""
        return field_name in self._get_source_fields(model)

    def _has_stored_field(self, model, field_name):
        """Whether the source can actually READ that field back.

        Presence in ``fields_get`` is not enough. It also lists computed
        fields that were never stored, and asking for one of those in a
        ``read`` makes the source raise UndefinedColumn - which takes the whole
        phase down. Measured against a live Odoo 15: hr.rfid.event.user
        advertises department_id, and selecting it fails because the column
        does not exist there.

        Older sources may not report the attribute at all; treat that as
        stored, which is the pre-existing behaviour.
        """
        fields_info = self._get_source_fields(model)
        if field_name not in fields_info:
            return False
        return (fields_info[field_name] or {}).get('store', True)

    def _readable_fields(self, model, candidates):
        """The subset of ``candidates`` this source can actually hand over.

        Asked outright, the source can be wrong about itself. Measured against
        a live Odoo 15: ``hr.rfid.event.user.department_id`` is declared
        ``store=True`` (it is a stored related field) and the column does not
        exist in the database - the model and the schema had drifted apart
        there long before this migration. Selecting it raises UndefinedColumn
        and takes the whole step down.

        So the set is PROVEN, not trusted: one cheap read of a single row. If
        that fails, the fields are tried one at a time and the offenders are
        left out, with a warning naming them - a column the source cannot
        produce is worth knowing about even though the transfer goes on.
        """
        wanted = [f for f in candidates if self._has_stored_field(model, f)]
        if not wanted:
            return []
        cache_key = (model, tuple(wanted))
        if cache_key in self._readable_cache:
            return self._readable_cache[cache_key]

        if self._can_read_fields(model, wanted):
            self._readable_cache[cache_key] = wanted
            return wanted

        usable, refused = [], []
        for field in wanted:
            (usable if self._can_read_fields(model, [field]) else refused).append(field)
        if refused:
            _logger.warning(
                "%s: the other system cannot return %s - those columns are "
                "missing there. Carrying on without them.",
                model, ', '.join(refused))
            # Missing, or closed to this account: find_what_was_refused asks.
            getattr(self._get_source_fields(model), 'not_found', set()).update(refused)
        self._readable_cache[cache_key] = usable
        return usable

    def _can_read_fields(self, model, fields):
        """Whether one row of ``model`` can be read with exactly these fields."""
        if not getattr(self, 'rpc_models', None):
            # Nothing to ask (a stand-in source in the tests). Take the
            # declaration at face value, which is the behaviour that was there
            # before the probe existed.
            return True
        try:
            self.rpc_models.execute_kw(
                self.source_db, self.source_uid, self.source_password,
                model, 'search_read', [[]],
                {'fields': list(fields), 'limit': 1,
                 'context': dict(self.SOURCE_READ_CONTEXT)},
            )
            return True
        except xmlrpc.client.Fault:
            return False

    def _get_source_fields(self, model):
        """Get all source fields metadata (cached)."""
        if model not in self._field_cache:
            self._field_cache[model] = _SourceFields(self.rpc_models.execute_kw(
                self.source_db, self.source_uid, self.source_password,
                model, 'fields_get', [],
                {'attributes': ['type', 'relation', 'required', 'store']}
            ))
        return self._field_cache[model]

    def _has_model(self, model):
        """Whether the source keeps that kind of data and lets us read it.

        A refusal is remembered apart from a model that is not there: the
        first is data left behind and is said (find_what_was_refused).
        """
        try:
            self.rpc_models.execute_kw(
                self.source_db, self.source_uid, self.source_password,
                model, 'search_count', [[]]
            )
            return True
        except xmlrpc.client.Fault as fault:
            if fault.faultCode == self.RPC_FAULT_ACCESS_ERROR:
                self.refused_models.add(model)
            return False

    def find_what_was_refused(self):
        """Tell the fields we may not see from those that are not there.

        Asked once for every field a step looked for and did not find: a field
        that exists and is closed to this account is refused with the code for
        it, one that does not exist fails in another way. The refused ones
        join ``refused_fields`` and reach the summary.
        """
        for model, known in self._field_cache.items():
            asked = (getattr(known, 'not_found', set())
                     - self.asked_fields.get(model, set()))
            if not asked:
                continue
            try:
                if model not in self.asked_fields and self._is_refused(model, ['id']):
                    self.refused_models.add(model)
                if model in self.refused_models:
                    # Closed as a whole, not one field of it.
                    refused = set()
                else:
                    refused = {name for name in sorted(asked)
                               if self._is_refused(model, [name])}
            except (xmlrpc.client.ProtocolError, HTTPException, OSError) as exc:
                # No reason to undo the phase that has just finished; the
                # next one asks again.
                _logger.warning("Could not ask about the fields of %s: %s", model, exc)
                return
            self.asked_fields.setdefault(model, set()).update(asked)
            if refused:
                self.refused_fields.setdefault(model, set()).update(refused)

    def _is_refused(self, model, fields):
        """Whether the source forbids this account to read those fields."""
        try:
            self.rpc_models.execute_kw(
                self.source_db, self.source_uid, self.source_password,
                model, 'search_read', [[]],
                {'fields': list(fields), 'limit': 1,
                 'context': dict(self.SOURCE_READ_CONTEXT)},
            )
        except xmlrpc.client.Fault as fault:
            return fault.faultCode == self.RPC_FAULT_ACCESS_ERROR
        return False

    # ── Target writing (ORM) ──────────────────────────────────

    def _load_records(self, model_name, data_list):
        """Create by external ID, or refresh what that external ID already names.

        A record is never created twice: the external ID is looked up first and
        an existing one is written to instead (odoo/orm/models.py:5150-5169).

        A SECOND RUN THEREFORE REFRESHES FROM THE SOURCE. That is the intended
        behaviour, decided by the owner. The ``'noupdate': True`` carried in
        ``data_list`` is recorded on the metadata row but changes nothing here:
        core only honours it when it is called with ``update=True``
        (``if not (update and d_noupdate)``, odoo/orm/models.py:5165), and this
        call does not. So anything altered here since the last transfer - a
        corrected name, a card switched off - is put back to what the other
        system holds. The operator is told this before starting; see the
        wizard's warnings.

        Args:
            model_name: Target model name (e.g. 'hr.rfid.webstack')
            data_list: List of dicts with keys: xml_id, values, noupdate

        Returns:
            Created/updated recordset
        """
        if not data_list:
            return self.env[model_here(model_name)]
        # How many of these were here already, for the protocol line of the
        # step (_make_result): a record that is refreshed is not one that was
        # brought. Asked before the load, which makes the missing ones.
        already_here = self._count_already_here(data_list)
        Model = self.env[model_here(model_name)].with_context(**IMPORT_CONTEXT)
        records = Model._load_records(data_list)
        self._note_refreshed(model_name, already_here)
        return records

    def write_what_differs(self, record, vals):
        """Write onto a record only the values it does not hold already.

        For the steps that set values on records brought by another step. A
        second run over a finished transfer changes nothing, and a step that
        wrote - and counted - every record again read like a first run.

        :param vals: plain values, a many2one as an id, a many2many as the
                     command ``[(6, 0, ids)]`` (_map_m2m)
        :return: True when something was written
        """
        differs = self.what_differs(record, vals)
        if differs:
            record.with_context(**IMPORT_CONTEXT).write(differs)
        return bool(differs)

    @staticmethod
    def what_differs(record, vals):
        """The part of ``vals`` that a record does not hold already."""
        differs = {}
        for name, value in vals.items():
            field = record._fields[name]
            held = record[name]
            if field.type == 'many2many':
                same = set(held.ids) == set(value[0][2])
            elif field.type == 'many2one':
                same = held.id == (value or False)
            elif field.type in ('float', 'monetary'):
                same = float_compare(held, value or 0.0, precision_digits=6) == 0
            else:
                same = held == value
            if not same:
                differs[name] = value
        return differs

    def _is_untouched(self, record, name):
        """Whether a value here is still what a new record starts with.

        Empty, or the default of the field: a department is born with
        tolerances of its own, so an empty one is not a zero - a zero there
        was typed by somebody.
        """
        field = record._fields[name]
        held = record[name]
        start = field.default(record.browse()) if field.default else False
        if field.type in ('float', 'monetary'):
            digits = field.get_digits(self.env) if field.type == 'float' else None
            return float_compare(held, start or 0.0,
                                 precision_digits=digits[1] if digits else 6) == 0
        return not held or held == start

    def fill_what_is_empty(self, record, vals, as_one=False):
        """Write onto a record only what nobody has set on it here.

        For values a later run brings to a record that is here already: what
        was changed here stays, what is still empty is filled.

        :param as_one: the values are one setting (the tolerances of a
                       department): one of them set here keeps all of them
        :return: True when something was written
        """
        untouched = [name for name in vals if self._is_untouched(record, name)]
        if as_one and len(untouched) != len(vals):
            return False
        return self.write_what_differs(
            record, {name: vals[name] for name in untouched})

    def made_here(self, model, field, values):
        """Which of ``values`` a record made in this system carries in ``field``.

        A transfer writes an external ID for everything it brings; a record
        without one came into being here. Asked of the database in one query:
        the vending history of a big site is hundreds of thousands of rows.
        """
        self.env[model_here(model)].flush_model()
        self.env['ir.model.data'].flush_model()
        self.env.cr.execute(SQL(
            """
            SELECT DISTINCT r.%(field)s
              FROM %(table)s r
             WHERE r.%(field)s = ANY(%(values)s)
               AND NOT EXISTS (
                   SELECT 1 FROM ir_model_data d
                    WHERE d.model = %(model)s AND d.res_id = r.id
                      AND d.module = %(module)s AND d.name LIKE %(name)s)
            """,
            field=SQL.identifier(field),
            table=SQL.identifier(self.env[model_here(model)]._table),
            values=list(values), model=model_here(model), module=EXTERNAL_ID_MODULE,
            name=EXTERNAL_ID_PREFIX.replace('_', r'\_') + '%',
        ))
        return {row[0] for row in self.env.cr.fetchall()}

    def linked_here(self, model, source_val):
        """The record here behind a link of the other system, or False.

        For a link that may point outside what the transfer brings: a missing
        one is counted in the protocol line (note_lost_link) and stays empty.
        One the operator chose to leave out is recorded where they chose it.
        """
        source_id = self._m2o_id(source_val)
        if not source_id:
            return False
        target_id = self._find_target(model, source_id)
        if target_id is False:
            self.note_lost_link(model, source_id, outside=True)
        return target_id or False

    def _find_target(self, model, source_id):
        """The record here that a record of the other system became.

        The memory of this pass first, then the external ID, which is what
        survives from one pass to the next.

        :return: its id, None when the operator chose to leave it out, False
                 when it is not here
        """
        target_id = self._get_target_id(model, source_id)
        if target_id is None or target_id:
            return target_id
        return self._resolve_from_imd(model, source_id)

    def _count_already_here(self, data_list):
        """How many of the records about to be loaded exist here already."""
        return sum(
            1 for data in data_list
            if self.env.ref(data['xml_id'], raise_if_not_found=False))

    def _note_refreshed(self, model_name, already_here):
        """Remember, for the step's protocol line, records that were loaded
        over themselves (_count_refreshed_as_matched)."""
        if not already_here:
            return
        refreshed = getattr(self, '_pending_refreshed', None)
        if refreshed is None:
            refreshed = self._pending_refreshed = {}
        refreshed[model_name] = refreshed.get(model_name, 0) + already_here

    def _try_load_records(self, model_name, data_list, note=True):
        """Load records with savepoint - skip silently on failure.

        Use this for records that may have incompatible schemas between versions
        (e.g., hardware sub-records like input_mask, output_ts, alarm, th).

        Returns:
            Recordset on success, empty recordset on failure.
        """
        if not data_list:
            return self.env[model_here(model_name)]
        try:
            with self.env.cr.savepoint():
                return self._load_records(model_name, data_list)
        except Exception as e:
            _logger.warning("Skipped %s create: %s", model_name, e)
            # The refusal reaches the protocol line, not only the server log -
            # UserError/ValidationError texts are already written for people.
            # note=False is for callers with their own recovery: the verbatim
            # membership copy lands exactly these rows a moment later, and a
            # live protocol read "done - Cannot change the employee, 64 rows"
            # over a step that had in fact delivered all sixty-four.
            if note:
                self.note_skip_reason(str(e).split('\n')[0][:160])
            return self.env[model_here(model_name)]

    def _try_load_records_quiet_env(self, model_env, data_list):
        """_try_load_records on a caller-prepared environment.

        The leaves enter through core's own import contexts
        (leave_fast_create / leave_skip_state_check) - the caller builds that
        environment; the savepoint and the reason-noting stay the same here.
        """
        if not data_list:
            return model_env
        already_here = self._count_already_here(data_list)
        try:
            with self.env.cr.savepoint():
                records = model_env._load_records(data_list)
            self._note_refreshed(model_env._name, already_here)
            return records
        except Exception as e:
            _logger.warning("Skipped %s create: %s", model_env._name, e)
            self.note_skip_reason(str(e).split('\n')[0][:160])
            return model_env.browse()

    def _direct_sql_insert(self, table, columns, rows, batch_size=5000):
        """Direct SQL INSERT into target DB - bypass ORM.

        Uses execute_values for performance. Skips duplicates via ON CONFLICT.

        WARNING - NOT idempotent on re-run: rows are inserted with a fresh
        auto-generated ``id`` and the target tables only have a PK, so
        ``ON CONFLICT DO NOTHING`` never matches and a second run DUPLICATES
        every row. Use :meth:`_direct_sql_insert_tracked` for migration data
        (it records an ``ir.model.data`` external ID per row, exactly like the
        ORM import path, which makes re-runs idempotent).
        """
        if not rows:
            return 0
        from psycopg2.extras import execute_values
        total = 0
        for i in range(0, len(rows), batch_size):
            batch = rows[i:i + batch_size]
            placeholders = ', '.join(['%s'] * len(columns))
            cols = ', '.join(columns)
            execute_values(
                self.env.cr._obj,
                f"INSERT INTO {table} ({cols}) VALUES %s ON CONFLICT DO NOTHING",
                batch,
                template=f"({placeholders})",
            )
            total += len(batch)
        return total

    def already_imported(self, model, source_ids):
        """Map source ids that were already imported to their target ids.

        Mirrors the ORM import dedup (ir.model.data) for bulk-inserted rows.
        The lookup JOINs the target table, so an external ID whose row is gone
        (deleted, or cascaded away) does NOT count as imported - the record is
        re-imported instead of being silently skipped forever.

        Returns:
            dict: {source_id: target_id} for the records already present.
        """
        if not source_ids:
            return {}
        prefix = model.replace('.', '_')
        by_name = {self._xml_id_name(prefix, sid): sid for sid in source_ids}
        # Model-derived table name (trusted, not user input).
        table = self.env[model_here(model)]._table
        found = {}
        names = list(by_name)
        for i in range(0, len(names), 10000):
            chunk = names[i:i + 10000]
            self.env.cr.execute(
                f"SELECT d.name, d.res_id FROM ir_model_data d "
                f'JOIN "{table}" t ON t.id = d.res_id '
                f"WHERE d.module = %s AND d.model = %s AND d.name = ANY(%s)",
                (EXTERNAL_ID_MODULE, model_here(model), chunk),
            )
            for name, res_id in self.env.cr.fetchall():
                found[by_name[name]] = res_id
        return found

    def _match_by_external_id(self, model, source_ids):
        """Map source records to the SAME records shipped with our modules.

        For reference data that both systems get from the same module - card
        types, and anything else defined in module data - the external id is a
        stable code shared by both sides. Bringing such a record across as a
        new row creates a second one that the application does not recognise
        as the original, because the code refers to the shipped one.

        Returns {source_id: target_id} for those that exist on both sides.
        """
        try:
            return self._shipped_on_both_sides(model, source_ids)
        except Exception:
            _logger.warning(
                "Could not read the external ids of %s from the other system; "
                "records that ship with the modules may be duplicated instead "
                "of matched", model, exc_info=True)
            return {}

    def _shipped_on_both_sides(self, model, source_ids):
        """_match_by_external_id for a step that has to say why it could not."""
        if not source_ids:
            return {}
        rows = self._search_read(
            'ir.model.data',
            [('model', '=', model), ('res_id', 'in', list(source_ids))],
            ['module', 'name', 'res_id'],
        )
        matched = {}
        for row in rows:
            if row['module'].startswith('__'):
                # Written by an import on the source side, not shipped data.
                continue
            shipped = '%s.%s' % (row['module'], row['name'])
            target = self.env.ref(SHIPPED_HERE.get(shipped, shipped),
                                  raise_if_not_found=False)
            if target and target._name == model_here(model):
                matched[row['res_id']] = target.id
        return matched

    def prefetch_external_ids(self, model, source_ids):
        """Load what a previous pass already imported into the in-memory map.

        ``id_map`` lives in memory (see __init__). A new process - the next
        cron cycle, or another worker picking the job up - starts with it
        empty, so every relation resolves to False and the row is counted as
        skipped. The protocol then looks perfectly normal while the data is
        not there. The external IDs are the durable half of that map; this
        reads them back in one query instead of one per lookup.
        """
        if not source_ids:
            return 0
        found = self.already_imported(model, source_ids)
        for source_id, target_id in found.items():
            self._set_target_id(model, source_id, target_id)
        return len(found)

    def all_brought(self, model, domain):
        """{source id: target id} of every record the transfer has brought.

        For a step that goes over what is already here. ``id_map`` alone holds
        only what this very pass has touched: over a transfer done in several
        passes that is a few records, or none.

        :param domain: what belongs to the companies of this run, over there
        """
        self.prefetch_external_ids(model, [
            rec['id'] for rec in self._search_read(model, domain, ['id'])
            if not self._get_target_id(model, rec['id'])])
        return {source_id: target_id for source_id, target_id
                in (self.id_map.get(model) or {}).items() if target_id}

    def find_by_external_id(self, model, source_id, expect_text=None,
                            text_field='name'):
        """The only identity allowed: the source id, through its external ID.

        Matching by TEXT (name, e-mail, number) merges DIFFERENT things that
        happen to read alike, and splits one thing in two when the text drifts
        by a single character. Both are silent. Measured live: this transfer
        matched employees by ``name`` and 1059 people at one customer arrived
        as 1022 - exactly the number of distinct names; the missing ones were
        merged into their namesakes together with their cards and events.

        ``expect_text`` is a SECOND check on the record already found by id -
        it confirms we landed on the right one. A mismatch does NOT send the
        search elsewhere; it is reported, because it means either the record
        metadata or the data itself has moved.

        Returns:
            recordset - the record found, or empty when no external ID names
            it (=> NEW).
        """
        Model = self.env[model_here(model)].sudo().with_context(active_test=False)
        target_id = self._get_target_id(model, source_id)
        if not target_id:
            target_id = self._resolve_from_imd(model, source_id)
        if not target_id:
            return Model.browse()
        rec = Model.browse(target_id).exists()
        if rec and expect_text and text_field in rec._fields:
            actual = rec[text_field] or ''
            if actual.strip().lower() != (expect_text or '').strip().lower():
                _logger.warning(
                    "%s source=%s: the external ID points at record %s whose "
                    "%s is %r while the source says %r - the match by id "
                    "stands, but the difference needs a look",
                    model, source_id, rec.id, text_field, actual, expect_text)
        return rec

    #: Temporary bridge under the old name. The camera, people and service
    #: importers still call it and are outside the scope of this change;
    #: remove once those three have been renamed too.
    find_by_external_id = find_by_external_id

    def link_existing(self, model, source_id, target_id):
        """Record a source->target mapping for a record we did NOT create.

        The external ID IS the migration's source->target map, so it has to
        exist whether the target record was created by this import or matched
        to one that was already present. Without it, reconciliation counts the
        class as missing even though the data is there and correctly mapped -
        measured on the pilot: 16 time schedules linked, reconciliation
        reported 0 in the target for both pilot tenants.
        """
        self._set_target_id(model, source_id, target_id)
        self.env.cr.execute(
            "INSERT INTO ir_model_data "
            "(module, name, model, res_id, noupdate, create_date, write_date) "
            "VALUES (%s, %s, %s, %s, TRUE, now() at time zone \'UTC\', "
            "now() at time zone \'UTC\') "
            "ON CONFLICT (module, name) DO NOTHING",
            (EXTERNAL_ID_MODULE, self._xml_id_name(model.replace('.', '_'), source_id),
             model_here(model), target_id),
        )

    def _direct_sql_insert_tracked(self, table, columns, rows, model, source_ids,
                                   batch_size=5000):
        """Idempotent bulk INSERT: SQL speed + ``ir.model.data`` external ID.

        This is the bulk counterpart of the standard Odoo import: every row gets
        an external ID (``__import__.rfid_import_{source_slug}_{model}_{source_id}``)
        exactly like ORM-loaded records, so a second run skips what is already
        there instead of duplicating it.

        ``rows[i]`` must correspond to ``source_ids[i]``.

        Target ids are drawn from the table sequence UP FRONT (rather than read
        back with ``RETURNING``) so the source→target mapping stays exact even
        when a batch is partially skipped. An external ID is written ONLY for a
        row the database actually accepted, so "external ID exists" always
        means "row exists".

        Returns:
            tuple[int, int, int]: (inserted now, already imported before,
            rejected by a constraint). ``rejected`` is reported so the phase
            log can distinguish "nothing to do" from "the database refused
            every row" - a rejection that is only logged is invisible to the
            operator reading the import protocol.
        """
        if not rows:
            return 0, 0, 0
        if len(rows) != len(source_ids):
            raise UserError(_(
                "Bulk import bug: %(rows)d rows but %(ids)d source ids for %(model)s.",
                rows=len(rows), ids=len(source_ids), model=model,
            ))
        from psycopg2.extras import execute_values

        done = self.already_imported(model, source_ids)
        # A resumed run must still resolve these for later phases/relations,
        # otherwise FKs pointing at bulk models would silently become NULL.
        for sid, target_id in done.items():
            self._set_target_id(model, sid, target_id)

        pending = [(r, sid) for r, sid in zip(rows, source_ids) if sid not in done]
        if not pending:
            _logger.info("%s: all %d rows already imported (external ID) - skipped",
                         model, len(rows))
            return 0, len(done), 0

        prefix = model.replace('.', '_')
        cols = ', '.join(['id'] + list(columns))
        placeholders = ', '.join(['%s'] * (len(columns) + 1))
        inserted = 0
        rejected = 0
        # Buffered: only published once every batch succeeded, so a savepoint
        # rollback in the caller cannot leave stale ids behind in id_map.
        mapped = []

        for i in range(0, len(pending), batch_size):
            batch = pending[i:i + batch_size]
            # Reserve target ids from the table sequence (exact, ordered mapping).
            self.env.cr.execute(
                "SELECT nextval(pg_get_serial_sequence(%s, 'id')) "
                "FROM generate_series(1, %s)",
                (table, len(batch)),
            )
            new_ids = [r[0] for r in self.env.cr.fetchall()]

            returned = execute_values(
                self.env.cr._obj,
                f"INSERT INTO {table} ({cols}) VALUES %s "
                f"ON CONFLICT DO NOTHING RETURNING id",
                [(nid,) + tuple(row) for nid, (row, _sid) in zip(new_ids, batch)],
                template=f"({placeholders})",
                fetch=True,
            )
            accepted_ids = {r[0] for r in returned}
            accepted = [(nid, sid) for nid, (_row, sid) in zip(new_ids, batch)
                        if nid in accepted_ids]
            if len(accepted) != len(batch):
                refused = [(row, sid) for nid, (row, sid)
                           in zip(new_ids, batch) if nid not in accepted_ids]
                rejected += len(refused)
                _logger.warning(
                    "%s: %d of %d rows rejected by a constraint - no external ID "
                    "(they will be retried on the next run)",
                    model, len(refused), len(batch),
                )
                self._explain_refused_rows(table, columns, model, refused)
            if not accepted:
                continue

            execute_values(
                self.env.cr._obj,
                "INSERT INTO ir_model_data "
                "(module, name, model, res_id, noupdate, create_date, write_date) "
                "VALUES %s ON CONFLICT (module, name) DO NOTHING",
                [
                    (EXTERNAL_ID_MODULE, self._xml_id_name(prefix, sid), model_here(model), nid, True)
                    for nid, sid in accepted
                ],
                template="(%s, %s, %s, %s, %s, now() at time zone 'UTC', now() at time zone 'UTC')",
            )
            mapped.extend(accepted)
            inserted += len(accepted)

        # Publish the mapping only after the whole call succeeded.
        for nid, sid in mapped:
            self._set_target_id(model, sid, nid)

        _logger.info("%s: inserted %d rows (%d already imported, %d rejected)",
                     model, inserted, len(done), rejected)
        return inserted, len(done), rejected

    # ── ID Mapping ────────────────────────────────────────────

    def _explain_refused_rows(self, table, columns, model, refused):
        """Name the exact constraint behind every refused row, in the protocol.

        ON CONFLICT DO NOTHING skips a row without saying which constraint
        stopped it - the protocol showed "1 rejected" and nothing else, and
        the owner's rule stands: the log carries the cause, nobody guesses.
        Each refused row (they are rare - capped by MAX_REJECT_PROBES) is
        retried alone inside a savepoint WITHOUT the conflict clause; the
        database then names the constraint and the colliding values itself,
        and the attempt is rolled back either way.
        """
        from psycopg2 import IntegrityError, errors as pg_errors
        by_cause = {}
        for row, sid in refused[:MAX_REJECT_PROBES]:
            try:
                with mute_logger('odoo.sql_db'), self.env.cr.savepoint():
                    self.env.cr.execute(
                        "INSERT INTO %s (%s) VALUES (%s)" % (
                            table, ', '.join(columns),
                            ', '.join(['%s'] * len(columns))),
                        tuple(row),
                    )
                    # It went in this time (the collision was with a row of
                    # the same batch, say) - still refused: keep behaviour
                    # identical and let the next run take it.
                    raise pg_errors.UniqueViolation()
            except IntegrityError as exc:
                diag = getattr(exc, 'diag', None)
                cause = (getattr(diag, 'message_detail', '')
                         or getattr(diag, 'constraint_name', '')
                         or str(exc).split('\n')[0])
                by_cause.setdefault(cause, []).append(sid)
            except Exception:
                _logger.warning("Could not probe refused %s row %s",
                                model, sid, exc_info=True)
        for cause, sids in by_cause.items():
            shown = self.first_few(
                sids, lambda x: self.env._("№%(num)s", num=x), 3, separator=', ')
            self.note_skip_reason(self.env._(
                "record(s) %(which)s were refused by the database: %(cause)s",
                which=shown, cause=cause,
            ), count=len(sids))
        left = len(refused) - MAX_REJECT_PROBES
        if left > 0:
            self.note_skip_reason(self.env._(
                "%(count)s more refused row(s) were not examined one by one",
                count=left,
            ), count=left)

    def _xml_id_name(self, model_prefix, source_id):
        """Name part of the external ID (without the module prefix).

        Carries the source identity so that records from different systems
        cannot collide - and so that the SAME system read from two places
        (a restored backup, then the live server) writes one set of ids.
        Format: rfid_import_{source_slug}_{model_prefix}_{source_id}
        """
        return f'{EXTERNAL_ID_PREFIX}{self.source_slug}_{model_prefix}_{source_id}'

    def _xml_id(self, model_prefix, source_id):
        """Full XML ID for ir.model.data.

        Format: __import__.rfid_import_{source_slug}_{model_prefix}_{source_id}
        """
        return f'{EXTERNAL_ID_MODULE}.{self._xml_id_name(model_prefix, source_id)}'

    def _get_target_id(self, model, source_id):
        """Get target ID from previously imported record.

        Returns:
            int: Target record ID, or None if skipped, or False if not found.
        """
        if model not in self.id_map:
            return False
        if source_id not in self.id_map[model]:
            return False
        return self.id_map[model][source_id]  # None=skipped, int=mapped

    def _set_target_id(self, model, source_id, target_id):
        """Store source → target ID mapping."""
        self.id_map.setdefault(model, {})[source_id] = target_id

    def _require_target_id(self, model, source_id, context_msg=''):
        """Get target ID or raise error if not found (fail hard).

        Args:
            model: Model name for lookup
            source_id: Source record ID (can be [id, name] tuple from M2O)
            context_msg: Additional context for error message

        Returns:
            int: Target record ID

        Raises:
            UserError: If mapping not found (indicates bug in previous phase)
        """
        sid = self._m2o_id(source_id)
        if not sid:
            return False
        target_id = self._find_target(model, sid)
        if target_id is None:
            # None = explicitly skipped by conflict resolution
            return False
        if not target_id:
            raise UserError(_(
                "Cannot map %(model)s ID=%(source_id)d to target. "
                "This indicates a bug in a previous import phase. %(context)s",
                model=model, source_id=sid, context=context_msg,
            ))
        return target_id

    def _resolve_from_imd(self, model, source_id):
        """The record here that an external ID of this source names, or False.

        A record deleted by the database (the rows and doors of a deleted
        controller) leaves its external ID behind: that one names nobody.
        """
        prefix = model.replace('.', '_')
        name = self._xml_id_name(prefix, source_id)
        imd = self.env['ir.model.data'].sudo().search([
            ('module', '=', EXTERNAL_ID_MODULE),
            ('name', '=', name),
            ('model', '=', model_here(model)),
        ], limit=1)
        if imd.res_id and self.env[model_here(model)].sudo().browse(imd.res_id).exists():
            self._set_target_id(model, source_id, imd.res_id)
            return imd.res_id
        return False

    # ── Company mapping ───────────────────────────────────────

    def adopt_existing(self, model, source_id, record):
        """Attach the transfer identity to a record the TARGET's own automation
        created - instead of building a twin next to it.

        The access-control module creates hardware by itself: a heartbeat
        provisions missing controllers, the F0 reply builds their doors and
        readers, a camera fabricates its own door. When the live equipment
        talks to the target before (or between) transfer runs, those records
        exist WITHOUT a transfer identity - and creating our own copy either
        trips a unique constraint (controllers) or plants silent twins (doors
        and readers carry no constraint at all; four camera doors did exactly
        that on a live migration). The owner's instruction: manual hardware
        creation must be precise - so the import adopts what the automation
        made, matched by the SAME device key the automation itself uses,
        never by name.

        Returns True when adopted (and mapped), False when the record already
        carries a DIFFERENT transfer identity - that is a conflict to report,
        not to merge over.
        """
        if not record:
            return False
        Imd = self.env['ir.model.data'].sudo()
        expected = self._xml_id_name(model.replace('.', '_'), source_id)
        carried = Imd.search([
            ('model', '=', model_here(model)), ('res_id', '=', record.id),
            ('module', '=', EXTERNAL_ID_MODULE),
            ('name', '=like', EXTERNAL_ID_PREFIX + self.source_slug + '_%'),
        ], limit=1)
        if carried:
            if carried.name == expected:
                self._set_target_id(model, source_id, record.id)
                return True
            self.note_skip_reason(self.env._(
                "an existing record here already belongs to a different "
                "record of the other system, so the two were not merged"))
            return False
        # Of a record that is no more; the name is unique.
        Imd.search([('module', '=', EXTERNAL_ID_MODULE), ('name', '=', expected)]).unlink()
        Imd.create({
            'module': EXTERNAL_ID_MODULE, 'name': expected,
            'model': model_here(model), 'res_id': record.id, 'noupdate': True,
        })
        self._set_target_id(model, source_id, record.id)
        _logger.info("%s: adopted target record %s as source %s (%s)",
                     model, record.id, source_id, expected)
        return True

    def describe_unmatched_door(self, source_id):
        """One sentence from the SOURCE about a door we could not match.

        Read live at diagnosis time. Three protocols in a row said only
        "door N has no match here" and the operator had to guess which of
        three very different situations that was - the log has to carry the
        real picture by itself (owner's rule, 2026-08-15):

        - the door was DELETED on the other system -> the permission points at
          nothing and never will; skipping it is the correct final outcome;
        - the door belongs to a COMPANY not included in this transfer -> the
          operator decides: add the company, or accept the skip;
        - the door is in scope and still did not arrive -> a real defect in
          the hardware step, and only then is the row a genuine error.

        Returns (sentence, is_a_real_problem).
        """
        try:
            doors = self._search_read(
                'hr.rfid.door', [('id', '=', source_id)],
                ['name', 'controller_id'])
            if not doors:
                return self.env._(
                    "the other system no longer has door №%(num)s - the "
                    "permission points at a door deleted over there",
                    num=source_id,
                ), False
            door = doors[0]
            company_id = False
            ctrl_id = self._m2o_id(door.get('controller_id'))
            if ctrl_id:
                ctrls = self._search_read(
                    'hr.rfid.ctrl', [('id', '=', ctrl_id)], ['webstack_id'])
                ws_id = ctrls and self._m2o_id(ctrls[0].get('webstack_id'))
                if ws_id:
                    wss = self._search_read(
                        'hr.rfid.webstack', [('id', '=', ws_id)],
                        ['company_id'])
                    company_id = wss and self._m2o_id(wss[0].get('company_id'))
            elif self._has_model('cctv.camera'):
                cams = self._search_read(
                    'cctv.camera', [('door_id', '=', source_id)],
                    ['name', 'company_id'])
                if cams:
                    company_id = self._m2o_id(cams[0].get('company_id'))
                    if company_id in self.company_map:
                        # A camera door: it is CREATED by the camera step,
                        # which by design runs after the access step. Not an
                        # error - the permission waits for its second pass.
                        return self.env._(
                            "door №%(num)s \"%(name)s\" belongs to camera "
                            "\"%(cam)s\" - it is attached again right after "
                            "the cameras come across",
                            num=source_id, name=door.get('name') or '?',
                            cam=cams[0].get('name') or '?',
                        ), False
            if company_id and company_id not in self.company_map:
                names = self._search_read(
                    'res.company', [('id', '=', company_id)], ['name'])
                return self.env._(
                    "door №%(num)s \"%(name)s\" belongs to company "
                    "\"%(company)s\", which is not included in this "
                    "transfer - add that company on the first page to bring "
                    "its doors",
                    num=source_id, name=door.get('name') or '?',
                    company=(names and names[0].get('name')) or company_id,
                ), False
            # In scope and still missing: before blaming the hardware step,
            # say what the TARGET side holds - the identity searched for, and
            # whether a door of the same name arrived under another identity.
            # Three live protocols dead-ended exactly here.
            expected = self._xml_id_name('hr_rfid_door', source_id)
            _logger.warning(
                "door %s is in scope but unmatched; searched %s.%s",
                source_id, EXTERNAL_ID_MODULE, expected)
            twin = self.env['hr.rfid.door'].sudo().with_context(
                active_test=False).search(
                [('name', '=', door.get('name'))], limit=1)
            if twin:
                return self.env._(
                    "door №%(num)s \"%(name)s\" is part of this transfer; a "
                    "door with the same name exists here (№%(target)s) but "
                    "under a different transfer identity, so they are not "
                    "recognised as one - send this protocol to support",
                    num=source_id, name=door.get('name') or '?',
                    target=twin.id,
                ), True
            return self.env._(
                "door №%(num)s \"%(name)s\" is part of this transfer and "
                "still did not arrive - look at the hardware step above",
                num=source_id, name=door.get('name') or '?',
            ), True
        except Exception:
            _logger.warning(
                "Could not ask the source about door %s while writing the "
                "protocol", source_id, exc_info=True)
            return self.env._(
                "door №%(num)s from the other system has no match here",
                num=source_id,
            ), True

    def _source_company_named(self, company):
        """The company of a record of the other system, as the operator knows it.

        The other system's reads give a many2one as a bare id, the test
        doubles as (id, name): both are taken. The name is the company it
        became here; one that did not come across is named by its id there.
        """
        source_id = self._m2o_id(company)
        target_id = (self.company_map or {}).get(source_id)
        if target_id:
            return self.env['res.company'].sudo().browse(target_id).display_name
        return self.env._("company %(id)s of the other system", id=source_id or '-')

    def _modules_left_out_named(self, rows):
        """'ID 228, serial 243585 (ESBC)' for each module left out by decision."""
        return ', '.join(
            self.env._("ID %(id)s, serial %(serial)s (%(company)s)",
                       id=row['id'], serial=row.get('serial') or '-',
                       company=self._source_company_named(row.get('company_id')))
            for row in rows)

    def _map_company(self, source_company_id):
        """Map source company ID to target company ID."""
        sid = self._m2o_id(source_company_id)
        if not sid:
            return False
        target = self.company_map.get(sid, False)
        if not target:
            self.note_skip('res.company', sid)
        return target

    def _company_domain(self):
        """Return domain filter for source companies being imported."""
        source_ids = list(self.company_map.keys())
        if len(source_ids) == 1:
            return [('company_id', '=', source_ids[0])]
        return [('company_id', 'in', source_ids)]

    def _target_columns(self, model):
        """Real database columns of a target model.

        ``_fields`` also contains non-stored related/computed fields, which
        have NO column. Naming one in a raw INSERT raises UndefinedColumn and
        takes the whole bulk step down - e.g. v19 `hr.rfid.event.user` exposes
        `card_number` as a related field with no column of its own. Only the
        bulk (SQL) paths need this; the ORM paths legitimately write
        non-column fields such as Many2many.
        """
        return {
            name for name, field in self.env[model_here(model)]._fields.items()
            if field.store and field.column_type
        }

    def _scoped_domain(self, path=''):
        """Domain restricting a model to the companies in scope.

        A model without its own ``company_id`` is attributed through the
        Many2one chain that owns it (``path``), e.g. ``'webstack_id'`` for
        system events or ``'employee_id'`` for attendance.

        WITHOUT this, a per-company run reads the WHOLE source table over
        XML-RPC and relies on a later ``continue`` to drop foreign rows -
        which silently leaks any row whose foreign key happens to be
        nullable (reproduced on hr.rfid.zone: importing a tenant that owns
        zero zones created all nine zones of the other tenants).

        Note: a dotted domain compiles to an EXISTS sub-query, so rows whose
        link is NULL do NOT match. That is intended - a row with no owner
        cannot be attributed to a company - but it means the caller must
        add an explicit branch when NULL links are legitimately in scope
        (see ``_import_system_events``).
        """
        field = '%s.company_id' % path if path else 'company_id'
        return [(field, 'in', self._source_company_ids())]

    def _source_company_ids(self):
        """Return list of source company IDs being imported."""
        return list(self.company_map.keys())

    # ── Utility ───────────────────────────────────────────────

    @staticmethod
    def _m2o_id(value):
        """Bare id of a Many2one value, whichever shape the read returned.

        Reads run with load='_classic_write', which hands a Many2one back as a
        bare integer - and every ``value[0]`` written for the [id, name] shape
        then dies with "'int' object is not subscriptable". It took the People
        phase of a live migration with it, and cards and memberships cascaded
        after. One shape-tolerant accessor, used everywhere, instead of four
        copies of the same indexing.
        """
        if isinstance(value, (list, tuple)):
            return value[0] if value else False
        return value or False

    def _map_m2o(self, model, source_val):
        """Map Many2one field: [id, name] or id → target_id or False.

        Does NOT fail hard - use _require_target_id for mandatory fields.

        Falls back to the external ID, exactly as ``_require_target_id`` does. The
        in-memory map does not survive the process: a transfer that continues
        in a later pass starts with it empty, every link resolves to False and
        the row is counted as skipped. The protocol then reads as a clean run
        while whole phases of relations are missing.
        """
        source_id = self._m2o_id(source_val)
        if not source_id:
            return False
        target_id = self._find_target(model, source_id)
        if target_id is None:
            # Deliberately skipped by the operator - said so in the protocol.
            self.note_skip_reason(self.env._(
                "left out by the operator's own choice"))
            return False
        if not target_id:
            self.note_skip(model, source_id)
        return target_id or False

    def _map_m2m(self, model, source_ids, may_be_outside=False, note=True):
        """Map Many2many field: [id1, id2, ...] → [(6, 0, [target_ids])].

        A member with no match here is never left out in silence. The record
        still arrives, with the members that have a match - and the protocol
        line of the step counts and names what is missing (note_lost_link,
        _make_result). A record that looks complete while it has lost a door,
        a person or a group is the worst outcome a transfer has: nobody goes
        looking for it.

        What that does to the step depends on the relation:

        * by default the step is reported as FAILED. The members are records
          this transfer brings whole (the doors of a reader, the groups a
          group inherits), so one that is missing is a fault;
        * with ``may_be_outside`` the step is reported as PARTLY done. The
          members may lie outside what the operator chose to bring - people
          without cards, contacts nobody asked for, the doors of a module
          another company owns - so a missing one is a fact to read, not a
          fault to stop for.

        A member the operator chose to leave out (None in the map) is their
        decision, recorded where they made it; it changes nothing here.

        ``note=False`` is for a second pass over a list that was mapped, and
        noted, once already: one missing member is one line, not two.
        """
        if not source_ids:
            return [(6, 0, [])]
        # One query for the whole list rather than one per miss.
        self.prefetch_external_ids(model, [
            s for s in source_ids if not self._get_target_id(model, s)])
        target_ids = []
        for sid in source_ids:
            tid = self._get_target_id(model, sid)
            if tid:
                target_ids.append(tid)
            elif tid is not None and note:
                self.note_lost_link(model, sid, outside=may_be_outside)
        return [(6, 0, target_ids)]

    def _common_fields(self, source_model, target_model):
        """Get fields that exist in both source and target.

        Returns set of field names present in both, excluding
        computed/readonly/relational metadata fields.
        """
        source_fields = self._get_source_fields(source_model)
        target_fields = set(self.env[target_model]._fields.keys())
        # Exclude auto-generated fields
        exclude = {
            'id', '__last_update', 'create_uid', 'create_date',
            'write_uid', 'write_date', 'display_name',
            'message_follower_ids', 'message_ids', 'message_main_attachment_id',
            'activity_ids', 'activity_state', 'activity_summary',
            'activity_type_id', 'activity_date_deadline',
            'activity_user_id', 'activity_exception_decoration',
            'activity_exception_icon', 'activity_type_icon',
            'has_message', 'message_attachment_count',
            'message_has_error', 'message_has_error_counter',
            'message_has_sms_error', 'message_is_follower',
            'message_needaction', 'message_needaction_counter',
            'message_partner_ids', 'website_message_ids',
        }
        return (set(source_fields.keys()) & target_fields) - exclude

    def note_skip(self, model, source_id, count=1):
        """Remember why a row was left behind, for the current protocol line.

        Tolerant of test doubles built without __init__ - the same convention
        _can_read_fields already follows for rpc_models.
        """
        pending = getattr(self, '_pending_skips', None)
        if pending is None:
            pending = self._pending_skips = {}
        key = (model, source_id)
        pending[key] = pending.get(key, 0) + count

    def note_skip_reason(self, text, count=1):
        """Free-text variant for causes that are not a missing record."""
        pending = getattr(self, '_pending_skips', None)
        if pending is None:
            pending = self._pending_skips = {}
        key = (None, text)
        pending[key] = pending.get(key, 0) + count

    def note_refusal(self, name, refusal):
        """Why this system did not take something, with whose it is."""
        self.note_skip_reason(self.env._(
            "%(name)s: %(problem)s", name=name,
            problem=str(refusal).split('\n')[0][:160]))

    def note_lost_link(self, model, source_id, outside=False):
        """Remember a link that could not be made, for the current protocol line.

        Unlike a skipped row (note_skip), the record itself came across - it
        is one of its links to other records that did not. Tolerant of test
        doubles built without __init__, like note_skip.

        :param outside: what the link points at may lie outside what this
                        transfer was asked to bring (see _map_m2m)
        """
        name = '_pending_outside_links' if outside else '_pending_lost_links'
        lost = getattr(self, name, None)
        if lost is None:
            lost = {}
            setattr(self, name, lost)
        key = (model, source_id)
        lost[key] = lost.get(key, 0) + 1
        _logger.warning(
            "A link to %s №%s of the other system could not be made: that "
            "record has no match here. The record that points at it came "
            "across without the link.", model, source_id)

    def forget_pending_notes(self):
        """Drop what was noted for a protocol line that will never be written.

        A step that fell over is undone and reported by its own error; what
        it had noted about records that no longer exist must not be read
        into the first line of the step after it.
        """
        self._pending_skips = {}
        self._pending_lost_links = {}
        self._pending_outside_links = {}
        self._pending_refreshed = {}

    def _drain_links(self, name):
        """The links noted under ``name`` since the last line: how many, and
        which records they point at."""
        lost = getattr(self, name, {})
        setattr(self, name, {})
        if not lost:
            return 0, ''

        def describe(item):
            (model, ident), count = item
            label = (self.env[model_here(model)]._description
                     if model_here(model) in self.env else model)
            return self.env._(
                "%(kind)s №%(num)s (%(count)s link(s))",
                kind=label, num=ident, count=count)

        ordered = sorted(lost.items(), key=lambda kv: (-kv[1], str(kv[0])))
        return sum(lost.values()), self.first_few(ordered, describe, 8)

    def _drain_lost_links(self):
        """What is to be said about the links lost since the last line.

        :return: (links that fail the step, links outside what was brought,
                 the sentence for the protocol line)
        """
        failed, failed_what = self._drain_links('_pending_lost_links')
        outside, outside_what = self._drain_links('_pending_outside_links')
        parts = []
        if failed:
            parts.append(self.env._(
                "%(total)s link(s) were left out, because what they point at did "
                "not come across: %(what)s. The records of this line that came "
                "across are here without those links. Bring the missing records across - look at "
                "the step that carries them - and run the transfer again.",
                total=failed, what=failed_what))
        if outside:
            parts.append(self.env._(
                "%(total)s link(s) point at records outside what this transfer "
                "brings and were left out: %(what)s. The records of this line "
                "are here without those links.",
                total=outside, what=outside_what))
        return failed, outside, " | ".join(parts)

    def _drain_skip_summary(self):
        """The reasons collected since the last line, as one sentence."""
        pending = getattr(self, '_pending_skips', {})
        self._pending_skips = {}
        if not pending:
            return ''
        parts = []
        for (model, ident), count in sorted(
                pending.items(), key=lambda kv: -kv[1])[:8]:
            if model is None:
                what = ident
            else:
                label = (self.env[model_here(model)]._description
                         if model_here(model) in self.env else model)
                what = self.env._(
                    "%(kind)s №%(num)s from the other system has no match "
                    "here", kind=label, num=ident)
            parts.append(
                self.env._("%(what)s - %(count)s row(s)",
                           what=what, count=count))
        more = len(pending) - 8
        if more > 0:
            parts.append(self.env._("and %(more)s more reason(s)", more=more))
        return "; ".join(parts)

    def first_few(self, items, describe, limit, separator='; '):
        """``items`` described one by one up to ``limit``, then "and N more".

        One shape for every protocol line that names records: only the first
        ``limit`` are described, so a long list costs no more than a short one.
        """
        shown = separator.join(describe(item) for item in items[:limit])
        if len(items) > limit:
            shown = self.env._("%(first)s and %(more)s more", first=shown,
                               more=len(items) - limit)
        return shown

    def _make_result(self, model, source_count, imported_count, linked_count=0,
                     skipped_count=0, duration=0, status='done', error='',
                     rejected_count=0, decided_count=0):
        """One row of the import protocol.

        The counts must add up: a source row is imported, linked to an
        existing target record, skipped (out of scope / unresolvable
        relation) or rejected (the database refused it). An uncounted
        ``continue`` makes "no data in the source" indistinguishable from
        "every row was dropped" - the operator cannot tell a clean run from
        a broken one.
        """
        reasons = self._drain_skip_summary()
        if reasons:
            error = ("%s | %s" % (error, reasons)) if error else reasons
        imported_count, linked_count = self._count_refreshed_as_matched(
            model, imported_count, linked_count)
        lost_links, outside_links, lost_text = self._drain_lost_links()
        if lost_text:
            # The rows are counted as arrived, and they did arrive - which is
            # exactly why the line must not read as done.
            error = ("%s | %s" % (error, lost_text)) if error else lost_text
            if lost_links and status in ('done', 'partial'):
                status = 'error'
            elif outside_links and status == 'done':
                status = 'partial'
        # Left over there by the operator's decision is accounted for, not
        # lost: the line says so (``decided_count``) and is not failed for it.
        landed = imported_count + linked_count + decided_count
        skipped_count += decided_count
        if status == 'done' and source_count and not landed:
            # The source holds records of this kind and not one arrived. That
            # is not "there was nothing to move" - it is "all of it fell
            # through", and from the numbers alone the two look identical.
            # Calling this done is how a broken transfer reads as a clean one.
            status = 'error'
            error = error or self.env._(
                "The other system holds %(count)s record(s) of this kind and "
                "none of them came across. Look at the step before this one - "
                "what these records point at is probably missing.",
                count=source_count,
            )
        elif status == 'done' and source_count and landed < source_count:
            status = 'partial'
        return {
            'model': model,
            'source_count': source_count,
            'imported_count': imported_count,
            'linked_count': linked_count,
            'skipped_count': skipped_count,
            'rejected_count': rejected_count,
            'duration': duration,
            'status': status,
            'error': error,
        }

    def _log(self, msg, *args):
        """Log a message."""
        if args:
            _logger.info(msg, *args)
        else:
            _logger.info(msg)
