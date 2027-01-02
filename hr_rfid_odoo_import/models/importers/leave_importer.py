# -*- coding: utf-8 -*-
"""Phase 2c: Leaves - types, allocations and the absences themselves.

The owner's request (2026-08-14): being an HR system, customers usually run
the employees-and-leaves modules too, so the transfer carries them across.

hr.leave guards its lifecycle hard - state machines, double validation, mail
to approvers. Migrated absences are HISTORY: they were already approved on
the other system, so they enter through core's own import path -
``leave_fast_create`` + ``leave_skip_state_check``
(odoo/addons/hr_holidays/models/hr_leave.py, create and
_check_approval_update) - which core itself
uses to create leaves without replaying the approval theatre. No mail, no
activities, and hr_rfid_leave_block's card snapshot stays quiet: it reacts to
the validate ACTION, which history never fires again.
"""
import logging
import time
from datetime import UTC, datetime
from zoneinfo import ZoneInfo

from odoo import fields
from odoo.exceptions import UserError

from .base_importer import IMPORT_CONTEXT, NAMED_PEOPLE, REFUSALS, model_here
from .phase import PhaseImporter

_logger = logging.getLogger(__name__)

#: Context key under which an absence approved on the other system is taken
#: in as it stands, where this system's own rules for a NEW request (the
#: person's balance, a mandatory day) would refuse it. Its value is an
#: AsApprovedThere, which collects what was let through. Read by the wrapper
#: this module puts around hr.leave._check_validity
#: (import_run._register_hook); nothing else sets it.
LEAVE_AS_APPROVED_THERE = 'rfid_import_leave_as_approved_there'

#: The state of an absence whose approval is finished over there. One that
#: has only its first approval ('validate1') still waits for a decision, and
#: that decision is made here, under this system's rules.
APPROVED_STATES = ('validate',)


class AsApprovedThere:
    """What core's check for a new request said about absences that were
    let through because they are approved history."""

    __slots__ = ('refusals',)

    def __init__(self):
        self.refusals = []

#: Lifecycle states worth carrying: approved history and requests mid-flight.
#: Refused and draft ones are the other system's noise.
LEAVE_STATES = ('confirm', 'validate1', 'validate')

#: "Does this kind of leave need a balance first?" - asked with words on the
#: older systems ('yes' / 'no', where "no" is labelled "No Limit") and with a
#: yes/no box here. Carried over as it stands, the WORD "no" is a non-empty
#: string, so it arrives as YES: a kind of leave that needed no balance at all
#: starts demanding one, and every absence of that kind is then refused on the
#: way in - "%(name)s does not have a valid allocation". Measured on the cloud:
#: 14 of its 22 kinds said "no", and 72 of 1 083 approved absences were turned
#: away, with the message blaming the employee.
NEEDS_BALANCE_WORDS = {'yes': True, 'true': True, '1': True,
                       'no': False, 'false': False, '0': False, '': False,
                       # Odoo 14 asks the same question under another name and
                       # with three answers: "No Limit", "Allow Employees
                       # Requests", "Set by Time Off Officer". Only the first
                       # means no balance is needed. Unread, every kind of
                       # leave arrived demanding one, and 2 848 of an Odoo 14
                       # tenant's 3 300 approved absences were refused - 86 per
                       # cent of its history.
                       'fixed': True, 'fixed_allocation': True,
                       'unlimited': False}


#: What a kind of leave says about itself under the same name on both sides,
#: carried as it stands. Read only where both systems have the field - the
#: Form 76 pair exists only with that module installed on both.
LEAVE_TYPE_SAME_NAME_FIELDS = (
    'active', 'requires_allocation', 'request_unit', 'color', 'sequence',
    'unpaid', 'support_document', 'create_calendar_meeting', 'form76_code',
    'form76_description',
)

#: What a kind of leave says over there that is kept under another name here,
#: where it is one of the time types (hr.work.entry.type): whose it is, and
#: whether the person counts as working meanwhile.
LEAVE_TYPE_ONLY_THERE = ('company_id', 'country_id', 'time_type')

#: The word for a time the person is at work all the same (a business trip, a
#: training); every other kind of leave is an absence.
WORKING_ALL_THE_SAME = 'other'

#: Who approves, in this system's words. The older systems call the Time Off
#: Officer 'officer' and "nobody" 'no'; the rest is spelled the same. A word
#: that is not here is NOT guessed: the default would quietly change who has
#: to approve that kind of leave.
WHO_APPROVES = {
    'officer': 'hr',
    'no': 'no_validation',
    'no_validation': 'no_validation',
    'hr': 'hr',
    'manager': 'manager',
    'both': 'both',
}
WHO_APPROVES_FIELDS = ('leave_validation_type', 'allocation_validation_type')

#: Asked the other way round over there: "public holidays are left out of
#: the absence" there, "public holidays count in the absence" here.
HOLIDAYS_LEFT_OUT_THERE = 'exclude_public_holidays'
HOLIDAYS_COUNTED_HERE = 'include_public_holidays_in_duration'

#: Who approved, and the rest of an absence that is carried as it stands.
LEAVE_APPROVERS = ('first_approver_id', 'second_approver_id')
ALLOCATION_APPROVERS = ('approver_id', 'second_approver_id')

#: How much of a day an absence takes, in the other system's own fields.
HOW_MUCH_OF_THE_DAY = ('request_unit_half', 'request_date_from_period',
                       'request_date_to_period')

#: What Odoo 14 calls the approver of an allocation; 'approver_id' since 15.
ALLOCATION_APPROVER_BEFORE = 'first_approver_id'


class LeaveImporter(PhaseImporter):
    """Leave types, allocations, leaves - in that order (each needs the last)."""

    PHASE_ID = 'Phase 2c'
    NAME = 'Leaves'
    REQUIRES_SOURCE = ('hr_holidays',)
    REQUIRES_TARGET = ('hr.leave', 'hr.leave.allocation', 'hr.work.entry.type')
    OPTION = 'import_leaves'
    WEIGHT = 5

    def run(self, wizard):
        return self.steps(
            self._import_leave_types,
            self._import_allocations,
            self._import_leaves,
        )

    @staticmethod
    def _needs_balance(value):
        """The older system's word for it, as the yes/no box here.

        An unknown word keeps the strict answer (a balance IS needed) rather
        than quietly making a kind of leave more permissive than the other
        system had it - a refusal is loud and can be put right; a policy
        loosened behind the operator's back is not.
        """
        if isinstance(value, str):
            known = NEEDS_BALANCE_WORDS.get(value.strip().lower())
            if known is None:
                _logger.warning(
                    "Leave type says %r about needing a balance - a word this "
                    "transfer does not know; kept as 'needed'", value)
                return True
            return known
        return bool(value)

    def _who_approves(self, rec, field):
        """The other system's word for who approves, in this system's words.

        :raise UserError: for a word this transfer does not know. It stops
            there: taken as the default, the kind of leave would be approved
            by somebody else than over there, and nothing would say so.
        """
        word = rec.get(field)
        known = WHO_APPROVES.get(str(word).strip().lower())
        if known is None:
            raise UserError(self.env._(
                'The leave type "%(type)s" of the other system says '
                '"%(word)s" about who approves (%(field)s). This transfer '
                'does not know that word and will not guess it. Nothing of '
                'the leaves was brought.',
                type=rec.get('name'), word=word, field=field))
        return known

    def _approvers(self, rec, fields_to_read, approver_fields):
        """Who approved over there, as employees here.

        An approver who is not part of this transfer is left empty rather
        than replaced by somebody else: the record then says nobody, not the
        wrong person.

        :return: (values, how many approvers could not be found here)
        """
        vals = {}
        missing = 0
        for field in approver_fields:
            if field not in fields_to_read or not rec.get(field):
                continue
            approver = self.b._map_m2o('hr.employee', rec[field])
            if approver:
                vals[field] = approver
            else:
                missing += 1
        return vals, missing

    def _as_counted_there(self, leave, rec, as_approved_there):
        """Give an approved absence the days and hours it has over there.

        Core counts an absence again as it is created - by the working
        schedule the person has HERE at that moment (hr_leave.py, create:
        "recompute now that create returned"). For history that is a second
        opinion nobody asked for: a day off taken on a worked Sunday became
        zero days under a Monday-to-Friday schedule, a day and a half became
        two. The days are what the person was paid by and what the monthly
        sheet says, so the approved absence keeps the other system's count,
        whatever schedule the person has here now or gets later.

        An absence still waiting for approval is not touched: it is decided
        here, by this system's rules.

        :return: False when the values could not be written
        """
        kept = {field: rec[field]
                for field in ('date_from', 'date_to', 'number_of_days')
                if rec.get(field) not in (None, False)}
        if not kept:
            return True
        days = kept.pop('number_of_days', None)
        try:
            with self.env.cr.savepoint():
                there = self._leave_env(
                    leave._name, as_approved_there=as_approved_there,
                ).browse(leave.id)
                # The hours first, and what core counts from them is let to
                # settle; the days go in last and alone, or the new hours
                # would have them counted once more.
                if kept:
                    there.write(kept)
                    there.flush_recordset()
                if days is not None:
                    there.write({'number_of_days': days})
                    there.flush_recordset()
        except Exception as exc:
            _logger.warning(
                "Absence %s kept the days this system counts: %s",
                rec['id'], exc, exc_info=True)
            self.b.note_skip_reason(str(exc).split('\n')[0][:160])
            return False
        return True

    def _leave_env(self, model, as_approved_there=None):
        """The model, entered the way core imports leaves - quietly.

        ``as_approved_there`` (an AsApprovedThere): for an absence that was
        approved on the other system and that this system would refuse for
        the person's balance.
        It is history - the days were taken - so it comes across as it is
        (the owner, 01.12.2026: a faithful copy; the balance may come out
        negative, the customer's leave types are not changed). Core's
        switch for its balance check (hr_leave.py, skip_check_validity) would
        not say which absences are over the balance, so this module wraps the
        check - see import_run._register_hook.
        """
        # Without core's time rules: they credit balances and cut an absence
        # in pieces, and the balances and the days of this one come from the
        # other system as they are.
        context = dict(IMPORT_CONTEXT, leave_fast_create=True,
                       leave_skip_state_check=True, skip_time_rules=True)
        if as_approved_there:
            # Only core's check for a new request is answered for; every
            # other rule - two absences over the same days among them -
            # holds for history as it does for anything else.
            context[LEAVE_AS_APPROVED_THERE] = as_approved_there
        return self.env[model].with_context(**context)

    def _whose_type(self, rec, countries, with_kinds):
        """The country a kind of leave is offered in here.

        A time type belongs to a country here and not to a company, and a
        company is offered either the kinds of its country or the ones of no
        country, never both (hr_leave.py, _compute_allowed_work_entry_type_ids).
        So a kind goes to a country only where that country has kinds already:
        the first one there would take the paid time off of Odoo itself, which
        has no country, away from everybody in it. Where nobody here is of that
        country there is nobody to take it from, and the kind keeps it. Any
        other kind comes without a country.

        :param countries: {country over there: the same country here}
        :param with_kinds: the countries here that had kinds of their own
        :return: (the country here or False, the companies it was for over
                 there, whether the type comes at all: one of a company that is
                 not here, or of a country nobody here knows, does not)
        """
        companies = self.env['res.company'].sudo().search([])
        if rec.get('company_id'):
            # Not _map_company: it says that the row was left out, and the kind
            # may be here since the transfer of that company.
            company = self.env['res.company'].browse(
                self.b.company_map.get(self.b._m2o_id(rec['company_id'])) or [])
            if not company:
                return False, company, False
            country_id, whose = company.country_id.id, company
        else:
            there = self.b._m2o_id(rec.get('country_id'))
            if there and there not in countries:
                return False, companies.browse(), False
            country_id = countries.get(there, False)
            whose = companies.filtered(lambda c: not country_id or c.country_id.id == country_id)
        return country_id if country_id in with_kinds or not whose else False, whose, True

    def _said_of_who_is_offered(self, came, with_kinds):
        """Where the kinds that came are offered to others than over there.

        :param came: [(kind of leave here, the companies it was for over there)],
                     with the ones an earlier transfer brought: a company that
                     came since may be of a country with kinds of its own
        :return: the sentences
        """
        not_offered, offered_to_more, of_a_country = [], [], []
        # The country whose kinds a company is offered, False for the ones of
        # no country.
        offered_in = {
            company: company.country_id.id if company.country_id.id in with_kinds else False
            for company in self.env['res.company'].sudo().search([])}
        for kind, whose in came:
            if not kind.active:
                continue
            offered = whose.browse().union(*(
                company for company, country_id in offered_in.items()
                if country_id == kind.country_id.id))
            if not whose:
                of_a_country.append(kind.name)
            if whose - offered:
                not_offered.append(self.env._(
                    "%(kind)s (%(companies)s)", kind=kind.name,
                    companies=self.b.first_few(
                        (whose - offered).mapped('name'), str, NAMED_PEOPLE, separator=', ')))
            if offered - whose:
                offered_to_more.append(kind.name)
        # Any of these may be theirs; nobody but the operator knows.
        nowhere = [company.name for company in offered_in if not company.country_id]
        return ' '.join(filter(None, [
            self.env._(
                "%(count)s kind(s) of leave belong to a country no company here is in: "
                "%(which)s. These companies have no country filled in: %(companies)s. "
                "Fill it in, and they are offered the kinds of leave of their country.",
                count=len(of_a_country),
                which=self.b.first_few(of_a_country, str, NAMED_PEOPLE, separator=', '),
                companies=self.b.first_few(nowhere, str, NAMED_PEOPLE, separator=', '),
            ) if of_a_country and nowhere else '',
            self.env._(
                "%(count)s kind(s) of leave cannot be chosen in some companies: %(which)s. "
                "The country of such a company has time types of its own, and Odoo "
                "offers only those there. Duplicate the kind and give the copy that country.",
                count=len(not_offered),
                which=self.b.first_few(not_offered, str, NAMED_PEOPLE, separator=', '),
            ) if not_offered else '',
            self.env._(
                "%(count)s kind(s) of leave can now be chosen in more companies than in "
                "the other system, because a time type belongs to a country here and not "
                "to a company: %(which)s.",
                count=len(offered_to_more),
                which=self.b.first_few(offered_to_more, str, NAMED_PEOPLE, separator=', '),
            ) if offered_to_more else '',
        ]))

    def _asked_as_here(self, rec, leave_type, employee):
        """How much of the day an absence takes, asked the way this system asks.

        Over there "half a day" and "some hours" are boxes of their own, or
        follow from the kind of leave; here one choice says it
        (hr_leave.py, request_duration), and the hours are kept with it: left
        at zero, core takes them for never filled in.
        """
        first, last = rec.get('request_date_from'), rec.get('request_date_to')
        begins, ends = 'am', 'pm'
        if rec.get('request_unit_half'):
            begins = rec.get('request_date_from_period') or 'am'
            # Before the second answer existed, half a day was always one half.
            ends = rec.get('request_date_to_period') or begins
        one_day = bool(first) and first == last
        vals = {'request_date_from_period': begins,
                'request_date_to_period': ends,
                'request_duration': 'full'}
        if leave_type.request_unit == 'day':
            return vals
        if one_day and begins == ends:
            vals['request_duration'] = begins
        elif one_day and leave_type.request_unit == 'hour':
            vals['request_duration'] = 'specific'
        if (leave_type.request_unit == 'hour' and first and last
                and rec.get('date_from') and rec.get('date_to')):
            zone = ZoneInfo(employee._get_tz(first))
            vals['request_hour_from'] = self._hour_of(rec.get('date_from'), first, zone)
            vals['request_hour_to'] = self._hour_of(rec.get('date_to'), last, zone)
        return vals

    @staticmethod
    def _hour_of(moment, day, zone):
        """The hour of that day at a moment, between 0 and 24 (its midnight)."""
        local = fields.Datetime.to_datetime(moment).replace(tzinfo=UTC).astimezone(zone)
        midnight = datetime.combine(fields.Date.to_date(day), datetime.min.time())
        hours = (local.replace(tzinfo=None) - midnight).total_seconds() / 3600
        return min(max(hours, 0.0), 24.0)

    def _import_leave_types(self):
        """Step 2c-1: hr.leave.type, which are time types here.

        Both sides ship standard types with the module - matched by their OWN
        external ids first (the card-type lesson: creating them again makes a
        second "Paid Time Off" the application does not recognise).
        """
        start = time.time()
        model = 'hr.leave.type'
        source_fields = self.b._get_source_fields(model)
        target_fields = set(self.env[model_here(model)]._fields.keys())

        fields_to_read = ['name'] + [
            f for f in LEAVE_TYPE_SAME_NAME_FIELDS + WHO_APPROVES_FIELDS
            if f in source_fields and f in target_fields]
        only_there = [f for f in LEAVE_TYPE_ONLY_THERE if f in source_fields]
        fields_to_read += only_there
        holidays_asked_the_other_way = (
            HOLIDAYS_LEFT_OUT_THERE in source_fields
            and HOLIDAYS_COUNTED_HERE in target_fields
            and HOLIDAYS_COUNTED_HERE not in source_fields)
        if holidays_asked_the_other_way:
            fields_to_read.append(HOLIDAYS_LEFT_OUT_THERE)
        # The same question under the name the older versions use. Read
        # separately because the field does not exist HERE, so the intersection
        # above would drop it.
        older_name = ('allocation_type'
                      if 'requires_allocation' not in fields_to_read
                      and 'allocation_type' in source_fields else None)
        if older_name:
            fields_to_read.append(older_name)
        # Every tenant, because a type belongs to one: read without a company
        # filter, and those of a tenant that is not part of this transfer are
        # left out below. Brought along, all 22 types of the 27-tenant cloud
        # were offered to every tenant.
        source_records = self.b._search_read(model, [], fields_to_read)
        shipped = self.b._match_by_external_id(
            model, [r['id'] for r in source_records])
        countries = self.b._match_by_external_id('res.country', sorted({
            self.b._m2o_id(r['country_id']) for r in source_records
            if r.get('country_id') and not r.get('company_id')}))
        with_kinds = {country.id for (country,) in self.env[model_here(model)]._read_group(
            [('country_id', '!=', False)], ['country_id'])}
        imported = linked = skipped = 0
        came = []
        prefix = model.replace('.', '_')

        for rec in source_records:
            country_id, whose, comes = self._whose_type(rec, countries, with_kinds)
            # What an earlier pass linked comes first: the balances already
            # here are of that type, and the absences must meet them there.
            existing = self.b.find_by_external_id(model, rec['id'],
                                                  rec.get('name'))
            if not existing and rec['id'] in shipped:
                existing = self.env[model_here(model)].browse(shipped[rec['id']])
            if existing:
                # Remembered, or the absences and balances of that type find
                # none here and are left out.
                self.b.link_existing(model, rec['id'], existing.id)
                linked += 1
                if comes:
                    came.append((existing, whose))
                continue
            vals = {f: rec[f] for f in fields_to_read
                    if f != 'active' and f not in only_there
                    and rec.get(f) not in (None, False)}
            if 'active' in fields_to_read:
                vals['active'] = bool(rec.get('active'))
            # A yes/no answer that is "no" is an answer too: left out, the
            # box would take this system's default.
            for answer in ('unpaid', 'support_document',
                           'create_calendar_meeting'):
                if answer in fields_to_read:
                    vals[answer] = bool(rec.get(answer))
            if holidays_asked_the_other_way:
                vals.pop(HOLIDAYS_LEFT_OUT_THERE, None)
                vals[HOLIDAYS_COUNTED_HERE] = not rec.get(
                    HOLIDAYS_LEFT_OUT_THERE)
            for who in WHO_APPROVES_FIELDS:
                if who in vals:
                    vals[who] = self._who_approves(rec, who)
            if older_name:
                vals.pop(older_name, None)
                if 'requires_allocation' in target_fields:
                    vals['requires_allocation'] = self._needs_balance(
                        rec.get(older_name))
            if 'requires_allocation' in vals:
                vals['requires_allocation'] = self._needs_balance(
                    vals['requires_allocation'])
            # A type of a tenant that is NOT part of this transfer must not
            # arrive at all - it would be offered to the tenants in the base.
            if not comes:
                # Otherwise of a country nobody here knows: not for everybody.
                missing = 'company_id' if rec.get('company_id') else 'country_id'
                self.b.note_skip('res.' + missing[:-3], self.b._m2o_id(rec[missing]))
                skipped += 1
                continue
            vals.update({
                'country_id': country_id,
                # Required here and unique in a country, unknown over there:
                # taken from the identity, the only thing that tells two kinds
                # of leave with one name apart.
                'code': '%s-%s' % (self.b.source_slug, rec['id']),
                'count_as': ('working_time'
                             if rec.get('time_type') == WORKING_ALL_THE_SAME
                             else 'absence'),
                # A balance over there is in hours exactly where the kind of
                # leave is asked for in hours (19.0 hr_leave_allocation.py,
                # type_request_unit).
                'unit_of_measure': ('hour' if vals.get('request_unit') == 'hour'
                                    else 'day'),
                # Nothing of the wage (hr_work_entry_type.py, amount_rate).
                'amount_rate': 0.0 if vals.get('unpaid') else 1.0,
            })
            created = self.b._load_records(model, [{
                'xml_id': self.b._xml_id(prefix, rec['id']),
                'values': vals,
                'noupdate': True,
            }])
            if created:
                self.b._set_target_id(model, rec['id'], created.id)
                imported += 1
                came.append((created, whose))
            else:
                skipped += 1

        # Read in one go (a handful of types) - no slicing, no running totals.
        self.results.append(self.b._make_result(
            model, len(source_records), imported, linked, skipped,
            duration=time.time() - start,
            error=self._said_of_who_is_offered(came, with_kinds),
        ))

    def _import_allocations(self):
        """Step 2c-2: hr.leave.allocation - approved balances only."""
        start = time.time()
        model = 'hr.leave.allocation'
        source_fields = self.b._get_source_fields(model)
        target_fields = set(self.env[model]._fields.keys())

        fields_to_read = ['employee_id', 'holiday_status_id', 'state'] + [
            f for f in ('name', 'number_of_days', 'date_from', 'date_to',
                        'allocation_type') + ALLOCATION_APPROVERS
            if f in source_fields and f in target_fields]
        older_name = ('approver_id' not in source_fields
                      and ALLOCATION_APPROVER_BEFORE in source_fields)
        if older_name:
            fields_to_read.append(ALLOCATION_APPROVER_BEFORE)
        cursor_key = 'leaves:%s' % model
        source_records = self.b._read_all(
            model,
            [('state', '=', 'validate')] + self.b._scoped_domain('employee_id'),
            fields_to_read, cursor_key)
        if older_name:
            fields_to_read.append('approver_id')
            for rec in source_records:
                rec['approver_id'] = rec.get(ALLOCATION_APPROVER_BEFORE)
        imported = linked = skipped = approvers_not_here = completed = 0
        unapproved = []
        prefix = model.replace('.', '_')

        for rec in source_records:
            if rec.get('state') != 'validate':
                skipped += 1
                continue
            emp = self.b._map_m2o('hr.employee', rec.get('employee_id'))
            ltype = self.b._map_m2o('hr.leave.type', rec.get('holiday_status_id'))
            if not emp or not ltype:
                skipped += 1
                continue
            existing = self.b.find_by_external_id(model, rec['id'])
            if existing:
                self.b.link_existing(model, rec['id'], existing.id)
                approvers, missing = self._approvers(
                    rec, fields_to_read,
                    [f for f in ALLOCATION_APPROVERS if not existing[f]])
                approvers_not_here += missing
                if self.b.fill_what_is_empty(existing, approvers):
                    completed += 1
                # Still waiting: an earlier transfer could not approve it.
                # One refused here by a person stays as they left it.
                if existing.state == 'confirm' and not self._approve_as_there(existing):
                    unapproved.append(existing.employee_id.display_name)
                    skipped += 1
                else:
                    linked += 1
                continue
            # The allocation model refuses to be BORN approved ("Incorrect
            # state for new allocation") - so it enters the way a person
            # would: written down first, approved right after, both under the
            # quiet import contexts so nobody is asked to approve it again.
            vals = {
                'employee_id': emp,
                'work_entry_type_id': ltype,
                'state': 'confirm',
            }
            for f in ('name', 'number_of_days', 'date_from', 'date_to',
                      'allocation_type'):
                if f in fields_to_read and rec.get(f) not in (None, False):
                    vals[f] = rec[f]
            approvers, missing = self._approvers(
                rec, fields_to_read, ALLOCATION_APPROVERS)
            vals.update(approvers)
            created = self.b._try_load_records_quiet_env(
                self._leave_env(model), [{
                    'xml_id': self.b._xml_id(prefix, rec['id']),
                    'values': vals,
                    'noupdate': True,
                }])
            if created:
                self.b._set_target_id(model, rec['id'], created.id)
                if self._approve_as_there(created):
                    imported += 1
                else:
                    unapproved.append(created.employee_id.display_name)
                    skipped += 1
                approvers_not_here += missing
            else:
                skipped += 1

        # The line is written again by every pass and speaks for all of them.
        totals = self.b.accumulate(
            cursor_key, completed=completed, approvers_not_here=approvers_not_here)
        totals['unapproved'] = [*totals.get('unapproved', ()), *unapproved]
        waiting = totals['unapproved']
        self.results.append(self.b.accumulated_result(
            cursor_key, model, len(source_records), imported, linked, skipped,
            duration=time.time() - start,
            status='partial' if waiting else 'done',
            error=' '.join(filter(None, [
                self.env._(
                    "%(count)s balance(s) could not be approved here and wait "
                    "for approval: %(who)s. Put right what the reason says "
                    "and run the transfer again, or approve them by hand.",
                    count=len(waiting), who=self.b.first_few(
                        waiting, str, NAMED_PEOPLE, separator=', '),
                ) if waiting else '',
                self.env._(
                    "%(count)s balance(s) that were here already got the "
                    "approver they have over there.",
                    count=totals['completed']) if totals['completed'] else '',
                self._approvers_not_here_note(totals['approvers_not_here']),
            ])),
        ))

    def _approve_as_there(self, allocation):
        """Approve a balance that is approved over there.

        :return: False when this system refuses; the reason is noted
        """
        try:
            with self.env.cr.savepoint():
                allocation.with_context(
                    **IMPORT_CONTEXT,
                    leave_skip_state_check=True,
                ).write({'state': 'validate'})
        except REFUSALS as exc:
            _logger.warning("Allocation %s stayed unapproved: %s",
                            allocation.id, exc, exc_info=True)
            self.b.note_refusal(allocation.employee_id.display_name, exc)
            return False
        return True

    def _approvers_not_here_note(self, count):
        if not count:
            return ''
        return self.env._(
            "%(count)s approval(s) were given over there by somebody who is "
            "not among the employees brought here. Those records came "
            "without that approver rather than with another name.",
            count=count)

    def _import_leaves(self):
        """Step 2c-3: hr.leave - the absences, in their real states."""
        start = time.time()
        model = 'hr.leave'
        source_fields = self.b._get_source_fields(model)
        target_fields = set(self.env[model]._fields.keys())

        fields_to_read = ['employee_id', 'holiday_status_id', 'state',
                          'date_from', 'date_to'] + [
            f for f in ('request_date_from', 'request_date_to',
                        'number_of_days', 'name', 'private_name')
            + LEAVE_APPROVERS
            if f in source_fields and f in target_fields] + [
            f for f in HOW_MUCH_OF_THE_DAY if f in source_fields]
        cursor_key = 'leaves:%s' % model
        source_records = self.b._read_all(
            model,
            [('state', 'in', list(LEAVE_STATES))]
            + self.b._scoped_domain('employee_id'),
            fields_to_read, cursor_key)
        imported = linked = skipped = over_balance = approvers_not_here = 0
        not_as_counted_there = 0
        prefix = model.replace('.', '_')

        for rec in source_records:
            # Belt over the domain: refused and draft ones are the other
            # system's noise and must not appear here even if a source hands
            # them over anyway.
            if rec.get('state') not in LEAVE_STATES:
                skipped += 1
                continue
            emp = self.b._map_m2o('hr.employee', rec.get('employee_id'))
            ltype = self.b._map_m2o('hr.leave.type', rec.get('holiday_status_id'))
            if not emp or not ltype:
                skipped += 1
                continue
            existing = self.b.find_by_external_id(model, rec['id'])
            if existing:
                self.b.link_existing(model, rec['id'], existing.id)
                linked += 1
                continue
            vals = {
                'employee_id': emp,
                'work_entry_type_id': ltype,
                'state': rec.get('state') or 'validate',
                'date_from': rec.get('date_from'),
                'date_to': rec.get('date_to'),
                **self._asked_as_here(
                    rec, self.env[model_here('hr.leave.type')].browse(ltype),
                    self.env['hr.employee'].sudo().browse(emp)),
            }
            for f in ('request_date_from', 'request_date_to',
                      'number_of_days', 'name', 'private_name'):
                if f in fields_to_read and rec.get(f) not in (None, False):
                    vals[f] = rec[f]
            approvers, missing = self._approvers(
                rec, fields_to_read, LEAVE_APPROVERS)
            vals.update(approvers)
            data = [{
                'xml_id': self.b._xml_id(prefix, rec['id']),
                'values': vals,
                'noupdate': True,
            }]
            let_through = (AsApprovedThere()
                           if vals['state'] in APPROVED_STATES else None)
            created = self.b._try_load_records_quiet_env(
                self._leave_env(model, as_approved_there=let_through), data)
            if created and let_through and let_through.refusals:
                over_balance += 1
            if created and let_through:
                not_as_counted_there += not self._as_counted_there(
                    created, rec, let_through)
            if created:
                self.b._set_target_id(model, rec['id'], created.id)
                imported += 1
                approvers_not_here += missing
            else:
                skipped += 1

        # The line is written again by every pass and speaks for all of them.
        totals = self.b.accumulate(
            cursor_key, not_as_counted_there=not_as_counted_there,
            approvers_not_here=approvers_not_here, over_balance=over_balance)
        not_accepted = totals.get('skipped', 0) + skipped
        notes = []
        if totals['not_as_counted_there']:
            notes.append(self.env._(
                "%(count)s approved absence(s) could not be given the days "
                "and hours they have on the other system and show what this "
                "system counts for them. Compare them by hand.",
                count=totals['not_as_counted_there']))
        if totals['approvers_not_here']:
            notes.append(self._approvers_not_here_note(totals['approvers_not_here']))
        if totals['over_balance']:
            notes.append(self.env._(
                "%(count)s absence(s) approved on the other system would not "
                "be accepted here as new requests - as a rule because they "
                "are more than the balance this system counts for the person. "
                "They were brought as they were approved; where it is the "
                "balance, it shows the difference as negative.",
                count=totals['over_balance']))
        if not_accepted:
            # The reasons underneath are this system's own words, and they read
            # as if the person were at fault ("X does not have a valid
            # allocation"). An absence still waiting for approval over there
            # is asked for again here under this system's rules, so the
            # operator needs to know it is about balances and that the
            # transfer will finish the job once they exist.
            notes.append(self.env._(
                "%(count)s absence(s) of the other system were not accepted "
                "here. Where the reason is a balance: an absence that was "
                "still waiting for approval needs a balance that covers it. "
                "Give those people the missing allocation, or - if that kind "
                "of leave never needed a balance over there - untick "
                "\"Requires allocation\" on it here. Then run the transfer "
                "again: it brings exactly the ones still missing.",
                count=not_accepted))
        note = ' '.join(notes)
        self.results.append(self.b.accumulated_result(
            cursor_key, model, len(source_records), imported, linked, skipped,
            duration=time.time() - start, error=note,
        ))
