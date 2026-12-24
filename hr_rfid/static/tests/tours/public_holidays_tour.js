import { registry } from "@web/core/registry";

/**
 * E2E tour - own hours on public holidays.
 *
 * Process: the manager opens a time schedule, switches on "Own Hours on Public
 * Holidays" and is warned that the Holiday row has no hours; opens "Details",
 * types 10:00 - 14:00 in the first Holiday row and saves. Opened again, the
 * schedule warns about nothing, and its button lists the public holidays.
 *
 * Pre-conditions (HttpCase fixture): the schedule has hours on weekdays only,
 * one public holiday of the company is ahead.
 */
const holidayRow =
    ".modal .o_field_widget[name='interval_ids'] tr.o_data_row:has(td[name='day']:contains(/^Holiday/)):has(td[name='number']:contains(/^1$/))";

registry.category("web_tour.tours").add("hr_rfid_public_holidays_tour", {
    steps: () => [
        {
            content: "A public holiday is a day like any other: no warning yet",
            trigger: ".o_form_view:not(:has(.alert-warning:visible))",
        },
        {
            content: "Switch on the hours on public holidays",
            trigger: ".o_field_widget[name='use_holidays'] input",
            run: "click",
        },
        {
            content: "The Holiday row is empty and the form says so",
            trigger: ".o_form_view .alert-warning:contains(nobody is let in)",
        },
        {
            content: "Save the schedule",
            trigger: ".o_form_button_save",
            run: "click",
        },
        {
            content: "The holiday ahead is counted",
            trigger:
                "button[name='action_public_holidays'] .o_stat_value:contains(/^1$/)",
        },
        {
            content: "Details",
            trigger: ".oe_stat_button:has(.o_stat_text:contains(Details))",
            run: "click",
        },
        {
            content: "The first Holiday row",
            trigger: `${holidayRow} td[name='begin']`,
            run: "click",
        },
        {
            content: "From 10:00",
            trigger: ".modal .o_selected_row .o_field_widget[name='begin'] input",
            run: "edit 10:00",
        },
        {
            content: "To 14:00",
            trigger: ".modal .o_selected_row .o_field_widget[name='end'] input",
            run: "edit 14:00",
        },
        {
            content: "Save the hours",
            trigger: ".modal button[name='save_ts']",
            run: "click",
        },
        {
            content: "The schedules are listed; open this one again",
            trigger:
                "body:not(:has(.modal)) .o_kanban_record:contains(HolidayTour), " +
                "body:not(:has(.modal)) .o_data_row td:contains(HolidayTour)",
            run: "click",
        },
        {
            content: "Nothing is missing any more",
            trigger:
                ".o_form_view:has([name='action_public_holidays']):not(:has(.alert-warning:visible))",
        },
        {
            content: "See which days these are",
            trigger: "button[name='action_public_holidays']",
            run: "click",
        },
        {
            content: "The public holiday of the company is listed",
            trigger: ".o_list_view .o_data_row:contains(Holiday)",
        },
    ],
});
