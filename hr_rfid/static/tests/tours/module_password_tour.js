import { registry } from "@web/core/registry";

/**
 * E2E tours - a person gives Odoo the password of a module, and adds the
 * modules Odoo found on the network.
 *
 * Pre-conditions (HttpCase fixture): the module wants the password
 * "gate-pass-1" on all its pages; the new one has none until it was asked once.
 */
const writeThePassword = {
    content: "Write the password of the module",
    trigger: ".o_form_view .o_field_widget[name='module_password'] input",
    run: "edit gate-pass-1",
};

registry.category("web_tour.tours").add("hr_rfid_the_password_of_a_module_is_written_tour", {
    steps: () => [
        {
            content: "Press Read controllers",
            trigger: ".o_form_view button[name='get_controllers']",
            run: "click",
        },
        {
            content: "It says that the password is missing, and nothing of a server error",
            trigger:
                ".modal:contains(refused the password):contains(Module Password):not(:contains(Server Error))",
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
        writeThePassword,
        {
            content: "Press Read controllers again",
            trigger: ".o_form_view button[name='get_controllers']",
            run: "click",
        },
        {
            content: "The controllers of the module are shown",
            trigger: ".o_breadcrumb:contains(Controllers)",
        },
    ],
});

registry.category("web_tour.tours").add("hr_rfid_a_new_module_is_added_tour", {
    steps: () => [
        {
            content: "Write the serial number",
            trigger: ".modal .o_field_widget[name='webstack_serial'] input",
            run: "edit 470201",
        },
        {
            content: "Odoo reaches the module",
            trigger: ".modal .o_field_widget[name='behind_nat'] input",
            run: "click",
        },
        {
            content: "At this address",
            trigger: ".modal .o_field_widget[name='local_ip_address'] input",
            run: "edit 192.0.2.13",
        },
        {
            content: "Press Add module",
            trigger: ".modal button[name='create_webstack']",
            run: "click",
        },
        {
            content: "It is added and waits for its password",
            trigger: ".o_notification:contains(is not set up yet):contains(The module is new)",
        },
        {
            content: "The message is read: close it",
            trigger: ".o_notification .o_notification_close",
            run: "click",
        },
        writeThePassword,
        {
            content: "Press the set up button",
            trigger: ".o_form_view button[name='action_set_webstack_settings']",
            run: "click",
        },
        {
            content: "The module is set up",
            trigger: ".o_notification:has(.bg-success)",
        },
    ],
});

const process = {
    content: "Press Process",
    trigger: ".modal button[name='setup_modules']",
    run: "click",
};
const closed = {
    content: "The window is closed and the modules are listed",
    trigger: "body:not(:has(.modal)) .o_kanban_view .o_kanban_record:contains(FRONT)",
};

registry.category("web_tour.tours").add("hr_rfid_found_modules_are_set_up_tour", {
    steps: () => [
        {
            content: "Both modules are in the list; the second one is not wanted",
            trigger: ".modal .o_data_row:contains(BACK) .o_list_record_remove",
            run: "click",
        },
        {
            content: "Only the first is left, to be set up and read",
            trigger:
                ".modal:not(:has(.o_data_row:contains(BACK))) .o_data_row:contains(FRONT)",
        },
        process,
        closed,
        {
            content: "Its card shows the controller that was read",
            trigger:
                ".o_kanban_record:contains(FRONT) a:has([data-icon='memory']):contains(1)",
        },
    ],
});

registry.category("web_tour.tours").add("hr_rfid_found_modules_want_a_password_tour", {
    steps: () => [
        process,
        {
            content: "It says which modules are not set up and what to do",
            trigger:
                ".o_notification:contains(not set up yet):contains(FRONT):contains(BACK):contains(Module Password)",
        },
        closed,
    ],
});

registry.category("web_tour.tours").add("hr_rfid_found_modules_are_written_down_tour", {
    steps: () => [
        {
            content: "Open what to do with them",
            trigger: ".modal .o_field_widget[name='what_to_do'] input",
            run: "click",
        },
        {
            content: "Only write them down",
            trigger: ".o_select_menu_item:contains(Add as Inactive only)",
            run: "click",
        },
        process,
        closed,
    ],
});

registry.category("web_tour.tours").add("hr_rfid_a_found_module_has_no_number_tour", {
    steps: () => [
        {
            content: "The module is in the list",
            trigger: ".modal .o_data_row:contains(FRONT)",
        },
        process,
        {
            content: "It says which module was not added and whom to turn to",
            trigger:
                ".o_notification:contains(Some modules were not added):contains(FRONT):contains(no serial number yet):contains(Contact the supplier)",
        },
        {
            content: "The window is closed and the module is not in Odoo",
            trigger:
                "body:not(:has(.modal)) .o_kanban_view:not(:has(.o_kanban_record:contains(FRONT)))",
        },
    ],
});
