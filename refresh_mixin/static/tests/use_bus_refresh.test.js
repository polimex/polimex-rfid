/** @odoo-module **/

import {describe, expect, test} from "@odoo/hoot";
import {advanceTime, animationFrame} from "@odoo/hoot-mock";
import {Deferred, KeepLast} from "@web/core/utils/concurrency";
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

describe.current.tags("desktop", "refresh_mixin");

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
    static props = ["resModel", "model", "reloadOnAnyChange?", "minInterval?", "reload?"];
    // At once, unless a test is about the waiting itself.
    static defaultProps = {minInterval: 0};
    setup() {
        this.state = useState({});
        useBusRefresh({
            resModel: this.props.resModel,
            model: this.props.model,
            reloadOnAnyChange: this.props.reloadOnAnyChange,
            minInterval: this.props.minInterval,
            reload: this.props.reload,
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

test("record_changed reloads when any of the changed records is visible", async () => {
    mockBusService();
    const model = new FakeModel();
    const {env} = await mountWithCleanup(HostComponent, {
        props: {resModel: "hr.rfid.card", model},
    });

    // One write on several records is one notice; the visible one is not first.
    env.services.bus_service._dispatch("polimex.hr.rfid.card.record_changed", {
        record_ids: [99, 12],
    });
    await waitForSteps(["load"]);
    expect(model.loadCount).toBe(1);

    env.services.bus_service._dispatch("polimex.hr.rfid.card.record_changed", {
        record_ids: [98, 99],
    });
    await animationFrame();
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
    patchWithCleanup(user, {activeCompanies: [{id: 3}, {id: 7}]});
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

    // Shared with one of the active companies -> reload, even though the legacy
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

test("a view with its own reload gets every changed id, visible or not", async () => {
    // A map has no root.records: it decides itself what a number means to it.
    mockBusService();
    const model = new FakeModel();
    delete model.root;
    const {env} = await mountWithCleanup(HostComponent, {
        props: {
            resModel: "fleet.vehicle",
            model,
            reload: async (recordIds) => asyncStep(JSON.stringify(recordIds)),
        },
    });
    const notify = (kind, payload) =>
        env.services.bus_service._dispatch(`polimex.fleet.vehicle.${kind}`, payload);

    notify("record_changed", {record_ids: [99, 98]});
    await waitForSteps(["[99,98]"]);
    notify("record_created", {record_ids: [100]});
    await waitForSteps(["null"]);
    expect(model.loadCount).toBe(0);
});

test("numbers that arrive during a reload are read together after it", async () => {
    mockBusService();
    const reading = new Deferred();
    const {env} = await mountWithCleanup(HostComponent, {
        props: {
            resModel: "fleet.vehicle",
            model: new FakeModel(),
            reload: async (recordIds) => {
                asyncStep(JSON.stringify(recordIds));
                await reading;
            },
        },
    });
    const notify = (...ids) =>
        env.services.bus_service._dispatch("polimex.fleet.vehicle.record_changed", {
            record_ids: ids,
        });

    notify(1);
    await waitForSteps(["[1]"]);
    notify(2, 3);
    notify(3, 4);
    await animationFrame();
    await waitForSteps([]);

    reading.resolve();
    await waitForSteps(["[2,3,4]"]);
});

test("minInterval holds a stream back and does not lose its last change", async () => {
    mockBusService();
    const {env} = await mountWithCleanup(HostComponent, {
        props: {
            resModel: "fleet.vehicle",
            model: new FakeModel(),
            minInterval: 5000,
            reload: async (recordIds) => asyncStep(JSON.stringify(recordIds)),
        },
    });
    const notify = (...ids) =>
        env.services.bus_service._dispatch("polimex.fleet.vehicle.record_changed", {
            record_ids: ids,
        });

    notify(1);
    await waitForSteps(["[1]"]);
    notify(2);
    await advanceTime(3000);
    notify(3);
    await waitForSteps([]);
    await advanceTime(2000);
    await waitForSteps(["[2,3]"]);

    await advanceTime(20000);
    await waitForSteps([]);
    notify(4);
    await waitForSteps(["[4]"]);
});

test("a view closed while a change is held back is not reloaded", async () => {
    mockBusService();
    class Parent extends Component {
        static components = {HostComponent};
        static props = [];
        static template = xml`<HostComponent t-if="state.open" t-props="hostProps"/>`;
        setup() {
            this.state = useState({open: true});
            this.hostProps = {
                resModel: "fleet.vehicle",
                model: new FakeModel(),
                minInterval: 5000,
            };
        }
    }
    const parent = await mountWithCleanup(Parent);
    const notify = () =>
        parent.env.services.bus_service._dispatch(
            "polimex.fleet.vehicle.record_changed",
            {record_ids: [11]}
        );

    notify();
    await waitForSteps(["load"]);
    notify();
    parent.state.open = false;
    await animationFrame();
    await advanceTime(20000);
    await waitForSteps([]);
});

test("after a reload that failed the next one reads everything", async () => {
    expect.errors(1);
    mockBusService();
    let broken = true;
    const {env} = await mountWithCleanup(HostComponent, {
        props: {
            resModel: "fleet.vehicle",
            model: new FakeModel(),
            reload: async (recordIds) => {
                asyncStep(JSON.stringify(recordIds));
                if (broken) {
                    broken = false;
                    throw new Error("no connection");
                }
            },
        },
    });
    const notify = (...ids) =>
        env.services.bus_service._dispatch("polimex.fleet.vehicle.record_changed", {
            record_ids: ids,
        });

    notify(1);
    await waitForSteps(["[1]"]);
    await animationFrame();
    expect.verifyErrors(["no connection"]);
    notify(2);
    await waitForSteps(["null"]);
    notify(3);
    await waitForSteps(["[3]"]);
});

/**
 * Loads as the models of core do (RelationalModel, HierarchyModel): of two
 * loads that overlap only the last one lands, the promise of the first never
 * settles.
 */
class KeepLastModel extends FakeModel {
    keepLast = new KeepLast();
    answers = [];
    async load() {
        this.loadCount += 1;
        const answer = new Deferred();
        this.answers.push(answer);
        await this.keepLast.add(answer);
    }
    async answerAll() {
        this.answers.splice(0).forEach((answer) => answer.resolve());
        await animationFrame();
    }
}

const ownReloads = {
    "the list's reload": () => null,
    "a reload of its own": (model) => () => model.load(),
};
for (const [name, ownReload] of Object.entries(ownReloads)) {
    test(`${name} replaced by a search does not stop the refresh`, async () => {
        mockBusService();
        const model = new KeepLastModel();
        const {env} = await mountWithCleanup(HostComponent, {
            props: {resModel: "hr.rfid.card", model, reload: ownReload(model)},
        });
        const notify = () =>
            env.services.bus_service._dispatch("polimex.hr.rfid.card.record_changed", {
                record_ids: [12],
            });

        notify();
        await animationFrame();
        expect(model.loadCount).toBe(1);
        model.load(); // the user searches before the answer is back
        await animationFrame();
        expect(model.loadCount).toBe(2);
        await model.answerAll();
        expect(model.loadCount).toBe(3); // the replaced reload, once more
        await model.answerAll();
        expect(model.loadCount).toBe(3);

        notify();
        await animationFrame();
        expect(model.loadCount).toBe(4);
        await model.answerAll();
    });
}

test("two quick searches do not stop the refresh", async () => {
    mockBusService();
    const model = new KeepLastModel();
    const {env} = await mountWithCleanup(HostComponent, {
        props: {resModel: "hr.rfid.card", model},
    });
    const notify = () =>
        env.services.bus_service._dispatch("polimex.hr.rfid.card.record_changed", {
            record_ids: [12],
        });

    model.load();
    model.load();
    notify();
    await animationFrame();
    // The notice waits for the last search, as before.
    expect(model.loadCount).toBe(2);
    await model.answerAll();
    expect(model.loadCount).toBe(3);
    await model.answerAll();

    notify();
    await animationFrame();
    expect(model.loadCount).toBe(4);
    await model.answerAll();
});

test("a reload replaced by another read is repeated after that read", async () => {
    // Counting the records, opening a branch: they go through keepLast as well.
    mockBusService();
    const model = new KeepLastModel();
    const {env} = await mountWithCleanup(HostComponent, {
        props: {resModel: "hr.rfid.site", model, reloadOnAnyChange: true},
    });

    env.services.bus_service._dispatch("polimex.hr.rfid.site.record_changed", {
        record_ids: [12],
    });
    await animationFrame();
    const branch = new Deferred();
    model.keepLast.add(branch).then(() => asyncStep("branch opened"));
    await model.answerAll();
    expect(model.loadCount).toBe(1);

    branch.resolve();
    await waitForSteps(["branch opened"]);
    await animationFrame();
    expect(model.loadCount).toBe(2);
    await model.answerAll();
    expect(model.loadCount).toBe(2);
});

test("a change during the first load is read after it", async () => {
    mockBusService();
    const model = new KeepLastModel();
    delete model.root;
    const {env} = await mountWithCleanup(HostComponent, {
        props: {resModel: "hr.rfid.card", model},
    });

    model.load();
    env.services.bus_service._dispatch("polimex.hr.rfid.card.record_changed", {
        record_ids: [12],
    });
    await animationFrame();
    expect(model.loadCount).toBe(1);
    await model.answerAll();
    expect(model.loadCount).toBe(2);
    await model.answerAll();
});

/**
 * A screen that chose no interval of its own, as the lists and cards do.
 * `random` stands for the part of the spread this screen drew.
 */
async function mountWithDefaults(random) {
    mockBusService();
    patchWithCleanup(Math, {random: () => random});
    class DefaultsComponent extends HostComponent {
        static defaultProps = {};
    }
    const {env} = await mountWithCleanup(DefaultsComponent, {
        props: {
            resModel: "hr.rfid.door",
            model: new FakeModel(),
            reload: async (recordIds) => asyncStep(JSON.stringify(recordIds)),
        },
    });
    return (...ids) =>
        env.services.bus_service._dispatch("polimex.hr.rfid.door.record_changed", {
            record_ids: ids,
        });
}

test("screens that hear the same notice do not all reload at once", async () => {
    const notify = await mountWithDefaults(0.4);
    notify(1);
    await advanceTime(300);
    await waitForSteps([]);
    await advanceTime(200);
    await waitForSteps(["[1]"]);
});

test("a stream of notices reloads a screen no more than once in two seconds", async () => {
    const notify = await mountWithDefaults(0.5);
    notify(1);
    await advanceTime(500);
    await waitForSteps(["[1]"]);

    // A notice every fifth of a second, for almost two seconds.
    for (let id = 2; id < 11; id++) {
        notify(id);
        await advanceTime(200);
    }
    await waitForSteps([]);
    await advanceTime(100);
    await waitForSteps([]);
    await advanceTime(200);
    // 2000 after the first one started, and this screen's own 500.
    await waitForSteps(["[2,3,4,5,6,7,8,9,10]"]);
});

test("the last change of a stream is shown, also when nothing follows it", async () => {
    const notify = await mountWithDefaults(0);
    notify(1);
    await advanceTime(0);
    await waitForSteps(["[1]"]);
    notify(2);
    await advanceTime(1800);
    await waitForSteps([]);
    await advanceTime(200);
    await waitForSteps(["[2]"]);
    await advanceTime(20000);
    await waitForSteps([]);
});

test("a view that chose its own interval gets nothing added to it", async () => {
    mockBusService();
    patchWithCleanup(Math, {random: () => 0.9});
    const {env} = await mountWithCleanup(HostComponent, {
        props: {
            resModel: "fleet.vehicle",
            model: new FakeModel(),
            minInterval: 1000,
            reload: async (recordIds) => asyncStep(JSON.stringify(recordIds)),
        },
    });
    const notify = (...ids) =>
        env.services.bus_service._dispatch("polimex.fleet.vehicle.record_changed", {
            record_ids: ids,
        });

    notify(1);
    await waitForSteps(["[1]"]);
    notify(2);
    await advanceTime(1000);
    await waitForSteps(["[2]"]);
});
