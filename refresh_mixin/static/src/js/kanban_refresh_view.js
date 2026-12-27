/** @odoo-module **/

import {kanbanView} from "@web/views/kanban/kanban_view";
import {registry} from "@web/core/registry";
import {RefreshSelectionBox} from "@refresh_mixin/js/selection_box";
import {rememberTicked, startOfRange, useBusRefresh} from "@refresh_mixin/js/use_bus_refresh";
import {useActionsOnChosen} from "@refresh_mixin/js/chosen_records";

class KanbanRefreshController extends kanbanView.Controller {
    static components = {
        ...kanbanView.Controller.components,
        SelectionBox: RefreshSelectionBox,
    };

    setup() {
        super.setup();
        useActionsOnChosen(this);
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

class KanbanRefreshRenderer extends kanbanView.Renderer {
    toggleSelection() {
        this.lastCheckedRecord = startOfRange(this.props.list);
        super.toggleSelection(...arguments);
        rememberTicked(this.props.list, this.lastCheckedRecord);
    }
}

registry.category("views").add("kanban_refresh_view", {
    ...kanbanView,
    Controller: KanbanRefreshController,
    Renderer: KanbanRefreshRenderer,
});
