import { registry } from "@web/core/registry";

/**
 * E2E tour - an officer approves a module with newer firmware.
 *
 * Pre-conditions (HttpCase fixture): one module that has sent its key, opened
 * from the list by its serial number, 470020.
 */
registry.category("web_tour.tours").add("hr_rfid_module_approval_tour", {
    steps: () => [
        {
            content: "Open the menu of filters",
            trigger: ".o_searchview_dropdown_toggler",
            run: "click",
        },
        {
            content: "Only the modules that wait",
            trigger: ".o_filter_menu .o-dropdown-item:contains(Waiting for Approval)",
            run: "click",
        },
        {
            content: "The filter is on: a module that has sent no key is not shown",
            trigger:
                ".o_action_manager:has(.o_facet_value:contains(Waiting for Approval))" +
                ":not(:has(.o_kanban_record:contains(470021)))",
        },
        {
            content: "Open the module",
            trigger: ".o_kanban_record:contains(470020)",
            run: "click",
        },
        {
            content: "It says that it waits, with the code to compare",
            trigger:
                ".o_form_view:has(.alert-info) [name='ws_check_code']:contains(/^[0-9a-f]{8}$/)",
        },
        {
            content: "There is nothing to turn on before the approval",
            trigger: ".o_form_view:not(:has(button[name='action_ws_enable']))",
        },
        {
            content: "Approve it",
            trigger: ".o_statusbar_buttons button[name='action_ws_allow']",
            run: "click",
        },
        {
            content: "Approved: the notice and the button are gone",
            trigger:
                ".o_form_view:not(:has(.alert-info)):not(:has(button[name='action_ws_allow'])) " +
                "button[name='action_ws_disable']",
        },
        {
            content: "A new key can be asked for",
            trigger: ".o_form_view button[name='action_ws_rekey']:contains(New Key)",
        },
    ],
});
