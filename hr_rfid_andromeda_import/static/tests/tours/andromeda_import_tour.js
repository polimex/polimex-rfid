import { registry } from "@web/core/registry";

/**
 * E2E tour - the people of an Andromeda system are imported.
 *
 * The test answers in place of the Andromeda database: one person, "An Old
 * User", with code 0070.
 */
registry.category("web_tour.tours").add("andromeda_import_tour", {
    steps: () => [
        {
            content: "The usual user name is proposed",
            trigger: ".modal .o_field_widget[name='db_user'] input:value(sysdba)",
        },
        {
            content: "Type the password; it is not readable while typed",
            trigger: ".modal .o_field_widget[name='db_password'] input[type='password']",
            run: "edit typed-by-hand-77",
        },
        {
            content: "Go on",
            trigger: ".modal button[name='do_check_connection']",
            run: "click",
        },
        {
            content: "The person of the old system is offered",
            trigger: ".modal .o_field_widget[name='users_ids'] td:contains(0070)",
        },
        {
            content: "Bring everybody in",
            trigger: ".modal footer button[name='do_import'], .modal-footer button[name='do_import']",
            run: "click",
        },
        {
            content: "Confirm",
            trigger: ".modal-footer .btn-primary:contains(Ok)",
            run: "click",
        },
        {
            content: "Nobody is left to be brought in",
            trigger:
                ".modal .o_field_widget[name='users_ids']:not(:has(td:contains(0070)))",
        },
    ],
});
