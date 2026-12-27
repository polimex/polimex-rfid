/** @odoo-module **/

import {kanbanView} from "@web/views/kanban/kanban_view";
import {registry} from "@web/core/registry";
import {useState} from "@odoo/owl";
import {findAgain, placeOf, useBusRefresh} from "@refresh_mixin/js/use_bus_refresh";

class KanbanRefreshController extends kanbanView.Controller {
    setup() {
        super.setup();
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
    /** A range begins at the card ticked last, also when it was read again. */
    toggleSelection(record) {
        this.lastCheckedRecord = findAgain(this.props.list, this.lastCheckedPlace);
        super.toggleSelection(...arguments);
        this.lastCheckedPlace = placeOf(this.props.list, record);
    }
}

registry.category("views").add("kanban_refresh_view", {
    ...kanbanView,
    Controller: KanbanRefreshController,
    Renderer: KanbanRefreshRenderer,
});
