/** @odoo-module **/

import {useInterval} from "@hr_rfid_vertical_elections/display/useInterval";
import {deserializeDateTime} from "@web/core/l10n/dates";

import { Component, signal, t, useProps, xml } from "@odoo/owl";

export class SessionRemainingTime extends Component {
    static template = xml`
        <div class="o_display_remaining_time mt-5 w-100 rounded py-3 bg-black-25 display-4 text-center text-white">
             <span t-out="this.timePast().toFormat('hh:mm:ss')"/>
             <div class="progress w-100 mt-2" style="height: 1px;">
                <div class="progress-bar" role="progressbar" 
                     t-att-style="'width: ' + (this.timePast().as('seconds') / this.props.currentSession.voting_time * 100) + '%;'" 
                     t-att-aria-valuenow="this.timePast().as('seconds')" 
                     t-att-aria-valuemin="0" 
                     t-att-aria-valuemax="this.props.currentSession.voting_time">
                </div>
            </div>
        </div>     
             
    `;
    props = useProps({
        currentSession: t.object(),
        onVotingEnd: t.function(),
    });
    // The template always reads the time, also before the voting has a start.
    timePast = signal(luxon.Duration.fromMillis(0));

    setup() {
        if (this.props.currentSession.start_datetime) {
            this.startTime = deserializeDateTime(this.props.currentSession.start_datetime);
            this.timePast.set(luxon.DateTime.now().diff(this.startTime));

            useInterval(this.intervalAction.bind(this), 1000);
        }
    }

    intervalAction() {
        this.timePast.set(luxon.DateTime.now().diff(this.startTime));
        if (this.timePast().as("seconds") > this.props.currentSession.voting_time) {
            this.props.onVotingEnd(this.props.currentSession.id);
        }
    }
}
