odoo.define("hr_rfid.module_set_up_tour", function (require) {
"use strict";

const tour = require("web_tour.tour");

/**
 * A person sets up a module that has a barcode reader on its serial port for
 * controllers, and then reads its controllers.
 *
 * Pre-conditions (HttpCase fixture): the module answers, and its password is
 * already written in Odoo.
 */
tour.register("hr_rfid_a_module_is_set_up_tour", {test: true}, [
    {
        content: "Press the set up button",
        trigger: ".o_form_view button[name='action_set_webstack_settings']",
    },
    {
        content: "The person reads that another device is on the port; close the message",
        trigger: ".o_notification.bg-warning .o_notification_close",
        extra_trigger: ".o_notification.bg-warning:contains(used by another device)",
    },
    {
        content: "Press Read controllers",
        trigger: ".o_form_view button[name='get_controllers']",
        extra_trigger: "body:not(:has(.o_notification))",
    },
    {
        content: "The controllers of the module are shown",
        trigger: ".breadcrumb-item.active:contains(Controllers)",
        run: () => {},
    },
]);

});
