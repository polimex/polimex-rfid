import { registry } from "@web/core/registry";

/**
 * E2E tour - a controller has lost two of its three cards.
 *
 * An officer opens the controller, sees how many cards it holds and what is
 * missing, reads the warning in its system events and does what it says.
 */
registry.category("web_tour.tours").add("hr_rfid_cards_are_counted_tour", {
    steps: () => [
        {
            content: "Go to what the controller says about itself",
            trigger: ".o_notebook .nav-link[name='current_status']",
            run: "click",
        },
        {
            content: "It holds one card",
            trigger: ".o_field_widget[name='cards_count']:contains(/^1$/)",
        },
        {
            content: "When it said so",
            trigger: ".o_field_widget[name='cards_counted_at']:contains(/[0-9]/)",
        },
        {
            content: "Two are missing",
            trigger: ".o_field_widget[name='cards_difference']:contains(-2)",
        },
        {
            content: "Open its system events",
            trigger: ".oe_stat_button:contains(System Events)",
            run: "click",
        },
        {
            content: "The warning says what to press",
            trigger: ".o_list_view .o_data_row:contains(Reload cards)",
        },
        {
            content: "Back to the controller",
            trigger: ".o_breadcrumb .o_back_button a, .breadcrumb-item.o_back_button a",
            run: "click",
        },
        {
            content: "Open the menu the warning names",
            trigger: ".o_form_view .o_cp_action_menus button:has([data-icon='more_vert'])",
            run: "click",
        },
        {
            content: "Press Reload cards",
            trigger: ".o-dropdown-item:contains(Reload cards)",
            run: "click",
        },
        {
            content: "It is on its way",
            trigger: ".o_notification",
        },
    ],
});
