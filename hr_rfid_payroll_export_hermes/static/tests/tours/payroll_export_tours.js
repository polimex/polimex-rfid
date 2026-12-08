import { registry } from "@web/core/registry";
import { session } from "@web/session";

/**
 * The payroll export as the people who run it see it.
 *
 * The fixtures and what each tour leaves behind are in
 * hr_rfid_payroll_export_hermes/tests/test_tours.py, which checks the result
 * in the database and on the disk after every tour.
 */

// The folder the administrator types; the Python side creates it and removes
// it. One per database, so two databases' tests never share it.
const TOUR_FOLDER = `/tmp/hr_rfid_payroll_export_tour_${session.db}`;

// Pieces of the keys of process 4: the one trusted before, and the one the
// server shows now (test_tours.py).
const REPLACED_KEY = "machine-that-was-replaced";
const NEW_KEY = "eMk9XKlQb4Pj2";

const RUN_IS_DONE = ".o_statusbar_status button.o_arrow_button_current[data-value='done']";

// The choices are picked by a name no translation changes (a brand, an
// acronym): their order depends on the modules installed.
function chooseInSelection(fieldName, text) {
    return [
        {
            content: `Open the choices of ${fieldName}`,
            trigger: `.o_field_widget[name='${fieldName}'] .o_select_menu_toggler`,
            run: "click",
        },
        {
            content: `Choose ${text} for ${fieldName}`,
            trigger: `.o_select_menu_menu .o_select_menu_item:contains(${text})`,
            run: "click",
        },
    ];
}

/**
 * Process 1 - an administrator sets up the export for HeRMeS with delivery to
 * a folder, forgets the folder at first, and makes the first file by hand.
 */
registry.category("web_tour.tours").add("hr_rfid_payroll_export_set_up_tour", {
    url: "/odoo/action-hr_rfid_payroll_export.hr_rfid_payroll_export_action",
    steps: () => [
        {
            content: "Create a new export",
            trigger: ".o_list_button_add",
            run: "click",
        },
        {
            content: "Name it",
            trigger: ".o_field_widget[name='name'] input",
            run: "edit HeRMeS - tour && click body",
        },
        ...chooseInSelection("target", "HeRMeS"),
        {
            content: "The HeRMeS settings appear: the organisation code",
            trigger: ".o_field_widget[name='hermes_org_code'] input",
            run: "edit ORG01 && click body",
        },
        // People are known to HeRMeS by the number of their access card.
        ...chooseInSelection("employee_identifier", "RFID"),
        {
            content: "The file goes to a folder on the server",
            trigger: ".o_field_widget[name='delivery'] input.o_radio_input[data-value='folder']",
            run: "click",
        },
        {
            content: "Make the file before saying which folder",
            trigger: ".o_form_view button[name='action_generate']",
            run: "click",
        },
        {
            content: "The folder is asked for, nothing is made",
            trigger: ".o_field_widget.o_field_invalid[name='folder_path']",
        },
        {
            content: "Type the folder",
            trigger: ".o_field_widget[name='folder_path'] input",
            run: `edit ${TOUR_FOLDER} && click body`,
        },
        {
            content: "Make the file now",
            trigger: ".o_form_view button[name='action_generate']",
            run: "click",
        },
        {
            content: "The run opens: the file was made and delivered",
            trigger: `.o_form_view ${RUN_IS_DONE}`,
        },
        {
            content: "The file HeRMeS reads is there to download",
            trigger: ".o_field_widget[name='file']:contains(IMP_PA_CHECKINS.TXT)",
        },
    ],
});

/**
 * Process 3 - an access-control manager sees that the last file was not
 * delivered, opens the run and hands the same file over again once the folder
 * is there. The folder itself is not theirs to change.
 */
registry.category("web_tour.tours").add("hr_rfid_payroll_export_deliver_again_tour", {
    url: "/odoo/action-hr_rfid_payroll_export.hr_rfid_payroll_export_action",
    steps: () => [
        {
            content: "Open the export",
            trigger: ".o_data_row .o_data_cell[name='name']:contains(Tour - not delivered)",
            run: "click",
        },
        {
            content: "The export says its last file was not delivered, and why",
            trigger: ".alert-danger .o_field_widget[name='last_run_message']:contains(not-there-yet)",
        },
        {
            content: "The manager sees the folder but cannot change it",
            trigger: ".o_field_widget[name='folder_path_display']:contains(not-there-yet)",
        },
        {
            content: "There is no editable folder for the manager",
            trigger: ".o_form_view:not(:has(.o_field_widget[name='folder_path']))",
        },
        {
            content: "Open the runs of the export",
            trigger: "button[name='action_view_runs']",
            run: "click",
        },
        {
            content: "Open the run that was not delivered",
            trigger:
                ".o_view_controller.o_list_view:not(.o_view_sample_data) .o_data_row.text-warning .o_data_cell[name='started']",
            run: "click",
        },
        {
            content: "Deliver the same file again",
            trigger: ".o_form_view button[name='action_deliver_again']",
            run: "click",
        },
        {
            content: "It was delivered",
            trigger: ".o_notification .o_notification_bar.bg-success",
        },
        {
            content: "The run is done, and there is nothing more to deliver",
            trigger: `.o_form_view:not(:has(button[name='action_deliver_again'])) ${RUN_IS_DONE}`,
        },
    ],
});

/**
 * Process 4 - the SFTP server shows another key than the one Odoo trusts. The
 * test of the delivery is refused and the export shows the key the server
 * showed; after the server's administrator confirmed that key, the manager
 * trusts exactly it and the next test works.
 */
registry.category("web_tour.tours").add("hr_rfid_payroll_export_server_key_tour", {
    url: "/odoo/action-hr_rfid_payroll_export.hr_rfid_payroll_export_action",
    steps: () => [
        {
            content: "Open the export that goes over SFTP",
            trigger: ".o_data_row .o_data_cell[name='name']:contains(Tour - SFTP)",
            run: "click",
        },
        {
            content: "The key Odoo trusts is shown, and no other key",
            trigger: `.o_form_view:not(:has(.o_field_widget[name='sftp_host_key_offered'])) .o_field_widget[name='sftp_host_key']:contains(${REPLACED_KEY})`,
        },
        {
            content: "Test the delivery",
            trigger: ".o_form_view button[name='action_test_delivery']",
            run: "click",
        },
        {
            content: "Refused: the server shows another key, named in the message",
            trigger: `.o_notification:has(.o_notification_bar.bg-danger):contains(${NEW_KEY})`,
        },
        {
            content: "The export shows the key the server showed",
            trigger: `.o_field_widget[name='sftp_host_key_offered']:contains(${NEW_KEY})`,
        },
        {
            content: "Trust the new server key",
            trigger: ".o_form_view button[name='action_trust_new_host_key']",
            run: "click",
        },
        {
            content: "Confirm, after the administrator said it is the key of the server",
            trigger: ".modal .modal-footer .btn-primary",
            run: "click",
        },
        {
            content: "Exactly the key shown is trusted now, and nothing else is offered",
            trigger: `.o_form_view:not(:has(.o_field_widget[name='sftp_host_key_offered'])) .o_field_widget[name='sftp_host_key']:contains(${NEW_KEY})`,
        },
        {
            content: "Test the delivery again",
            trigger: ".o_form_view button[name='action_test_delivery']",
            run: "click",
        },
        {
            content: "It works",
            trigger: ".o_notification .o_notification_bar.bg-success",
        },
    ],
});
