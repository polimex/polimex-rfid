import { registry } from "@web/core/registry";

/**
 * The cashier prolongs a service that still runs: the new period on the screen
 * starts at the moment the old one ends, and "Register" sells exactly that.
 * Runs at a desk's and at a phone's width.
 */
const shown = (name) => {
    const field = document.querySelector(`.modal .o_field_widget[name='${name}']`);
    return (field?.querySelector("input")?.value || field?.textContent || "").trim();
};

registry.category("web_tour.tours").add("rfid_service_base_extend_a_running_service", {
    steps: () => [
        {
            content: "The sale of the running service is open",
            trigger: ".o_form_view .o_field_widget[name='service_id']",
        },
        {
            content: "On a phone the buttons of the sale are behind the cogwheel",
            trigger: "body",
            run: async ({ click }) => {
                if (!document.querySelector("button[name='extend_service']")) {
                    await click(".o_statusbar_buttons .dropdown-toggle, .o_cp_action_menus button");
                }
            },
        },
        {
            content: "Extend the service",
            trigger: "button[name='extend_service']",
            run: "click",
        },
        {
            content: "The new start is the old end",
            trigger: ".modal .o_field_widget[name='ext_end_date']",
            run: () => {
                const oldEnd = shown("ext_end_date");
                const newStart = shown("start_date");
                if (!oldEnd || oldEnd !== newStart) {
                    throw new Error(`The old period ends ${oldEnd}, the new starts ${newStart}`);
                }
            },
        },
        {
            content: "Register the new period",
            trigger: ".modal button[name='write_card']",
            run: "click",
        },
        {
            content: "The sales are shown",
            trigger: "body:not(:has(.modal)) .o_breadcrumb:contains(Service Sales)",
        },
    ],
});
