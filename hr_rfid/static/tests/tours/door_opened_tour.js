/** @odoo-module **/

import { registry } from "@web/core/registry";

/**
 * A guard opens a door from its card. Its module is behind NAT, so the command
 * waits, and the message says so with a link to the command.
 */
registry.category("web_tour.tours").add("hr_rfid_a_door_is_opened_tour", {
    test: true,
    steps: () => [
        {
            content: "Open the door on its card",
            trigger:
                ".o_kanban_record:contains(Tour Gate) [name='open_door']",
            run: "click",
        },
        {
            content: "The operator is told that the command waits, with a link to it",
            trigger:
                ".o_notification:contains(behind NAT) a[href*='model=hr.rfid.command']",
            isCheck: true,
        },
    ],
});

/**
 * The address of that link opens the command.
 */
registry.category("web_tour.tours").add("hr_rfid_the_command_of_a_door_tour", {
    test: true,
    steps: () => [
        {
            content: "The link opens the command of this door",
            trigger:
                ".o_form_view [name='controller_id']:contains(Tour Gate)",
            isCheck: true,
        },
    ],
});
