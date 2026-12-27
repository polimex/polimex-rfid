/** @odoo-module **/

import {SelectionBox} from "@web/views/view_components/selection_box";

/**
 * Core keeps the records it was opened with, because a reload used to leave
 * nothing ticked and the box went away. Here the ticks stay (see keepTicked), so
 * the box reads the records of now: its count, and "Unselect All". Written as
 * core's own DocumentsSelectionBox (Enterprise), and like it given only to the
 * views that need it.
 */
export class RefreshSelectionBox extends SelectionBox {
    setup() {
        super.setup();
        Object.defineProperty(this, "root", {get: () => this.props.root});
    }
}
