import { registry } from "@web/core/registry";

/**
 * Process: Anna is here from an earlier import, Boris is new. The operator is
 * told that somebody is left out, imports the rest and reads what was done.
 */
registry.category("web_tour.tours").add("andromeda_import_says_what_it_did_tour", {
    steps: () => [
        {
            content: "The password is typed every time",
            trigger: ".modal .o_field_widget[name='db_password'] input",
            run: "edit typed-by-hand-77",
        },
        {
            content: "People already imported are not listed unless asked for",
            trigger: ".modal div[name='offer_imported'] input:not(:checked)",
        },
        {
            content: "Go on",
            trigger: ".modal button[name='do_check_connection']",
            run: "click",
        },
        {
            content: "One person is left out, and it is said",
            trigger: ".modal .alert:has(div[name='already_here_count']:contains(1))",
        },
        {
            content: "Boris is offered, Anna is not",
            trigger:
                ".modal div[name='users_ids']:contains(Boris):not(:contains(Anna))",
        },
        {
            content: "Import everybody",
            trigger: ".modal button[name='do_import']:contains(Start Full Import)",
            run: "click",
        },
        {
            content: "Confirm",
            trigger: ".modal .btn-primary:contains(Ok)",
            run: "click",
        },
        {
            content: "Read what was done",
            trigger: ".o_notification:contains(1 people imported)",
        },
        {
            content: "Now both are here",
            trigger: ".modal .alert:has(div[name='already_here_count']:contains(2))",
        },
    ],
});

/**
 * Process: Anna is here from an earlier import and has got a card and access in
 * the old system since. The operator asks for the people already here, sees that
 * she is one of them and stays what she is, and imports what is new for her.
 */
registry.category("web_tour.tours").add("andromeda_import_again_tour", {
    steps: () => [
        {
            content: "The password is typed every time",
            trigger: ".modal .o_field_widget[name='db_password'] input",
            run: "edit typed-by-hand-77",
        },
        {
            content: "List also the people already imported",
            trigger: ".modal div[name='offer_imported'] input",
            run: "click",
        },
        {
            content: "Go on",
            trigger: ".modal button[name='do_check_connection']",
            run: "click",
        },
        {
            content: "Anna is marked as already here",
            trigger:
                ".modal .o_data_row:contains(Anna) td[name='already_here'] input:checked",
        },
        {
            content: "Choose her",
            trigger: ".modal .o_data_row:contains(Anna) td[name='import_as']",
            run: "click",
        },
        {
            content: "What she is here is not chosen again",
            trigger:
                ".modal .o_selected_row td[name='import_as']:contains(Employee):not(:has(select, input))",
        },
        {
            content: "Import everybody",
            trigger: ".modal button[name='do_import']:contains(Start Full Import)",
            run: "click",
        },
        {
            content: "Confirm",
            trigger: ".modal .btn-primary:contains(Ok)",
            run: "click",
        },
        {
            content: "Read what was done",
            trigger: ".o_notification:contains(1 people were already here)",
        },
    ],
});
