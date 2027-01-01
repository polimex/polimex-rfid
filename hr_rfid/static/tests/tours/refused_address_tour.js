import { registry } from "@web/core/registry";

/**
 * E2E tours - a module did not take the new address of its real-time
 * connection. The person opens it, reads why, and does what the message says.
 *
 * Pre-conditions (HttpCase fixture): the first module refused another server
 * and Odoo can reach it; the second refused an address without encryption and
 * sits behind NAT.
 */
const notice = ".o_form_view div[name='ws_refused']";

const judgeTheAddress = () => [
    {
        content: "It shows the new address, for the person to judge",
        trigger: `${notice} .o_field_widget[name='ws_address']:contains(http://new.example.test)`,
    },
    {
        content: "It says what to do when that address is wrong",
        trigger: `${notice}:contains(If it is wrong, change nothing on the module)`,
    },
];

const readWhatToPress = () => [
    ...judgeTheAddress(),
    {
        content: "It names the button to press",
        trigger: `${notice}:contains(press "Setup module for this odoo"):not(:contains(open the page of the module))`,
    },
];

registry.category("web_tour.tours").add("hr_rfid_a_refused_address_is_given_again_tour", {
    steps: () => [
        {
            content: "The form says that the module refused the address, and why",
            trigger: `${notice}:contains(is on another server):not(:contains(without encryption))`,
        },
        ...readWhatToPress(),
        {
            content: "Press it",
            trigger: ".o_form_view button[name='action_set_webstack_settings']:contains(Setup module for this odoo)",
            run: "click",
        },
        {
            content: "The module was set up",
            trigger: ".o_notification:contains(The settings are sent to the module)",
        },
    ],
});

registry.category("web_tour.tours").add("hr_rfid_a_refused_address_behind_nat_tour", {
    steps: () => [
        {
            content: "The form says that the address is without encryption",
            trigger: `${notice}:contains(it is without encryption):not(:contains(is on another server))`,
        },
        ...judgeTheAddress(),
        {
            content: "It sends the person to the page of the module, not to a button that is not there",
            trigger: `${notice}:contains(open the page of the module):not(:contains(press "Setup module))`,
        },
        {
            content: "The set up button is not on this form",
            trigger: ".o_form_view:has(div[name='ws_refused']):not(:has(button[name='action_set_webstack_settings']))",
        },
    ],
});

registry.category("web_tour.tours").add("hr_rfid_an_address_refused_for_another_reason_tour", {
    steps: () => [
        {
            content: "The form says that the module refused the address, with no reason it does not know",
            trigger: `${notice}:contains(did not take the new address of the real-time connection.):not(:contains(another server)):not(:contains(without encryption))`,
        },
        ...readWhatToPress(),
    ],
});
