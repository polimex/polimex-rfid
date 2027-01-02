import { registry } from "@web/core/registry";

/**
 * E2E tours - a new site is filled from its own form, and a contact is offered
 * the access groups of the sites they may enter.
 *
 * Pre-conditions (HttpCase fixture): the door "FormTour Door" and the module
 * "FormTour WS" are on no site; the contacts "FormTour Guest" (of the building
 * above "FormTour Floor") and "FormTour Anybody" (of no site) are opened; the
 * groups "FormTour Any Site", "FormTour Floor Group", "FormTour Elsewhere
 * Group" exist.
 */
const page = (name) => ({
    content: `Open the page ${name}`,
    trigger: `.o_notebook .nav-link[name='${name}']`,
    run: "click",
});

registry.category("web_tour.tours").add("hr_rfid_new_site_is_filled_tour", {
    steps: () => [
        {
            content: "Name the site",
            trigger: ".o_form_view .o_field_widget[name='name'] input",
            run: "edit FormTour New Site",
        },
        page("door_list"),
        {
            content: "Look for the door",
            trigger: ".o_field_widget[name='door_ids'] input",
            run: "edit FormTour Door",
        },
        {
            content: "Put it on the site",
            trigger: ".o-autocomplete--dropdown-menu li a:contains(FormTour Door)",
            run: "click",
        },
        page("module_list"),
        {
            content: "Add a module",
            trigger:
                ".o_field_widget[name='webstack_ids'] .o_field_x2many_list_row_add button",
            run: "click",
        },
        {
            content: "Choose one that is there",
            trigger: ".modal .o_data_row td:contains(FormTour WS)",
            run: "click",
        },
        {
            content: "It is on the site",
            trigger: ".o_field_widget[name='webstack_ids'] .o_data_row:contains(FormTour WS)",
        },
        page("ctrl_list"),
        {
            content: "A controller can be added too",
            trigger:
                ".o_field_widget[name='controller_ids'] .o_field_x2many_list_row_add button",
        },
        page("access_group_list"),
        {
            content: "Add an access group",
            trigger:
                ".tab-pane.active .o_field_widget[name='access_group_ids'] .o_field_x2many_list_row_add button",
            run: "click",
        },
        {
            content: "Choose one that is there",
            trigger: ".modal .o_data_row td:contains(FormTour Free)",
            run: "click",
        },
        {
            content: "It is on the site",
            trigger:
                ".tab-pane.active .o_field_widget[name='access_group_ids'] .o_data_row:contains(FormTour Free)",
        },
        page("alarm_group_list"),
        {
            content: "And a group of alarm lines",
            trigger:
                ".o_field_widget[name='alarm_line_group_ids'] .o_field_x2many_list_row_add button",
        },
        {
            content: "Save",
            trigger: ".o_form_button_save",
            run: "click",
        },
        {
            content: "It is saved, and the button counts the door",
            trigger:
                ".o_form_view:has(.o_form_saved) button[name='open_door_list_action']:contains(1)",
        },
    ],
});

registry.category("web_tour.tours").add("hr_rfid_group_taken_off_a_site_tour", {
    steps: () => [
        page("access_group_list"),
        {
            content: "Take the group off the site",
            trigger:
                ".tab-pane.active .o_field_widget[name='access_group_ids'] .o_data_row:contains(FormTour Taken Off) .o_list_record_remove",
            run: "click",
        },
        {
            content: "It is not in the list",
            trigger:
                ".tab-pane.active .o_field_widget[name='access_group_ids']:not(:contains(FormTour Taken Off))",
        },
        {
            content: "Save",
            trigger: ".o_form_button_save",
            run: "click",
        },
        {
            content: "It is saved, and no group is counted",
            trigger:
                ".o_form_view:has(.o_form_saved):not(:has(button[name='open_access_group_list_action']:contains(1)))",
        },
    ],
});

registry.category("web_tour.tours").add("hr_rfid_own_group_stays_on_its_site_tour", {
    steps: () => [
        page("access_group_list"),
        {
            content: "Take the group the site made off it",
            trigger:
                ".o_field_widget[name='access_group_ids'] .o_data_row:contains(FormTour Own) .o_list_record_remove",
            run: "click",
        },
        {
            content: "It is not in the list",
            trigger:
                ".o_field_widget[name='access_group_ids']:not(:contains(FormTour Own))",
        },
        {
            content: "Save",
            trigger: ".o_form_button_save",
            run: "click",
        },
        {
            content: "It is said why not, and what to do",
            trigger: ".modal:contains(FormTour Own):contains(Make access group) .modal-footer .btn",
            run: "click",
        },
        {
            content: "Give up the change",
            trigger: "body:not(:has(.modal)) .o_form_button_cancel",
            run: "click",
        },
        {
            content: "The group is there",
            trigger:
                ".o_field_widget[name='access_group_ids'] .o_data_row:contains(FormTour Own)",
        },
    ],
});

const offered = (names, notOffered) => [
    {
        content: "Go to the access",
        trigger: ".o_notebook .nav-link[name='rfid_main_page']",
        run: "click",
    },
    {
        content: "Go to the access groups",
        trigger: ".o_notebook .nav-link[name='rfid_ag_page']",
        run: "click",
    },
    {
        content: "Give one more group",
        trigger:
            ".o_field_widget[name='hr_rfid_access_group_ids'] .o_field_x2many_list_row_add button",
        run: "click",
    },
    {
        content: "Look what is offered",
        trigger: ".o_field_widget[name='access_group_id'] input",
        run: "edit FormTour",
    },
    {
        content: "These are, and the others are not",
        trigger: `.o-autocomplete--dropdown-menu${names
            .map((name) => `:has(li:contains(${name}))`)
            .join("")}${notOffered.map((name) => `:not(:has(li:contains(${name})))`).join("")}`,
    },
    {
        content: "Take the first",
        trigger: `.o-autocomplete--dropdown-menu li a:contains(${names[0]})`,
        run: "click",
    },
    {
        content: "Save",
        trigger: ".o_form_button_save",
        run: "click",
    },
    {
        content: "It is saved",
        trigger: ".o_form_view .o_form_saved",
    },
];

registry
    .category("web_tour.tours")
    .add("hr_rfid_groups_for_a_contact_of_a_site_tour", {
        steps: () =>
            offered(["FormTour Any Site", "FormTour Floor Group"], ["FormTour Elsewhere"]),
    });

registry
    .category("web_tour.tours")
    .add("hr_rfid_groups_for_a_contact_without_sites_tour", {
        steps: () =>
            offered(
                [
                    "FormTour Any Site",
                    "FormTour Floor Group",
                    "FormTour Elsewhere Group",
                ],
                []
            ),
    });
