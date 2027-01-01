import { registry } from "@web/core/registry";

/**
 * E2E tours - a camera that still sends to its old address.
 *
 * The first opens a camera whose last report came with its serial number: the
 * form warns and carries the button. The second opens the same camera after
 * it has reported with its own key. The third opens it after a reset, when it
 * was refused at the old address.
 */
registry.category("web_tour.tours").add("ipcam_old_address_tour", {
    steps: () => [
        {
            content: "Press the button beside the warning",
            trigger:
                ".alert[name='old_address']:contains(serial number) button[name='action_set_http_host']",
            run: "click",
        },
        {
            content: "The camera has taken the new address",
            trigger: ".o_notification:contains(HTTP Host Configuration Set)",
        },
    ],
});

registry.category("web_tour.tours").add("ipcam_new_address_tour", {
    steps: () => [
        {
            content: "Open the settings of the camera",
            trigger: ".o_notebook .nav-link[name='network_settings']",
            run: "click",
        },
        {
            content: "Nothing warns any more",
            trigger:
                ".o_form_view:not(:has(.alert[name='old_address'])):not(:has(.alert[name='refused_address']))",
        },
    ],
});

registry.category("web_tour.tours").add("ipcam_refused_camera_tour", {
    steps: () => [
        {
            content: "Press the button beside the refusal",
            trigger:
                ".alert[name='refused_address']:contains(refused) button[name='action_set_http_host']",
            run: "click",
        },
        {
            content: "The camera has taken its address again",
            trigger: ".o_notification:contains(HTTP Host Configuration Set)",
        },
    ],
});
