/** @odoo-module **/

import { registry } from "@web/core/registry";

/**
 * A guard looks why a module is silent: it is switched off in Odoo, and the
 * events of today say so in one row, with how many times it was refused.
 *
 * Pre-conditions (HttpCase fixture): the module "Test Stack" was refused twice.
 */
registry.category("web_tour.tours").add("hr_rfid_a_refused_module_is_seen_tour", {
    test: true,
    steps: () => [
        {
            content: "The events of today are shown",
            trigger: ".o_searchview .o_facet_value:contains(Events from today)",
            isCheck: true,
        },
        {
            content: "The refused module has one row, and it was refused twice",
            trigger:
                ".o_list_view:not(:has(.o_data_row:eq(1))) .o_data_row:contains(Test Stack):contains(Webstack is not active) td[name='occurrences']:containsExactText(2)",
            isCheck: true,
        },
        {
            content: "Open it",
            trigger: ".o_data_row td[name='error_description']",
            run: "click",
        },
        {
            content: "The form names the module and the reason",
            trigger:
                ".o_form_view:has(.o_field_widget[name='name']:containsExactText(System Event on Test Stack)) .o_field_widget[name='error_description']:contains(Webstack is not active)",
            isCheck: true,
        },
        {
            content: "And how many times",
            trigger:
                ".o_form_view .o_field_widget[name='occurrences']:containsExactText(2)",
            isCheck: true,
        },
        {
            content: "Back to the list",
            trigger: ".o_breadcrumb .o_back_button",
            run: "click",
        },
        {
            content: "The list is shown again",
            trigger: ".o_list_view .o_data_row:contains(Test Stack)",
            isCheck: true,
        },
    ],
});

const onlyThePeriod = (period) => [
    {
        content: "Remove the filter that is on",
        trigger: ".o_searchview .o_facet_remove",
        run: "click",
    },
    {
        content: "Without it the ended trouble is shown too",
        trigger: ".o_data_row:contains(Ended long ago)",
        isCheck: true,
    },
    {
        content: "Open the filters",
        trigger: ".o_searchview_dropdown_toggler",
        run: "click",
    },
    {
        content: `Choose "${period}"`,
        trigger: `.o_filter_menu .o_menu_item:containsExactText(${period})`,
        run: "click",
    },
    {
        content: "Close the filters",
        trigger: ".o_searchview_dropdown_toggler",
        extra_trigger: ".o_filter_menu",
        run: "click",
    },
    {
        content: "The trouble that goes on is there, the ended one is not",
        trigger: `.o_action:has(.o_facet_value:contains(${period})):not(:has(.o_data_row:contains(Ended long ago))) .o_data_row:contains(Still going on)`,
        isCheck: true,
    },
];

/**
 * A guard looks at the events of last week and of this week. What began last
 * week, or before it, and still goes on is in both.
 */
registry.category("web_tour.tours").add("hr_rfid_the_events_of_a_week_tour", {
    test: true,
    steps: () => [
        ...onlyThePeriod("Events from last week"),
        ...onlyThePeriod("Events from this week"),
    ],
});
