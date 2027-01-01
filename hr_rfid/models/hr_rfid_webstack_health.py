"""What a module (``hr.rfid.webstack``) says about its own condition: since when it
runs, why it last started, which firmware it has.

``polimex_ws`` reads it and keeps it once for the device; the module shows it from
there. Here are the heartbeat over HTTP, which does not pass through the real-time
connection, and the system events for what the module did by itself.
"""

from odoo import models


class HrRfidWebstackHealth(models.Model):
    _inherit = "hr.rfid.webstack"

    def _take_health_from_heartbeat(self, post_data):
        """Keep what a heartbeat over HTTP says about the condition of the module.

        Whatever is wrong with it, the heartbeat is answered: a module without an
        answer sends the same again and waits with everything else."""
        self.ensure_one()
        if "health" not in post_data:
            return
        # The real-time connection shields its messages; HTTP does not.
        self._ws_shielded(
            lambda said: self._ws_take_health(said["health"]),
            {"t": "heartbeat", "health": post_data["health"]},
            self._bc_in_company_lang().env._(
                "What the module says about its condition could not be processed"
            ),
        )

    def _ws_on_health_event(self, event):
        """Write in the system events what the module did by itself, at the moment
        it did it."""
        super()._ws_on_health_event(event)
        module = self._bc_in_company_lang().with_context(sys_ev_own_row=True)
        if event.get("ws_stall_at"):
            seconds = event.get("ws_stall_seconds")
            text = (
                module.env._(
                    "The module restarted by itself: it had not asked its controllers for %(seconds)s seconds",
                    seconds=seconds,
                )
                if seconds
                else module.env._(
                    "The module restarted by itself: it had stopped asking its controllers"
                )
            )
            happened = event["ws_stall_at"]
        elif event.get("ws_rollback_at"):
            text = module.env._(
                "The module went back to its previous firmware by itself: the newer one had failed several times"
            )
            happened = event["ws_rollback_at"]
        else:
            # A newer polimex_ws may tell of more.
            return
        said = {name: str(value) for name, value in event.items()}
        module._bc_tell(text, {"health": said}, timestamp=happened)
