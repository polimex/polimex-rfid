/** @odoo-module **/

import {listView} from "@web/views/list/list_view";
import {registry} from "@web/core/registry";
import {findAgain, placeOf, useBusRefresh} from "@refresh_mixin/js/use_bus_refresh";

class ListRefreshController extends listView.Controller {
    setup() {
        super.setup();
        useBusRefresh({resModel: this.props.resModel, model: this.model});
    }
}

class ListRefreshRenderer extends listView.Renderer {
    /** A range begins at the row ticked last, also when it was read again. */
    toggleRecordSelection(record) {
        if (!this.canSelectRecord) {
            return; // as core does: nothing is ticked while a row is written in
        }
        this.lastCheckedRecord = findAgain(this.props.list, this.lastCheckedPlace);
        super.toggleRecordSelection(...arguments);
        this.lastCheckedPlace = placeOf(this.props.list, record);
    }
}

registry.category("views").add("list_refresh_view", {
    ...listView,
    Controller: ListRefreshController,
    Renderer: ListRefreshRenderer,
});
