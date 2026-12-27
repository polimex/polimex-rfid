/** @odoo-module **/

import {patch} from "@web/core/utils/patch";
import {SelectionBox} from "@web/views/view_components/selection_box";

/**
 * Core keeps the records it was opened with, because a reload used to leave
 * nothing ticked and the box went away. Here the ticks stay (see keepTicked), so
 * the box reads the records of now: its count, and "Unselect All". Written as in
 * core's own DocumentsSelectionBox (Enterprise), which must be able to do it
 * once more on top of this one.
 */
patch(SelectionBox.prototype, {
    setup() {
        super.setup();
        Object.defineProperty(this, "root", {
            configurable: true,
            get: () => this.props.root,
        });
    },
});
