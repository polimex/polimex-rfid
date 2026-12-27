/** @odoo-module **/

import {listView} from "@web/views/list/list_view";
import {registry} from "@web/core/registry";
import {RefreshSelectionBox} from "@refresh_mixin/js/selection_box";
import {rememberTicked, startOfRange, useBusRefresh} from "@refresh_mixin/js/use_bus_refresh";
import {useActionsOnChosen} from "@refresh_mixin/js/chosen_records";

class ListRefreshController extends listView.Controller {
    static components = {
        ...listView.Controller.components,
        SelectionBox: RefreshSelectionBox,
    };

    setup() {
        super.setup();
        useActionsOnChosen(this);
        useBusRefresh({resModel: this.props.resModel, model: this.model});
    }
}

class ListRefreshRenderer extends listView.Renderer {
    toggleRecordSelection() {
        this.lastCheckedRecord = startOfRange(this.props.list);
        super.toggleRecordSelection(...arguments);
        rememberTicked(this.props.list, this.lastCheckedRecord);
    }
}

registry.category("views").add("list_refresh_view", {
    ...listView,
    Controller: ListRefreshController,
    Renderer: ListRefreshRenderer,
});
