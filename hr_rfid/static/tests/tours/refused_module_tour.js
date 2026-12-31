/** @odoo-module **/

import tour from "web_tour.tour";

const look = () => {};

/**
 * A guard looks why a module is silent: it is switched off in Odoo, and the
 * events of today say so in one row, with how many times it was refused.
 *
 * Pre-conditions (HttpCase fixture): the module "Test Stack" was refused twice.
 */
tour.register("hr_rfid_a_refused_module_is_seen_tour", {test: true}, [
    {
        content: "The events of today are shown",
        trigger: ".o_searchview .o_facet_value:contains(Events from today)",
        run: look,
    },
    {
        content: "The refused module was refused twice",
        trigger:
            ".o_data_row:contains(Test Stack):contains(Webstack is not active) td[name='occurrences']:contains(2)",
        run: () => {
            const rows = document.querySelectorAll(".o_list_view .o_data_row").length;
            if (rows !== 1) {
                console.error(`One row was expected for the refused module, not ${rows}`);
            }
        },
    },
    {
        content: "Open it",
        trigger: ".o_data_row td[name='error_description']",
    },
    {
        content: "The form names the reason",
        trigger:
            ".o_form_view .o_field_widget[name='error_description']:contains(Webstack is not active)",
        run: () => {
            const title = document
                .querySelector(".o_form_view .oe_title .o_field_widget[name='name']")
                .textContent.trim();
            if (title !== "System Event on Test Stack") {
                console.error(`The form names the module as "${title}"`);
            }
        },
    },
    {
        content: "And how many times",
        trigger: ".o_form_view .o_field_widget[name='occurrences']:contains(2)",
        run: look,
    },
    {
        content: "Back to the list",
        trigger: ".breadcrumb-item.o_back_button",
    },
    {
        content: "The list is shown again",
        trigger: ".o_list_view .o_data_row:contains(Test Stack)",
        run: look,
    },
]);

/**
 * A guard opens the events: the trouble that goes on is the first row, though
 * it began before the others.
 */
tour.register("hr_rfid_a_refusal_that_goes_on_is_first_tour", {test: true}, [
    {
        content: "What happened once today is shown",
        trigger: ".o_list_view .o_data_row:contains(Happened once today)",
        run: look,
    },
    {
        content: "The refusal that goes on is above it",
        trigger: ".o_list_view .o_data_row:first:contains(Refused since last week)",
        run: look,
    },
]);

const onlyThePeriod = (period) => [
    {
        content: "Remove the filter that is on",
        trigger: ".o_searchview .o_facet_remove",
    },
    {
        content: "Without it the ended trouble is shown too",
        trigger: ".o_data_row:contains(Ended long ago)",
        run: look,
    },
    {
        content: "Open the filters",
        trigger: ".o_filter_menu > button",
    },
    {
        content: `Choose "${period}"`,
        trigger: `.o_filter_menu .o_menu_item:contains(${period})`,
    },
    {
        content: "Close the filters",
        trigger: ".o_filter_menu > button",
        extra_trigger: `.o_searchview .o_facet_value:contains(${period})`,
    },
    {
        content: "The trouble that goes on is there, the ended one is not",
        trigger: ".o_list_view:not(:has(.o_data_row:contains(Ended long ago))) .o_data_row:contains(Still going on)",
        extra_trigger: `.o_searchview .o_facet_value:contains(${period})`,
        run: look,
    },
];

/**
 * A guard looks at the events of last week and of this week. What began last
 * week, or before it, and still goes on is in both.
 */
tour.register("hr_rfid_the_events_of_a_week_tour", {test: true}, [
    ...onlyThePeriod("Events from last week"),
    ...onlyThePeriod("Events from this week"),
]);
