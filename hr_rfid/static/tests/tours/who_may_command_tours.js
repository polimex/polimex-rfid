import { registry } from "@web/core/registry";
import { card, findCard } from "./find_card";

/**
 * E2E tours - the hardware is commanded from the screen by who may.
 *
 * The `commands` tours are of a user with the three rights (doors, alarm,
 * emergency); the `no_command` ones open the same screens as an officer
 * without them, who is offered no button and no menu item that is refused.
 *
 * Pre-conditions (HttpCase fixture): door "OpenTour Door" on controller
 * "OpenTour Controller", alarm group "OpenTour Alarm", emergency group
 * "OpenTour Fire". What reached the controller is checked by the test.
 */
const openMenu = (name) => [
    {
        content: "Open the menu of the card",
        trigger: card(name),
        run: `hover && click ${card(name)} .o_dropdown_kanban .dropdown-toggle`,
    },
    {
        content: "The menu is open",
        trigger: ".o-dropdown--menu .dropdown-item:contains(Edit)",
    },
];

const told = (title) => [
    {
        content: `The screen says: ${title}`,
        trigger: `.o_notification:contains(${title})`,
    },
    {
        content: "Close the message",
        // With "body": over an open window a tour looks for the button in the
        // first .o_notification_manager only (web_tour/static/src/tour_step.js),
        // and that can be the one of the uploads of html_editor.
        trigger: `body .o_notification:contains(${title}) .o_notification_close`,
        run: "click",
    },
    { content: "It is gone", trigger: "body:not(:has(.o_notification))" },
];

// The groups open as a tree; as cards, those without a parent are in a folded column.
const toCards = [
    {
        content: "Show the groups as cards",
        trigger: ".o_switch_view.o_kanban",
        run: "click",
    },
    {
        content: "Unfold the groups without a parent",
        trigger: ".o_kanban_group.o_column_folded:contains(None)",
        run: "click",
    },
];

const tours = registry.category("web_tour.tours");

tours.add("hr_rfid_commands_doors_tour", {
    steps: () => [
        ...findCard("OpenTour Door"),
        {
            content: "Unlock the door from its card",
            trigger: `${card("OpenTour Door")} button[name='open_door']`,
            run: "click",
        },
        ...told("Open door command success"),
        ...openMenu("OpenTour Door"),
        {
            content: "Open the window for the doors",
            trigger: ".o-dropdown--menu .dropdown-item:contains(Open/close door)",
            run: "click",
        },
        {
            content: "The door is chosen",
            trigger: ".modal .o_field_widget[name='doors'] td:contains(OpenTour Door)",
        },
        {
            content: "For seven seconds",
            trigger: ".modal .o_field_widget[name='time'] input",
            run: "edit 7",
        },
        {
            content: "Open it",
            trigger: ".modal button[name='open_doors']",
            run: "click",
        },
        ...told("Doors opened"),
    ],
});

tours.add("hr_rfid_commands_alarm_tour", {
    steps: () => [
        ...toCards,
        ...findCard("OpenTour Alarm"),
        ...openMenu("OpenTour Alarm"),
        {
            content: "Arm the group",
            trigger: ".o-dropdown--menu .dropdown-item:contains(/^Arm Group/)",
            run: "click",
        },
        ...told("Some alarm lines are not switched"),
    ],
});

tours.add("hr_rfid_commands_emergency_tour", {
    steps: () => [
        ...findCard("OpenTour Fire"),
        ...openMenu("OpenTour Fire"),
        {
            content: "Switch the emergency on",
            trigger: ".o-dropdown--menu .dropdown-item:contains(Emergency On)",
            run: "click",
        },
        ...told("The group turn on Emergency Mode Manually"),
    ],
});

const openSetup = [
    ...findCard("OpenTour Controller"),
    {
        content: "Open the controller",
        trigger: `${card("OpenTour Controller")} .o_kanban_record_title`,
        run: "click",
    },
];

const sirenPage = {
    content: "Go to the page with the siren",
    trigger: ".o_form_view .o_notebook .nav-link[name='debug']",
    run: "click",
};

tours.add("hr_rfid_commands_siren_tour", {
    steps: () => [
        ...openSetup,
        sirenPage,
        {
            content: "Sound the siren",
            trigger: "button[name='siren_on']",
            run: "click",
        },
        {
            content: "It sounds, and there is a button to silence it",
            trigger: ".o_form_view:has(.o_field_widget[name='siren_state'] input:checked) button[name='siren_off']",
            run: "click",
        },
        {
            content: "It is silent again, and the other button is back",
            trigger:
                ".o_form_view:has(.o_field_widget[name='siren_state'] input:not(:checked)) button[name='siren_on']",
        },
    ],
});

tours.add("hr_rfid_no_command_doors_tour", {
    steps: () => [
        ...findCard("OpenTour Door"),
        {
            content: "The card has no button to unlock the door",
            trigger: `${card("OpenTour Door")}:not(:has(button[name='open_door']))`,
        },
        ...openMenu("OpenTour Door"),
        {
            content: "Nor does its menu",
            trigger: ".o-dropdown--menu:not(:contains(Open/close door))",
        },
    ],
});

tours.add("hr_rfid_no_command_alarm_tour", {
    steps: () => [
        ...toCards,
        ...findCard("OpenTour Alarm"),
        ...openMenu("OpenTour Alarm"),
        {
            content: "The menu does not arm",
            trigger: ".o-dropdown--menu:contains(Create Sub-group):not(:contains(Arm Group))",
        },
    ],
});

tours.add("hr_rfid_no_command_emergency_tour", {
    steps: () => [
        ...findCard("OpenTour Fire"),
        ...openMenu("OpenTour Fire"),
        {
            content: "The menu does not switch the emergency",
            trigger: ".o-dropdown--menu:not(:contains(Emergency On)):not(:contains(Emergency Off))",
        },
    ],
});

tours.add("hr_rfid_no_command_siren_tour", {
    steps: () => [
        ...openSetup,
        sirenPage,
        {
            content: "The siren is shown and cannot be touched",
            trigger:
                ".o_form_view:not(:has(button[name='siren_on'], button[name='siren_off'])) .o_field_widget[name='siren_state'].o_readonly_modifier input:disabled",
        },
    ],
});
