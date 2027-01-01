import { registry } from "@web/core/registry";

/**
 * E2E tour - the last door of a controller would stay closed in a fire.
 *
 * The manager opens the controller, reads the warning and presses the button in
 * it. The warning stays until the controller confirms.
 */
registry.category("web_tour.tours").add("hr_rfid_every_door_opens_tour", {
    steps: () => [
        {
            content: "The warning says what is wrong; correct it",
            trigger:
                ".alert-danger:contains(stays closed) button[name='action_open_every_door_in_emergency']",
            run: "click",
        },
        {
            content: "It is on its way",
            trigger: ".alert-danger:contains(stays closed):contains(when the controller confirms)",
        },
    ],
});
