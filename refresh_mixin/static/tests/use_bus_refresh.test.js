/** @odoo-module **/

import {describe, expect, test} from "@odoo/hoot";
import {advanceTime, animationFrame} from "@odoo/hoot-mock";
import {Deferred, KeepLast} from "@web/core/utils/concurrency";
import {Component, useState, xml} from "@odoo/owl";
import {
    asyncStep,
    mountWithCleanup,
    patchWithCleanup,
    waitForSteps,
} from "@web/../tests/web_test_helpers";
import {ConnectionLostError} from "@web/core/network/rpc";
import {user} from "@web/core/user";
import {mockBusService} from "./bus_service_mock";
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
    static props = ["resModel", "model", "reloadOnAnyChange?", "minInterval?", "reload?", "retriesLostConnection?"];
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
            retriesLostConnection: this.props.retriesLostConnection,
        });
    }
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
    // What core puts there before the first answer.
    model.isReady = false;
    model.whenReady = {resolve: () => (model.isReady = true)};
    model.root = {records: []};
    const {env} = await mountWithCleanup(HostComponent, {
        props: {resModel: "hr.rfid.card", model},
    });

    model.load().then(() => {
        model.root = {records: [{resId: 11}, {resId: 12}]};
        model.whenReady.resolve();
    });
    env.services.bus_service._dispatch("polimex.hr.rfid.card.record_changed", {
        record_ids: [12],
    });
    await animationFrame();
    expect(model.loadCount).toBe(1);
    await model.answerAll();
    expect(model.loadCount).toBe(2);
    await model.answerAll();
});

test("a change of a record the first load did not bring reads nothing", async () => {
    mockBusService();
    const model = new KeepLastModel();
    model.isReady = false;
    model.whenReady = {resolve: () => (model.isReady = true)};
    model.root = {records: []};
    const {env} = await mountWithCleanup(HostComponent, {
        props: {resModel: "hr.rfid.card", model},
    });

    model.load().then(() => {
        model.root = {records: [{resId: 11}]};
        model.whenReady.resolve();
    });
    env.services.bus_service._dispatch("polimex.hr.rfid.card.record_changed", {
        record_ids: [99],
    });
    await model.answerAll();
    expect(model.loadCount).toBe(1);
});

test("a reload replaced by a search that hides the record is not repeated", async () => {
    mockBusService();
    const model = new KeepLastModel();
    const {env} = await mountWithCleanup(HostComponent, {
        props: {resModel: "hr.rfid.card", model},
    });

    env.services.bus_service._dispatch("polimex.hr.rfid.card.record_changed", {
        record_ids: [12],
    });
    await animationFrame();
    model.load().then(() => (model.root = {records: [{resId: 5}]}));
    await model.answerAll();
    expect(model.loadCount).toBe(2);
});

test("a view with its own reload gets the same ids after a replaced one", async () => {
    mockBusService();
    const model = new KeepLastModel();
    const {env} = await mountWithCleanup(HostComponent, {
        props: {
            resModel: "hr.rfid.card",
            model,
            reload: (recordIds) => {
                asyncStep(JSON.stringify(recordIds));
                return model.load();
            },
        },
    });

    env.services.bus_service._dispatch("polimex.hr.rfid.card.record_changed", {
        record_ids: [12],
    });
    await waitForSteps(["[12]"]);
    model.load();
    await model.answerAll();
    await waitForSteps(["[12]"]);
    await model.answerAll();
});

/** A view with a reload of its own that finds no connection `lost` times. */
async function mountWithLostConnection(lost, props = {}) {
    mockBusService();
    const {env} = await mountWithCleanup(HostComponent, {
        props: {
            resModel: "hr.rfid.card",
            model: new FakeModel(),
            reload: async (recordIds) => {
                asyncStep(JSON.stringify(recordIds));
                if (lost.times) {
                    lost.times--;
                    throw new ConnectionLostError("/web/dataset/call_kw");
                }
            },
            ...props,
        },
    });
    return () =>
        env.services.bus_service._dispatch("polimex.hr.rfid.card.record_changed", {
            record_ids: [12],
        });
}

test("a change that met no connection is read when the server is back", async () => {
    expect.errors(2);
    const notify = await mountWithLostConnection(
        {times: 2},
        {retriesLostConnection: true}
    );

    notify();
    await waitForSteps(["[12]"]);
    await advanceTime(2000);
    await waitForSteps(["[12]"]);
    await advanceTime(3000); // the second wait is longer
    await waitForSteps([]);
    await advanceTime(1000);
    await waitForSteps(["[12]"]);
    await advanceTime(120000);
    await waitForSteps([]);
    expect.verifyErrors([/couldn't be established/, /couldn't be established/]);
});

test("a view that tries again by itself is not read twice", async () => {
    expect.errors(1);
    const notify = await mountWithLostConnection({times: 1});
    notify();
    await waitForSteps(["[12]"]);
    await advanceTime(120000);
    await waitForSteps([]);
    expect.verifyErrors([/couldn't be established/]);
});

test("a long loss is tried once a minute, the next one from the start", async () => {
    expect.errors(8);
    const lost = {times: 7};
    const notify = await mountWithLostConnection(lost, {retriesLostConnection: true});
    notify();
    await waitForSteps(["[12]"]);
    for (const seconds of [2, 4, 8, 16, 32, 60, 60]) {
        await advanceTime(seconds * 1000 - 100);
        await waitForSteps([]);
        await advanceTime(100);
        await waitForSteps(["[12]"]);
    }
    lost.times = 1;
    notify();
    await waitForSteps(["[12]"]);
    await advanceTime(2000);
    await waitForSteps(["[12]"]);
    expect.verifyErrors(Array(8).fill(/couldn't be established/));
});

test("a list from the cache that lost the connection is read when it is back", async () => {
    expect.errors(1);
    mockBusService();
    const model = new FakeModel();
    let isFirst = true;
    model._getCacheParams = () => ({callback: () => {}});
    let lost = false;
    model.load = async function () {
        asyncStep("load");
        if (isFirst) {
            isFirst = false;
            this._getCacheParams();
        } else if (lost) {
            lost = false;
            throw new ConnectionLostError("/web/dataset/call_kw");
        }
    };
    const {env} = await mountWithCleanup(HostComponent, {
        props: {resModel: "hr.rfid.card", model},
    });

    await model.load();
    await waitForSteps(["load"]);
    lost = true;
    env.services.bus_service._dispatch("polimex.hr.rfid.card.record_changed", {
        record_ids: [5],
    });
    await waitForSteps(["load"]);
    await advanceTime(2000);
    await waitForSteps(["load"]);
    expect.verifyErrors([/couldn't be established/]);
});

test("a list opened from the cache is read again until the server has answered", async () => {
    // Core shows what it kept from the last visit and asks the server meanwhile.
    mockBusService();
    let serverAnswers = null;
    class CachedModel extends FakeModel {
        _getCacheParams() {
            return serverAnswers
                ? undefined
                : {type: "disk", callback: () => asyncStep("server answered")};
        }
        async load() {
            serverAnswers = this._getCacheParams()?.callback || serverAnswers;
            await super.load();
        }
    }
    const model = new CachedModel();
    const {env} = await mountWithCleanup(HostComponent, {
        props: {resModel: "hr.rfid.card", model},
    });
    const notify = (id) =>
        env.services.bus_service._dispatch("polimex.hr.rfid.card.record_changed", {
            record_ids: [id],
        });

    await model.load();
    await waitForSteps(["load"]);
    notify(5); // new since the last visit
    await waitForSteps(["load"]);
    notify(5); // that was the answer of the server
    await animationFrame();
    await waitForSteps([]);

    serverAnswers = null;
    await model.load();
    await serverAnswers([], false);
    await waitForSteps(["load", "server answered"]);
    notify(5);
    await animationFrame();
    await waitForSteps([]);
});

test("a record that a search brings is read again when it changes meanwhile", async () => {
    // The answer with record 5 is on its way; the screen still holds 11 and 12.
    mockBusService();
    const model = new KeepLastModel();
    const {env} = await mountWithCleanup(HostComponent, {
        props: {resModel: "hr.rfid.card", model},
    });
    const notify = (id) =>
        env.services.bus_service._dispatch("polimex.hr.rfid.card.record_changed", {
            record_ids: [id],
        });

    model.load().then(() => (model.root = {records: [{resId: 5}]}));
    notify(5);
    await model.answerAll();
    expect(model.loadCount).toBe(2);
    await model.answerAll();

    model.load();
    notify(99); // on neither screen
    await model.answerAll();
    expect(model.loadCount).toBe(3);
});

test("after a failed reload a change of another record brings the missed one", async () => {
    expect.errors(1);
    mockBusService();
    const model = new FakeModel();
    let broken = true;
    model.load = async () => {
        asyncStep("load");
        if (broken) {
            broken = false;
            throw new Error("no connection");
        }
    };
    const {env} = await mountWithCleanup(HostComponent, {
        props: {resModel: "hr.rfid.card", model},
    });
    const notify = (id) =>
        env.services.bus_service._dispatch("polimex.hr.rfid.card.record_changed", {
            record_ids: [id],
        });

    notify(12);
    await waitForSteps(["load"]);
    await animationFrame();
    expect.verifyErrors(["no connection"]);
    notify(99);
    await waitForSteps(["load"]);
    notify(99);
    await animationFrame();
    await waitForSteps([]);
});

test("records read after a first load that failed are shown", async () => {
    expect.errors(1);
    mockBusService();
    const model = new FakeModel();
    model.isReady = false;
    model.whenReady = {resolve: () => (model.isReady = true)};
    model.root = {records: []};
    let broken = true;
    model.load = async () => {
        asyncStep("load");
        if (broken) {
            broken = false;
            throw new Error("no answer");
        }
    };
    const {env} = await mountWithCleanup(HostComponent, {
        props: {resModel: "hr.rfid.card", model},
    });

    model.load();
    await waitForSteps(["load"]);
    await animationFrame();
    expect.verifyErrors(["no answer"]);
    env.services.bus_service._dispatch("polimex.hr.rfid.card.record_changed", {
        record_ids: [12],
    });
    await waitForSteps(["load"]);
    await animationFrame();
    expect(model.isReady).toBe(true);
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
