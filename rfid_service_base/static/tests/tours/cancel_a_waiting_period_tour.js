import { registry } from "@web/core/registry";

/**
 * The cashier cancels the next period of a service that still runs. The sale
 * then says "Canceled", and there is nothing left to cancel on it.
 * Runs at a desk's and at a phone's width.
 */
const MORE = ".o_statusbar_buttons button[title='More']";
const onAPhoneOpenTheButtons = {
    content: "On a phone all buttons but the first are behind More",
    trigger: ".o_statusbar_buttons button[name='extend_service']",
    run: async ({ click }) => {
        if (document.querySelector(MORE)) {
            await click(MORE);
        }
    },
};

registry.category("web_tour.tours").add("rfid_service_base_cancel_a_waiting_period", {
    steps: () => [
        {
            content: "The sale of the next period is open",
            trigger: ".o_form_view .o_field_widget[name='service_id']",
        },
        onAPhoneOpenTheButtons,
        {
            content: "Cancel it",
            trigger: "button[name='cancel_sale']",
            run: "click",
        },
        {
            content: "Yes, stop it",
            trigger: ".o_dialog .modal-footer .btn-primary",
            run: "click",
        },
        {
            content: "The sale says it is cancelled",
            trigger:
                // On a phone the bar is one button with the current state on it.
                "body:not(:has(.o_dialog)) .o_field_widget[name='state'] .o_arrow_button_current:visible:contains(Canceled), " +
                "body:not(:has(.o_dialog)) .o_field_widget[name='state'] .dropdown-toggle:visible:contains(Canceled)",
        },
        onAPhoneOpenTheButtons,
        {
            content: "Print is still there, and there is nothing to cancel",
            trigger: "button[name='print_card']",
            run: () => {
                if (document.querySelector("button[name='cancel_sale']")) {
                    throw new Error("A cancelled sale still offers Cancel Service");
                }
            },
        },
    ],
});
