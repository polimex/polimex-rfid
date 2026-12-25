# -*- coding: utf-8 -*-
import json

from odoo import api, fields, models, exceptions, _
import requests
from requests.exceptions import InvalidHeader, RequestException
import logging

_logger = logging.getLogger(__name__)


class OldCloudWelcomeWiz(models.TransientModel):
    _name = 'hr.rfid.old.cloud.welcome.wiz'
    _description = 'Old Polimex Cloud Import Welcome'

    url_domain = fields.Selection(
        [
            ('pc', 'my.polimex.online'),
            ('ss', 'schoolsafety.online'),
        ],
        default='pc',
        help="Which legacy cloud to import from — the public Polimex cloud or the School Safety variant. Determines the API base URL used by the wizard.",
    )
    url_token = fields.Char(
        string='Access token',
        required=True,
        help="Bearer token that authenticates this Odoo instance with the legacy cloud's REST API. Generate one from your account on the source cloud (My account → API Keys) and paste it here.",
    )
    users_count = fields.Integer(
        default=0,
        help="Number of users discovered in the source cloud after Test Connection — informational, used to estimate import volume.",
    )
    company_dict = fields.Char(
        help="Internal mapping JSON (source-cloud company ID → local res.company ID) cached after Test Connection. Not user-editable.",
    )
    ag_dict = fields.Char(
        help="Internal mapping JSON (source-cloud access-group ID → local hr.rfid.access.group ID) cached after Test Connection. Not user-editable.",
    )

    connection_checked = fields.Boolean(
        default=False,
        help="True after Test Connection succeeded and the mapping dictionaries are populated. Gates the Import button.",
    )
    default_import_as = fields.Selection(
        [('contact', 'Contacts'), ('employee', 'Employees')],
        default='employee',
        help="How users from the source cloud become Odoo records — Employees: imported into hr.employee (full HR profile); Contacts: imported into res.partner (lighter, suitable for visitors).",
    )

    import_hardware = fields.Boolean(
        default=True,
        help="Include webstacks, controllers, doors and readers in the import.",
    )
    import_access_groups = fields.Boolean(
        default=True,
        help="Include access groups and their door bindings in the import.",
    )
    import_users = fields.Boolean(
        default=True,
        help="Include users (employees or contacts depending on Default Import As) and their card assignments.",
    )
    import_events = fields.Boolean(
        default=True,
        help="Include the historical access-event log. May be large — disable for a faster first import and re-run separately later.",
    )

    offer_imported = fields.Boolean(
        string='List people already imported',
        help="People imported before are listed too. Importing them again gives them every card and access group "
             "the old system still has for them, also those taken away in Odoo. Nothing else about them is changed.",
    )

    def _cloud_url(self):
        if self.url_domain == 'pc':
            return 'https://api.polimex.online'
        else:
            return 'https://schoolsafety.online'

    def _get(self, path, head=False):
        headers = {
            'Cache-Control': 'no-cache',
            'Accept-Encoding': 'gzip,deflate,br',
            'polimex-token': self.url_token
        }
        try:
            url = self._cloud_url()
            if head:
                response = requests.head('%s%s' % (url, path), timeout=5, headers=headers, verify=False)
            else:
                response = requests.get('%s%s' % (url, path), timeout=5, headers=headers, verify=False)
            if response.status_code == 200:
                return len(response.content) > 0 and response.json() or {}
            reason = '%s%s: %s %s' % (url, path, response.status_code, response.reason)
        except InvalidHeader:
            # Its text quotes the token, with some of the characters changed.
            reason = "the access token has characters that cannot be sent"
        except (RequestException, ValueError) as e:
            reason = str(e)
        raise self._cloud_error(reason)

    def _cloud_error(self, reason):
        """What the person is told; why it happened is in the log, without the
        access token."""
        _logger.warning(
            "Old cloud: it could not be read: %s",
            reason.replace(self.url_token or '***', '***'))
        return exceptions.UserError(self.env._(
            "The old cloud could not be read. Check the chosen cloud and the access token, "
            "then try again."))

    def _holders(self):
        res = self._get('/v1/holders?include=tags,access_groups,departments')
        if res:
            return res['data']
        else:
            return []

    def _access_groups(self):
        res = self._get('/v1/access_groups')
        if res:
            return res['data']
        else:
            return []

    def _chech_connection(self):
        return self._get('/v1/holders?include=tags,access_groups', head=True)

    def do_check_connection(self):
        self._chech_connection()
        self.company_dict = [('-1', 'Old Cloud Customer')]
        self.connection_checked = True
        # Goes through the browser: never the access token.
        curr_vals = self.read(['url_domain',
                               'users_count',
                               'company_dict',
                               'ag_dict',
                               'connection_checked',
                               'import_access_groups',
                               'import_hardware',
                               'import_events',
                               'import_users',
                               'default_import_as',
                               'offer_imported',
                               ])[0]
        curr_vals['connection_id'] = curr_vals.pop('id')
        do_import_action = self.env['ir.actions.act_window']._for_xml_id(
            'hr_rfid_old_cloud_import.old_cloud_import_wizard_action')
        do_import_action['context'] = {"defs": curr_vals}
        return do_import_action

        # return {
        #         'type': 'ir.actions.client',
        #         'tag': 'display_notification',
        #         'params': {
        #             'title': _('The following replenishment order has been generated'),
        #             'message': '%s',
        #             # 'links': [{
        #             #     'label': production.name,
        #             #     'url': f'#action={action.id}&id={production.id}&model=mrp.production'
        #             # }],
        #             'sticky': False,
        #         }}

        # return {'type': 'ir.actions.client', 'tag': 'reload'}
