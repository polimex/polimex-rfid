import { registry } from "@web/core/registry";

/**
 * E2E tours - a person sets a module up and restarts it from its form.
 *
 * Pre-conditions (HttpCase fixture): the form of the module is open in
 * developer mode, the module answers "OK" to everything it is asked.
 */
const restart = [
    {
        content: "Press Reboot",
        trigger: ".o_form_view button[name='reboot_cmd']",
        run: "click",
    },
    {
        content: "Agree",
        trigger: ".modal .modal-footer .btn-primary",
        run: "click",
    },
];

registry.category("web_tour.tours").add("hr_rfid_a_100_2_is_set_up_and_restarted_tour", {
    steps: () => [
        {
            content: "Press the set up button",
            trigger: ".o_form_view button[name='action_set_webstack_settings']",
            run: "click",
        },
        {
            content: "It is set up: close the message",
            trigger: ".o_notification:has(.bg-success) .o_notification_close",
            run: "click",
        },
        {
            content: "The message is closed",
            trigger: "body:not(:has(.o_notification))",
        },
        ...restart,
        {
            content: "It says that the module was restarted",
            trigger: ".o_notification:contains(The module was rebooted)",
        },
    ],
});

const refused = (reason) => [
    ...restart,
    {
        content: "It says that the module was not restarted",
        trigger: `.modal:contains(The module was not restarted):contains(${reason})`,
    },
    {
        content: "And nowhere that it was",
        trigger: "body:not(:has(.o_notification:contains(was rebooted)))",
    },
    {
        content: "Close the message",
        trigger: ".modal .modal-footer .btn-primary",
        run: "click",
    },
    {
        content: "Back on the module",
        trigger: "body:not(:has(.modal)) .o_form_view",
    },
];

registry.category("web_tour.tours").add("hr_rfid_a_restart_that_is_not_possible_tour", {
    steps: () => refused("Odoo cannot restart this type of module"),
});

registry.category("web_tour.tours").add("hr_rfid_a_module_of_unknown_type_is_restarted_tour", {
    steps: () => [
        ...refused("its type is not known yet"),
        {
            content: "Switch off Behind NAT",
            trigger: ".o_form_view .o_field_widget[name='behind_nat'] input:checked",
            run: "click",
        },
        {
            content: "Press Test module connection",
            trigger: ".o_form_view button[name='action_check_if_ws_available']",
            run: "click",
        },
        {
            content: "The module answered and said its type",
            trigger: ".o_notification:contains(Everything looks just great)",
        },
        ...restart,
        {
            content: "It says that the module was restarted",
            trigger: ".o_notification:contains(The module was rebooted)",
        },
    ],
});
