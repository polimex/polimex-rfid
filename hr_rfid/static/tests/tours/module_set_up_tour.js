/** @odoo-module **/

import { registry } from "@web/core/registry";

/**
 * A person reads the controllers of a module that wants a password, and sets it
 * up. Its serial port for controllers has a barcode reader on it.
 *
 * Pre-conditions (HttpCase fixture): the module answers, and its password is
 * already written in Odoo.
 */
registry.category("web_tour.tours").add("hr_rfid_a_module_is_set_up_tour", {
    test: true,
    steps: () => [
        {
            content: "Press the set up button",
            trigger: ".o_form_view button[name='action_set_webstack_settings']",
            run: "click",
        },
        {
            content: "The person reads that another device is on the port",
            trigger: ".o_notification.border-warning:contains(used by another device)",
            isCheck: true,
        },
        {
            content: "Close the message",
            trigger: ".o_notification .o_notification_close",
            run: "click",
        },
        {
            content: "Press Read controllers",
            trigger: ".o_form_view button[name='get_controllers']",
            run: "click",
        },
        {
            content: "The controllers of the module are shown",
            trigger: ".o_breadcrumb:contains(Controllers)",
            isCheck: true,
        },
    ],
});
