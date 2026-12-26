/** @odoo-module **/

import {describe, expect, test} from "@odoo/hoot";
import {advanceTime} from "@odoo/hoot-dom";
import {animationFrame} from "@odoo/hoot-mock";
import {serializeDateTime} from "@web/core/l10n/dates";
import {defineMailModels} from "@mail/../tests/mail_test_helpers";
import {mountWithCleanup} from "@web/../tests/web_test_helpers";
import {SessionRemainingTime} from "@hr_rfid_vertical_elections/display/session_remaining_time";

describe.current.tags("desktop", "hr_rfid_vertical_elections");

defineMailModels();

const luxon = window.luxon;

test("SessionRemainingTime renders progress bar", async () => {
    const startedAt = serializeDateTime(luxon.DateTime.now().minus({seconds: 30}));
    await mountWithCleanup(SessionRemainingTime, {
        props: {
            currentSession: {
                id: 1,
                start_datetime: startedAt,
                voting_time: 300,
            },
            onVotingEnd: () => {},
        },
    });
    await animationFrame();

    expect(".o_display_remaining_time").toHaveCount(1);
    expect(".o_display_remaining_time span").toHaveText("00:00:30");
    expect(".progress-bar").toHaveAttribute("aria-valuenow", /^30\b/);
});

test("SessionRemainingTime fires onVotingEnd when voting_time is exceeded", async () => {
    const startedAt = serializeDateTime(luxon.DateTime.now().minus({seconds: 9}));
    let endedSessionId = null;

    await mountWithCleanup(SessionRemainingTime, {
        props: {
            currentSession: {
                id: 42,
                start_datetime: startedAt,
                voting_time: 10,
            },
            onVotingEnd: (id) => {
                endedSessionId = id;
            },
        },
    });
    await animationFrame();

    // After two seconds the cumulative diff (~11s) exceeds voting_time (10s).
    await advanceTime(2000);
    await animationFrame();

    expect(endedSessionId).toBe(42);
});

test("SessionRemainingTime without start_datetime is a no-op", async () => {
    await mountWithCleanup(SessionRemainingTime, {
        props: {
            currentSession: {id: 1, start_datetime: false, voting_time: 60},
            onVotingEnd: () => {
                throw new Error("should not fire");
            },
        },
    });
    await animationFrame();
    await advanceTime(2000);
    await animationFrame();
    expect(".o_display_remaining_time span").toHaveText("00:00:00");
});
