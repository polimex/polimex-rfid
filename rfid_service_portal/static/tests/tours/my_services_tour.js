import { registry } from "@web/core/registry";

// The customer finds their services from the first page of their account.
registry.category("web_tour.tours").add("rfid_service_portal_my_services", {
    steps: () => [
        {
            content: "Open the card of the services",
            trigger: ".o_portal_index_card a[href='/my/rfid_services']:contains('RFID Services')",
            run: "click",
            expectUnloadPage: true,
        },
        {
            content: "The bought service is listed",
            trigger: "td:contains('POOL-0001')",
        },
    ],
});

registry.category("web_tour.tours").add("rfid_service_portal_no_services", {
    steps: () => [
        {
            content: "The page has finished counting what there is",
            trigger: ".o_portal_my_home:not(:has(.o_portal_doc_spinner:not(.d-none)))",
        },
        {
            content: "Whoever bought nothing has no card for it",
            trigger:
                ".o_portal_my_home:not(:has(.o_portal_index_card:not(.d-none) a[href='/my/rfid_services']))",
        },
    ],
});
