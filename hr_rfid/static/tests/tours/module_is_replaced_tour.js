import { registry } from "@web/core/registry";

/**
 * E2E tours - a module is replaced by another one: the window does not offer
 * the module itself, whichever side it is opened from.
 *
 * Pre-conditions (HttpCase fixture): the modules "Swap Old WS", with the
 * controller "Swap Old CTRL", and "Swap New WS"; the form of one is open.
 */
const open = (action) => [
    {
        content: "Open the actions of the module",
        trigger: ".o_form_view .o_cp_action_menus button:has([data-icon='more_vert'])",
        run: "click",
    },
    {
        content: action,
        trigger: `.o-dropdown--menu .o_menu_item:contains(${action})`,
        run: "click",
    },
];

const choose = (field, other, itself) => [
    {
        content: "Look for the other module",
        trigger: `.modal .o_field_widget[name='${field}'] input`,
        run: "edit Swap",
    },
    {
        content: "The other one is offered, the module itself is not",
        trigger: `.o-autocomplete--dropdown-menu:has(li:contains(${other})):not(:has(li:contains(${itself})))`,
    },
    {
        content: "Choose it",
        trigger: `.o-autocomplete--dropdown-menu li a:contains(${other})`,
        run: "click",
    },
    {
        content: "The controllers that will move are shown",
        trigger:
            ".modal .o_field_widget[name='source_controller_ids'] .o_data_row:contains(Swap Old CTRL)",
    },
    {
        content: "Close the window",
        trigger: ".modal .modal-footer button:contains(Cancel)",
        run: "click",
    },
    {
        content: "Back on the module",
        trigger: "body:not(:has(.modal)) .o_form_view",
    },
];

registry.category("web_tour.tours").add("hr_rfid_module_moves_its_controllers_tour", {
    steps: () => [
        ...open("Move controllers to ..."),
        ...choose("destination_webstack_id", "Swap New WS", "Swap Old WS"),
    ],
});

registry.category("web_tour.tours").add("hr_rfid_module_takes_controllers_tour", {
    steps: () => [
        ...open("Get controllers from ..."),
        ...choose("source_webstack_id", "Swap Old WS", "Swap New WS"),
    ],
});
