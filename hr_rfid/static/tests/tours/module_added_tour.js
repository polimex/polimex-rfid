odoo.define("hr_rfid.module_added_tour", function (require) {
"use strict";

const tour = require("web_tour.tour");

const look = () => {};

/**
 * A person adds a module: by hand, or one that Odoo found on the network. What
 * is left to do on it is said in a message, and the list of the modules opens.
 *
 * Pre-conditions (HttpCase fixture): the module 470201 answers at 192.0.2.13.
 */
const openFromTheMenu = (menu) => [
    {
        content: "Open the menu of the hardware; on a narrow screen it is behind the +",
        trigger:
            ".o_menu_sections [data-menu-xmlid='hr_rfid.hr_rfid_root_menu_hardware_manager'], .o_menu_sections .o_extra_menu_items > a",
    },
    {
        content: "Choose what to do",
        trigger: `.o_menu_sections .dropdown-item[data-menu-xmlid='hr_rfid.${menu}']`,
    },
];

const typeTheNumber = [
    {
        content: "Type the serial number",
        trigger: "input[name='webstack_serial']",
        run: "text_blur 470201",
    },
    {
        content: "Odoo gives it a name; type another one",
        trigger: "input[name='webstack_name']:propValue(Module 470201)",
        run: "text Yard",
    },
];

const add = {
    content: "Add the module",
    trigger: "footer button[name='create_webstack']",
};

const typeTheAddress = [
    {
        content: "Odoo reaches the module",
        trigger: ".o_field_widget[name='behind_nat'] .custom-control-label, .o_field_widget[name='behind_nat'] input",
    },
    {
        content: "Type where it is",
        trigger: "input[name='local_ip_address']:visible",
        run: "text 192.0.2.13",
    },
];

const writeThePasswordAndDoWhatIsLeft = [
    {
        content: "Change the module",
        trigger: ".o_form_button_edit",
        extra_trigger: "body:not(:has(.modal))",
    },
    {
        content: "Write the password of the module",
        trigger: ".o_form_view input[name='module_password']",
        run: "text another",
    },
    {
        content: "Set the module up",
        trigger: ".o_form_view button[name='action_set_webstack_settings']",
    },
    {
        content: "The person reads that it is done",
        trigger: ".o_notification.bg-success:contains(Setup the Module)",
        run: look,
    },
    {
        content: "Read the controllers",
        trigger: ".o_form_view button[name='get_controllers']",
    },
    {
        content: "The controllers of the module are shown",
        trigger: ".breadcrumb-item.active:contains(Controllers)",
        run: look,
    },
];

tour.register("hr_rfid_a_module_with_a_password_is_added_tour", {test: true}, [
    ...openFromTheMenu("hr_rfid_menu_create_module_manual"),
    ...typeTheNumber,
    ...typeTheAddress,
    add,
    {
        content: "The person reads that it is added and what to do; close it",
        trigger: ".o_notification.bg-warning .o_notification_close",
        extra_trigger:
            ".o_notification.bg-warning:contains(Yard was added, but it is not set up yet):contains(Module Password):contains(Setup module for this odoo)",
    },
    {
        content: "The form of the module is open; read the controllers too early",
        trigger: ".o_form_view button[name='get_controllers']",
        extra_trigger: "body:not(:has(.modal))",
    },
    {
        content: "It is a message to a person, and not a failure of Odoo; close it",
        trigger: "footer button",
        extra_trigger:
            ".modal:has(.modal-title:contains(Validation Error)) .modal-body:contains(refused the password):contains(Module Password)",
    },
    ...writeThePasswordAndDoWhatIsLeft,
]);

tour.register("hr_rfid_a_found_module_with_a_password_tour", {test: true}, [
    ...openFromTheMenu("hr_rfid_menu_modules_discovery"),
    {
        content: "The module is found; add it",
        trigger: "footer button[name='setup_modules']",
        extra_trigger: ".modal .o_data_row:contains(470201)",
    },
    {
        content: "The person reads which module wants a password; close it",
        trigger: ".o_notification.bg-warning .o_notification_close",
        extra_trigger: ".o_notification.bg-warning:contains(want a password):contains(Gate)",
    },
    {
        content: "Open the module",
        trigger: ".o_kanban_view .o_kanban_record:contains(Gate) .o_kanban_record_title a",
        extra_trigger: "body:not(:has(.modal))",
    },
    ...writeThePasswordAndDoWhatIsLeft,
]);

tour.register("hr_rfid_a_module_is_added_tour", {test: true}, [
    ...openFromTheMenu("hr_rfid_menu_create_module_manual"),
    ...typeTheNumber,
    ...typeTheAddress,
    add,
    {
        content: "The person reads that the commands want another password; close it",
        trigger: ".o_notification.bg-warning .o_notification_close",
        extra_trigger:
            ".o_notification.bg-warning:contains(password for the commands):contains(Module Password):contains(Read controllers)",
    },
    {
        content: "The window is closed and the module is among the others; open it",
        trigger: ".o_kanban_view .o_kanban_record:contains(Yard) .o_kanban_record_title a",
        extra_trigger: "body:not(:has(.modal))",
    },
    {
        content: "Change the module",
        trigger: ".o_form_button_edit",
    },
    {
        content: "Write the password of the module",
        trigger: ".o_form_view input[name='module_password']",
        run: "text another",
    },
    {
        content: "Save",
        trigger: ".o_form_button_save",
    },
    {
        content: "Press Read controllers",
        trigger: ".o_form_view button[name='get_controllers']",
        extra_trigger: ".o_form_view.o_form_readonly",
    },
    {
        content: "The controllers of the module are shown",
        trigger: ".breadcrumb-item.active:contains(Controllers)",
        run: look,
    },
]);

tour.register("hr_rfid_a_module_is_found_tour", {test: true}, [
    ...openFromTheMenu("hr_rfid_menu_modules_discovery"),
    {
        content: "The module is found; add it",
        trigger: "footer button[name='setup_modules']",
        extra_trigger: ".modal .o_data_row:contains(470201)",
    },
    {
        content: "The person reads which module has another device on the port",
        trigger: ".o_notification.bg-warning:contains(another device):contains(Gate)",
        run: look,
    },
    {
        content: "The window is closed and the module is among the others",
        trigger: ".o_kanban_view .o_kanban_record:contains(Gate)",
        extra_trigger: "body:not(:has(.modal))",
        run: look,
    },
]);

tour.register("hr_rfid_a_known_module_is_not_added_tour", {test: true}, [
    ...openFromTheMenu("hr_rfid_menu_create_module_manual"),
    ...typeTheNumber,
    add,
    {
        content: "The person reads that the module is here already; close the message",
        trigger: "footer button:contains(Ok)",
        extra_trigger: ".modal:contains(is already registered)",
    },
    {
        content: "The window stays, with what was typed",
        trigger: "input[name='webstack_serial']:propValue(470201)",
        extra_trigger: "body:not(:has(.modal:contains(is already registered)))",
        run: look,
    },
    {
        content: "Leave without adding",
        trigger: "footer button[special='cancel'], footer button:contains(Cancel)",
    },
    {
        content: "The modules are shown",
        trigger: ".o_kanban_view",
        extra_trigger: "body:not(:has(.modal))",
        run: look,
    },
]);

});
