# -*- coding: utf-8 -*-
import contextlib
import json
import logging

import fdb

from odoo import exceptions, fields, models

_logger = logging.getLogger(__name__)


class AndromedaWelcomeWiz(models.TransientModel):
    _name = 'hr.rfid.andromeda.welcome.wiz'
    _description = 'Andromeda Import Welcome'

    ip_address = fields.Char(
        string='IP address',
        required=True,
        default='192.168.10.89',
        help="IP address of the Windows host running the Andromeda Firebird DB engine. Reachable from this Odoo box on the Firebird port (3050).",
    )
    database_path = fields.Char(
        string='Database Path',
        required=True,
        default=r'C:\Program Files (x86)\Polimex\Andromeda\Database\Andromeda.fdb',
        help="Absolute path to the Andromeda.fdb file as seen by the Firebird server (Windows path on a Windows host). Default points to a typical install.",
    )
    db_user = fields.Char(
        string='User Name',
        required=True,
        default='sysdba',
        help="The user name of the Andromeda database. On most installations it is the one proposed here.",
    )
    db_password = fields.Char(
        string='Password',
        required=True,
        help="The password of this user of the Andromeda database. Whoever installed or supports Andromeda knows it; it is kept only for this import.",
    )

    users_count = fields.Integer(
        default=0,
        help="Number of users discovered in the Andromeda DB after Test Connection - informational, used to size the import.",
    )
    company_dict = fields.Char(
        help="Internal JSON mapping (Andromeda company ID → Odoo res.company ID) populated after Test Connection. Not user-editable.",
    )
    ag_dict = fields.Char(
        help="Internal JSON mapping (Andromeda access group → Odoo hr.rfid.access.group) populated after Test Connection. Not user-editable.",
    )

    connection_checked = fields.Boolean(
        default=False,
        help="True after a successful Firebird login and structural probe. Gates the Import button.",
    )
    default_import_as = fields.Selection(
        [('contact', 'Contacts'), ('employee', 'Employees')],
        default='employee',
        help="Where Andromeda users land in Odoo by default - hr.employee for staff, res.partner for external contacts.",
    )

    import_access_groups = fields.Boolean(
        default=True,
        help="Include Andromeda access groups and their door bindings in the import.",
    )
    import_users = fields.Boolean(
        default=True,
        help="Include Andromeda users (with cards) in the import. Disable to import only structure first.",
    )

    offer_imported = fields.Boolean(
        string='List people already imported',
        help="People imported before are listed too. Importing them again gives them every card and access group "
             "the old system still has for them, also those taken away in Odoo. Nothing else about them is changed.",
    )

    def _open_database(self):
        """A connection to the Andromeda database with what was typed here."""
        self.ensure_one()
        return fdb.connect(
            host=self.ip_address,
            database=self.database_path,
            user=self.db_user,
            password=self.db_password or '',
            charset='UTF8',
        )

    def _database_error(self, error):
        """What the person is told; what the database answered is in the log."""
        _logger.warning("Andromeda: the database did not answer: %s", error)
        return exceptions.UserError(self.env._(
            "The Andromeda database could not be read. Check the IP address, the path to the "
            "database file, the user name and the password, then try again."))

    def do_check_connection(self):
        try:
            with contextlib.closing(self._open_database()) as con:
                cur = con.cursor()

                def get_users_count():
                    cur.execute("select count(*) from USERS")
                    return cur.fetchall()[0][0]

                def get_companies():
                    cur.execute("select c_id,c_name from COMPANY")
                    return cur.fetchall()

                def get_ags():
                    cur.execute("select ag_id, ag_name from ACCESS_GROUPS")
                    return cur.fetchall()

                self.users_count = get_users_count()
                self.company_dict = json.dumps(get_companies())
                self.ag_dict = json.dumps(get_ags())
                self.connection_checked = True
            # curr_vals = self.read(list(set(self._fields)))[0]
            # Goes through the browser: never the login of the database.
            curr_vals = self.read(['ip_address',
                                   'database_path',
                                   'users_count',
                                   'company_dict',
                                   'ag_dict',
                                   'connection_checked',
                                   'import_access_groups',
                                   'import_users',
                                   'default_import_as',
                                   'offer_imported',
                                   ])[0]
            curr_vals['connection_id'] = curr_vals.pop('id')
            do_import_action = self.env['ir.actions.act_window']._for_xml_id(
            'hr_rfid_andromeda_import.andromeda_import_wizard_action')
            do_import_action['context'] = {"defs": curr_vals}
            return do_import_action
        except fdb.DatabaseError as e:
            raise self._database_error(e) from e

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
