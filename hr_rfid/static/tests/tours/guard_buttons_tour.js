import { registry } from "@web/core/registry";

/**
 * E2E tours - the guard switches the alarm and the emergency.
 *
 * Whoever may change the records opens them and presses the button that says
 * what is wanted: the armed line is disarmed, the partly armed group is armed,
 * the emergency of a group is called.
 *
 * Pre-conditions (HttpCase fixture): "GuardTour Line 1" is armed, 2 disarmed;
 * "GuardTour Room" is partly armed, under "GuardTour Floor" (armed), under
 * "GuardTour Building" (no line of its own); "GuardTour Emergency" and
 * "GuardTour Lifts" are normal.
 */
const card = (name) => `.o_kanban_record:contains(${name})`;
const on = (name) => `:has(button[name='${name}'])`;
const off = (name) => `:not(:has(button[name='${name}']))`;
const toKanban = {
    content: "Show the groups as cards",
    trigger: ".o_switch_view.o_kanban",
    run: "click",
};
const confirm = (question) => ({
    content: "The question says what will happen",
    trigger: `.modal:contains(${question}) .modal-footer .btn-primary`,
    run: "click",
});

registry.category("web_tour.tours").add("hr_rfid_guard_disarms_a_line_tour", {
    steps: () => [
        {
            content: "The card of a disarmed line offers to arm it only",
            trigger: card("GuardTour Line 2") + on("arm") + off("disarm"),
        },
        {
            content: "The card of an armed line offers to disarm it only; open it",
            trigger: `${card("GuardTour Line 1")}${on("disarm")}${off("arm")} .o_kanban_record_title`,
            run: "click",
        },
        {
            content: "Its form offers the same",
            trigger: ".o_form_view:not(:has(button[name='arm'])) button[name='disarm']:contains(Disarm)",
            run: "click",
        },
        {
            content: "The module has not taken the command yet: the line is named",
            trigger: ".o_notification:contains(Some alarm lines are not switched):contains(GuardTour Line 1)",
        },
    ],
});

registry.category("web_tour.tours").add("hr_rfid_guard_arms_a_group_tour", {
    steps: () => [
        {
            content: "In the tree a group with groups under it offers both",
            trigger: `.o_hierarchy_node:contains(GuardTour Building)${on("arm")}${on("disarm")}`,
        },
        toKanban,
        {
            content: "On the cards too, though its own line is armed",
            trigger: card("GuardTour Floor") + on("arm") + on("disarm"),
        },
        {
            content: "A group partly armed offers both; open it",
            trigger: `${card("GuardTour Room")}${on("arm")}${on("disarm")} .o_kanban_record_title`,
            run: "click",
        },
        {
            content: "Its form offers to disarm",
            trigger: ".o_form_view button[name='disarm']:contains(Disarm)",
        },
        {
            content: "And to arm",
            trigger: ".o_form_view button[name='arm']:contains(Arm)",
            run: "click",
        },
        confirm("Arm all lines"),
        {
            content: "Both lines wait for the module and are named",
            trigger: ".o_notification:contains(GuardTour Line 2):contains(GuardTour Line 3)",
        },
    ],
});

registry.category("web_tour.tours").add("hr_rfid_emergency_from_the_form_tour", {
    steps: () => [
        {
            content: "Open the group",
            trigger: `${card("GuardTour Emergency")} .o_kanban_record_title`,
            run: "click",
        },
        {
            content: "Call the emergency",
            trigger: ".o_form_view button[name='emergency_on']",
            run: "click",
        },
        confirm("Emergency mode"),
        {
            content: "The group is in emergency and offers to end it",
            trigger: ".o_form_view button[name='emergency_off']",
        },
    ],
});

// One lift of two knows the emergency; the other one is too old for it.
registry.category("web_tour.tours").add("hr_rfid_emergency_of_the_lifts_tour", {
    steps: () => [
        {
            content: "Open the group",
            trigger: `${card("GuardTour Lifts")} .o_kanban_record_title`,
            run: "click",
        },
        {
            content: "Call the emergency",
            trigger: ".o_form_view button[name='emergency_on']",
            run: "click",
        },
        confirm("Emergency mode"),
        {
            content: "The person is told which doors stay shut",
            trigger: ".o_notification:contains(Not all doors are open):contains(GuardTour Old Lift)",
        },
        {
            content: "The list shows which of the two is in emergency",
            trigger:
                ".o_form_view .o_data_row:contains(GuardTour Lift):contains(Group Emergency)",
        },
        {
            content: "And that the other one is not",
            trigger: ".o_form_view .o_data_row:contains(GuardTour Old Lift):contains(No Emergency)",
        },
        {
            content: "Until the lift answers the emergency can be ended and called again",
            trigger:
                ".o_form_view:has(button[name='emergency_on']) button[name='emergency_off']",
        },
    ],
});
