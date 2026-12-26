/** @odoo-module **/

import {finalVoteLabel} from "@hr_rfid_vertical_elections/display/final_vote";
import {useInterval} from "@hr_rfid_vertical_elections/display/useInterval";

import {Component, useState, xml} from "@odoo/owl";

export class SessionVoteResult extends Component {
    static template = xml`
        <div class="o_display_remaining_time mt-5 w-100 rounded py-3 bg-black-25 display-4 text-center text-white">
            <span t-out="finalVoteLabel(props.currentSession.final_vote)" class="text-uppercase"/>
            <div class="progress w-100 mt-2" style="height: 1px;">
                <div class="progress-bar" role="progressbar" 
                     t-att-style="'width: ' + (state.currentTime / vote_results_time * 100) + '%;'" 
                     t-att-aria-valuenow="state.currentTime" 
                     t-att-aria-valuemin="0" 
                     t-att-aria-valuemax="vote_results_time">
                </div>
            </div>
        </div>
    `;
    static props = {
        currentSession: {type: Object},
        onVoteResultEnd: {type: Function},
    };

    setup() {
        this.finalVoteLabel = finalVoteLabel;
        // The template always reads both, also before the voting has a start.
        this.state = useState({currentTime: 0});
        this.vote_results_time =
            this.props.currentSession.final_vote === "no_vote"
                ? 10
                : this.props.currentSession.vote_results_time;
        if (this.props.currentSession.start_datetime) {
            useInterval(() => {
                this.state.currentTime += 1;
                if (this.state.currentTime > this.vote_results_time) {
                    this.props.onVoteResultEnd(this.props.currentSession.id);
                }
            }, 1000);
        }
    }
}
