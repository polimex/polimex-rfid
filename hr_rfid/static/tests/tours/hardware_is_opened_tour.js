import { registry } from "@web/core/registry";

/**
 * E2E tours - who does not set the hardware up still opens it.
 *
 * An officer opens a controller from its card and reads when its outputs
 * work, but cannot change that. A viewer, who gets to the doors from the
 * events, opens the card of a door and is offered no zones.
 *
 * Pre-conditions (HttpCase fixture): controller "OpenTour Controller" with a
 * schedule on output 1 and a door "OpenTour Door" that is in a zone.
 */
const findByName = (name) => [
    {
        content: "Look for the record by its name",
        trigger: ".o_searchview_input",
        run: `edit ${name}`,
    },
    {
        content: "Search",
        trigger: ".o_searchview_input",
        run: "press Enter",
    },
    {
        content: "Open its card",
        trigger: `.o_kanban_record:contains(${name}) .o_kanban_record_title`,
        run: "click",
    },
    {
        content: "The form is open",
        trigger: `.o_form_view .o_breadcrumb:contains(${name}), .o_form_view .o_last_breadcrumb_item:contains(${name})`,
    },
];

registry.category("web_tour.tours").add("hr_rfid_officer_opens_a_controller_tour", {
    steps: () => [
        ...findByName("OpenTour Controller"),
        {
            content: "Go to the setup",
            trigger: ".o_notebook .nav-link[name='setup']",
            run: "click",
        },
        {
            content: "The schedule of the output is there, and nothing to add one with",
            trigger:
                ".o_field_widget[name='output_ts_ids']:not(:has(.o_field_x2many_list_row_add)) td[name='time_schedule_id']:contains(OpenTour Schedule)",
        },
    ],
});

registry.category("web_tour.tours").add("hr_rfid_viewer_opens_a_door_tour", {
    steps: () => [
        ...findByName("OpenTour Door"),
        {
            content: "The zones are not the viewer's to see",
            trigger: ".o_form_view:not(:has([name='zone_count']))",
        },
    ],
});
