import { registry } from "@web/core/registry";

/**
 * E2E tours - the inputs and outputs of the module itself, and a module
 * without a password.
 *
 * Pre-conditions (HttpCase fixture): FRONT GATE said that its input 2 closed
 * and its output 1 went on; BACK GATE never said anything of the kind.
 */
const form = ".o_form_view";
const warning = `${form} div[name='no_password']`;

const openFromCards = (name) => ({
    content: `Open ${name}`,
    trigger: `.o_kanban_record:contains(${name}) .o_kanban_record_title`,
    run: "click",
});

registry.category("web_tour.tours").add("hr_rfid_the_inputs_of_a_module_are_seen_tour", {
    steps: () => [
        openFromCards("BACK GATE"),
        {
            content: "A module that never told about them shows nothing",
            trigger: `${form}:has(.o_field_widget[name='name']):not(:has(div[name='io_inputs'])):not(:contains(Inputs and Outputs))`,
        },
        {
            content: "Back to the modules",
            trigger: ".o_back_button, .breadcrumb-item a",
            run: "click",
        },
        openFromCards("FRONT GATE"),
        {
            content: "The inputs as they are now",
            trigger: `${form} div[name='io_inputs']:contains(1 open, 2 closed, 3 open, 4 open)`,
        },
        {
            content: "The outputs as they are now",
            trigger: `${form} div[name='io_outputs']:contains(1 on, 2 off)`,
        },
        {
            content: "When the module said it",
            trigger: `${form} div[name='io_reported_at']:contains(:)`,
        },
        {
            content: "How many changes never came",
            trigger: `${form} div[name='io_lost']:contains(2)`,
        },
        {
            content: "There is no warning about a password",
            trigger: `${form}:not(:has(div[name='no_password']))`,
        },
        {
            content: "Nothing of it is wider than the screen",
            trigger: `${form} div[name='io_inputs']`,
            run() {
                const { right } = this.anchor.getBoundingClientRect();
                if (right > window.innerWidth) {
                    throw new Error(`The inputs end at ${right}, the screen at ${window.innerWidth}`);
                }
            },
        },
        {
            content: "Open what happened",
            trigger: "button.oe_stat_button[name='return_action_to_open']:has([name='system_event_count']), .o_button_more",
            run: "click",
        },
        {
            content: "On a narrow screen the button is behind More",
            trigger: ".o_list_view, .o_kanban_view, .o-dropdown--menu button[name='return_action_to_open']:has([name='system_event_count'])",
            run() {
                if (this.anchor.matches("button")) {
                    this.anchor.click();
                }
            },
        },
        {
            content: "Each change is a line of its own",
            trigger: ".o_data_row:contains(Input 2 closed)",
        },
        {
            content: "And the other one says what was lost before it",
            trigger: ".o_data_row:contains(Output 1 on. Changes before it that did not reach Odoo: 2)",
        },
    ],
});

registry.category("web_tour.tours").add("hr_rfid_a_module_without_a_password_is_found_tour", {
    steps: () => [
        {
            content: "Both modules are here",
            trigger: ".o_action:contains(FRONT GATE):contains(BACK GATE)",
        },
        {
            content: "Open the search on a narrow screen, or its menu on a wide one",
            trigger: ".o_searchview_dropdown_toggler, .o_control_panel button:has(.oi-search), .o_control_panel button:has(.fa-search)",
            run: "click",
        },
        {
            content: "On a narrow screen the filters are behind one more button",
            trigger: ".o_searchview_dropdown_toggler",
            run() {
                if (!document.querySelector(".o_filter_menu")) {
                    this.anchor.click();
                }
            },
        },
        {
            content: "Choose the modules without a password",
            trigger: ".o_filter_menu .o_menu_item:contains(Without a Password)",
            run: "click",
        },
        {
            content: "Only the one without a password is left",
            trigger: ".o_action:contains(FRONT GATE):not(:contains(BACK GATE))",
        },
        {
            content: "Open it",
            trigger: ".o_data_row:contains(FRONT GATE) td[name='name'], .o_kanban_record:contains(FRONT GATE) .o_kanban_record_title",
            run: "click",
        },
        {
            content: "It says what is missing and what to do",
            trigger: `${warning}:contains(This module has no password.):contains(Set one on the page of the module)`,
        },
    ],
});

registry.category("web_tour.tours").add("hr_rfid_no_password_for_the_settings_tour", {
    steps: () => [
        {
            content: "Only the password for the settings is missing",
            trigger: `${warning}:contains(no password for its settings):not(:contains(for commands))`,
        },
        {
            content: "Odoo cannot reach it, so there is nothing to write in Odoo",
            trigger: `${warning}:contains(Set one on the page of the module.):not(:contains(Module Password))`,
        },
    ],
});

registry.category("web_tour.tours").add("hr_rfid_no_password_for_the_commands_tour", {
    steps: () => [
        {
            content: "Only the password for commands is missing",
            trigger: `${warning}:contains(no password for commands):not(:contains(for its settings))`,
        },
        {
            content: "Odoo works with it at its address, so it needs the same password",
            trigger: `${warning}:contains(Set one on the page of the module, then write the same one in Module Password here.)`,
        },
    ],
});
