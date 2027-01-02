# -*- coding: utf-8 -*-
import logging
import time
import xmlrpc.client
from dataclasses import dataclass, field
from datetime import timedelta
from functools import cached_property

from odoo import fields
from odoo.tools import SQL
from .base_importer import IMPORT_CONTEXT, NAMED_PEOPLE, REFUSALS
from .phase import PhaseImporter
from .vending_importer import VENDING_BROUGHT

_logger = logging.getLogger(__name__)


#: {link of an employee: what it points at}. Written once all people are here.
EMPLOYEE_LINKS = {
    'job_id': 'hr.job',
    'parent_id': 'hr.employee',
    'coach_id': 'hr.employee',
    'leave_manager_id': 'res.users',
}

#: Why and when a person left. Kept as a departure of theirs here
#: (hr.employee.departure), read through the person.
EMPLOYEE_DEPARTURE = ['departure_date', 'departure_reason_id', 'departure_description']

#: Odoo 14 keeps the reason as a choice (its hr/models/hr_employee.py,
#: departure_reason); since then the same three are records that ship with hr.
DEPARTURE_REASONS_OF_14 = {
    'fired': 'hr.departure_fired',
    'resigned': 'hr.departure_resigned',
    'retired': 'hr.departure_retired',
}

#: The groups that make an administrator. Never given by a transfer, on their
#: own or through a group that implies them: the administrator of one company
#: over there would become the administrator of every company here.
ADMIN_GROUPS = ('base.group_erp_manager', 'base.group_system')

#: The phrase a version of this module gave to every account it made. Kept only
#: to recognise it and take it away (_close_old_accounts); no account gets it.
OLD_COMMON_PASSWORD = 'ChangeMe123!'

#: How far the search for that phrase has got, and whom it found.
OLD_ACCOUNTS_CURSOR = 'people:accounts of earlier transfers'


@dataclass
class SourceGroups:
    """The groups of the users over there, by their id there."""

    #: {id there: the group here}, without the ones that make an administrator
    here: dict = field(default_factory=dict)
    #: those that make an administrator
    admin: set = field(default_factory=set)
    #: those this system does not have
    unmatched: set = field(default_factory=set)
    #: why they could not be read, when they could not
    problem: str = ''


class PeopleImporter(PhaseImporter):
    """Phase 2: People (res.partner, res.users, hr.job, hr.employee).

    Import order follows Odoo 19 auto-creation chain:
      res.partner → res.users (optional) → hr.employee
    The links between people come last, when everybody is here: a manager may
    be read long after the people they manage.
    """

    PHASE_ID = 'Phase 2'
    NAME = 'People'
    REQUIRES_SOURCE = ('hr_rfid',)
    REQUIRES_TARGET = ('hr.employee', 'res.partner')
    OPTION = 'import_people'
    WEIGHT = 15

    def run(self, wizard):
        """Execute Phase 2."""
        self._import_partners()
        # On their own: accounts or jobs the other system does not let us read
        # must not keep the people themselves away.
        self.steps(self._close_old_accounts)
        if self.b.options.get('import_users'):
            self.steps(self._import_users)
        self.steps(self._import_jobs)
        self._import_employees()
        if (self._employees_domain is None
                or self.b.read_is_finished('people:hr.employee')):
            # Departments first: a person's own manager has the last word.
            self.steps(self._place_employees, self._set_department_managers,
                       self._link_employees, self._bring_departures)
        return self.results

    def _contacts_this_tenant_uses(self, co_domain):
        """Ids of the contacts this tenant's cards and access groups refer to."""
        ids = set()
        for rec in self.b._search_read('hr.rfid.card', co_domain, ['contact_id']):
            if rec.get('contact_id'):
                ids.add(self.b._m2o_id(rec['contact_id']))
        rel = 'hr.rfid.access.group.contact.rel'
        if self.b._has_model(rel):
            for rec in self.b._search_read(
                    rel, self.b._scoped_domain('access_group_id'), ['contact_id']):
                if rec.get('contact_id'):
                    ids.add(self.b._m2o_id(rec['contact_id']))
        # The company the customers of a visitor service are written under.
        service = 'rfid.service'
        if (self.b.options.get('import_service') and self.b._has_model(service)
                and 'parent_id' in self.b._get_source_fields(service)):
            for rec in self.b._search_read(service, co_domain, ['parent_id']):
                ids.add(self.b._m2o_id(rec.get('parent_id')))
        ids.discard(False)
        return sorted(ids)

    def _import_partners(self):
        """Step 5: res.partner - scope depends on user choice."""
        start = time.time()
        model = 'res.partner'
        co_domain = self.b._company_domain()

        # Contacts that this tenant's access control actually USES: whoever
        # holds one of its cards, and whoever is a member of one of its access
        # groups. Their own company field is usually EMPTY - a contact in Odoo
        # is shared, not owned - so a scope built on company alone leaves them
        # behind. Measured moving an Odoo 14 tenant: all 11 card-holding
        # contacts had no company, so none of them arrived, their 23 group
        # memberships were dropped, and the card step then broke on the first
        # unresolvable owner and cost the tenant every one of its 400 cards.
        used_ids = self._contacts_this_tenant_uses(co_domain)

        if self.b.options.get('import_all_partners'):
            domain = list(co_domain)
            if used_ids:
                domain = ['|'] + domain + [('id', 'in', used_ids)]
        else:
            if not used_ids:
                self.results.append(self.b._make_result(
                    model, 0, 0, duration=time.time() - start,
                ))
                return
            domain = [('id', 'in', used_ids)]

        source_fields_info = self.b._get_source_fields(model)
        target_fields = set(self.env[model]._fields.keys())
        # Required fields
        fields_to_read = ['name', 'company_id', 'active']
        # Optional fields (company_name needed for name fallback)
        for f in ['email', 'phone', 'mobile', 'vat', 'street', 'street2',
                  'city', 'zip', 'country_id', 'company_type', 'is_company',
                  'parent_id', 'company_name', 'comment', 'type', 'tz',
                  'function', 'website', 'ref', 'lang', 'title']:
            if f in source_fields_info and f in target_fields:
                fields_to_read.append(f)
        if self.b.options.get('import_images') and 'image_1920' in source_fields_info:
            fields_to_read.append('image_1920')

        cursor_key = 'people:%s' % model
        source_records = self.b._read_all(model, domain, fields_to_read,
                                          cursor_key)
        imported = 0
        linked = 0
        prefix = model.replace('.', '_')

        for rec in source_records:
            target_company_id = self.b._map_company(rec.get('company_id'))

            # Идентичност САМО по source id (external ID). Текстът е втора
            # проверка на вече намерения запис, не ключ за търсене.
            existing = self.b.find_by_external_id(model, rec['id'], rec.get('name'))

            if existing:
                self.b.link_existing(model, rec['id'], existing.id)
                linked += 1
                continue

            # Name fallback: name → company_name → email → 'Partner #ID'
            partner_name = (
                rec.get('name')
                or rec.get('company_name')
                or rec.get('email')
                or f"Partner #{rec['id']}"
            )
            vals = {
                'name': partner_name,
                'active': rec.get('active', True),
            }
            if rec.get('company_name') and 'company_name' in target_fields:
                vals['company_name'] = rec['company_name']
            # Simple fields
            for f in ['email', 'phone', 'mobile', 'vat', 'street', 'street2',
                       'city', 'zip', 'company_type', 'is_company',
                       'comment', 'type', 'tz', 'function', 'website',
                       'ref', 'lang']:
                if rec.get(f) and f in target_fields:
                    val = rec[f]
                    # Map deprecated selection values
                    if f == 'type' and val == 'private':
                        val = 'other'
                    vals[f] = val

            # Written even when there is none: a contact in Odoo is usually
            # shared and carries NO company, and left out of the values the
            # field falls to this system's default company - so a contact
            # belonging to nobody arrived belonging to whichever company the
            # transfer was started from. Measured on the Odoo 14 tenant: its
            # 11 card-holding contacts all landed in "My Company", and the
            # final check then reported 19 of the tenant's cards as held by a
            # person of another company - correctly, because they were.
            vals['company_id'] = target_company_id or False

            # Държавата е справочник на самата платформа - съпоставя се по
            # СТАБИЛЕН ISO код през external ID-то на base (`base.bg`), не по
            # преводимо име и не по сурово id (id-тата на res.country не са
            # гарантирано еднакви между инсталации).
            if rec.get('country_id'):
                country = self._resolve_country(rec['country_id'])
                if country:
                    vals['country_id'] = country

            # Image
            if rec.get('image_1920'):
                vals['image_1920'] = rec['image_1920']

            data_list = [{
                'xml_id': self.b._xml_id(prefix, rec['id']),
                'values': vals,
                'noupdate': True,
            }]
            created = self.b._load_records(model, data_list)
            if created:
                self.b._set_target_id(model, rec['id'], created.id)
                imported += 1

        # Pass 2: parent_id - over the WHOLE scope, and only once the reading
        # has reached the end of it. A contact's parent is often a contact
        # with a higher id, so on a source read in slices it lands in a later
        # pass than its child; done per slice, every such link would be
        # dropped for good. Reading id + parent_id again is cheap next to
        # losing the company a person belongs to.
        if self.b.read_is_finished(cursor_key):
            self._link_partner_parents(model, domain)

        self.results.append(self.b.accumulated_result(
            cursor_key, model, len(source_records), imported, linked,
            duration=time.time() - start,
        ))

    def _link_partner_parents(self, model, domain):
        """Attach every imported contact to its parent contact."""
        pairs = self.b._search_read(model, domain, ['parent_id'])
        for rec in pairs:
            if not rec.get('parent_id'):
                continue
            target_id = self.b._get_target_id(model, rec['id']) \
                or self.b._resolve_from_imd(model, rec['id'])
            parent_target = self.b._map_m2o(model, rec['parent_id'])
            if not (target_id and parent_target):
                continue
            # Each write on its own so a cycle in the source cannot take the
            # rest of the links with it.
            try:
                with self.env.cr.savepoint():
                    self.env[model].browse(target_id).with_context(
                        **IMPORT_CONTEXT
                    ).write({'parent_id': parent_target})
            except Exception as e:
                _logger.warning(
                    "Cannot set parent_id on partner %s → %s: %s",
                    target_id, parent_target, e,
                )

    def _resolve_country(self, source_country):
        """ID на държавата в целта, по ISO код от external ID-то на източника.

        `res.country` е справочник на Odoo, не мигриран обект: и двете страни го
        носят с един и същ external ID (`base.bg`), който кодира ISO кода.
        Сравняване по `name` е превод-зависимо, а по сурово `id` - зависи от
        реда на инсталация.
        """
        source_id = self.b._m2o_id(source_country)
        if not hasattr(self, '_country_cache'):
            self._country_cache = {}
        if source_id in self._country_cache:
            return self._country_cache[source_id]
        result = False
        imd = self.b._search_read(
            'ir.model.data',
            [('model', '=', 'res.country'), ('res_id', '=', source_id)],
            ['module', 'name'],
        )
        if imd:
            rec = self.env.ref('%s.%s' % (imd[0]['module'], imd[0]['name']),
                               raise_if_not_found=False)
            if rec:
                result = rec.id
        if not result:
            _logger.warning("Държава %s от източника не се резолва по external ID "
                            "- оставя се празна", source_country)
        self._country_cache[source_id] = result
        return result

    def _import_users(self):
        """Step 6: res.users - optional, recognised by external ID only.

        A login that is taken here by somebody else is reported, not matched.
        """
        start = time.time()
        model = 'res.users'
        co_domain = self.b._company_domain()

        # Get users linked to employees in selected companies
        source_employees = self.b._search_read(
            'hr.employee', co_domain, ['user_id']
        )
        user_ids = list(set(
            self.b._m2o_id(e['user_id']) for e in source_employees
            if e.get('user_id')
        ))
        if not user_ids:
            self.results.append(self.b._make_result(
                model, 0, 0, duration=time.time() - start,
            ))
            return

        # The groups of a user are 'group_ids' since Odoo 19.
        groups_there = ('group_ids' if 'group_ids' in self.b._get_source_fields(model)
                        else 'groups_id')
        source_records = self.b._search_read(
            model,
            [('id', 'in', user_ids)],
            ['name', 'login', 'partner_id', groups_there, 'active', 'company_id',
             'share'],
        )
        for rec in source_records:
            rec['groups_id'] = rec.get(groups_there)
        imported = 0
        linked = 0
        skipped = 0
        taken_here = 0
        prefix = model.replace('.', '_')
        groups = self._groups_to_transfer(source_records)
        portal = self.env.ref('base.group_portal')
        #: logins of users who were here and have other rights than over there
        other_rights = []

        for rec in source_records:
            groups_here = self._groups_of(rec, groups)
            # Идентичност САМО по source id (external ID). Текстът е втора
            # проверка на вече намерения запис, не ключ за търсене.
            existing = self.b.find_by_external_id(model, rec['id'], rec.get('login'), 'login')
            if existing:
                self.b.link_existing(model, rec['id'], existing.id)
                linked += 1
                if (bool(rec.get('share')) != existing.share
                        or groups_here - existing.all_group_ids):
                    other_rights.append(rec['login'])
                continue

            # Няма външния идентификатор => НОВ потребител. Ако login-ът вече е зает в целта,
            # това е КОНФЛИКТ за докладване, не покана за сливане: login-ът е
            # credential, не идентичност. Най-честият случай е системният
            # потребител на източника (admin), закачен за служител - целта си
            # има свой и не бива да бъде пренаписан.
            clash = self.env[model].sudo().with_context(active_test=False).search(
                [('login', '=', rec['login'])], limit=1)
            if clash:
                skipped += 1
                taken_here += 1
                # Said in the protocol, with the name: the operator decides
                # by hand whose account it is, and has to know which one.
                self.b.note_skip_reason(self.env._(
                    "User \"%(login)s\" was not brought across: that login "
                    "already belongs to another user here. The two are not "
                    "merged by themselves - decide by hand whose account it "
                    "is; the employee came across without a user.",
                    login=rec['login']))
                _logger.warning(
                    "Потребител %s от източника не е внесен: login-ът вече е зает "
                    "от %s в целта, а външния идентификатор не сочи към него - изисква решение "
                    "на оператора, не автоматично сливане", rec['login'], clash.id)
                continue

            # res.users.company_id/company_ids both default to env.company.
            # Left to the default, a tenant's staff account is created inside
            # whichever company the operator happens to be in - an internal
            # user who can read THAT company and cannot see their own.
            target_company_id = self.b._map_company(rec.get('company_id'))
            if not target_company_id:
                skipped += 1
                continue

            # Create new user
            partner_target_id = self.b._map_m2o('res.partner', rec.get('partner_id'))
            vals = {
                'name': rec['name'],
                'login': rec['login'],
                'active': rec.get('active', True),
                'company_id': target_company_id,
                'company_ids': [(6, 0, [target_company_id])],
            }
            if partner_target_id:
                vals['partner_id'] = partner_target_id
            if rec.get('share'):
                # Left to the default they would become an internal user, with
                # more rights than they ever had.
                vals['group_ids'] = [(6, 0, portal.ids)]

            data_list = [{
                'xml_id': self.b._xml_id(prefix, rec['id']),
                'values': vals,
                'noupdate': True,
            }]
            try:
                with self.env.cr.savepoint():
                    # Without a password: nobody signs in with one until it is
                    # set here. One phrase for all would open the account of
                    # everybody whose login is known.
                    created = self.b._load_records(model, data_list)
                    # On top of what such a user gets here anyway.
                    created.with_context(**IMPORT_CONTEXT).write(
                        {'group_ids': [(4, group.id) for group in groups_here]})
                self.b._set_target_id(model, rec['id'], created.id)
                imported += 1
            except REFUSALS as e:
                skipped += 1
                self.b.note_refusal(rec['login'], e)
                _logger.warning("Failed to create user %s: %s", rec['login'], e,
                                exc_info=True)

        # A login taken here is a decision left to the operator, not a
        # transfer that fell through: when that is all that kept users back,
        # the line is partial and says who - never "look at the step before".
        only_logins_taken = taken_here and skipped == taken_here
        notes, groups_lost = self._what_users_still_need(source_records, groups)
        if other_rights:
            notes.append(self.env._(
                "%(count)s user(s) who were here already have other rights "
                "than over there, and theirs were not changed: %(who)s.",
                count=len(other_rights), who=self._first_people(other_rights)))
        self.results.append(self.b._make_result(
            model, len(source_records), imported, linked, skipped,
            duration=time.time() - start,
            status='partial' if only_logins_taken or groups_lost else 'done',
            error=' '.join(notes),
        ))

    def _first_people(self, names):
        return self.b.first_few(names, str, NAMED_PEOPLE, separator=', ')

    def _what_users_still_need(self, source_records, groups):
        """What an administrator here has to give the brought users by hand.

        Read from the users as they are now, not counted while creating them:
        this step runs again in every pass and in every later transfer, and
        the last line is the one people read.

        :return: ([sentences], whether some groups did not come)
        """
        here = {rec['id']: target for rec in source_records
                if (target := self.b._get_target_id('res.users', rec['id']))}
        parts = []
        if groups.problem:
            parts.append(self.env._(
                "The groups of the users could not be read from the other "
                "system, so the users came without them: %(problem)s",
                problem=groups.problem))
        self.env['res.users'].flush_model(['password'])
        self.env.cr.execute(SQL(
            "SELECT count(*) FROM res_users "
            "WHERE id = ANY(%s) AND COALESCE(password, '') = ''",
            list(here.values())))
        without_password = self.env.cr.fetchone()[0]
        if without_password:
            parts.append(self.env._(
                "%(count)s user(s) have no password here and cannot sign in "
                "with one until an administrator sets it or sends them the "
                "invitation.", count=without_password))
        brought = [rec for rec in source_records if rec['id'] in here]
        admins = sum(1 for rec in brought
                     if groups.admin.intersection(rec.get('groups_id') or []))
        if admins:
            parts.append(self.env._(
                "%(count)s user(s) had administrator rights over there. Those "
                "rights are never brought across: give them by hand to whoever "
                "needs them here.", count=admins))
        lost, who = set(), []
        for rec in brought:
            missing = self._groups_missing_here(rec, groups)
            if missing:
                lost |= missing
                who.append(rec['login'])
        if lost:
            parts.append(self.env._(
                "%(count)s group(s) of these users have no match here and were "
                "left out: %(groups)s. It concerns: %(who)s.",
                count=len(lost), groups=self._names_of_groups(lost),
                who=self._first_people(who)))
        return parts, bool(groups.problem or lost)

    @cached_property
    def _admin_groups(self):
        """The groups that make an administrator, as records."""
        return self.env['res.groups'].union(
            [self.env.ref(xml_id) for xml_id in ADMIN_GROUPS])

    def _groups_to_transfer(self, source_records):
        """The groups of the source users, matched by external ID.

        Nothing to match when the operator did not ask for the groups. When
        the other system does not let us read them the users come without
        groups, and the line says so.
        """
        ids = sorted({
            gid for rec in source_records for gid in rec.get('groups_id') or []})
        if not ids or not self.b.options.get('import_user_groups'):
            return SourceGroups()
        try:
            matched = self.b._shipped_on_both_sides('res.groups', ids)
        except xmlrpc.client.Fault as fault:
            _logger.warning("Could not read the groups of the users: %s", fault)
            return SourceGroups(problem=str(fault.faultString)[:160])
        here, admin = {}, set()
        for source_id, target_id in matched.items():
            group = self.env['res.groups'].browse(target_id)
            if group.all_implied_ids & self._admin_groups:
                admin.add(source_id)
            else:
                here[source_id] = group
        return SourceGroups(here, admin, set(ids) - set(matched))

    def _groups_of(self, rec, groups):
        """The groups here that a user of the other system is to have."""
        wanted = self.env['res.groups'].union([
            groups.here[gid] for gid in rec.get('groups_id') or []
            if gid in groups.here])
        return wanted - self._not_for_portal(wanted) if rec.get('share') else wanted

    def _not_for_portal(self, wanted):
        """Groups that make an internal user: a portal one cannot hold them."""
        internal = self.env.ref('base.group_user')
        return wanted.filtered(lambda group: internal in group.all_implied_ids)

    def _groups_missing_here(self, rec, groups):
        """The groups over there that this user does not get here, by id there."""
        return {
            gid for gid in rec.get('groups_id') or []
            if gid in groups.unmatched or (
                rec.get('share') and gid in groups.here
                and self._not_for_portal(groups.here[gid]))}

    def _names_of_groups(self, source_ids):
        """How the other system calls its groups; their numbers if it won't say."""
        try:
            names = {rec['id']: rec['name'] for rec in self.b._search_read(
                'res.groups', [('id', 'in', sorted(source_ids))], ['name'])}
        except xmlrpc.client.Fault as fault:
            _logger.warning("Could not read the names of the groups: %s", fault)
            names = {}
        return self._first_people([
            names.get(gid) or self.env._("№%(num)s", num=gid)
            for gid in sorted(source_ids)])

    def _close_old_accounts(self):
        """The accounts earlier transfers made with one password for all.

        A version of this module gave every account it made the same phrase,
        and whoever knows a login and that phrase can sign in. Where it is
        still in place it is removed; the account stays, and a password chosen
        here is not touched. Runs whether or not users are transferred this
        time, a few accounts a pass: checking one password is slow on purpose.

        An account brought by a transfer that is an administrator here is
        named. The rights are not taken: it may be the only one there is.
        """
        start = time.time()
        Users = self.env['res.users'].sudo().with_context(active_test=False)
        totals = self.b.step_totals.setdefault(OLD_ACCOUNTS_CURSOR, {})
        brought = self._accounts_brought()
        if not self.b.read_is_finished(OLD_ACCOUNTS_CURSOR):
            Users.flush_model(['password'])
            self.env.cr.execute(SQL(
                "SELECT id, login, password FROM res_users WHERE id = ANY(%s) "
                "AND id > %s AND COALESCE(password, '') != '' ORDER BY id",
                brought.ids, self.b.read_cursors.get(OLD_ACCOUNTS_CURSOR, 0)))
            context = Users._crypt_context()
            for user_id, login, stored in self.env.cr.fetchall():
                if context.identify(stored) and context.verify(OLD_COMMON_PASSWORD, stored):
                    self.env.cr.execute(SQL(
                        "UPDATE res_users SET password = NULL WHERE id = %s", user_id))
                    Users.browse(user_id).invalidate_recordset(['password'])
                    # Whoever is signed in with it is signed out.
                    self.env.transaction.invalidate_ormcache()
                    totals['closed'] = [*totals.get('closed', ()), login]
                self.b.read_cursors[OLD_ACCOUNTS_CURSOR] = user_id
                if self.b.time_is_up and self.b.time_is_up():
                    self.b.stopped_early = True
                    break
            else:
                self.b.read_cursors[OLD_ACCOUNTS_CURSOR] = self.b.CURSOR_FINISHED
        admins = brought.filtered(lambda user: user.all_group_ids & self._admin_groups)
        closed = totals.get('closed', [])
        parts = []
        if closed:
            parts.append(self.env._(
                "%(count)s account(s) of an earlier transfer still had the "
                "password that was the same for all of them. It was removed: "
                "%(who)s. Send them an invitation, so that each chooses "
                "their own.", count=len(closed), who=self._first_people(closed)))
        if admins:
            parts.append(self.env._(
                "%(count)s account(s) brought from the other system have "
                "administrator rights here: %(who)s. Take the rights from "
                "whoever should not have them.", count=len(admins),
                who=self._first_people(admins.mapped('login'))))
        if parts:
            named = len(set(closed) | set(admins.mapped('login')))
            self.results.append(self.b._make_result(
                'res.users (brought earlier)', named, 0, named,
                duration=time.time() - start, error=' '.join(parts)))

    def _accounts_brought(self):
        """The accounts here that came from the other system, archived too."""
        return self.env['res.users'].sudo().with_context(active_test=False).browse(
            sorted(self.b.ids_brought_over('res.users'))).exists()

    def _import_jobs(self):
        """hr.job - the positions of the companies in scope."""
        start = time.time()
        model = 'hr.job'
        if not self.b._has_model(model):
            return
        fields_to_read = self.b._readable_fields(
            model, ['name', 'company_id', 'department_id', 'description', 'active'])
        source_records = self.b._search_read(
            model, self.b._company_domain(), fields_to_read)
        imported = linked = skipped = kept_here = 0
        Job = self.env[model].with_context(active_test=False)
        for rec in source_records:
            company_id = self.b._map_company(rec['company_id'])
            existing = self.b.find_by_external_id(model, rec['id'], rec['name'])
            if existing:
                self.b.link_existing(model, rec['id'], existing.id)
                linked += 1
                continue
            department_id = self.b.linked_here('hr.department', rec.get('department_id'))
            twins = Job.search([
                ('name', '=', rec['name']), ('company_id', '=', company_id),
                ('department_id', '=', department_id)])
            if self.b.made_here(model, 'id', twins.ids):
                # Two jobs of one name are not proof of one job, and the
                # database refuses a second one in the same department.
                skipped += 1
                kept_here += 1
                self.b.note_skip_reason(self.env._(
                    "The job \"%(name)s\" was not brought across: this system "
                    "already keeps a job with that name in the same department. "
                    "People come without it - choose their job by hand.",
                    name=rec['name']))
                continue
            created = self.b._try_load_records(model, [{
                'xml_id': self.b._xml_id('hr_job', rec['id']),
                'values': {
                    'name': rec['name'],
                    'company_id': company_id,
                    'department_id': department_id,
                    'description': rec.get('description') or False,
                    'active': rec.get('active', True),
                    # Left out, whoever runs the transfer would be the
                    # recruiter of every job.
                    'recruiter_id': False,
                },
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
            status='partial' if kept_here and skipped == kept_here else 'done',
        ))

    def _here_by_source_id(self, model, records):
        """[(source record, record here)] of those that are here."""
        self.b.prefetch_external_ids(model, [
            rec['id'] for rec in records
            if not self.b._get_target_id(model, rec['id'])])
        pairs = [(rec, target) for rec in records
                 if (target := self.b._get_target_id(model, rec['id']))]
        # Browsed together, so their values are read in one query.
        targets = self.env[model].browse([target for _rec, target in pairs])
        return list(zip([rec for rec, _target in pairs], targets, strict=True))

    def _write_links(self, record, vals):
        """One record's links, on their own: a refusal costs only them."""
        return self._accepted(record, vals, record.with_context(
            **IMPORT_CONTEXT, rfid_import_keep_managers=True).write)

    def _accepted(self, record, vals, write):
        """Whether this system took the values; why not is noted for the protocol."""
        try:
            with self.env.cr.savepoint():
                write(vals)
            return True
        except REFUSALS as exc:
            _logger.warning("Values %s refused on %s: %s", vals, record, exc,
                            exc_info=True)
            self.b.note_refusal(record.display_name, exc)
            return False

    def _describe_departure(self, employee, vals):
        """Write down that somebody who has left here too has left, and when.

        As a departure that is over: with a day it was applied, or core's job
        would apply it now - archive the person's user and delete what came
        after (hr_employee_departure.py, _cron_apply_departure).

        Core takes a departure only after the person's first version
        (_check_departure_validity), and the versions of who came with a
        transfer begin on the day of the transfer. So theirs is written for
        the day after it and then given its own day. Somebody with a contract
        here is left to core's answer: their contract would end on that day.

        :return: False when this system refuses; the reason is noted
        """
        if not (vals.get('departure_date') and vals.get('departure_reason_id')):
            self.b.note_refusal(employee.display_name, self.env._(
                'the leaving is kept here only with both its day and its '
                'reason - enter it by hand'))
            return False
        day = fields.Date.to_date(vals['departure_date'])
        vals = {
            **vals,
            'employee_id': employee.id,
            'dismissal_date': day,
            'departure_date': day,
            'action_date': day + timedelta(days=1),
            'apply_date': day,
        }
        versions = employee.version_ids
        begins = min(versions.mapped('date_version'), default=day)

        def write(values):
            accepted = values
            if begins >= day and not any(versions.mapped('contract_date_start')):
                accepted = {**values, 'departure_date': begins + timedelta(days=1)}
            departure = self.env['hr.employee.departure'].with_context(
                **IMPORT_CONTEXT, active_test=False).create(accepted)
            departure.write({field: values[field]
                             for field in ('departure_date', 'action_date')})

        return self._accepted(employee, vals, write)

    def _place_employees(self):
        """The user and the department of everybody who has none here.

        Before the managers: Odoo looks at a manager's user. A person who came
        with a transfer without users gets the user from a later one.
        """
        start = time.time()
        model = 'hr.employee'
        names = self.b._readable_fields(model, ['user_id', 'department_id'])
        domain = self._employees_domain
        if not names or domain is None:
            return
        records = [rec for rec in self.b._search_read(model, domain, names)
                   if any(rec.get(f) for f in names)]
        filled = kept = skipped = refused = users_not_asked = 0
        without_user = []
        pairs = self._here_by_source_id(model, records)
        for rec, employee in pairs:
            done = []
            lost = False
            if rec.get('department_id') and not employee.department_id:
                department_id = self.b.linked_here('hr.department', rec['department_id'])
                if department_id:
                    # On the record of the person's work, past the access
                    # control: there a new department gives and takes access,
                    # and who may open what comes from the other system.
                    done.append(self._write_links(
                        employee.version_id, {'department_id': department_id}))
                lost = not department_id
            if rec.get('user_id') and not employee.user_id:
                user_id = self._find_user(rec['user_id'])
                if user_id and user_id not in self._claimed_users:
                    written = self._write_links(employee, {
                        'user_id': user_id,
                        # Odoo takes these from the contact of the user.
                        **{f: employee[f] for f in ('work_email', 'work_phone')
                           if employee[f]}})
                    done.append(written)
                    if written:
                        self._claimed_users.add(user_id)
                elif user_id is False and not self.b.options.get('import_users'):
                    users_not_asked += 1
                else:
                    without_user.append(employee.display_name)
                    lost = True
            refused += done.count(False)
            if any(done):
                filled += 1
            elif lost or done:
                skipped += 1
            else:
                kept += 1
        notes = []
        if without_user:
            notes.append(self.env._(
                "%(count)s person(s) stay without a user, because the one they "
                "have over there did not come across or is already the user of "
                "somebody else here: %(who)s. Choose their user by hand.",
                count=len(without_user), who=self._first_people(without_user)))
        if users_not_asked:
            notes.append(self.env._(
                "%(count)s person(s) have a user over there and none here, "
                "because \"Create users\" was not ticked.",
                count=users_not_asked))
        self.results.append(self.b._make_result(
            'hr.employee (user, department)', len(records), filled, kept,
            skipped + self._note_not_here(model, records, pairs),
            duration=time.time() - start,
            status='partial' if refused or without_user else 'done',
            error=' '.join(notes),
        ))

    def _note_not_here(self, model, records, pairs):
        """Records of the other system a step had to pass over, as reasons.

        :return: how many they are
        """
        here = {rec['id'] for rec, _record in pairs}
        missing = [rec['id'] for rec in records if rec['id'] not in here]
        for source_id in missing:
            self.b.note_skip(model, source_id)
        return len(missing)

    def _set_department_managers(self):
        """The manager of every department that has none here."""
        start = time.time()
        model = 'hr.department'
        if not self.b._readable_fields(model, ['manager_id']):
            return
        records = [rec for rec in self.b._search_read(
            model, self.b._company_domain(), ['manager_id']) if rec.get('manager_id')]
        filled = kept = skipped = 0
        pairs = self._here_by_source_id(model, records)
        for rec, department in pairs:
            if department.manager_id:
                kept += 1
                continue
            manager_id = self.b.linked_here('hr.employee', rec['manager_id'])
            if manager_id and self._write_links(department, {'manager_id': manager_id}):
                filled += 1
            else:
                skipped += 1
        self.results.append(self.b._make_result(
            'hr.department (manager)', len(records), filled, kept,
            skipped + self._note_not_here(model, records, pairs),
            duration=time.time() - start,
        ))

    def _link_employees(self):
        """Job, manager, coach and approver of everybody - what is empty here.

        The three people are written together: given the manager alone, Odoo
        makes the manager coach and approver too, and that is a guess where the
        other system says nobody (hr/models/hr_employee.py _compute_coach,
        hr_holidays/models/hr_employee.py write).
        """
        start = time.time()
        model = 'hr.employee'
        names = self.b._readable_fields(model, [
            f for f in EMPLOYEE_LINKS if f in self.env[model]._fields])
        domain = self._employees_domain
        if not names or domain is None:
            return
        records = [rec for rec in self.b._search_read(model, domain, names)
                   if any(rec.get(f) for f in names)]
        filled = kept = skipped = refused = users_not_asked = 0
        pairs = self._here_by_source_id(model, records)
        for rec, employee in pairs:
            empty = [f for f in names if rec.get(f) and not employee[f]]
            if ('leave_manager_id' in empty and not self.b.options.get('import_users')
                    and self._find_user(rec['leave_manager_id']) is False):
                # Nobody asked for the users, so this one is not a loss.
                users_not_asked += 1
                empty.remove('leave_manager_id')
            if not empty:
                kept += 1
                continue
            vals = {f: target for f in empty
                    if (target := self.b.linked_here(EMPLOYEE_LINKS[f], rec[f]))}
            writes = []
            job_id = vals.pop('job_id', False)
            if job_id:
                # A new job rewrites the title; the one that came stays.
                title = ({'job_title': employee.job_title}
                         if employee.job_title else {})
                writes.append({'job_id': job_id, **title})
            if vals:
                for f in ('coach_id', 'leave_manager_id'):
                    if f in employee._fields:
                        vals.setdefault(f, employee[f].id)
                writes.append(vals)
            done = [self._write_links(employee, links) for links in writes]
            refused += done.count(False)
            if any(done):
                filled += 1
            else:
                skipped += 1
        self.results.append(self.b._make_result(
            'hr.employee (job, manager, coach, approver)', len(records), filled,
            kept, skipped + self._note_not_here(model, records, pairs),
            duration=time.time() - start,
            status='partial' if refused else 'done',
            error=self.env._(
                "%(count)s person(s) have an approver over there who has no "
                "user here, because \"Create users\" was not ticked.",
                count=users_not_asked) if users_not_asked else '',
        ))

    def _bring_departures(self):
        """Why and when somebody left - who has left here too, and has none."""
        start = time.time()
        model = 'hr.employee'
        names = self.b._readable_fields(
            model, [*EMPLOYEE_DEPARTURE, 'departure_reason'])
        domain = self._employees_domain
        if not names or domain is None:
            return
        records = [rec for rec in self.b._search_read(
            model, [*domain, ('active', '=', False)], names)
            if any(rec.get(f) for f in names)]
        reasons = self._departure_reasons(records)
        filled = kept = skipped = 0
        pairs = self._here_by_source_id(model, records)
        for rec, employee in pairs:
            # Back at work here, or their leaving was described here.
            if employee.active or any(employee[f] for f in EMPLOYEE_DEPARTURE):
                kept += 1
                continue
            vals = {f: rec[f] for f in ('departure_date', 'departure_description')
                    if rec.get(f)}
            if rec.get('departure_reason_id'):
                reason = self.b._m2o_id(rec['departure_reason_id'])
                vals['departure_reason_id'] = reasons.get(reason, False)
                if not vals['departure_reason_id']:
                    self.b.note_lost_link('hr.departure.reason', reason)
            elif rec.get('departure_reason'):
                vals['departure_reason_id'] = self._departure_reason_of_14(
                    employee, rec['departure_reason'])
            if self._describe_departure(employee, vals):
                filled += 1
            else:
                skipped += 1
        self.results.append(self.b._make_result(
            'hr.employee (departure)', len(records), filled, kept,
            skipped + self._note_not_here(model, records, pairs),
            duration=time.time() - start,
        ))

    def _departure_reason_of_14(self, employee, choice):
        xml_id = DEPARTURE_REASONS_OF_14.get(choice)
        reason = xml_id and self.env.ref(xml_id, raise_if_not_found=False)
        if not reason:
            self.b.note_refusal(employee.display_name, self.env._(
                'the reason for leaving "%(reason)s" is not known here',
                reason=choice))
        return reason.id if reason else False

    def _departure_reasons(self, records):
        """{reason there: reason here}; the ones somebody added are made here."""
        model = 'hr.departure.reason'
        asked = {self.b._m2o_id(rec['departure_reason_id'])
                 for rec in records if rec.get('departure_reason_id')}
        # Not known for sure which of them ship with hr: the step gives up, or
        # a second "Fired" would be made for everybody here.
        here = dict(self.b._shipped_on_both_sides(model, asked))
        missing = sorted(asked - set(here))
        added = self.b._search_read(
            model, [('id', 'in', missing)], ['name']) if missing else []
        for reason in added:
            known = self.b.find_by_external_id(model, reason['id'])
            here[reason['id']] = (known or self.b._load_records(model, [{
                'xml_id': self.b._xml_id(model.replace('.', '_'), reason['id']),
                'values': {'name': reason['name'], 'country_id': False},
                'noupdate': True,
            }])).id
        return here

    def _find_user(self, source_val):
        """The user here, None when left out by choice, False when not here."""
        return self.b._find_target('res.users', self.b._m2o_id(source_val))

    @cached_property
    def _claimed_users(self):
        """Users who already are somebody here: one user, one person.

        Odoo 19 refuses a second person for a user; the older ones do not, and
        an administrator there is often the user of several.
        """
        return set(self.env['hr.employee'].sudo().with_context(
            active_test=False).search([('user_id', '!=', False)]).mapped('user_id').ids)

    @cached_property
    def _employees_domain(self):
        """Which employees of the other system come, or None when nobody does."""
        co_domain = self.b._company_domain()
        if self.b.options.get('import_all_employees'):
            return co_domain
        # Only employees with RFID cards
        emp_ids = sorted({
            self.b._m2o_id(rec['employee_id'])
            for rec in self.b._search_read('hr.rfid.card', co_domain, ['employee_id'])
            if rec.get('employee_id')
        })
        return [('id', 'in', emp_ids)] if emp_ids else None

    def _import_employees(self):
        """Step 7: hr.employee - scope depends on user choice."""
        start = time.time()
        model = 'hr.employee'
        domain = self._employees_domain
        if domain is None:
            self.results.append(self.b._make_result(
                model, 0, 0, duration=time.time() - start,
            ))
            return
        source_fields_info = self.b._get_source_fields(model)
        target_fields = set(self.env[model]._fields.keys())

        # Required fields
        fields_to_read = ['name', 'company_id', 'active']
        # Optional fields
        for f in ['department_id', 'user_id', 'job_title',
                  'work_phone', 'work_email', 'barcode', 'pin',
                  'hr_rfid_pin_code', 'hr_rfid_access_group_ids',
                  'mobile_phone', 'certificate', 'birthday',
                  'emergency_contact', 'emergency_phone',
                  'gender', 'marital', 'identification_id', 'passport_id',
                  'country_of_birth', 'place_of_birth']:
            if f in source_fields_info and f in target_fields:
                fields_to_read.append(f)
        if self.b.options.get('import_images') and 'image_1920' in source_fields_info:
            fields_to_read.append('image_1920')

        cursor_key = 'people:%s' % model
        source_records = self.b._read_all(model, domain, fields_to_read,
                                          cursor_key)
        imported = 0
        linked = 0
        skipped = 0
        prefix = model.replace('.', '_')

        for rec in source_records:
            target_company_id = self.b._map_company(rec.get('company_id'))
            if not target_company_id:
                skipped += 1
                continue

            # Идентичност САМО по source id. Съпоставянето по име сля
            # съименници: от 1059 души на един клиент в целта влязоха 1022
            # (точно броят различни имена), заедно с картите и събитията им.
            existing = self.b.find_by_external_id(model, rec['id'], rec.get('name'))

            if existing:
                self.b.link_existing(model, rec['id'], existing.id)
                linked += 1
                continue

            vals = {
                'name': rec['name'],
                'company_id': target_company_id,
                'active': rec.get('active', True),
            }

            # Department
            if rec.get('department_id'):
                dept_target = self.b._map_m2o('hr.department', rec['department_id'])
                if dept_target:
                    vals['department_id'] = dept_target

            # User. v19 налага UNIQUE(user_id) на hr.employee, а източникът
            # НЕ го налага - admin (uid 2) виси на служители в две различни
            # фирми. Взимаме връзката само ако потребителят е свободен; иначе
            # служителят се внася без нея, вместо цялата фаза да падне.
            # Който остане без потребител, се назовава в _place_employees.
            user_target = self._find_user(rec.get('user_id'))
            if user_target and user_target not in self._claimed_users:
                vals['user_id'] = user_target
                self._claimed_users.add(user_target)

            # Simple fields
            for f in ['job_title', 'work_phone', 'work_email', 'barcode', 'pin',
                       'mobile_phone', 'certificate', 'birthday',
                       'emergency_contact', 'emergency_phone',
                       'gender', 'marital', 'identification_id', 'passport_id',
                       'place_of_birth']:
                if rec.get(f) and f in target_fields:
                    vals[f] = rec[f]

            # RFID pin code
            if rec.get('hr_rfid_pin_code') and 'hr_rfid_pin_code' in target_fields:
                vals['hr_rfid_pin_code'] = rec['hr_rfid_pin_code']

            # Image
            if rec.get('image_1920'):
                vals['image_1920'] = rec['image_1920']

            data_list = [{
                'xml_id': self.b._xml_id(prefix, rec['id']),
                'values': vals,
                'noupdate': True,
            }]
            # no_hardware_commands prevents auto add_acc_gr in Employee.create()
            created = self.b._load_records(model, data_list)
            if created:
                # Their vending has not come yet; that step says when it has.
                self.b.brought(VENDING_BROUGHT)[str(rec['id'])] = None
                self.b._set_target_id(model, rec['id'], created.id)
                imported += 1

        self.results.append(self.b.accumulated_result(
            cursor_key, model, len(source_records), imported, linked, skipped,
            duration=time.time() - start,
        ))
