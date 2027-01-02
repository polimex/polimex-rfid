from odoo import fields, models, api


class AliasMixin(models.AbstractModel):
    """ A mixin for models that need to return balloon msg in backend.
    """
    _name = 'balloon.mixin'
    _description = 'Balloon Messages Mixin'

    @api.model
    def balloon_success(self, title: str, message: str, links: [dict] = None, sticky: bool = False):
        return self.balloon(title, message, links, sticky=sticky)

    @api.model
    def balloon_success_sticky(self, title: str, message: str, links: [dict] = None):
        return self.balloon(title, message, links, sticky=True)

    @api.model
    def balloon_warning(self, title: str, message: str, links: [dict] = None, sticky: bool = False):
        return self.balloon(title, message, links, type='warning', sticky=sticky)

    @api.model
    def balloon_warning_sticky(self, title: str, message: str, links: [dict] = None):
        return self.balloon(title, message, links, type='warning', sticky=True)

    @api.model
    def balloon_danger(self, title: str, message: str, links: [dict] = None, sticky: bool = False):
        return self.balloon(title, message, links, type='danger', sticky=sticky)

    @api.model
    def balloon_danger_sticky(self, title: str, message: str, links: [dict] = None):
        return self.balloon(title, message, links, type='danger', sticky=True)

    @api.model
    def balloon(self, title: str, message: str, links: [dict] = None, type: str = 'success', sticky: bool = False):
        '''
        Return action for message in balloon.
        Required: title, message
        Optional:
            links like:
                [{'label': cmd_id.name,
                  'model': 'hr.rfid.command',
                  'res_id': cmd.id,
                  'action': 'hr_rfid.hr_rfid_command_action'
                }]
            type: success(default), danger, warning
            sticky: bool (default False)

        '''
        action = {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': title,
                'message': message,
                'type': type,
                'sticky': sticky,
            }}
        if links:
            # The web client puts each link where the message has a %s
            # (web/static/src/webclient/actions/client_actions.js,
            # displayNotificationAction); the address is the record's own, as
            # core gives it (mrp/models/stock_orderpoint.py).
            action['params']['message'] = ' '.join([message] + ['%s'] * len(links))
            action['params']['links'] = [{
                'label': link['label'],
                'url': f"/odoo/action-{link['action']}/{link['res_id']}",
            } for link in links]
        return action

        # cmd_id = cmd_env.create([cmd_dict])
        # action = self.env.ref('	hr_rfid.hr_rfid_command_action').sudo()
        # {
        #     'type': 'ir.actions.client',
        #     'tag': 'display_notification',
        #     'params': {
        #         'title': _('Command creation successful'),
        #         'message': _(
        #             'Because the webstack is behind NAT, we have to wait for the webstack to call us, so we created a command. The door will open/close as soon as possible.'),
        #         'links': [{
        #             'label': cmd_id.name,
        #             'url': f'#action={action.id}&id={cmd_id.id}&model=hr.rfid.command&view_type=form'
        #         }],
        #         'type': 'warning',
        #         'sticky': False,
        #     }}

    @api.model
    def _and_show_the_new_state(self, balloon):
        """A balloon alone leaves the screen as it was before the button."""
        balloon['params']['next'] = {'type': 'ir.actions.act_window_close'}
        return balloon
