/** @odoo-module **/

import {describe, expect, test} from "@odoo/hoot";
import {advanceTime, animationFrame} from "@odoo/hoot-mock";
import {serializeDateTime} from "@web/core/l10n/dates";
import {BusPlugin} from "@bus/services/bus_plugin";
import {defineMailModels} from "@mail/../tests/mail_test_helpers";
import {makeTestApp, mountWithCleanup, onRpc, patchWithCleanup} from "@web/../tests/web_test_helpers";
import {finalVoteLabel} from "@hr_rfid_vertical_elections/display/final_vote";
import {DisplayView} from "@hr_rfid_vertical_elections/display/display_view/display_view";

describe.current.tags("desktop", "hr_rfid_vertical_elections");

defineMailModels();

const baseProps = {
    accessToken: "test-token",
    name: "Test Display",
    company_name: "Polimex",
    description: "",
    votingBgColor: "#ff0000",
    noVotingBgColor: "#00ff00",
};

/** What the server sends to the screen is handed over with `send`. */
function mockBusService() {
    const handlers = {};
    patchWithCleanup(BusPlugin.prototype, {
        addChannel() {},
        deleteChannel() {},
        subscribe(name, handler) {
            handlers[name] = handler;
            return () => {};
        },
        unsubscribe() {},
    });
    return {send: (name, payload) => handlers[name](payload)};
}

const draft = {
    id: 7,
    name: "Budget approval",
    state: "draft",
    start_datetime: false,
    end_datetime: false,
    voting_time: 300,
    vote_results_time: 30,
    vote_yes: 0,
    vote_no: 0,
    vote_abstain: 0,
    vote_total: 0,
    final_vote: "no_vote",
};

test("renders idle state when no sessions are open", async () => {
    mockBusService();
    onRpc("/voting_display/test-token/get_existing_sessions", () => []);

    await mountWithCleanup(DisplayView, {props: baseProps});
    await animationFrame();

    expect(".o_display_main").toHaveCount(1);
    expect(".o_display_main h1").toHaveText("DISCUSSIONS");
});

test("renders open voting session with vote counters", async () => {
    mockBusService();
    onRpc("/voting_display/test-token/get_existing_sessions", () => [
        {
            id: 7,
            name: "Budget approval",
            state: "open",
            start_datetime: "2026-04-30 10:00:00",
            end_datetime: "2026-04-30 10:05:00",
            voting_time: 300,
            vote_results_time: 30,
            vote_yes: 4,
            vote_no: 1,
            vote_abstain: 2,
            vote_total: 7,
            final_vote: false,
        },
    ]);

    await mountWithCleanup(DisplayView, {props: baseProps});
    await animationFrame();

    expect(".o_display_main").toHaveText(/BUDGET APPROVAL/);
    expect(".o_display_main").toHaveText(/Yes:/);
    expect(".o_display_main").toHaveText(/Total votes:/);
});

for (const [when, sessions] of [
    ["today", [draft]],
    ["for another day", []],
]) {
    test(`a voting planned ${when} comes on the screen when it is opened, and its votes as they come`, async () => {
        const bus = mockBusService();
        onRpc("/voting_display/test-token/get_existing_sessions", () => sessions);
        await mountWithCleanup(DisplayView, {props: baseProps});
        await animationFrame();
        expect(".o_display_main").not.toHaveText(/BUDGET APPROVAL/);

        const now = serializeDateTime(luxon.DateTime.now());
        bus.send("session/change_state", [{...draft, state: "open", start_datetime: now}]);
        await advanceTime(1000);
        await animationFrame();
        expect(".o_display_main").toHaveText(/BUDGET APPROVAL/);
        expect(".o_display_main").toHaveText(/Total votes: 0/);

        bus.send("session/voting", [
            {id: 7, vote_yes: 1, vote_no: 1, vote_abstain: 1, vote_total: 3, final_vote: "no"},
        ]);
        await animationFrame();
        expect(".o_display_main").toHaveText(/Total votes: 3/);
    });
}

test("a voting planned for another day comes on the screen after one that was held", async () => {
    const bus = mockBusService();
    onRpc("/voting_display/test-token/get_existing_sessions", () => [draft]);
    await mountWithCleanup(DisplayView, {props: baseProps});
    await animationFrame();

    const now = serializeDateTime(luxon.DateTime.now());
    const held = {...draft, start_datetime: now, vote_total: 1, vote_yes: 1, final_vote: "yes"};
    bus.send("session/change_state", [{...held, state: "open"}]);
    bus.send("session/change_state", [{...held, state: "closed", end_datetime: now}]);
    bus.send("session/change_state", [
        {...draft, id: 9, name: "New roof", state: "open", start_datetime: now},
    ]);
    await advanceTime(1000);
    await animationFrame();

    expect(".o_display_main").toHaveText(/NEW ROOF/);
});

test("the side list tells the outcome in words", async () => {
    mockBusService();
    onRpc("/voting_display/test-token/get_existing_sessions", () => [
        {
            id: 8,
            name: "New roof",
            state: "closed",
            start_datetime: "2026-04-30 10:00:00",
            end_datetime: "2026-04-30 10:05:00",
            final_vote: "no_vote",
        },
    ]);

    await mountWithCleanup(DisplayView, {props: baseProps});
    await animationFrame();

    expect(".o_display_sidebar").toHaveText(/NO VOTES CAST/);
});

test("the outcome is a word of the language and not the value of the field", async () => {
    await makeTestApp();

    expect(String(finalVoteLabel("yes"))).toBe("Yes");
    expect(String(finalVoteLabel("no"))).toBe("No");
});

test("the announcements are shown while nobody votes", async () => {
    mockBusService();
    onRpc("/voting_display/test-token/get_existing_sessions", () => []);

    await mountWithCleanup(DisplayView, {
        props: {...baseProps, description: "<p>We start at <b>ten</b></p>"},
    });
    await animationFrame();

    expect(".o_display_announcements b").toHaveText("ten");
    expect(".o_display_main h1").toHaveCount(0);
});
