/** @odoo-module **/

import {expect, test} from "@odoo/hoot";
import {animationFrame} from "@odoo/hoot-mock";
import {Deferred} from "@web/core/utils/concurrency";
import {Component, useState, xml} from "@odoo/owl";
import {
    asyncStep,
    mockService,
    mountWithCleanup,
    patchWithCleanup,
    waitForSteps,
} from "@web/../tests/web_test_helpers";
import {user} from "@web/core/user";
import {useBusRefresh} from "@refresh_mixin/js/use_bus_refresh";

class FakeModel {
    constructor() {
        this.loadCount = 0;
        this.root = {records: [{resId: 11}, {resId: 12}]};
    }
    async load() {
        this.loadCount += 1;
        asyncStep("load");
    }
}

class HostComponent extends Component {
    static template = xml`<div class="host"/>`;
    static props = ["resModel", "model", "reloadOnAnyChange?"];
    setup() {
        this.state = useState({});
        useBusRefresh({
            resModel: this.props.resModel,
            model: this.props.model,
            reloadOnAnyChange: this.props.reloadOnAnyChange,
        });
    }
}

/**
 * Mock the bus_service in-process so tests can dispatch handlers directly
 * without spinning up the real WebSocket worker. Pattern adapted from
 * Odoo core's mockService("bus_service", ...) usage.
 */
function mockBusService() {
    const handlers = new Map();
    mockService("bus_service", {
        addChannel() {},
        deleteChannel() {},
        subscribe(eventName, callback) {
            if (!handlers.has(eventName)) {
                handlers.set(eventName, new Set());
            }
            handlers.get(eventName).add(callback);
        },
        unsubscribe(eventName, callback) {
            handlers.get(eventName)?.delete(callback);
        },
        _dispatch(eventName, payload) {
            for (const cb of handlers.get(eventName) || []) {
                cb(payload);
            }
        },
    });
    return handlers;
}

test("record_changed triggers reload only when visible id matches", async () => {
    mockBusService();
    const model = new FakeModel();
    const {env} = await mountWithCleanup(HostComponent, {
        props: {resModel: "hr.rfid.card", model},
    });

    env.services.bus_service._dispatch("polimex.hr.rfid.card.record_changed", {
        record_ids: [99],
    });
    expect(model.loadCount).toBe(0);

    env.services.bus_service._dispatch("polimex.hr.rfid.card.record_changed", {
        record_ids: [12],
    });
    await waitForSteps(["load"]);
    expect(model.loadCount).toBe(1);
});

test("record_created skips when payload company_id differs", async () => {
    mockBusService();
    const model = new FakeModel();
    const {env} = await mountWithCleanup(HostComponent, {
        props: {resModel: "hr.rfid.card", model},
    });

    env.services.bus_service._dispatch("polimex.hr.rfid.card.record_created", {
        company_id: 99999,
    });
    expect(model.loadCount).toBe(0);
});

test("record_created honours the multi-company list of a shared record", async () => {
    mockBusService();
    patchWithCleanup(user, {activeCompany: {id: 7}});
    const model = new FakeModel();
    const {env} = await mountWithCleanup(HostComponent, {
        props: {resModel: "hr.rfid.card", model},
    });

    // The record concerns other companies only -> no reload.
    env.services.bus_service._dispatch("polimex.hr.rfid.card.record_created", {
        company_id: 5,
        company_ids: [5, 6],
    });
    expect(model.loadCount).toBe(0);

    // Shared with the active company -> reload, even though the legacy
    // single company_id points elsewhere.
    env.services.bus_service._dispatch("polimex.hr.rfid.card.record_created", {
        company_id: 5,
        company_ids: [5, 7],
    });
    await waitForSteps(["load"]);
    expect(model.loadCount).toBe(1);
});

test("a notice during a filtered load waits for it, then reloads with the filter", async () => {
    // The user turns a filter on; the list loads with the new domain. A notice
    // that arrives meanwhile must not start a reload of its own on the old
    // configuration (it would be the LAST load and win - the unfiltered list
    // under the filter): it waits, then reloads what the user asked for.
    mockBusService();
    const model = new FakeModel();
    const searching = new Deferred();
    model.load = async function (params = {}) {
        this.loadCount += 1;
        if (params.domain) {
            asyncStep("load with the filter");
            await searching;
            this.domain = params.domain;
        } else {
            asyncStep(`reload on ${JSON.stringify(this.domain || [])}`);
        }
    };
    const {env} = await mountWithCleanup(HostComponent, {
        props: {resModel: "hr.rfid.card", model},
    });

    const filtered = model.load({domain: [["active", "=", true]]});
    env.services.bus_service._dispatch("polimex.hr.rfid.card.record_changed", {
        record_ids: [12],
    });
    await animationFrame();
    await waitForSteps(["load with the filter"]);

    searching.resolve();
    await filtered;
    await waitForSteps([`reload on ${JSON.stringify([["active", "=", true]])}`]);
});

test("reloadOnAnyChange forces reload regardless of visible ids", async () => {
    mockBusService();
    const model = new FakeModel();
    const {env} = await mountWithCleanup(HostComponent, {
        props: {resModel: "hr.rfid.site", model, reloadOnAnyChange: true},
    });

    env.services.bus_service._dispatch("polimex.hr.rfid.site.record_changed", {
        record_ids: [9999],
    });
    await waitForSteps(["load"]);
    expect(model.loadCount).toBe(1);
});
