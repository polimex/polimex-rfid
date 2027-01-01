import { registry } from "@web/core/registry";

/**
 * The organiser looks at the votes of today.
 *
 * Pre-conditions (HttpCase fixture): "Voted Now" voted now, "Voted Before" two
 * days ago.
 */
registry.category("web_tour.tours").add("elections_votes_of_today_tour", {
    steps: () => [
        {
            content: "Both votes are listed",
            trigger: ".o_list_view:has(.o_data_row:contains(Voted Before)) .o_data_row:contains(Voted Now)",
        },
        {
            content: "Open the filters",
            trigger: ".o_searchview_dropdown_toggler:not(.show)",
            run: "click",
        },
        {
            content: "Choose the votes of today",
            trigger: ".o_filter_menu .o_menu_item:contains(/^Today Votes$/)",
            run: "click",
        },
        {
            content: "Only the vote of today is left",
            trigger:
                ".o_list_view:not(:has(.o_data_row:contains(Voted Before))) .o_data_row:contains(Voted Now)",
        },
    ],
});
