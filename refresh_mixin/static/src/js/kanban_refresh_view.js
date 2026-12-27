/** @odoo-module **/

import {kanbanView} from "@web/views/kanban/kanban_view";
import {registry} from "@web/core/registry";
import {useBusRefresh} from "@refresh_mixin/js/use_bus_refresh";

class KanbanRefreshController extends kanbanView.Controller {
    setup() {
        super.setup();
        useBusRefresh({
            resModel: this.props.resModel,
            model: this.model,
            isWriting: () => this.isNewCardShown(),
        });
    }

    /**
     * Core leaves `isOpen` true when the column of the new card goes away (a
     * search, another grouping) before the card is closed.
     */
    isNewCardShown() {
        const {isOpen, id} = this.quickCreateState;
        return (
            isOpen &&
            (this.model.root.groups || []).some(
                (group) => group.id === id && !group.isFolded
            )
        );
    }
}

registry.category("views").add("kanban_refresh_view", {
    ...kanbanView,
    Controller: KanbanRefreshController,
});
