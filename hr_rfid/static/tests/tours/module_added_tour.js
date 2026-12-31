import { registry } from "@web/core/registry";

/**
 * A person adds a module: by hand, or one that Odoo found on the network. What
 * is left to do on it is said in a message, and the list of the modules opens.
 *
 * Pre-conditions (HttpCase fixture): the module 470201 answers at 192.0.2.13.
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
        trigger: ".modal .o_field_widget[name='webstack_serial'] input",
        run: "edit 470201 && press Tab",
    },
    {
        content: "Odoo gives it a name; type another one",
        trigger: ".modal .o_field_widget[name='webstack_name'] input:value(Module 470201)",
        run: "edit Yard",
    },
];

const add = {
    content: "Add the module",
    trigger: ".modal footer button[name='create_webstack']",
    run: "click",
};

const typeTheAddress = [
    {
        content: "Odoo reaches the module",
        trigger: ".modal .o_field_widget[name='behind_nat'] input",
        run: "click",
    },
    {
        content: "Type where it is",
        trigger: ".modal .o_field_widget[name='local_ip_address'] input",
        run: "edit 192.0.2.13",
    },
];

const closeTheMessage = {
    content: "Close the message",
    trigger: ".o_notification .o_notification_close",
    run: "click",
};

const writeThePasswordAndSetItUp = [
    {
        content: "Write the password of the module",
        trigger:
            "body:not(:has(.modal)) .o_form_view .o_field_widget[name='module_password'] input",
        run: "edit another",
    },
    {
        content: "Set the module up",
        trigger: ".o_form_view button[name='action_set_webstack_settings']",
        run: "click",
    },
    {
        content: "The person reads that it is done",
        trigger: ".o_notification:has(.bg-success):contains(Setup the Module)",
    },
    {
        content: "Read the controllers",
        trigger: ".o_form_view button[name='get_controllers']",
        run: "click",
    },
    {
        content: "The controllers of the module are shown",
        trigger: ".o_breadcrumb:contains(Controllers)",
    },
];

registry
    .category("web_tour.tours")
    .add("hr_rfid_a_module_with_a_password_is_added_tour", {
        steps: () => [
            ...openFromTheMenu("hr_rfid_menu_create_module_manual"),
            ...typeTheNumber,
            ...typeTheAddress,
            add,
            {
                content: "The person reads that it is added and what to do",
                trigger:
                    ".o_notification:has(.bg-warning):contains(Yard was added, but it is not set up yet):contains(Module Password):contains(Setup module for this odoo)",
            },
            closeTheMessage,
            {
                content:
                    "The form of the module is open; read the controllers too early",
                trigger:
                    "body:not(:has(.modal)) .o_form_view button[name='get_controllers']",
                run: "click",
            },
            {
                content: "It is a message to a person, and not a failure of Odoo",
                trigger:
                    ".modal-content:has(.modal-title:contains(Odoo Warning)) .modal-body:contains(refused the password):contains(Module Password)",
            },
            {
                content: "Close it",
                trigger: ".modal-content footer button",
                run: "click",
            },
            ...writeThePasswordAndSetItUp,
        ],
    });

registry
    .category("web_tour.tours")
    .add("hr_rfid_a_module_with_a_password_is_found_tour", {
        steps: () => [
            ...openFromTheMenu("hr_rfid_menu_modules_discovery"),
            {
                content: "The module is found",
                trigger: ".modal .o_data_row:contains(470201)",
            },
            {
                content: "Add it",
                trigger: ".modal footer button[name='setup_modules']",
                run: "click",
            },
            {
                content: "The person reads which module wants a password and what to do",
                trigger:
                    ".o_notification:has(.bg-warning):contains(want a password: Gate.):contains(Behind NAT):contains(Module Password)",
            },
            closeTheMessage,
            {
                content: "Open the module",
                trigger:
                    "body:not(:has(.modal)) .o_kanban_view .o_kanban_record:contains(Gate)",
                run: "click",
            },
            {
                content: "Neither the password nor the buttons are shown yet",
                trigger:
                    ".o_form_view:not(:has(.o_field_widget[name='module_password'])):not(:has(button[name='get_controllers'])):not(:has(button[name='action_set_webstack_settings']))",
            },
            {
                content: "Switch off Behind NAT, as the message says",
                trigger: ".o_form_view .o_field_widget[name='behind_nat'] input",
                run: "click",
            },
            ...writeThePasswordAndSetItUp,
        ],
    });

registry.category("web_tour.tours").add("hr_rfid_a_module_is_added_tour", {
    steps: () => [
        ...openFromTheMenu("hr_rfid_menu_create_module_manual"),
        ...typeTheNumber,
        ...typeTheAddress,
        add,
        {
            content: "The person reads that the commands want another password",
            trigger:
                ".o_notification:has(.bg-warning):contains(password for the commands):contains(Module Password):contains(Read controllers)",
        },
        closeTheMessage,
        {
            content: "The window is closed and the module is among the others; open it",
            trigger: "body:not(:has(.modal)) .o_kanban_view .o_kanban_record:contains(Yard)",
            run: "click",
        },
        {
            content: "Write the password of the module",
            trigger: ".o_form_view .o_field_widget[name='module_password'] input",
            run: "edit another",
        },
        {
            content: "Press Read controllers",
            trigger: ".o_form_view button[name='get_controllers']",
            run: "click",
        },
        {
            content: "The controllers of the module are shown",
            trigger: ".o_breadcrumb:contains(Controllers)",
        },
    ],
});

registry.category("web_tour.tours").add("hr_rfid_a_module_is_found_tour", {
    steps: () => [
        ...openFromTheMenu("hr_rfid_menu_modules_discovery"),
        {
            content: "The module is found",
            trigger: ".modal .o_data_row:contains(470201)",
        },
        {
            content: "Add it",
            trigger: ".modal footer button[name='setup_modules']",
            run: "click",
        },
        {
            content: "The person reads which module has another device on the port",
            trigger: ".o_notification:has(.bg-warning):contains(another device):contains(Gate)",
        },
        {
            content: "The window is closed and the module is among the others",
            trigger: "body:not(:has(.modal)) .o_kanban_view .o_kanban_record:contains(Gate)",
        },
    ],
});

registry.category("web_tour.tours").add("hr_rfid_a_known_module_is_not_added_tour", {
    steps: () => [
        ...openFromTheMenu("hr_rfid_menu_create_module_manual"),
        ...typeTheNumber,
        add,
        {
            content: "The person reads that the module is here already",
            trigger: ".modal:contains(is already registered)",
        },
        {
            content: "Close the message",
            trigger: ".modal:contains(is already registered) footer button",
            run: "click",
        },
        {
            content: "The window stays, with what was typed",
            trigger:
                ".modal:not(:contains(is already registered)) .o_field_widget[name='webstack_serial'] input:value(470201)",
        },
        {
            content: "Leave without adding",
            trigger: ".modal footer button[special='cancel'], .modal footer .o_form_button_cancel",
            run: "click",
        },
        {
            content: "The modules are shown",
            trigger: "body:not(:has(.modal)) .o_kanban_view",
        },
    ],
});
