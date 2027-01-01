import { registry } from "@web/core/registry";

/**
 * A guard looks why a module is silent: it is switched off in Odoo, and the
 * events of today say so in one row, with how many times it was refused.
 *
 * Pre-conditions (HttpCase fixture): the module "Test Stack" was refused twice;
 * an event of another module began after the first refusal and ended before the
 * last one.
 */
registry.category("web_tour.tours").add("hr_rfid_a_refused_module_is_seen_tour", {
    steps: () => [
        {
            content: "The events of today are shown",
            trigger: ".o_searchview .o_facet_value:contains(Events from today)",
        },
        {
            content: "The refused module has one row, and it was refused twice",
            trigger:
                ".o_list_view:not(:has(.o_data_row:contains(Test Stack) ~ .o_data_row:contains(Test Stack))) .o_data_row:contains(Test Stack):contains(Webstack is not active) td[name='occurrences']:contains(2)",
        },
        {
            content: "It goes on, so it is above what began later and ended",
            trigger:
                ".o_list_view .o_data_row:contains(Test Stack) ~ .o_data_row:contains(Began later and ended)",
        },
        {
            content: "Open it",
            trigger: ".o_data_row:contains(Test Stack) td[name='error_description']",
            run: "click",
        },
        {
            content: "The form names the module and the reason",
            trigger:
                ".o_form_view:has(.o_field_widget[name='name']:contains(/^System Event on Test Stack$/)) .o_field_widget[name='error_description']:contains(Webstack is not active)",
        },
        {
            content: "And how many times",
            trigger: ".o_form_view .o_field_widget[name='occurrences']:contains(2)",
        },
        {
            content: "Back to the list",
            trigger: ".o_breadcrumb .o_back_button",
            run: "click",
        },
        {
            content: "The list is shown again",
            trigger: ".o_list_view .o_data_row:contains(Test Stack)",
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
    },
    {
        content: "Open the filters",
        trigger: ".o_searchview_dropdown_toggler:not(.show)",
        run: "click",
    },
    {
        content: `Choose "${period}"`,
        trigger: `.o_filter_menu .o_menu_item:contains(/^${period}$/)`,
        run: "click",
    },
    {
        content: "Close the filters",
        trigger: ".o_searchview_dropdown_toggler.show",
        run: "click",
    },
    {
        content: "The trouble that goes on is there, the ended one is not",
        trigger: `.o_action:has(.o_facet_value:contains(${period})):not(:has(.o_data_row:contains(Ended long ago))) .o_data_row:contains(Still going on)`,
    },
];

/**
 * A guard looks at the events of last week and of this week. What began last
 * week, or before it, and still goes on is in both.
 */
registry.category("web_tour.tours").add("hr_rfid_the_events_of_a_week_tour", {
    steps: () => [
        ...onlyThePeriod("Events from last week"),
        ...onlyThePeriod("Events from this week"),
    ],
});
