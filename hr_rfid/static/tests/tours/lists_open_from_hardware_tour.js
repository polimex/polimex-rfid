import { registry } from "@web/core/registry";

/**
 * E2E tours - from a module and from a door the officer opens what has happened
 * there, and is offered no list where nothing has happened. The manager opens
 * the IO table from the card of a controller.
 *
 * Pre-conditions (HttpCase fixture): the module "ListTour WS" with one command
 * and one system event, the door "ListTour Door" with one event of each kind.
 */
const openList = (button, from) => [
    {
        content: `Press ${button}`,
        trigger: `.o-form-buttonbox button.oe_stat_button:contains(${button})`,
        run: "click",
    },
    {
        content: "Its list is open, with what has happened",
        trigger: `.o_list_view .o_data_row:contains(${from})`,
    },
];

registry.category("web_tour.tours").add("hr_rfid_module_opens_its_lists_tour", {
    steps: () => [
        ...openList("Commands", "ListTour"),
        {
            content: "Go back to the module",
            trigger: ".o_back_button, .breadcrumb-item a:contains(ListTour WS)",
            run: "click",
        },
        ...openList("System Events", "ListTour"),
    ],
});

registry.category("web_tour.tours").add("hr_rfid_door_opens_its_events_tour", {
    steps: () => [
        ...openList("User Events", "ListTour"),
        {
            content: "Go back to the door",
            trigger: ".o_back_button, .breadcrumb-item a:contains(ListTour Door)",
            run: "click",
        },
        ...openList("System Events", "ListTour"),
    ],
});

registry.category("web_tour.tours").add("hr_rfid_new_module_offers_no_lists_tour", {
    steps: () => [
        {
            content: "The module has a controller and nothing else to list",
            trigger:
                ".o-form-buttonbox:has(button:contains(Controllers)):not(:has(button:contains(Commands))):not(:has(button:contains(System Events)))",
        },
    ],
});

registry.category("web_tour.tours").add("hr_rfid_io_table_from_the_card_tour", {
    steps: () => [
        {
            content: "Look for the controller",
            trigger: ".o_searchview_input",
            run: "edit ListTour Controller",
        },
        {
            content: "Search",
            trigger: ".o_searchview_input",
            run: "press Enter",
        },
        {
            content: "Open the menu of its card",
            trigger:
                ".o_kanban_record:contains(ListTour Controller)",
            run: "hover && click .o_kanban_record:contains(ListTour Controller) .o_dropdown_kanban button",
        },
        {
            content: "Choose the IO table",
            trigger: ".o-dropdown--menu .dropdown-item:contains(IO Table)",
            run: "click",
        },
        {
            content: "The table is open",
            trigger: ".modal .o_field_widget[name='io_row_ids'] .o_data_row",
        },
        {
            content: "Close it",
            trigger: ".modal .modal-footer button:contains(Close)",
            run: "click",
        },
        {
            content: "It is closed",
            trigger: "body:not(:has(.modal))",
        },
    ],
});
