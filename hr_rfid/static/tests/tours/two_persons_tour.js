import { registry } from "@web/core/registry";

/**
 * E2E tour - the administrator lets a door open only for two persons together.
 *
 * Pre-conditions (HttpCase fixture): the form of a relay iCON115 with firmware
 * 7.52, "TwoTour Controller", is open.
 */
registry.category("web_tour.tours").add("hr_rfid_two_persons_tour", {
    steps: () => [
        {
            content: "Go to the setup",
            trigger: ".o_notebook .nav-link[name='setup']",
            run: "click",
        },
        {
            content: "Switch Dual Person Mode on",
            trigger: ".o_field_widget[name='dual_person_mode'] input:not(:checked)",
            run: "click",
        },
        {
            content: "It is on",
            trigger: ".o_field_widget[name='dual_person_mode'] input:checked",
        },
        {
            content: "Save",
            trigger: ".o_form_button_save",
            run: "click",
        },
        {
            content: "Saved: the change is in the history of the controller",
            trigger: ".o-mail-Message:contains(Dual Person Mode)",
        },
    ],
});
