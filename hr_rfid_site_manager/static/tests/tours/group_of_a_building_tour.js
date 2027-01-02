import { registry } from "@web/core/registry";

/**
 * E2E tour - whoever has the access group of a building enters every floor.
 *
 * Process: a manager makes a building that keeps an access group, puts a door
 * on it, makes a floor below it, puts a door on the floor from the door's own
 * form, sees both doors in the group of the building, and archives the floor.
 * The Python side then checks what the group of the building opens.
 *
 * Pre-conditions (HttpCase fixture): the doors "Tour Gate" and "Tour Room".
 */
const openMenu = (xmlid, view) => [
    {
        content: "Open the Hardware Manager menu",
        trigger: "[data-menu-xmlid='hr_rfid.hr_rfid_root_menu_hardware_manager']",
        run: "click",
    },
    {
        content: `Choose ${xmlid}`,
        trigger: `.o-dropdown--menu [data-menu-xmlid='${xmlid}']`,
        run: "click",
    },
    {
        content: "The menu opened its list",
        trigger: view,
    },
];

const openSites = () =>
    openMenu("hr_rfid_site_manager.hr_rfid_menu_site_manager", ".o_hierarchy_view");

const save = () => [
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

const choose = (field, text) => [
    {
        content: `Type ${text}`,
        trigger: `.o_form_view .o_field_widget[name='${field}'] input`,
        run: `edit ${text}`,
    },
    {
        content: `Choose ${text}`,
        trigger: `.o-autocomplete--dropdown-menu li a:contains(${text})`,
        run: "click",
    },
];

const putDoorOn = (door, site) => [
    ...openMenu("hr_rfid.hr_rfid_menu_doors", ".o_kanban_view"),
    {
        content: `Open the door ${door}`,
        trigger: `.o_kanban_record:contains(${door})`,
        run: "click",
    },
    {
        content: "The form of the door is open",
        trigger: `.o_form_view .o_field_widget[name='name'] input:value(${door})`,
    },
    ...choose("site_id", site),
    ...save(),
];

const newSite = (name) => [
    {
        content: "Make a new site",
        trigger: ".o_hierarchy_button_add",
        run: "click",
    },
    {
        content: "Name the site",
        trigger: ".o_form_view .o_field_widget[name='name'] input",
        run: `edit ${name}`,
    },
];

registry.category("web_tour.tours").add("hr_rfid_group_of_a_building_tour", {
    url: "/odoo/action-hr_rfid_site_manager.hr_rfid_site_action",
    steps: () => [
        ...newSite("Tour Building"),
        {
            content: "The building keeps an access group",
            trigger: ".o_field_widget[name='make_access_group'] input",
            run: "click",
        },
        ...save(),
        ...putDoorOn("Tour Gate", "Tour Building"),
        ...openSites(),
        ...newSite("Tour Floor"),
        ...choose("parent_id", "Tour Building"),
        ...save(),
        ...putDoorOn("Tour Room", "Tour Building / Tour Floor"),
        ...openSites(),
        {
            content: "Open the building",
            trigger: ".o_hierarchy_node:contains(Tour Building)",
            run: "click",
        },
        {
            content: "Open its access groups",
            trigger: ".o_form_view button[name='open_access_group_list_action']",
            run: "click",
        },
        {
            // The list takes the focus once it is in place: a click on a row
            // drawn before that is lost.
            content: "The list of access groups is in place",
            trigger:
                ".o_control_panel:has(.o_last_breadcrumb_item:contains(Access Groups)) .o_searchview_input:focus",
        },
        {
            content: "Open the group of the building",
            trigger: ".o_data_row td:contains(Tour Building group)",
            run: "click",
        },
        {
            content: "The group says which site made it",
            trigger: ".o_field_widget[name='made_by_site_id']:contains(Tour Building)",
        },
        {
            content: "The group opens the door of the building",
            trigger: ".o_field_widget[name='door_ids'] td:contains(Tour Gate)",
        },
        {
            content: "The group opens the door of the floor",
            trigger: ".o_field_widget[name='door_ids'] td:contains(Tour Room)",
        },
        ...openSites(),
        {
            // The list shows every site; the tree opens folded or unfolded
            // depending on how many buildings there are.
            content: "Show the sites as a list",
            trigger: ".o_switch_view.o_list",
            run: "click",
        },
        {
            content: "Open the floor",
            trigger: ".o_data_row td:contains(Tour Floor)",
            run: "click",
        },
        {
            content: "Open the actions of the floor",
            trigger: ".o_form_view .o_cp_action_menus button:has([data-icon='more_vert'])",
            run: "click",
        },
        {
            content: "Archive the floor",
            trigger: ".o-dropdown--menu .o_menu_item:contains(Archive)",
            run: "click",
        },
        {
            content: "Confirm",
            trigger: ".modal-footer .btn-primary",
            run: "click",
        },
        {
            content: "The floor is archived",
            trigger: ".o_form_view .ribbon:contains(Archived)",
        },
    ],
});
