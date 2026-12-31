import { registry } from "@web/core/registry";

const only = (filter, shown, hidden) => [
    {
        content: "Open the filters",
        trigger: ".o_searchview_dropdown_toggler:not(.show)",
        run: "click",
    },
    {
        content: `Choose "${filter}"`,
        trigger: `.o_filter_menu .o_menu_item:contains(/^${filter}$/)`,
        run: "click",
    },
    {
        content: "Close the filters",
        trigger: ".o_searchview_dropdown_toggler.show",
        run: "click",
    },
    {
        content: `${shown} is shown, ${hidden} is not`,
        trigger: `.o_action:has(.o_facet_value:contains(${filter})):not(:has(.o_data_row:contains(${hidden}))) .o_data_row:contains(${shown})`,
    },
    {
        content: "Remove the filter",
        trigger: `.o_searchview_facet:contains(${filter}) .o_facet_remove`,
        run: "click",
    },
    {
        content: "Both are shown again",
        trigger: `.o_action:has(.o_data_row:contains(${hidden})) .o_data_row:contains(${shown})`,
    },
];

/**
 * A guard looks for the cards that are over, and for the ones that have not
 * begun. A card is given to the minute, so an hour ago and an hour from now are
 * not the same, also on the same day.
 *
 * Pre-conditions (HttpCase fixture): a card over an hour ago, one that is over
 * in an hour, and one that begins in an hour.
 */
registry.category("web_tour.tours").add("hr_rfid_card_filters_by_the_hour_tour", {
    steps: () => [
        ...only("Expired", "Over an hour ago", "Over in an hour"),
        ...only("Activate in Future", "Begins in an hour", "Over in an hour"),
    ],
});
