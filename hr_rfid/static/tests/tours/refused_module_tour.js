odoo.define("hr_rfid.refused_module_tour", function (require) {
"use strict";

const tour = require("web_tour.tour");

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
            ".o_data_row:contains(Test Stack):contains(Webstack is not active) td.o_list_number:contains(2)",
        run: () => {
            const rows = document.querySelectorAll(".o_list_view .o_data_row").length;
            if (rows !== 1) {
                console.error(`One row was expected for the refused module, not ${rows}`);
            }
        },
    },
    {
        content: "Open it",
        trigger: ".o_data_row td:contains(Webstack is not active)",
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

const onlyThePeriod = (period) => [
    {
        content: "Remove the filter that is on",
        trigger: ".o_searchview .o_facet_remove",
    },
    {
        content: "Without it all are shown, and on top the one that still goes on",
        trigger: ".o_data_row:contains(Ended long ago)",
        run: () => {
            const first = document.querySelector(".o_list_view .o_data_row").textContent;
            if (!first.includes("Still going on")) {
                console.error(`The first event is "${first}"`);
            }
        },
    },
    {
        content: "Open the filters",
        trigger: ".o_filter_menu > button",
    },
    {
        content: `Choose "${period}"`,
        trigger: `.o_filter_menu .o_menu_item > a:contains(${period})`,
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

});
