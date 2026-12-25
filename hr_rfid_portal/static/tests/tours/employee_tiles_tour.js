import { registry } from "@web/core/registry";

/**
 * E2E tour - an employee is offered their badge and passages on the
 * start page of the portal, and opens them.
 *
 * Pre-conditions (HttpCase fixture): the employee has the badge "Tiles Badge"
 * and two passages at the door "Tiles Door".
 */
const tile = (title) => `.o_portal_index_card:not(.d-none) a[title='${title}']`;

registry.category("web_tour.tours").add("hr_rfid_portal_employee_tiles_tour", {
    steps: () => [
        {
            content: "The passages are offered",
            trigger: tile("Events"),
        },
        {
            content: "So is the badge; open it",
            trigger: tile("WebCards"),
            run: "click",
            expectUnloadPage: true,
        },
        {
            content: "The badge is listed",
            trigger: "table:contains(Tiles Badge)",
        },
        {
            content: "Back to the start of the portal",
            trigger: ".breadcrumb a[href='/my/home'], .breadcrumb a[href='/my']",
            run: "click",
            expectUnloadPage: true,
        },
        {
            content: "Open the passages",
            trigger: tile("Events"),
            run: "click",
            expectUnloadPage: true,
        },
        {
            content: "They are listed",
            trigger: "table:contains(Tiles Door)",
        },
    ],
});
