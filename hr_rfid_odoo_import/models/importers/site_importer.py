# -*- coding: utf-8 -*-
"""Sites - the tree of physical locations and what hangs off it.

``make_access_group`` shapes both phases. With it on the site has an access
group of its own (``made_by_site_id``), which follows the doors of the site and
of every site below it: a door put on a site, a site put under another one and
the option itself all change the doors of people. A transfer gives nobody a
door they did not have, so:

* the option stays off until the groups and the doors of the source are here;
* every such change is tried first and undone when a group of a site would open
  other doors after it (SitePhase._try); the protocol names it instead.

What a transfer once gave - the site of a record, the option of a site - it
remembers (BaseImporter.brought), and does not give again to what a person took
it away from here.
"""
import logging
import time
from dataclasses import dataclass, field

from odoo.exceptions import AccessError, UserError

from .base_importer import (
    IMPORT_CONTEXT,
    OWN_GROUP,
    REFUSALS,
    SITE_OF,
    BaseImporter,
)
from .phase import PhaseImporter

_logger = logging.getLogger(__name__)

SITE = 'hr.rfid.site'
DOOR = 'hr.rfid.door'
GROUP = 'hr.rfid.access.group'

#: The protocol lines earlier transfers are asked by (may_have_been_brought).
EQUIPMENT_LINE = 'hr.rfid.site (equipment)'
OWN_GROUP_LINE = 'hr.rfid.site (own group)'


class _DoorsWouldChange(Exception):
    """The groups of sites whose doors a change moved; undoes the change."""

    def __init__(self, groups):
        super().__init__()
        self.groups = groups


@dataclass
class Linked:
    """What became of the site links of one protocol line."""

    given: int = 0
    #: had that site already
    same: int = 0
    #: has another one, or none, by a decision made here
    decided: int = 0
    no_equipment: int = 0
    no_site: int = 0
    #: doors to look at again when the rights to all doors are here
    waiting: int = 0
    #: [(door, its site, why it was not put there)]
    held: list = field(default_factory=list)

    @property
    def total(self):
        return (self.given + self.same + self.decided + self.no_equipment
                + self.no_site + len(self.held))


class SitePhase(PhaseImporter):
    """What both phases of the sites need: careful changes and careful links."""

    REQUIRES_SOURCE = ('hr_rfid_site_manager',)
    OPTION = 'import_sites'

    def _try(self, sites, change, groups=None):
        """Make a change of the sites, unless people get or lose a door by it.

        :param sites: the sites it concerns; the groups of the sites above
                      them follow it as well
        :param change: function that makes the change
        :param groups: access groups that are about to become groups of a site
        :return: '' when it was made; otherwise why not, and nothing changed
        """
        above = self.env[SITE].sudo().with_context(active_test=False).search(
            [('id', 'parent_of', sites.ids)])
        watched = above._own_access_groups()
        if groups:
            watched |= groups.sudo()
        doors = self._doors_by_group(watched)
        try:
            with self.env.cr.savepoint():
                change()
                now = self._doors_by_group(watched)
                moved = watched.filtered(lambda group: now[group.id] != doors[group.id])
                if moved:
                    raise _DoorsWouldChange(moved)
        except _DoorsWouldChange as exc:
            return self.env._(
                "it would change which doors the access group %(groups)s opens",
                groups=', '.join('"%s"' % name for name in exc.groups.mapped('name')))
        except REFUSALS as exc:
            _logger.warning("Sites %s: the change was refused: %s",
                            sites.ids, exc, exc_info=True)
            return str(exc).split('\n')[0][:200]
        return ''

    def _doors_by_group(self, groups):
        """{id of an access group: the ids of its doors}, as the database has them."""
        doors = {group_id: set() for group_id in groups.ids}
        for group, door in self.env['hr.rfid.access.group.door.rel'].sudo()._read_group(
                [('access_group_id', 'in', groups.ids)], ['access_group_id', 'door_id']):
            doors[group.id].add(door.id)
        return doors

    def _give_sites(self, model, records, linked, last_look=False):
        """Put the records on their site, where nobody has decided otherwise.

        Only what is on no site here and was never put on one by a transfer.

        :param records: [{'id', 'site_id'}] of the other system
        :param linked: the Linked to count in
        :param last_look: the rights to the doors are here; a door that is
                          not, or that would open for more people on its site,
                          is told about and no longer waits
        """
        memory = self.b.brought(SITE_OF % model)
        before = self.b.brought_before(SITE_OF % model)
        maybe = self.b.may_have_been_brought(
            model, [rec['id'] for rec in records], EQUIPMENT_LINE)
        Model = self.env[model].with_context(active_test=False, **IMPORT_CONTEXT)
        for rec in records:
            key = str(rec['id'])
            site_id = self.b._find_target(SITE, self.b._m2o_id(rec['site_id']))
            if not site_id:
                # Said by the first look.
                linked.no_site += not last_look
                continue
            here = Model.browse(
                self.b._find_target(model, rec['id']) or []).exists()
            if not here:
                # The groups come after the sites and bring their site along
                # (AccessImporter); a door may come with the cameras.
                if model == DOOR and not last_look:
                    linked.waiting += 1
                elif model != GROUP:
                    linked.no_equipment += 1
                continue

            known = before[key] == here.id if key in before else rec['id'] in maybe
            if here.site_id or known:
                if here.site_id.id == site_id:
                    linked.same += 1
                else:
                    linked.decided += 1
                memory[key] = here.id
                continue

            site = self.env[SITE].browse(site_id)
            if model == DOOR:
                problem = self._try(site, lambda door=here, site=site: door.write(
                    {'site_id': site.id}))
                if problem:
                    if last_look:
                        linked.held.append((here, site, problem))
                    else:
                        linked.waiting += 1
                    continue
            else:
                here.write({'site_id': site_id})
            memory[key] = here.id
            linked.given += 1

    def _linked_result(self, label, linked, start):
        """The protocol line of _give_sites."""
        notes = []
        if linked.no_equipment or linked.no_site:
            notes.append(self.env._(
                "%(equipment)s piece(s) of equipment had not arrived yet and "
                "%(sites)s pointed at a site that is not here.",
                equipment=linked.no_equipment, sites=linked.no_site))
        if linked.decided:
            notes.append(self.env._(
                "%(count)s piece(s) of equipment or access group(s) are not on "
                "the site they have in the other system, by a decision made in "
                "this system, and stay as they are.", count=linked.decided))
        if linked.held:
            notes.append(self.env._(
                "These doors came across but were not put on their site: "
                "%(doors)s. Put each one on its site by hand when the people "
                "of the named access group may open it.",
                doors='; '.join(
                    self.env._("%(door)s on %(site)s (%(why)s)", door=door.name,
                               site=site.complete_name, why=why)
                    for door, site, why in linked.held)))
        return self.b._make_result(
            label, linked.total, linked.given, linked.same,
            skipped_count=linked.no_equipment + linked.no_site + len(linked.held),
            duration=time.time() - start, error=' '.join(notes),
            status='partial' if linked.held else 'done',
            decided_count=linked.decided)


class SiteImporter(SitePhase):
    """Phase 3c: sites, then the hardware and people that point at them."""

    PHASE_ID = 'Phase 3c'
    NAME = 'Sites'
    REQUIRES_TARGET = (SITE, ('res.partner', 'site_ids'))
    WEIGHT = 4

    SITE_FIELDS = ('name', 'active', 'color', 'state')

    #: Models that carry a site_id and are imported by other phases. Their
    #: site link is filled in a second pass, once the sites exist. The groups
    #: are here only when an earlier transfer brought them.
    SITE_LINKED_MODELS = (
        'hr.rfid.webstack', 'hr.rfid.ctrl', DOOR, GROUP,
        'hr.rfid.ctrl.alarm.group',
    )

    def run(self, wizard):
        self._check_operator_may_write_sites()
        self._import_sites()
        self._link_sites_to_hardware()
        self._link_sites_to_partners()
        return self.results

    # ── Pre-flight ────────────────────────────────────────────

    def _check_operator_may_write_sites(self):
        """Fail with an explanation rather than an access traceback.

        Sites are granted to one group only. Running this with sudo() would
        quietly step around that, and a data transfer is the last place that
        should decide to ignore who is allowed to do what.
        """
        try:
            self.env[SITE].check_access('create')
        except AccessError as exc:
            raise UserError(self.env._(
                "You are not allowed to create sites here, so the sites and "
                "everything attached to them cannot be brought across. Ask an "
                "administrator for the rights to manage sites, then run the "
                "transfer again."
            )) from exc

    # ── Sites ─────────────────────────────────────────────────

    @staticmethod
    def _parent_first(records):
        """Sites ordered so that a parent always precedes its children.

        The tree is built downwards, so that parent_id is there at creation.
        """
        by_id = {r['id']: r for r in records}
        ordered, placed = [], set()

        def place(rec):
            if rec['id'] in placed:
                return
            parent_id = BaseImporter._m2o_id(rec.get('parent_id'))
            if parent_id and parent_id in by_id and parent_id not in placed:
                place(by_id[parent_id])
            placed.add(rec['id'])
            ordered.append(rec)

        for rec in records:
            place(rec)
        return ordered

    def _import_sites(self):
        start = time.time()
        source_fields = self.b._get_source_fields(SITE)
        target_fields = self.b._target_columns(SITE)
        wanted = [f for f in self.SITE_FIELDS
                  if f in source_fields and f in target_fields]

        source_records = self.b._search_read(
            SITE, self.b._company_domain(), ['company_id', 'parent_id'] + wanted)

        imported = linked = skipped = 0
        held = {}
        for rec in self._parent_first(source_records):
            target_company_id = self.b._map_company(rec.get('company_id'))
            if not target_company_id:
                skipped += 1
                continue
            existing = self.b.find_by_external_id(SITE, rec['id'], rec.get('name'))
            if existing:
                self.b.link_existing(SITE, rec['id'], existing.id)
                linked += 1
                continue
            parent = self.b._m2o_id(rec.get('parent_id'))
            if parent in held:
                # On its own it would come without what it is a part of.
                held[rec['id']] = (rec['name'], held[parent][1])
                continue

            vals = {f: rec.get(f) for f in wanted if rec.get(f) not in (None, False)}
            vals['company_id'] = target_company_id
            if 'active' in wanted:
                vals['active'] = bool(rec.get('active'))
            vals['parent_id'] = self.b._map_m2o(SITE, rec.get('parent_id'))
            # Always False at creation: SiteGroupImporter turns it on when the
            # group and the doors of the site are here.
            vals['make_access_group'] = False
            problem = self._create_site(rec['id'], vals)
            if problem:
                held[rec['id']] = (rec['name'], problem)
            else:
                imported += 1

        note = ''
        if held:
            note = self.env._(
                "These sites were not created: %(sites)s. Where an access group "
                "is named, give it the same doors as its site; then run the "
                "transfer again.",
                sites='; '.join(
                    self.env._("%(site)s (%(why)s)", site=name, why=why)
                    for name, why in held.values()))
        self.results.append(self.b._make_result(
            SITE, len(source_records), imported, linked, skipped + len(held),
            duration=time.time() - start, error=note,
            status='partial' if held else 'done',
        ))

    def _create_site(self, source_id, vals):
        """:return: why the site was not created, '' when it was"""
        created = []
        problem = self._try(
            self.env[SITE].browse(vals['parent_id'] or []),
            # One at a time: the external ID of each is needed for its children.
            lambda: created.append(self.b._load_records(SITE, [{
                'xml_id': self.b._xml_id(SITE.replace('.', '_'), source_id),
                'values': vals,
                'noupdate': True,
            }])))
        if not problem:
            self.b._set_target_id(SITE, source_id, created[0].id)
        return problem

    # ── Second passes ─────────────────────────────────────────

    def _link_sites_to_hardware(self):
        """Fill site_id on the equipment that was imported before the sites."""
        start = time.time()
        linked = Linked()
        for model in self.SITE_LINKED_MODELS:
            if model not in self.env or 'site_id' not in self.env[model]._fields:
                continue
            if not self.b._has_field(model, 'site_id'):
                continue
            # Scoped like every other read. Without it the counts include
            # other tenants' equipment, which reads as "skipped" and hides the
            # genuine misses among them.
            self._give_sites(model, self.b._read_all(
                model,
                [('site_id', '!=', False)] + self.b._scoped_domain('site_id'),
                ['site_id'], 'sites:equipment:%s' % model), linked)
        self.results.append(self._linked_result(EQUIPMENT_LINE, linked, start))

    def _link_sites_to_partners(self):
        """Give the contacts back the sites they belong to."""
        start = time.time()
        model = 'res.partner'
        if not self.b._has_field(model, 'site_ids'):
            self.results.append(self.b._make_result(
                'res.partner (sites)', 0, 0, status='skipped'))
            return

        records = self.b._read_all(
            model, [('site_ids', '!=', False)] + self.b._company_domain(),
            ['site_ids'], 'sites:contacts:%s' % model)
        updated = 0
        for rec in records:
            target_id = self.b._find_target(model, rec['id'])
            if not target_id:
                continue
            # A contact may be on the sites of a company that is not coming.
            mapped = self.b._map_m2m(
                SITE, rec.get('site_ids') or [], may_be_outside=True)
            if not mapped[0][2]:
                continue
            # Add, never replace. Two sources can write into one target (see
            # the source identity), and a replace would wipe the sites the
            # first transfer established, counted as a successful update.
            site_ids = [(4, sid) for sid in mapped[0][2]]
            self.env[model].with_context(**IMPORT_CONTEXT).browse(
                target_id).write({'site_ids': site_ids})
            updated += 1

        self.results.append(self.b._make_result(
            'res.partner (sites)', len(records), updated,
            skipped_count=len(records) - updated, duration=time.time() - start,
        ))


class SiteGroupImporter(SitePhase):
    """Phase 7d: the option Make access group, when all doors and rights are here.

    A group the site made in the source belongs to the site here as well and
    goes on following its doors. Where that would open or close a door for
    anybody - an older version there left the group without the doors of a
    floor - the option stays off, the group stays as it came, and the protocol
    names the site. The next transfer looks again.

    After the cameras (DoorRelFinisher): their doors and the rights to them are
    doors of the site and of its group like any other.
    """

    PHASE_ID = 'Phase 7d'
    NAME = 'Site Groups'
    REQUIRES_TARGET = (SITE,)
    WEIGHT = 1

    def run(self, wizard):
        return self.steps(self._put_the_waiting_doors, self._give_back_the_groups)

    def _put_the_waiting_doors(self):
        """The doors SiteImporter could not put on their site yet."""
        start = time.time()
        if not self.b._has_field(DOOR, 'site_id'):
            return
        done = self.b.brought(SITE_OF % DOOR)
        linked = Linked()
        # Read at once, not in slices: the groups come right after, and need
        # every door on its site.
        self._give_sites(DOOR, [rec for rec in self.b._search_read(
            DOOR, [('site_id', '!=', False)] + self.b._scoped_domain('site_id'),
            ['site_id']) if str(rec['id']) not in done], linked, last_look=True)
        if linked.total:
            self.results.append(self._linked_result(
                'hr.rfid.site (doors)', linked, start))

    def _give_back_the_groups(self):
        """The option on, and the group that came with the people as its own."""
        start = time.time()
        wanted = [rec for rec in self.b._search_read(
            SITE, self.b._company_domain(), ['make_access_group'])
            if rec.get('make_access_group')]
        groups_there = self._groups_made_by_sites()
        memory = self.b.brought(OWN_GROUP)
        before = self.b.brought_before(OWN_GROUP)
        maybe = self.b.may_have_been_brought(
            SITE, [rec['id'] for rec in wanted], OWN_GROUP_LINE,
            [('imported_count', '>', 0)])
        given = same = missing = 0
        stays_off, problems = [], {}
        for rec in wanted:
            key = str(rec['id'])
            site = self.env[SITE].with_context(**IMPORT_CONTEXT).browse(
                self.b._map_m2o(SITE, rec['id']) or [])
            if not site:
                missing += 1
                continue
            groups = groups_there.get(rec['id'], [])
            here = self.env[GROUP].with_context(**IMPORT_CONTEXT).browse(
                [target_id for target_id in groups if target_id]).exists()
            if site.make_access_group:
                if here and before.get(key) != site.id and not here & site._own_access_groups():
                    memory[key] = False
                    problems.setdefault('other', []).append(site.complete_name)
                else:
                    memory[key] = site.id
                    same += 1
                continue
            was_on = before[key] == site.id if key in before else rec['id'] in maybe
            if was_on:
                memory[key] = site.id
                stays_off.append(site.complete_name)
            elif not self.b.options.get('import_access'):
                problems.setdefault('no access', []).append(site.complete_name)
            elif len(here) < len(groups):
                problems.setdefault('no group', []).append(site.complete_name)
            elif here.filtered(lambda group, site=site: group.site_id != site):
                # A person took the group off the site here.
                stays_off.append(site.complete_name)
            else:
                problem = self._try(
                    site, lambda site=site, here=here: self._switch_on(site, here), here)
                if problem:
                    problems.setdefault('doors', []).append(self.env._(
                        "%(site)s (%(why)s)", site=site.complete_name, why=problem))
                else:
                    memory[key] = site.id
                    given += 1

        self.results.append(self.b._make_result(
            OWN_GROUP_LINE, len(wanted), given, same,
            skipped_count=missing + sum(map(len, problems.values())),
            duration=time.time() - start,
            error=self._what_a_person_does(problems, stays_off),
            status='partial' if problems else 'done',
            decided_count=len(stays_off),
        ))

    @staticmethod
    def _switch_on(site, groups):
        groups.made_by_site_id = site.id
        site.write({'make_access_group': True})

    def _groups_made_by_sites(self):
        """{source id of a site: the groups it made there, by their id here}.

        False for a group that is not here.
        """
        link = self.b.link_to_the_site_that_made_it()
        made = {}
        for rec in self.b._search_read(
                GROUP, [(link, '!=', False)] + self.b._company_domain(), [link]):
            made.setdefault(self.b._m2o_id(rec[link]), []).append(
                self.b._find_target(GROUP, rec['id']))
        return made

    def _what_a_person_does(self, problems, stays_off):
        """What the line says: which sites, and how to go on with them."""
        notes = []
        for problem, sites in problems.items():
            names = '; '.join(sites)
            if problem == 'doors':
                notes.append(self.env._(
                    "Make access group is off on these sites: %(sites)s. Their access groups keep "
                    "their people and doors. Where an access group is named, give it the same doors "
                    "as its site, leave the option off and run the transfer again: the group of the "
                    "site then follows its doors.", sites=names))
            elif problem == 'other':
                notes.append(self.env._(
                    "These sites have another access group of their own here: %(sites)s. The one "
                    "that came with its people is linked to the site and does not follow its doors. "
                    "Move the people of the other group to it, switch the option off and run the "
                    "transfer again: the option goes on with the group that came.", sites=names))
            elif problem == 'no access':
                notes.append(self.env._(
                    "Make access group is off on these sites, because their access groups were not "
                    "asked for: %(sites)s. Tick \"Import Access Control\" and run the transfer again.",
                    sites=names))
            else:
                notes.append(self.env._(
                    "Make access group is off on these sites, because their access group did not come "
                    "across: %(sites)s. Look at the line of the access groups, then run the transfer "
                    "again.", sites=names))
        if stays_off:
            notes.append(self.env._(
                "Make access group stays off on these sites, by a decision made in this system: "
                "%(sites)s.", sites='; '.join(stays_off)))
        return ' '.join(notes)
