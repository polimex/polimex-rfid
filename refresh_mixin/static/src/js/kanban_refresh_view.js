/** @odoo-module **/

import {kanbanView} from "@web/views/kanban/kanban_view";
import {registry} from "@web/core/registry";
import {useState} from "@odoo/owl";
import {useActionsOnChosen} from "@refresh_mixin/js/chosen_records";
import {RefreshSelectionBox} from "@refresh_mixin/js/selection_box";
import {rememberTicked, startOfRange, useBusRefresh} from "@refresh_mixin/js/use_bus_refresh";

class KanbanRefreshController extends kanbanView.Controller {
    static components = {
        ...kanbanView.Controller.components,
        SelectionBox: RefreshSelectionBox,
    };

    setup() {
        super.setup();
        useActionsOnChosen(this);
        // Core gives it only to the renderer; read from here, the view is drawn
        // again when the new card is opened or closed.
        this.newCard = useState(this.quickCreateState);
        useBusRefresh({
            resModel: this.props.resModel,
            model: this.model,
            isWriting: () => this.isNewCardShown(),
        });
    }

    /**
     * Core keeps the id of the group when its column goes away (a search,
     * another grouping) before the new card is closed.
     */
    isNewCardShown() {
        const {groupId} = this.newCard;
        return Boolean(
            groupId &&
                this.model.root.groups?.some(
                    (group) => group.id === groupId && !group.isFolded
                )
        );
    }
}

class KanbanRefreshRenderer extends kanbanView.Renderer {
    /** A range begins at the card ticked last, also when a refresh read it again. */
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
