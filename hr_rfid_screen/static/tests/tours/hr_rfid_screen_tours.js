import { registry } from "@web/core/registry";
import { stepUtils } from "@web_tour/tour_utils";
import { fitsTheScreen } from "@hr_rfid/../tests/tours/tour_steps";

/**
 * E2E tours - the screens next to the doors and the notes for people.
 * The same steps are walked on a computer and on a phone; the person, the
 * screen FRONT SCREEN and the doors come from the test (test_screen_tours.py).
 */
const form = ".o_form_view";
const dialog = ".modal .o_form_view";
const tours = registry.category("web_tour.tours");

const chooseReader = (name) => [
    {
        content: `Look for the reader ${name}`,
        trigger: `${form} div[name='reader_ids'] input`,
        run: "click",
    },
    {
        content: `Choose the reader ${name}`,
        trigger: `.o-autocomplete--dropdown-item:contains(${name}), .o_kanban_record:contains(${name})`,
        run: "click",
    },
    {
        content: `${name} is chosen`,
        trigger: `${form} div[name='reader_ids'] .o_tag:contains(${name})`,
    },
];

tours.add("hr_rfid_screen_is_set_up_tour", {
    steps: () => [
        {
            content: "The screen came by itself, and the list says that nothing is sent to it",
            trigger: `.o_action:contains(FRONT SCREEN):contains(no reader is chosen)`,
        },
        {
            content: "Open it",
            trigger: ".o_data_row:contains(FRONT SCREEN) td[name='name'], .o_kanban_record:contains(FRONT SCREEN)",
            run: "click",
        },
        {
            content: "Its page says so too, and there is nothing to switch on yet",
            trigger: `${form}:has([name='why_silent']:contains(no reader is chosen)):not(:has(div[name='say_refusal']))`,
        },
        {
            content: "Why the last card brought nothing",
            trigger: `${form} [name='why_empty']:contains(95 seconds)`,
        },
        ...chooseReader("New In"),
        {
            content: "Now it says that no message is switched on",
            trigger: `${form} [name='why_silent']:contains(no message is switched on)`,
        },
        {
            content: "Each of them is off",
            trigger: `${form}:not(:has(div[name^='say_'] input:checked)) div[name='say_refusal'] input:not(:checked)`,
        },
        {
            content: "Switch on why a card was refused",
            trigger: `${form} div[name='say_refusal'] input`,
            run: "click",
        },
        {
            content: "Nothing is missing any more, and one door needs no warning",
            trigger: `${form}:not(:has(div.alert[name='why_silent'])):not(:has(div.alert[name='several_doors']))`,
        },
        {
            content: "Switch on the notes",
            trigger: `${form} div[name='say_note'] input`,
            run: "click",
        },
        ...chooseReader("New Out"),
        {
            content: "It warns about several doors",
            trigger: `${form} div.alert[name='several_doors']:contains(several doors)`,
        },
        fitsTheScreen("The warning is not wider than the screen", `${form} div.alert[name='several_doors']`),
        {
            content: "How long a message stands",
            trigger: `${form} div[name='show_s'] input`,
            run: "edit 8 && press Tab",
        },
        {
            content: "The change is seen",
            trigger: `${form}.o_form_dirty, ${form} .o_form_dirty, .o_form_dirty`,
        },
        ...stepUtils.saveForm(),
    ],
});

tours.add("hr_rfid_screen_says_the_attendance_tour", {
    steps: () => [
        {
            content: "Switch on what was recorded as attendance",
            trigger: `${form} div[name='say_attendance'] input:not(:checked)`,
            run: "click",
        },
        {
            content: "Nothing is missing any more",
            trigger: `${form}:not(:has(div.alert[name='why_silent'])) div[name='say_attendance'] input:checked`,
        },
        ...stepUtils.saveForm(),
    ],
});

tours.add("hr_rfid_screen_notes_are_kept_tour", {
    steps: () => [
        {
            content: "Only what waits is listed",
            trigger: ".o_action:contains(It waits):not(:contains(It was read))",
        },
        {
            content: "Write a new one",
            trigger: ".o_list_button_add, .o-kanban-button-new",
            run: "click",
        },
        {
            content: "Look for the person",
            trigger: `${form} div[name='employee_id'] input`,
            // On a phone the field opens a list of its own.
            run: (helpers) =>
                window.innerWidth < 768 ? helpers.click() : helpers.edit("Somebody With A Badge"),
        },
        {
            content: "Choose them",
            trigger:
                ".o-autocomplete--dropdown-item:contains(Somebody With A Badge), .modal .o_kanban_record:contains(Somebody With A Badge)",
            run: "click",
        },
        {
            content: "One note is for one person, so no contact is asked for",
            trigger: `${form}:not(:has(div[name='contact_id'])) div[name='text'] input`,
            run: "edit Come to the office && press Tab",
        },
        fitsTheScreen("The note is not wider than the screen", `${form} div[name='text'] input`),
        ...stepUtils.saveForm(),
        {
            content: "It waits",
            trigger: `${form} .o_statusbar_status .o_arrow_button_current:contains(Waiting), ${form} .o_statusbar_status:contains(Waiting)`,
        },
        {
            content: "Change it",
            trigger: `${form} div[name='text'] input`,
            run: "edit Come to the office at noon && press Tab",
        },
        {
            content: "The change is seen",
            trigger: ".o_form_dirty",
        },
        ...stepUtils.saveForm(),
    ],
});

const writeANote = (text) => [
    {
        content: "On a narrow screen the button is behind More",
        trigger: ".o-form-buttonbox button:contains(Write a Note), .o-form-buttonbox .o_button_more",
        run: "click",
    },
    {
        content: "Press Write a Note",
        trigger: `${dialog}, .o-dropdown--menu button:contains(Write a Note)`,
        run() {
            if (this.anchor.matches("button")) {
                this.anchor.click();
            }
        },
    },
    {
        content: "It says that others read the note",
        trigger: `${dialog} [name='others_read_it']:contains(Everybody at the door can read this note)`,
    },
    {
        content: "Write it",
        trigger: `${dialog} div[name='text'] input`,
        run: `edit ${text}`,
    },
    {
        content: "The window has come to its place",
        trigger: ".modal .modal-content",
        async run() {
            await Promise.all(this.anchor.getAnimations().map((animation) => animation.finished));
        },
    },
    fitsTheScreen("The note is not wider than the screen", `${dialog} div[name='text'] input`),
];

const saveTheNote = [
    {
        content: "Save",
        trigger: ".modal footer button:contains(Save)",
        run: "click",
    },
    {
        content: "Back on the person",
        trigger: "body:not(:has(.modal))",
    },
];

tours.add("hr_rfid_screen_note_for_an_employee_tour", {
    steps: () => [
        ...writeANote("You have a parcel at the reception"),
        {
            content: "Nothing keeps it from the screen",
            trigger: `${dialog}:not(:has([name='why_waiting'])) div[name='employee_id']:contains(Somebody With A Badge)`,
        },
        ...saveTheNote,
    ],
});

tours.add("hr_rfid_screen_note_for_a_contact_tour", {
    steps: () => [
        ...writeANote("Your badge is ready"),
        {
            content: "It says that no screen shows notes now",
            trigger: `${dialog} [name='why_waiting']:contains(No screen shows personal notes now)`,
        },
        ...saveTheNote,
    ],
});

tours.add("hr_rfid_screen_log_is_read_by_a_guard_tour", {
    steps: () => [
        {
            content: "The note was shown",
            trigger: ".o_data_row:contains(FRONT SCREEN):contains(Note for a Person):contains(Shown), .o_kanban_record:contains(FRONT SCREEN):contains(Note for a Person):contains(Shown)",
        },
        {
            content: "The refusal was not, and it says why",
            trigger: ".o_data_row:contains(Refused Card):contains(Replaced by a Newer One), .o_kanban_record:contains(Refused Card):contains(Replaced by a Newer One)",
        },
        {
            content: "Neither the note nor the person is here",
            trigger: ".o_action:contains(FRONT SCREEN):not(:contains(parcel)):not(:contains(Somebody With A Badge))",
        },
    ],
});
