import { registry } from "@web/core/registry";

/**
 * A person sets a module up. The module wants another password for the
 * commands and has a barcode reader on its serial port for controllers. The
 * person reads both, writes the password, and the second set up speaks only of
 * the port.
 *
 * Pre-conditions (HttpCase fixture): the module answers; its own page takes
 * the password "gate-pass-0" Odoo has, and the commands want "gate-pass-1".
 * The person made them the same after the first set up.
 */
const setItUp = {
    content: "Press the set up button",
    trigger: ".o_form_view button[name='action_set_webstack_settings']",
    run: "click",
};

registry.category("web_tour.tours").add("hr_rfid_a_module_is_set_up_tour", {
    steps: () => [
        setItUp,
        {
            content: "The person reads about the port and about the password",
            trigger:
                ".o_notification:has(.bg-warning):contains(used by another device):contains(password for the commands):contains(Module Password)",
        },
        {
            content: "Close the message",
            trigger: ".o_notification .o_notification_close",
            run: "click",
        },
        {
            content: "Write the password of the module",
            trigger:
                "body:not(:has(.o_notification)) .o_form_view .o_field_widget[name='module_password'] input",
            run: "edit gate-pass-1",
        },
        setItUp,
        {
            content: "Only the port is left to look at",
            trigger:
                ".o_notification:has(.bg-warning):contains(used by another device):not(:contains(password for the commands))",
        },
    ],
});
