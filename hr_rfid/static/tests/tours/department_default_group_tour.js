import { registry } from "@web/core/registry";

/**
 * E2E tour - the manager gives a department its default access group.
 *
 * Pre-conditions (HttpCase fixture): the open department "DepTour Office" has
 * no access groups; the group "DepTour Hall" exists.
 */
registry.category("web_tour.tours").add("hr_rfid_department_default_group_tour", {
    steps: () => [
        {
            content: "Set the default group",
            trigger: ".o_form_view button:contains(Set Default Access group)",
            run: "click",
        },
        {
            content: "The group",
            trigger: ".modal .o_field_widget[name='acc_gr'] input",
            run: "edit DepTour Hall",
        },
        {
            content: "Choose the group",
            trigger: ".o-autocomplete--dropdown-menu li a:contains(DepTour Hall)",
            run: "click",
        },
        {
            content: "Set it",
            trigger: ".modal .modal-footer button.btn-primary",
            run: "click",
        },
        {
            content: "The department shows it, and the button is not needed any more",
            trigger:
                ".o_form_view:has(.o_field_widget[name='hr_rfid_default_access_group']:contains(DepTour Hall)):not(:has(button:contains(Set Default Access group)))",
        },
    ],
});
