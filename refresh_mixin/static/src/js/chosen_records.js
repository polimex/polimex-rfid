/** @odoo-module **/

import {EventBus} from "@odoo/owl";
import {useDeleteRecords, useExportRecords} from "@web/views/view_hook";

/**
 * Delete and Export ask in a dialog, and core reads what is ticked only once the
 * user has answered. The screen may read its records again behind the dialog: a
 * refresh makes a new list, sorting puts new records in the same one. So both go on
 * with the records that were ticked when they were chosen. When all records of the
 * search are chosen, they take what it finds at the answer, as core does.
 */
export function useActionsOnChosen(controller) {
    let chosen = null;
    const model = Object.create(controller.model, {root: {get: () => chosen}});
    const onChosen =
        (action) =>
        (...args) => {
            const {root} = controller.model;
            chosen = Object.create(root, {selection: {value: root.selection}});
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
