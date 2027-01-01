import { registry } from "@web/core/registry";
import { fitsTheScreen } from "@hr_rfid/../tests/tours/tour_steps";

/**
 * E2E tours - the inputs and outputs of the module itself, its condition, and a
 * module without a password.
 *
 * Pre-conditions (HttpCase fixture): FRONT GATE said that its input 2 closed
 * and its output 1 went on; for its condition it says since when it runs, that its
 * supply voltage was too low, that it restarted by itself and that it went back to
 * its previous firmware. BACK GATE has older firmware and never said anything of the
 * kind. In the tour of the devices FRONT GATE has devices connected to it, of which one
 * stopped, came back and stopped again.
 */
const form = ".o_form_view";
const warning = `${form} div[name='no_password']`;

const openFromCards = (name) => ({
    content: `Open ${name}`,
    trigger: `.o_kanban_record:contains(${name}) .o_kanban_record_title`,
    run: "click",
});

const backToTheModules = {
    content: "Back to the modules",
    trigger: ".o_back_button, .breadcrumb-item a",
    run: "click",
};
const openWhatHappened = [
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
];

registry.category("web_tour.tours").add("hr_rfid_the_inputs_of_a_module_are_seen_tour", {
    steps: () => [
        openFromCards("BACK GATE"),
        {
            content: "A module that never told about them shows nothing",
            trigger: `${form}:has(.o_field_widget[name='name']):not(:has(div[name='io_inputs'])):not(:contains(Inputs and Outputs))`,
        },
        backToTheModules,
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
        fitsTheScreen("The inputs are not wider than the screen", `${form} div[name='io_inputs']`),
        ...openWhatHappened,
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

registry.category("web_tour.tours").add("hr_rfid_the_devices_of_a_module_are_seen_tour", {
    steps: () => [
        openFromCards("FRONT GATE"),
        {
            content: "The inputs of the devices come after those of the module",
            trigger: `${form} div[name='io_inputs']:contains(4 open, 5 open, 6 open, 7 open, 8 open, 9 open, 10 open; no answer: 11, 12)`,
        },
        {
            content: "And so do the outputs",
            trigger: `${form} div[name='io_outputs']:contains(1 on, 2 off; no answer: 3, 4, 5, 6, 7, 8, 9, 10)`,
        },
        fitsTheScreen("The inputs are not wider than the screen", `${form} div[name='io_inputs']`),
        fitsTheScreen("The outputs are not wider than the screen", `${form} div[name='io_outputs']`),
        ...openWhatHappened,
        {
            content: "When a device stopped answering is a line of its own",
            trigger: ".o_data_row:contains(No answer from: input 11, input 12, output 3)",
        },
        {
            content: "And when it came back is another",
            trigger: ".o_data_row:contains(Answering again: input 11, input 12, output 3)",
        },
    ],
});

registry.category("web_tour.tours").add("hr_rfid_the_condition_of_a_module_is_seen_tour", {
    steps: () => [
        openFromCards("BACK GATE"),
        {
            content: "A module that says nothing of it shows nothing",
            trigger: `${form}:has(.o_field_widget[name='name']):not(:contains(Module Condition))`,
        },
        backToTheModules,
        openFromCards("FRONT GATE"),
        {
            content: "Since when it runs",
            trigger: `${form} div[name='ws_started_at']:contains(:)`,
        },
        {
            content: "Why it started",
            trigger: `${form} div[name='ws_restart_reason']:contains(Supply voltage too low)`,
        },
        {
            content: "When it restarted by itself",
            trigger: `${form} div[name='ws_stall_at']:contains(:)`,
        },
        {
            content: "The numbers for the support are not shown to everybody",
            trigger: `${form}:not(:has(div[name='ws_memory_lowest']))`,
        },
        {
            content: "When it went back to its previous firmware",
            trigger: `${form} div[name='ws_rollback_at']:contains(:)`,
        },
        {
            content: "Which firmware it has",
            trigger: `${form} div[name='ws_image']:contains(g29b794b)`,
        },
        fitsTheScreen("The firmware is not wider than the screen", `${form} div[name='ws_image']`),
        ...openWhatHappened,
        {
            content: "What the module did is written there",
            trigger: ".o_data_row:contains(had not asked its controllers for 612 seconds)",
        },
        {
            content: "And that it took its previous firmware",
            trigger: ".o_data_row:contains(went back to its previous firmware)",
        },
    ],
});

registry.category("web_tour.tours").add("hr_rfid_the_numbers_for_the_support_are_seen_tour", {
    steps: () => [
        {
            content: "The least free memory, for the one who asked for the details",
            trigger: `${form} div[name='ws_memory_lowest']:contains(/81.?234/)`,
        },
        {
            content: "For how long it had not asked its controllers",
            trigger: `${form} div[name='ws_stall_seconds']:contains(612)`,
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
