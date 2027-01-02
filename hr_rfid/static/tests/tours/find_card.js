import { rpcBus } from "@web/core/network/rpc";

/** The search box offers to look for what was typed: only now Enter means it. */
export const offeredToSearch = (text) => ({
    content: "The search box offers to look for it",
    trigger: `.o_searchview_autocomplete .o-dropdown-item.focus:contains(${text})`,
});

export const card = (name) => `.o_kanban_record:contains(${name})`;

/** The records looked for by this name have come from the server. */
const foundByName = (name) =>
    new Promise((resolve) => {
        const onAnswer = ({ detail: { data } }) => {
            const { method, kwargs } = data.params;
            if (method?.startsWith("web_") && JSON.stringify(kwargs?.domain || "").includes(name)) {
                rpcBus.removeEventListener("RPC:RESPONSE", onAnswer);
                resolve();
            }
        };
        rpcBus.addEventListener("RPC:RESPONSE", onAnswer);
    });

/**
 * Look for a record by its name among the cards, and wait for the answer.
 *
 * The cards are drawn again when it comes. A click on the menu of a card at
 * that very moment is lost, and nothing in the page tells the moment: the name
 * is in the search bar, and the card may be there, before the answer is.
 */
export const findCard = (name) => [
    {
        content: "Look for the record by its name",
        trigger: ".o_searchview_input",
        run: `edit ${name}`,
    },
    offeredToSearch(name),
    {
        content: "Search, until what was found is shown",
        trigger: ".o_searchview_input",
        async run({ press, animationFrame }) {
            const found = foundByName(name);
            await press("Enter");
            await found;
            await animationFrame();
            await animationFrame();
        },
    },
    { content: "Its card is there", trigger: card(name) },
];
