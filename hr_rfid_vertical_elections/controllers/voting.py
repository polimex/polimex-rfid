# -*- coding: utf-8 -*-

from datetime import datetime
from werkzeug import exceptions

from odoo import fields, http
from odoo.http import request
from odoo.tools import is_html_empty

class VoteController(http.Controller):

    # ------
    # ROUTES
    # ------

    @http.route("/voting_display/<string:short_code>/voting", type="http", auth="public", website=True, sitemap=False)
    def voting_main(self, short_code):
        display_sudo = request.env["voting.display"].sudo().search([("short_code", "=", short_code)])
        if not display_sudo:
            raise exceptions.NotFound()
        # The screen speaks the language of who made it, the announcements too.
        display_sudo = display_sudo.with_context(lang=display_sudo.create_uid.lang)
        announcements = display_sudo.description
        return request.render("hr_rfid_vertical_elections.voting_display", {
            "display": display_sudo,
            "announcements": "" if is_html_empty(announcements) else announcements,
        })

    @http.route("/voting_display/<string:access_token>/background", type="http", auth="public", sitemap=False)
    def display_background_image(self, access_token):
        display_sudo = self._fetch_display_from_access_token(access_token)
        if not display_sudo.display_background_image:
            return ""
        return request.env['ir.binary']._get_image_stream_from(display_sudo, "display_background_image").get_response()


    @http.route("/voting_display/<string:access_token>/get_existing_sessions", type="jsonrpc", auth="public", sitemap=False)
    def get_existing_sessions(self, access_token):
        display_sudo = self._fetch_display_from_access_token(access_token)
        # Today is a day of the hall, not of the server. One opened on another day
        # than planned is on the screen all the same: people are voting in it.
        today = fields.Date.context_today(display_sudo.with_context(tz=display_sudo.create_uid.tz))
        return request.env["voting.session"].sudo().search_read(
            [("display_id", "=", display_sudo.id), "|", ("planned_date", "=", today), ("state", "=", "open")],
            ["name", "create_uid", "planned_date", "start_datetime", "end_datetime", "state",
             'voting_time', 'vote_results_time', 'vote_total', 'vote_yes', 'vote_no', 'vote_abstain', 'final_vote'],
            order="start_datetime asc",
        )

    @http.route("/voting_display/<string:access_token>/session/<int:session_id>/close", type="jsonrpc", auth="public", sitemap=False)
    def session_close(self, access_token, session_id, **kwargs):
        session = self._fetch_sessions(session_id, access_token)
        # SECURITY: this is a public (token-only) endpoint, so it must never
        # accept a client-supplied state — writing an arbitrary `state` here
        # would let anyone holding the display token reopen or re-draft a
        # finished vote (election-integrity / mass-assignment). The kiosk only
        # ever closes the currently-open session; any other `state` passed in
        # kwargs is intentionally ignored.
        if session.state != 'open':
            return True
        session.write({"end_datetime": datetime.now(), "state": "closed"})
        session.message_post(body="Session closed from display.")
        return True

    # ------
    # TOOLS
    # ------

    def _fetch_sessions(self, display_id, access_token):
        """Return the sudo-ed booking if it takes place in the room corresponding
        to the given access token
        """
        display_sudo = self._fetch_display_from_access_token(access_token)
        session_sudo = display_sudo.voting_session_ids.filtered_domain([('id', '=', display_id)])
        if not session_sudo:
            raise exceptions.NotFound()
        return session_sudo

    def _fetch_display_from_access_token(self, access_token):
        """Return the sudo-ed record of the display corresponding to the given
        access token
        """
        display_sudo = request.env["voting.display"].sudo().search([("access_token", "=", access_token)])
        if not display_sudo:
            raise exceptions.NotFound()
        return display_sudo
