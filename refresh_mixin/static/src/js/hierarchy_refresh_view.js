/** @odoo-module **/

import {hierarchyView} from "@web_hierarchy/hierarchy_view";
import {registry} from "@web/core/registry";
import {useBusRefresh} from "@refresh_mixin/js/use_bus_refresh";

class HierarchyRefreshController extends hierarchyView.Controller {
    setup() {
        super.setup();
        const model = this.model;
        useBusRefresh({
            resModel: this.props.resModel,
            model,
            reload: (recordIds) => {
                if (recordIds && !recordIds.some((id) => model.resIds.includes(id))) {
                    return;
                }
                // Without a search load() reads the top records only and closes the
                // branches the user opened; reload() reads what is shown.
                if (recordIds && model.isSearchDefaultOrEmpty()) {
                    return model.reload();
                }
                return model.load();
            },
        });
    }
}

registry.category("views").add("hierarchy_refresh_view", {
    ...hierarchyView,
    Controller: HierarchyRefreshController,
});
