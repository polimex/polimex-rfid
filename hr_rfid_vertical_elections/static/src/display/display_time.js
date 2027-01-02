/** @odoo-module **/

import { useInterval } from "@hr_rfid_vertical_elections/display/useInterval";

import { Component, signal, xml } from "@odoo/owl";

export class DisplayTime extends Component {
    static template = xml`<div class="d-flex flex-column justify-content-center"><span class="display-6" t-out="this.currentTime().toFormat('T')"/><span class="smaller" t-out="this.currentTime().toFormat('DDDD')"/></div>`;

    currentTime = signal(luxon.DateTime.now());

    setup() {
        // Update the current time every second
        useInterval(() => this.currentTime.set(luxon.DateTime.now()), 1000);
    }
}
