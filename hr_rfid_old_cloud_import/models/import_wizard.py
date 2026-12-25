# -*- coding: utf-8 -*-

from odoo import api, fields, models, exceptions, _
import logging

import json

import json

_logger = logging.getLogger(__name__)

# ir.model.data module every record created by this import is registered under.
# '__import__' is what Odoo core itself writes for imported rows
# (odoo/odoo/orm/models.py:915, BaseModel.load()), so a second run recognises
# what the first run created exactly the way core would.
LEDGER_MODULE = '__import__'

# Identity of the source system inside the external ID. The two legacy clouds
# are separate installations with their own record numbering, so each one gets
# its own slug and the same numbers can never be taken for the same people.
SOURCE_SLUG_BY_DOMAIN = {
    'pc': 'old_cloud_pc',
    'ss': 'old_cloud_ss',
}
DEFAULT_SOURCE_DOMAIN = 'pc'

# Source table tokens. Holders and customers both land in res.partner, so the
# source record reference has to say which of them the id belongs to.
SRC_USER = 'u'
SRC_COMPANY = 'c'
SRC_DEPARTMENT = 'd'
SRC_ACCESS_GROUP = 'ag'
SRC_TAG = 'tag'
SRC_AG_USER = 'agu'
SRC_PLACEHOLDER_AG = 'placeholder'


class OldCloudImportusers(models.TransientModel):
    _name = 'hr.rfid.old.cloud.import.users'
    _description = 'Old Cloud Import Users'

    do_import = fields.Boolean(
        default=False,
        help="Tick the user to include them in the import run. Auto-set to True when you change Import As.",
    )
    import_as = fields.Selection(
        [('contact', 'Contact'), ('employee', 'Employee')],
        default='contact',
        help="Whether this particular user becomes an hr.employee or a res.partner in Odoo. Defaults from the welcome wizard's Default Import As; override per row.",
    )
    u_id = fields.Integer(
        string='Internal ID',
        help="Numeric user ID in the source cloud. Used as the dedup key during import.",
    )
    u_code = fields.Char(
        string='User code',
        help="External / facility user code from the source cloud (often the RFID card number).",
    )
    u_name = fields.Char(
        string='User name',
        help="Display name as stored in the source cloud — used as Odoo record name when the structured first/second/last name fields are empty.",
    )
    u_fname = fields.Char(
        string='First Name',
        help="First name field from the source cloud. Maps to res.partner.firstname / hr.employee personal name.",
    )
    u_sname = fields.Char(
        string='Second Name',
        help="Middle / second name field from the source cloud.",
    )
    u_lname = fields.Char(
        string='Last Name',
        help="Last name / surname field from the source cloud.",
    )
    d_id = fields.Integer(
        string='Department ID',
        help="Numeric department ID from the source cloud. Translated to a local hr.department via the welcome-wizard mapping.",
    )
    d_name = fields.Char(
        string='Department Name',
        help="Department display name from the source cloud — shown here for human cross-check.",
    )
    c_id = fields.Integer(
        string='Company ID',
        help="Numeric company ID from the source cloud. Translated to a local res.company via company_dict.",
    )
    c_name = fields.Char(
        string='Company Name',
        help="Company display name from the source cloud — shown here for human cross-check.",
    )
    json_data = fields.Char(
        string='Json Data',
        help="Full raw JSON record from the source cloud, kept for audit and for replay if the import needs to be re-run after a mapping fix.",
    )
    import_id = fields.Many2one(
        comodel_name='hr.rfid.old.cloud.import.wiz',
        help="Parent import-run wizard this user row belongs to. Set automatically when the wizard fetches the user list.",
    )

    @api.onchange('import_as')
    def _import_as_onchange(self):
        for u in self:
            u.do_import = True

    def get_full_name(self):
        self.ensure_one()
        return (f"{self.u_fname or ''} {self.u_sname or ''} {self.u_lname or ''}").strip()

    def get_record_for_note(self):
        self.ensure_one()
        return (
            f"User Code: {self.u_code or ''} User Name:{self.u_name or ''} Department:{self.d_name or ''} Company:{self.c_name or ''}").strip()

    def import_row(self):
        for row in self:
            _logger.debug('Old cloud import row selected: %s', row.u_fname)


class OldCloudImportWiz(models.TransientModel):
    _name = 'hr.rfid.old.cloud.import.wiz'
    _inherit = ['hr.rfid.old.cloud.welcome.wiz', 'balloon.mixin']
    _description = 'Import'

    # Typed in the first window and read from there, see _cloud_window.
    url_token = fields.Char(required=False)

    # company_list = fields.Selection(selection=lambda self: self.get_context_list('company_dict'))
    def _default_department(self):
        dep_id = self.env['hr.department'].with_company(self.env.company).search([], limit=1)
        return dep_id and dep_id.id or None

    default_department = fields.Many2one(
        comodel_name='hr.department',
        default=_default_department,
        help='Use this department if Employee have no Company and Department',
    )
    force_default_department = fields.Boolean(
        default=False,
        help='Force use only this department for selected import',
    )

    default_company = fields.Many2one(
        comodel_name='res.partner',
        default=lambda self: self.env['res.partner'].search([('is_company', '=', True)])[0].id,
        domain=[('is_company', '=', True)],
        help='Use this company if Contact have no Company and Department',
    )
    force_default_company = fields.Boolean(
        default=False,
        help='Force use only this company for selected import',
    )

    users_ids = fields.One2many(
        comodel_name='hr.rfid.old.cloud.import.users',
        inverse_name='import_id',
        help="Users discovered in the source cloud. Operator picks per-row which ones to import and as what (contact vs employee).",
    )

    import_as = fields.Selection(
        [('contact', 'Contacts'), ('employee', 'Employees')],
        default='employee',
        help="Bulk-applied default for the per-row Import As column. Changing this rewrites every users_ids row.",
    )

    select_all = fields.Boolean(
        default=False,
        help="Master toggle that ticks/un-ticks the do_import flag on every users_ids row.",
    )

    user_data = fields.Char(
        help="Raw payload received from the source cloud's user list endpoint, kept for diagnostics if the row-level parse misbehaves.",
    )

    @api.onchange('import_as')
    def _import_as_on_change(self):
        # self.users_ids.import_as = self.import_as
        self.users_ids.write({'import_as': self.import_as})

    @api.onchange('select_all')
    def _select_all_on_change(self):
        # self.users_ids.do_import = self.select_all
        self.users_ids.write({'do_import': self.select_all})

    def go_back(self):
        return self.env['ir.actions.act_window']._for_xml_id(
            'hr_rfid_old_cloud_import.old_cloud_welcome_wizard_action')

    @api.model
    def default_get(self, fields_list):
        res = super(OldCloudImportWiz, self).default_get(fields_list)
        defs = self.env.context.get('defs', {})
        default_import_as = defs['default_import_as']
        defs = {k: v for k, v in defs.items() if k in fields_list}
        # defs = {'default_%s' % k: v for k, v in defs.items() if k in self._fields.keys()}

        res.update(defs)
        if 'users_ids' in fields_list:
            window = self._cloud_window()
            users = window._holders()
            res['default_user_data'] = json.dumps(users)
            existing_user_ids = self._already_imported_user_ids()
            users = list(filter(lambda u: (u['id'] not in existing_user_ids), users))
            user_ids = self.env['hr.rfid.old.cloud.import.users'].create(
                [self.get_user_data_as_dict(user, self.id, default_import_as) for user in users]
            )
            # users_lines =user_ids.mapped('id')
            users_lines = [(6, 0, user_ids.mapped('id'))]
            # users_lines = [(5,0,0)] + [(0,0,self.get_user_data_as_dict(user, self.id)) for user in users]

            res['users_ids'] = users_lines
        return res

    @api.model
    def _cloud_window(self):
        """The first window, where the access token was typed."""
        window = self.env['hr.rfid.old.cloud.welcome.wiz'].browse(
            self.env.context.get('defs', {}).get('connection_id')).exists()
        if not window:
            raise exceptions.UserError(self.env._(
                "The access token is no longer kept. Press \"Go Back\" and enter the access token again."))
        return window

    @api.model
    def get_context_list(self, field):
        select = self.env.context.get('defs', {})
        if field in select.keys() and select[field]:
            return select[field]
        return []

    # -- Import ledger -----------------------------------------------------
    # Every record this wizard creates is registered with an external ID that
    # names the source cloud, the target model and the source record. That
    # register is what makes a second run of the same import find what the
    # first run created instead of creating it again.

    def _source_slug(self):
        """Identity of the cloud this run reads from."""
        domain = self.url_domain or self.get_context_list('url_domain') \
            or DEFAULT_SOURCE_DOMAIN
        return SOURCE_SLUG_BY_DOMAIN.get(domain, 'old_cloud_%s' % domain)

    def _xml_id_name(self, model, source_ref):
        """Name part of the external ID of one imported record."""
        return 'rfid_import_%s_%s_%s' % (
            self._source_slug(), model.replace('.', '_'), source_ref,
        )

    def _xml_id(self, model, source_ref):
        return '%s.%s' % (LEDGER_MODULE, self._xml_id_name(model, source_ref))

    def _find_imported(self, model, source_ref):
        """The record a previous run created for this source record, if any."""
        return self.env.ref(
            self._xml_id(model, source_ref), raise_if_not_found=False,
        )

    def _mark_imported(self, record, source_ref):
        """Register a freshly created record against its source record."""
        self.sudo().env['ir.model.data'].create({
            'model': record._name,
            'res_id': record.id,
            'module': LEDGER_MODULE,
            'name': self._xml_id_name(record._name, source_ref),
        })
        return record

    def _already_imported_user_ids(self):
        """Source user ids that a previous run already brought in.

        A user can have landed either as an employee or as a contact, so both
        target models are looked up. Customers also live in res.partner - the
        source table token in the reference keeps them out.
        """
        prefixes = [
            self._xml_id_name(model, '%s_' % SRC_USER)
            for model in ('hr.employee', 'res.partner')
        ]
        domain = ['|'] * (len(prefixes) - 1)
        domain += [('name', '=like', '%s%%' % prefix) for prefix in prefixes]
        imported = self.sudo().env['ir.model.data'].search(
            [('module', '=', LEDGER_MODULE)] + domain,
        )
        user_ids = set()
        for name in imported.mapped('name'):
            for prefix in prefixes:
                if name.startswith(prefix):
                    source_id = name[len(prefix):]
                    if source_id.isdigit():
                        user_ids.add(int(source_id))
                    break
        return user_ids

    @api.model
    def get_user_data_as_dict(self, u_data, import_id, import_as):
        return {
            'u_id': u_data['id'],
            'u_code': u_data['hcode'],
            'u_name': u_data['fname'],
            'u_fname': u_data['fname'],
            'u_sname': u_data['mname'],
            'u_lname': u_data['lname'],
            'd_id': u_data['department_id'],
            'd_name': u_data['departments'][0]['name'],
            'c_id': u_data['departments'][0]['customer_id'],
            'c_name': 'Customer %d' % u_data['departments'][0]['customer_id'],
            'import_id': import_id,
            'import_as': import_as,
            'json_data': json.dumps(u_data),
        }

    def create_res_partner_company(self, user_id):
        source_ref = f'{SRC_COMPANY}_{user_id.c_id}'
        company_id = self._find_imported('res.partner', source_ref)
        if not company_id:
            company_id = self.env['res.partner'].with_context({'mail_create_nolog': True}).create([{
                'name': user_id.c_name,
                'is_company': True,
            }])
            self._mark_imported(company_id, source_ref)
            company_id.message_post(
                body=_('Imported from %s Access Control System') % self._cloud_url()
            )
        return company_id

    def create_res_partner(self, user_id):
        if self.force_default_company:
            parent_id = self.default_company
        elif user_id.c_id or user_id.d_id:
            parent_id = self.create_res_partner_company(user_id)
        else:
            parent_id = self.default_company

        source_ref = f'{SRC_USER}_{user_id.u_id}'
        partner_id = self._find_imported('res.partner', source_ref)
        if not partner_id:
            partner_id = self.env['res.partner'].with_context({'mail_create_nolog': True}).create([{
                'name': user_id.get_full_name(),
                # 'is_company': False,
                'parent_id': parent_id and parent_id.id or None,
                'type': 'contact',
                'comment': user_id.get_record_for_note()
            }])
            self._mark_imported(partner_id, source_ref)
            partner_id.message_post(
                body=_('Imported from %s Access Control System') % self._cloud_url()
            )
        if partner_id:
            self.create_tags(user_id=user_id, partner_id=partner_id)
            self.create_user_ag_relation(user_id=user_id, partner_id=partner_id)
        return partner_id

    def create_department(self, d_id, d_name):
        source_ref = f'{SRC_DEPARTMENT}_{d_id}'
        department_id = self._find_imported('hr.department', source_ref)
        if not department_id:
            department_id = self.env['hr.department'].with_context({'mail_create_nolog': True}).create([{
                'name': d_name,
            }])
            self._mark_imported(department_id, source_ref)
            department_id.message_post(
                body=_('Imported from %s Access Control System') % self._cloud_url()
            )
        return department_id

    def create_employee(self, user_id, department_id):
        source_ref = f'{SRC_USER}_{user_id.u_id}'
        employee = self._find_imported('hr.employee', source_ref)
        if not employee:
            employee = self.env['hr.employee'].with_context({'mail_create_nolog': True}).create([{
                'name': user_id.get_full_name(),
                'identification_id': user_id.u_code,
                'department_id': department_id and department_id.id or None,
            }])
            self._mark_imported(employee, source_ref)
            employee.message_post(
                body=_('Imported from %s Access Control System') % self._cloud_url()
            )
        return employee

    def create_tags(self, user_id, employee_id=None, partner_id=None):
        tags = json.loads(user_id.json_data)['tags']
        for tag in tags:
            source_ref = '%s_%s' % (SRC_TAG, tag['id'])
            card_id = self._find_imported('hr.rfid.card', source_ref)
            if not card_id:
                card_dict = {
                    'number': tag['number'],
                    # 'card_reference': user_id.u_code,
                    'active': True,
                }
                if employee_id:
                    card_dict.update({'employee_id': employee_id.id})
                elif partner_id:
                    card_dict.update({'contact_id': partner_id.id})
                else:
                    raise exceptions.ValidationError(
                        _('Tag have no employee or contact. Something is wrong with data. Check the log'))
                card_id = self.env['hr.rfid.card'].with_context({'mail_create_nolog': True}).create([card_dict])
                self._mark_imported(card_id, source_ref)
                card_id.message_post(
                    body=_('Imported from %s Access Control System') % self._cloud_url()
                )
        return employee_id and employee_id.hr_rfid_card_ids or partner_id and partner_id.hr_rfid_card_ids

    def _get_placeholder_access_group(self, source_ag_id):
        """Placeholder group a department gets when it has no default one.

        Registered against the source access group that made it necessary, so
        a second run reuses it instead of leaving another one behind.
        """
        source_ref = '%s_%s' % (SRC_PLACEHOLDER_AG, source_ag_id)
        placeholder = self._find_imported('hr.rfid.access.group', source_ref)
        if not placeholder:
            placeholder = self.env['hr.rfid.access.group'].create([{
                'name': 'Dummy default group %s' % source_ag_id,
            }])
            self._mark_imported(placeholder, source_ref)
        return placeholder

    def _add_ag_membership(self, user_id, source_ag_id, access_group_id,
                           membership_vals, employee_id=None, partner_id=None):
        """Give one person one access group, once.

        Two guards, on purpose. The external ID is what makes a re-run skip a
        membership this import created. The (person, access group) lookup
        covers memberships made before external IDs were written at all -
        without it the first run after this change would duplicate every one
        of them, because nothing in the database says they came from here.
        """
        if employee_id:
            owner, owner_field = employee_id, 'employee_id'
            rel_model = 'hr.rfid.access.group.employee.rel'
        else:
            owner, owner_field = partner_id, 'contact_id'
            rel_model = 'hr.rfid.access.group.contact.rel'

        source_ref = '%s_%s_%s' % (SRC_AG_USER, user_id.u_id, source_ag_id)
        if self._find_imported(rel_model, source_ref):
            return self.env[rel_model]

        already = self.env[rel_model].search([
            (owner_field, '=', owner.id),
            ('access_group_id', '=', access_group_id.id),
        ], limit=1)
        if already:
            _logger.debug(
                'Access group %s is already given to %s - not given again',
                access_group_id.id, owner.display_name,
            )
            return already

        before = owner.hr_rfid_access_group_ids
        owner.write({
            'hr_rfid_access_group_ids': [(0, 0, dict(
                membership_vals,
                access_group_id=access_group_id.id,
                **{owner_field: owner.id},
            ))],
        })
        created = owner.hr_rfid_access_group_ids - before
        if len(created) == 1:
            self._mark_imported(created, source_ref)
        else:
            _logger.warning(
                'Could not register the access group %s given to %s; a later '
                'import run may offer it a second time',
                access_group_id.id, owner.display_name,
            )
        return created

    def create_user_ag_relation(self, user_id, employee_id=None, partner_id=None):
        if not employee_id and not partner_id:
            raise exceptions.ValidationError(_('Missing data: Partner AND Employee'))

        ag_users = json.loads(user_id.json_data)['access_groups']
        for ag in ag_users:
            access_group_id = self._find_imported(
                'hr.rfid.access.group', '%s_%s' % (SRC_ACCESS_GROUP, ag['id']),
            )
            if not access_group_id:
                _logger.info('Ignoring old cloud access group %s' % ag['name'])
                continue
            membership_vals = {
                'activate_on': ag['pivot']['start'] or fields.Datetime.now(),
                'expiration': ag['pivot']['end'],
            }
            if employee_id:
                if not employee_id.department_id.hr_rfid_default_access_group:
                    dummy_ag_id = self._get_placeholder_access_group(ag['id'])
                    employee_id.department_id.write({
                        'hr_rfid_default_access_group': dummy_ag_id.id,
                        'hr_rfid_allowed_access_groups': [(4, dummy_ag_id.id, 0)]
                    })
                if access_group_id not in employee_id.department_id.hr_rfid_allowed_access_groups:
                    employee_id.department_id.write({
                        'hr_rfid_allowed_access_groups': [(4, access_group_id.id, 0)]
                    })
                self._add_ag_membership(
                    user_id, ag['id'], access_group_id, membership_vals,
                    employee_id=employee_id,
                )
            elif partner_id:
                self._add_ag_membership(
                    user_id, ag['id'], access_group_id, membership_vals,
                    partner_id=partner_id,
                )

    def do_import_user_as_employee(self, user_id):
        if self.force_default_department:
            department_id = self.default_department
        elif (user_id.c_id or user_id.d_id):
            department_id = self.create_department(user_id.d_id, f'{user_id.c_name}/{user_id.d_name}')
        else:
            department_id = self.default_department
        employee_name = user_id.get_full_name()
        employee_id = self.create_employee(user_id, department_id)
        self.create_tags(user_id=user_id, employee_id=employee_id)
        self.create_user_ag_relation(user_id=user_id, employee_id=employee_id)
        return employee_id

    def do_import_user_as_contact(self, user_id):
        return self.create_res_partner(user_id)
        # c_id = None if user_id.import_as == 'contact' else user_id.c_id
        # d_id = None if user_id.import_as == 'contact' else user_id.d_id
        # department_id = None
        # if c_id:
        #     partner_id = self.create_res_partner(c_id, f'{user_id.c_name}/{user_id.d_name}', is_company=True)
        # partner_name = f"{user_id.u_fname} {user_id.u_sname} {user_id.u_lname} ({user_id.u_name or ''})"
        # partner_id = self.create_employee(user_id.u_id, user_id.u_code, employee_name, department_id)
        # self.create_employee_tags(employee_id, user_id.u_id)
        # return employee_id

    def import_ags(self):
        ags = self._cloud_window()._access_groups()
        for ag in ags:
            source_ref = '%s_%s' % (SRC_ACCESS_GROUP, ag['id'])
            nag = self._find_imported('hr.rfid.access.group', source_ref)
            if not nag:
                nag = self.env['hr.rfid.access.group'].with_context({'mail_create_nolog': True}).create([{
                    'name': ag['name']
                }])
                self._mark_imported(nag, source_ref)
                nag.message_post(
                    subject=_('Imported from Old Cloud Access Control System'),
                    body=_("Existing doors in Old Cloud: %s", 'See in the old system!')
                )
        return _('Imported %d Access groups from %s ') % (len(ags), self._cloud_url())

    def import_u(self, selected=False):
        imported_user_count = 0
        user_ids = self.users_ids if not selected else self.users_ids.filtered(lambda u: u.do_import)
        for index, user in enumerate(user_ids):
            # --------------------------------------------
            #             if index > 10:
            #                 continue
            # --------------------------------------------
            # user = self.get_user_data_as_dict(u)
            _logger.info(f'Old Cloud Import: Importing #{index} user with ID: {user.u_id} from {len(self.users_ids)}')
            if user.c_id:  # Company User
                if user.import_as == 'contact':  # Import users with defined company as Contacts
                    # Find or Create Company by Old Cloud ID and Name
                    # Create res.partner with company
                    # Find access group and add to partner with validity
                    # Create hr.rfid.card with partner with expiry from user
                    self.do_import_user_as_contact(user)
                    imported_user_count += 1
                    pass
                if user.import_as == 'employee':  # Import users with defined company as Department with Employees
                    # Find or Create Department by Old Company Company ID and Name
                    # Find access group and add as available in Department
                    # Create employee with this department and access group and validity
                    # Create hr.rfid.card with partner with expiry from user
                    self.do_import_user_as_employee(user)
                    imported_user_count += 1
                    pass
            else:  # Non Company User
                if user.import_as == 'contact':  # Import users without defined company as separate Contacts
                    # Create res.partner as person
                    # Find access group and add to partner with validity
                    # Create hr.rfid.card with partner with expiry from user
                    self.do_import_user_as_contact(user)
                    imported_user_count += 1
                    pass
                if user.import_as == 'employee':  # Import users without defined company as Employees without Department
                    self.do_import_user_as_employee(user)
                    imported_user_count += 1
        return _('Imported %d from %d users from %s. ') % (imported_user_count, len(self.users_ids), self._cloud_url())

    def do_import(self):
        final_message = _('The process finish successful! ')
        selected = self.env.context.get('selected', False)
        try:
            if self.import_access_groups:
                final_message += self.import_ags()
            if self.import_users:
                final_message += self.import_u(selected)
        finally:
            self.users_ids.filtered('do_import').unlink()

        do_import_action = self.env['ir.actions.act_window']._for_xml_id(
            'hr_rfid_old_cloud_import.old_cloud_import_wizard_action')
        do_import_action['context'] = {"defs": self.env.context.get('defs', {})}
        return do_import_action
        # if selected:
        #     return do_import_action
        # return self.balloon_success(
        #     title=_('Import success'),
        #     message=final_message,
        #     sticky=True
        # )
