/** @odoo-module **/

import {EventBus} from "@odoo/owl";
import {useDeleteRecords, useExportRecords} from "@web/views/view_hook";

/**
 * Delete and Export ask in a dialog, and core reads what is ticked only once the
 * user has answered. The screen may refresh behind the dialog, so both go on with
 * the records that were on it when they were chosen, as core does for Archive. When
 * all records of the search are chosen, all three take what it finds at the answer.
 */
export function useActionsOnChosen(controller) {
    let chosen = null;
    const model = Object.create(controller.model, {root: {get: () => chosen}});
    const onChosen =
        (action) =>
        (...args) => {
            chosen = controller.model.root;
            return action(...args);
        };
    controller.deleteRecordsWithConfirmation = onChosen(useDeleteRecords(model));
    controller.exportRecords = onChosen(
        useExportRecords(
            // The export of the whole list, without a dialog, stays with core.
            {model, searchModel: new EventBus()},
            controller.props.context,
            () => controller.getExportableFields()
        )
    );
}
