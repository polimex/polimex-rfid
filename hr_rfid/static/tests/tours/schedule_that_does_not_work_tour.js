import { registry } from "@web/core/registry";

/**
 * E2E tour - a time schedule the controller does not carry out is refused.
 *
 * Pre-conditions (HttpCase fixture): the form of an access group is open; the
 * door "AGTour Door" is on an iCON115; schedules 8 and 9 are named
 * "NineTour 8" and "NineTour 9".
 */
const chooseSchedule = (name) => [
    {
        content: `Look for ${name}`,
        trigger: ".modal .o_field_widget[name='time_schedule_id'] input",
        run: `edit ${name}`,
    },
    {
        content: `Choose ${name}`,
        trigger: `.o-autocomplete--dropdown-menu li a:contains(${name})`,
        run: "click",
    },
    {
        content: "Add the door",
        trigger: ".modal .modal-footer button[name='add_doors']",
        run: "click",
    },
];

registry.category("web_tour.tours").add("hr_rfid_schedule_that_does_not_work_tour", {
    steps: () => [
        {
            content: "Add doors to the group",
            trigger: "#hr_rfid_access_group_add_doors_btn",
            run: "click",
        },
        {
            content: "Look for the door",
            trigger: ".modal .o_field_widget[name='door_ids'] input",
            run: "edit AGTour Door",
        },
        {
            content: "Choose it",
            trigger: ".o-autocomplete--dropdown-menu li a:contains(AGTour Door)",
            run: "click",
        },
        ...chooseSchedule("NineTour 9"),
        {
            content: "Refused, with the numbers that work",
            trigger: ".modal .o_error_dialog:contains(0 to 8), .modal:contains(0 to 8)",
        },
        {
            content: "Close the message",
            trigger: ".modal:contains(0 to 8) .modal-footer button.btn-primary",
            run: "click",
        },
        ...chooseSchedule("NineTour 8"),
        {
            content: "The door is in the group",
            trigger: ".o_form_view .o_field_widget[name='door_ids'] td:contains(AGTour Door)",
        },
    ],
});
