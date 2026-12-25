import { registry } from "@web/core/registry";

/**
 * E2E tour - say how long the events are kept.
 *
 * Process: a manager opens the settings of the access control, types a
 * negative number of days by mistake, is told what to enter, enters 0 (keep
 * everything) and saves.
 *
 * Pre-conditions (HttpCase fixture): the company keeps its events 365 days.
 */
const LIFETIME = "#s_event_lifetime .o_field_widget[name='event_lifetime'] input";

registry.category("web_tour.tours").add("hr_rfid_event_lifetime_tour", {
    url: "/odoo/settings",
    steps: () => [
        {
            content: "Open the settings of the access control",
            trigger: ".settings_tab .tab[data-key='hr_rfid']",
            run: "click",
        },
        {
            content: "The setting says what 0 means",
            trigger: "#s_event_lifetime:contains(0 keeps all events)",
        },
        {
            content: "A negative number, by mistake",
            trigger: LIFETIME,
            run: "edit -5",
        },
        {
            content: "Save",
            trigger: ".o_form_button_save",
            run: "click",
        },
        {
            content: "It is refused, with what to enter instead",
            trigger: ".modal:contains(Enter 0 to keep all events)",
        },
        {
            content: "Close the message",
            trigger: ".modal footer button.btn-primary",
            run: "click",
        },
        {
            content: "Keep everything",
            trigger: `body:not(:has(.modal)) ${LIFETIME}`,
            run: "edit 0",
        },
        {
            content: "Save again",
            trigger: ".o_form_button_save",
            run: "click",
            expectUnloadPage: true,
        },
        {
            content: "The page is loaded again: back to the access control",
            trigger: ".settings_tab .tab[data-key='hr_rfid']",
            run: "click",
        },
        {
            content: "The new value is there",
            trigger: `${LIFETIME}:value(/^0$/)`,
        },
    ],
});
