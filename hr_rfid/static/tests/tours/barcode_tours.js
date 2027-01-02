import { registry } from "@web/core/registry";
import { offeredToSearch } from "./find_card";

/*
 * E2E tours of the barcode screens. The records are made by
 * tests/test_barcode_tours.py, by posting what a module sends.
 *
 * Only technical names in the selectors: the tours run in any language.
 */

const ROW = ".o_list_view:not(.o_view_sample_data) .o_data_row";
// A row with this text and, in the same list, none with the other one.
const ONLY = (shown, hidden) =>
    `.o_list_view:not(:has(.o_data_row:contains(${hidden}))) .o_data_row:contains(${shown})`;

/**
 * Switches a filter of the scans on or off, by its place in the menu: last 7
 * days, refused, not confirmed, not opened.
 */
const REFUSED = 1;
const NOT_OPENED = 3;
const toggleFilter = (place, content) => [
    {
        content: `${content}: open the search menu`,
        trigger: ".o_searchview_dropdown_toggler:not(.show)",
        run: "click",
    },
    {
        content,
        trigger: `.o_filter_menu .o_menu_item:eq(${place})`,
        run: "click",
    },
    {
        content: `${content}: close the search menu`,
        trigger: ".o_searchview_dropdown_toggler.show",
        run: "click",
    },
];

/**
 * Process 3: the security officer is asked why somebody's code did not open.
 * Finds the refused scan, reads who and why, then the one that was approved
 * but not opened (process 4).
 */
registry.category("web_tour.tours").add("hr_rfid_barcode_scans_tour", {
    steps: () => [
        {
            content: "The scans of the last days are listed",
            trigger: `${ROW}:contains(TOUR-UNKNOWN)`,
        },
        {
            content: "with the filter of the last days on",
            trigger: ".o_searchview_facet",
        },
        ...toggleFilter(REFUSED, "Show the refused scans only"),
        {
            content: "The refused scan is there and the approved one is not",
            trigger: ONLY("TOUR-UNKNOWN", "BarcodeTour Petrova"),
        },
        {
            content: "Open the refused scan",
            trigger: `${ROW}:contains(TOUR-UNKNOWN) .o_data_cell[name='code']`,
            run: "click",
        },
        {
            content: "The form says which code it was",
            trigger: ".o_form_view .o_field_widget[name='code']:contains(TOUR-UNKNOWN)",
        },
        {
            content: "and why it was refused",
            trigger: ".o_form_view .o_field_widget[name='reason']:not(.o_field_empty)",
        },
        {
            content: "and at which door",
            trigger: ".o_form_view .o_field_widget[name='door_id'] a, .o_form_view .o_field_widget[name='door_id']:not(.o_field_empty)",
        },
        {
            content: "Back to the list",
            trigger: ".o_back_button",
            run: "click",
        },
        {
            content: "The filter is still on",
            trigger: ONLY("TOUR-UNKNOWN", "BarcodeTour Petrova"),
        },
        ...toggleFilter(REFUSED, "Show the others too"),
        {
            content: "Both are listed",
            trigger: `.o_list_view:has(.o_data_row:contains(TOUR-UNKNOWN)) .o_data_row:contains(BarcodeTour Petrova)`,
        },
        ...toggleFilter(NOT_OPENED, "Show the scans approved but not opened"),
        {
            content: "Only the approved one that stayed shut is left",
            trigger: ONLY("BarcodeTour Petrova", "TOUR-UNKNOWN"),
        },
        ...toggleFilter(NOT_OPENED, "Show the others again"),
        {
            content: "Search by the code itself",
            trigger: "input.o_searchview_input",
            run: "edit TOUR-UNKNOWN",
        },
        offeredToSearch("TOUR-UNKNOWN"),
        {
            content: "with Enter",
            trigger: "input.o_searchview_input",
            run: "press Enter",
        },
        {
            content: "The scan of that code is found",
            trigger: ONLY("TOUR-UNKNOWN", "BarcodeTour Petrova"),
        },
    ],
});

/**
 * Process 8: the manager handles a failed request again.
 */
registry.category("web_tour.tours").add("hr_rfid_barcode_exchange_tour", {
    steps: () => [
        {
            content: "The failed request is listed; the one that went well is not",
            trigger: ONLY("BarcodeTour Module", "BarcodeTour Healthy"),
        },
        {
            content: "Open it",
            trigger: `${ROW}:contains(BarcodeTour Module) .o_data_cell[name='webstack_id']`,
            run: "click",
        },
        {
            content: "The error is shown",
            trigger: ".o_form_view .o_field_widget[name='error']:not(.o_field_empty)",
        },
        {
            content: "Handle it again",
            trigger: ".o_form_view .o_statusbar_buttons button[name='action_reprocess']",
            run: "click",
        },
        {
            content: "It says how it went",
            trigger: ".o_notification:has(.o_notification_bar.bg-success)",
        },
        {
            content: "It went well: the button and the error are gone",
            trigger:
                ".o_form_view:not(:has(button[name='action_reprocess'])):not(:has(.o_field_widget[name='error']))",
        },
        {
            content: "and its scan is recorded",
            trigger: ".o_field_widget[name='scan_ids'] .o_data_row:contains(TOUR-LATER)",
        },
    ],
});

/**
 * The system administrator, who may change the validators of every company,
 * orders them by dragging.
 */
registry.category("web_tour.tours").add("hr_rfid_barcode_validators_order_tour", {
    steps: () => [
        {
            content: "Drag it before the others",
            trigger: `${ROW}:contains(BarcodeTour Validator) .o_row_handle`,
            run: "drag_and_drop .o_data_row:first-child .o_row_handle",
        },
        {
            content: "It is the first one now",
            trigger: ".o_list_view .o_data_row:first-child:contains(BarcodeTour Validator)",
        },
    ],
});

/**
 * Setting up which codes are checked and in what order.
 */
registry.category("web_tour.tours").add("hr_rfid_barcode_validators_tour", {
    steps: () => [
        {
            content: "The built-in validator, of every company, is there and cannot be switched off",
            trigger: `${ROW} .o_field_widget[name='active'] input:disabled`,
        },
        {
            content: "Add a validator",
            trigger: ".o_list_button_add",
            run: "click",
        },
        {
            content: "Name it",
            trigger: ".o_selected_row .o_field_widget[name='name'] input",
            run: "edit BarcodeTour Validator",
        },
        {
            content: "Put it before the others",
            trigger: ".o_selected_row .o_field_widget[name='sequence'] input",
            run: "edit 1",
        },
        {
            content: "Type a pattern that cannot be read",
            trigger: ".o_selected_row .o_field_widget[name='pattern'] input",
            run: "edit [0-9",
        },
        {
            content: "Save it",
            trigger: ".o_list_button_save",
            run: "click",
        },
        {
            content: "It is refused with an explanation",
            trigger: ".modal:contains([0-9) .modal-footer button.btn-primary",
            run: "click",
        },
        {
            content: "Correct the pattern",
            trigger: ".o_selected_row .o_field_widget[name='pattern'] input",
            run: "edit T[0-9]{4}",
        },
        {
            content: "Save it",
            trigger: ".o_list_button_save",
            run: "click",
        },
        {
            content: "It is saved",
            trigger: `${ROW}:not(.o_selected_row):contains(BarcodeTour Validator)`,
        },
        {
            content: "Switch it off",
            trigger:
                ".o_data_row:contains(BarcodeTour Validator) .o_field_widget[name='active'] input:checked",
            run: "click",
        },
        {
            content: "It is off",
            trigger:
                ".o_data_row:contains(BarcodeTour Validator) .o_field_widget[name='active'] input:not(:checked)",
        },
        {
            content: "Open the list again",
            trigger: ".o_pager_counter, .o_control_panel .o_breadcrumb",
            run() {
                window.location.reload();
            },
            expectUnloadPage: true,
        },
        {
            content: "It is the first one, and still listed though off, so it can be switched on",
            trigger:
                ".o_data_row:first-child:contains(BarcodeTour Validator) .o_field_widget[name='active'] input:not(:checked)",
            run: "click",
        },
        {
            content: "It is on again",
            trigger:
                ".o_data_row:contains(BarcodeTour Validator) .o_field_widget[name='active'] input:checked",
        },
    ],
});

/**
 * Process 6: the installer opens the module after its first contact and finds
 * the barcode readers and their door; from there, the scans of the module.
 */
registry.category("web_tour.tours").add("hr_rfid_barcode_module_tour", {
    steps: () => [
        {
            content: "Open the Barcode page",
            trigger: ".o_form_view .o_notebook .nav-link[name='barcode']",
            run: "click",
        },
        {
            content: "It warns that the module checks receipts itself",
            trigger: ".o_notebook_content .alert-warning",
        },
        {
            content: "It names the door",
            trigger:
                ".o_notebook_content .o_field_widget[name='barcode_door_id']:not(.o_field_empty)",
        },
        {
            content: "It lists both readers",
            trigger:
                ".o_notebook_content .o_field_widget[name='barcode_reader_ids'] .o_data_row:nth-child(2)",
        },
        {
            content: "Open the scans of the module",
            trigger: "button[name='action_open_barcode_scans']",
            run: "click",
        },
        {
            content: "They are the scans of this module only",
            trigger: ONLY("TOUR-UNKNOWN", "TOUR-ELSEWHERE"),
        },
    ],
});
