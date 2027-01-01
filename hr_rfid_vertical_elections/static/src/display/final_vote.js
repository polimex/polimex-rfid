/** @odoo-module **/

import {_t} from "@web/core/l10n/translation";

/**
 * The outcome of a voting as people read it.
 * @param {String} finalVote value of the field `final_vote`
 */
export function finalVoteLabel(finalVote) {
    const labels = {yes: _t("Yes"), no: _t("No"), no_vote: _t("No votes cast")};
    return labels[finalVote] || finalVote;
}
