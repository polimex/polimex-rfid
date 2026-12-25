# Part of Polimex Modules. See LICENSE file for full copyright and licensing details.
"""Which groups belong to a site is noted from this version on: only they follow
its doors, and they go when the option Make access group is switched off.

Until now that was every group linked to a site with the option on, so all of
them are noted and nothing changes for the people who hold them. A group on a
site without the option belongs to whoever made it.

Earlier versions left some groups without doors of the sites below. Giving those
doors back opens them for people, so it is not done here: the differences go to
the log, and README says how a group is brought up to date.
"""

import logging

from odoo import SUPERUSER_ID, api

_logger = logging.getLogger(__name__)


def migrate(cr, version):
    if not version:
        return
    cr.execute(
        """
        UPDATE hr_rfid_access_group AS access_group
           SET made_by_site_id = site.id
          FROM hr_rfid_site AS site
         WHERE access_group.site_id = site.id
           AND access_group.made_by_site_id IS NULL
           AND site.make_access_group
     RETURNING access_group.id, site.id
        """
    )
    noted = cr.fetchall()
    _logger.info(
        "%s access groups are noted as belonging to their site: %s",
        len(noted),
        ", ".join("%s (site %s)" % row for row in sorted(noted)),
    )
    env = api.Environment(cr, SUPERUSER_ID, {})
    env.invalidate_all()  # the ORM does not know what the UPDATE wrote
    sites = env["hr.rfid.site"].browse({site_id for _group_id, site_id in noted})
    for group, missing, extra in sites._access_group_differences():
        _logger.warning(
            "Site %s: access group %s lacks doors %s and has extra doors %s. It is "
            "brought up to date with the next change of the sites, see README.",
            group.site_id.id,
            group.id,
            missing.ids,
            extra.ids,
        )
