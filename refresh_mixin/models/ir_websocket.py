from odoo import models

CHANNEL_PREFIX = "polimex."


class IrWebsocket(models.AbstractModel):
    _inherit = "ir.websocket"

    def _build_bus_channel_list(self, channels):
        """Keep the channels of ``refresh.mixin`` for those who may hear them.

        Their names are easy to guess and core subscribes any client to any
        text channel it asks for, a visitor of the website included. A notice
        names records of the whole company, while a portal user may read only
        their own: so only an internal user who may read the model hears it.
        """
        channels = [c for c in channels if self._may_hear_refresh_channel(c)]
        return super()._build_bus_channel_list(channels)

    def _may_hear_refresh_channel(self, channel):
        if not isinstance(channel, str) or not channel.startswith(CHANNEL_PREFIX):
            return True
        model = self.env.get(channel[len(CHANNEL_PREFIX) :])
        if model is None or not isinstance(model, self.env.registry["refresh.mixin"]):
            return True  # not a channel of ours
        return self.env.user._is_internal() and model.check_access_rights(
            "read", raise_exception=False
        )
