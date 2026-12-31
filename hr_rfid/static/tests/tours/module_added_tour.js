/** @odoo-module **/

import { registry } from "@web/core/registry";

/**
 * A person adds a module: by hand, or one that Odoo found on the network. What
 * is left to do on it is said in a message, and the list of the modules opens.
 *
 * Pre-conditions (HttpCase fixture): the module 470201 answers at 192.0.2.13.
 *
 * While a window is open, a step looks only in the last one, unless it says
 * `in_modal: false`.
 */
const openFromTheMenu = (menu) => [
    {
        content: "Open the menu of the hardware",
        trigger:
            ".o_menu_sections [data-menu-xmlid='hr_rfid.hr_rfid_root_menu_hardware_manager']",
        run: "click",
    },
    {
        content: "Choose what to do",
        trigger: `.o-dropdown--menu [data-menu-xmlid='hr_rfid.${menu}']`,
        run: "click",
    },
];

const typeTheNumber = [
    {
        content: "Type the serial number",
        trigger: ".o_field_widget[name='webstack_serial'] input",
        run: "text_blur 470201",
    },
    {
        content: "Odoo gives it a name; type another one",
        trigger: ".o_field_widget[name='webstack_name'] input:propValue(Module 470201)",
        run: "text_blur Yard",
    },
];

const add = {
    content: "Add the module",
    trigger: "footer button[name='create_webstack']",
    run: "click",
};

const typeTheAddress = [
    {
        content: "Odoo reaches the module",
        trigger: ".o_field_widget[name='behind_nat'] input",
        run: "click",
    },
    {
        content: "Type where it is",
        trigger: ".o_field_widget[name='local_ip_address'] input",
        run: "text_blur 192.0.2.13",
    },
];

registry
    .category("web_tour.tours")
    .add("hr_rfid_a_found_module_with_a_password_tour", {
        test: true,
        steps: () => [
            ...openFromTheMenu("hr_rfid_menu_modules_discovery"),
            {
                content: "Add what was found",
                trigger: ".modal:has(.o_data_row:contains(470201)) button[name='setup_modules']",
                in_modal: false,
                run: "click",
            },
            {
                content: "The person reads which module wants a password",
                trigger:
                    ".o_notification.border-warning:contains(want a password):contains(Gate)",
                in_modal: false,
                isCheck: true,
            },
            {
                content: "Close the message",
                trigger: ".o_notification .o_notification_close",
                in_modal: false,
                run: "click",
            },
            {
                content: "Open the module",
                trigger:
                    "body:not(:has(.modal)) .o_kanban_view .o_kanban_record:contains(Gate) .o_kanban_record_title a",
                in_modal: false,
                run: "click",
            },
            {
                content: "Odoo reaches the module",
                trigger: ".o_form_view .o_field_widget[name='behind_nat'] input",
                run: "click",
            },
            {
                content: "Write the password of the module",
                trigger: ".o_form_view .o_field_widget[name='module_password'] input",
                run: "text_blur another",
            },
            {
                content: "Set the module up",
                trigger: ".o_form_view button[name='action_set_webstack_settings']",
                run: "click",
            },
            {
                content: "The person reads that it is done",
                trigger: ".o_notification.border-success:contains(Setup the Module)",
                isCheck: true,
            },
            {
                content: "Read the controllers",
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

registry
    .category("web_tour.tours")
    .add("hr_rfid_a_module_with_a_password_is_added_tour", {
        test: true,
        steps: () => [
            ...openFromTheMenu("hr_rfid_menu_create_module_manual"),
            ...typeTheNumber,
            ...typeTheAddress,
            add,
            {
                content: "The person reads that it is added and what to do",
                trigger:
                    ".o_notification.border-warning:contains(Yard was added, but it is not set up yet):contains(Module Password):contains(Setup module for this odoo)",
                in_modal: false,
                isCheck: true,
            },
            {
                content: "Close the message",
                trigger: ".o_notification .o_notification_close",
                in_modal: false,
                run: "click",
            },
            {
                content: "The form of the module is open; read the controllers too early",
                trigger:
                    "body:not(:has(.modal)) .o_form_view button[name='get_controllers']",
                in_modal: false,
                run: "click",
            },
            {
                content: "It is a message to a person, and not a failure of Odoo",
                trigger:
                    ".modal-content:has(.modal-title:contains(Odoo Warning)) .modal-body:contains(refused the password):contains(Module Password)",
                isCheck: true,
            },
            {
                content: "Close it",
                trigger: ".modal-content footer button",
                run: "click",
            },
            {
                content: "Write the password of the module",
                trigger:
                    "body:not(:has(.modal)) .o_form_view .o_field_widget[name='module_password'] input",
                in_modal: false,
                run: "text_blur another",
            },
            {
                content: "Set the module up",
                trigger: ".o_form_view button[name='action_set_webstack_settings']",
                run: "click",
            },
            {
                content: "The person reads that it is done",
                trigger: ".o_notification.border-success:contains(Setup the Module)",
                isCheck: true,
            },
            {
                content: "Read the controllers",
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

registry.category("web_tour.tours").add("hr_rfid_a_module_is_added_tour", {
    test: true,
    steps: () => [
        ...openFromTheMenu("hr_rfid_menu_create_module_manual"),
        ...typeTheNumber,
        ...typeTheAddress,
        add,
        {
            content: "The person reads that the commands want another password",
            trigger:
                ".o_notification.border-warning:contains(password for the commands):contains(Module Password):contains(Read controllers)",
            in_modal: false,
            isCheck: true,
        },
        {
            content: "Close the message",
            trigger: ".o_notification .o_notification_close",
            in_modal: false,
            run: "click",
        },
        {
            content: "The window is closed and the module is among the others; open it",
            trigger:
                "body:not(:has(.modal)) .o_kanban_view .o_kanban_record:contains(Yard) .o_kanban_record_title a",
            in_modal: false,
            run: "click",
        },
        {
            content: "Write the password of the module",
            trigger: ".o_form_view .o_field_widget[name='module_password'] input",
            run: "text_blur another",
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

registry.category("web_tour.tours").add("hr_rfid_a_module_is_found_tour", {
    test: true,
    steps: () => [
        ...openFromTheMenu("hr_rfid_menu_modules_discovery"),
        {
            content: "The module is found",
            trigger: ".o_data_row:contains(470201)",
            isCheck: true,
        },
        {
            content: "Add it",
            trigger: "footer button[name='setup_modules']",
            run: "click",
        },
        {
            content: "The person reads which module has another device on the port",
            trigger:
                ".o_notification.border-warning:contains(another device):contains(Gate)",
            in_modal: false,
            isCheck: true,
        },
        {
            content: "The window is closed and the module is among the others",
            trigger:
                "body:not(:has(.modal)) .o_kanban_view .o_kanban_record:contains(Gate)",
            in_modal: false,
            isCheck: true,
        },
    ],
});

registry.category("web_tour.tours").add("hr_rfid_a_known_module_is_not_added_tour", {
    test: true,
    steps: () => [
        ...openFromTheMenu("hr_rfid_menu_create_module_manual"),
        ...typeTheNumber,
        add,
        {
            content: "The person reads that the module is here already",
            trigger: ".modal-body:contains(is already registered)",
            isCheck: true,
        },
        {
            content: "Close the message",
            trigger: ".modal-content:contains(is already registered) footer button",
            run: "click",
        },
        {
            content: "The window stays, with what was typed",
            trigger: ".o_field_widget[name='webstack_serial'] input:propValue(470201)",
            isCheck: true,
        },
        {
            content: "Leave without adding",
            trigger: "footer button[special='cancel'], footer .o_form_button_cancel",
            run: "click",
        },
        {
            content: "The modules are shown",
            trigger: "body:not(:has(.modal)) .o_kanban_view",
            in_modal: false,
            isCheck: true,
        },
    ],
});
