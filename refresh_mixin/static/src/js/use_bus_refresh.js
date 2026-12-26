/** @odoo-module **/

import {onWillDestroy, usePlugin, useScope} from "@odoo/owl";
import {ConnectionLostError} from "@web/core/network/rpc";
import {OfflinePlugin} from "@web/core/offline/offline_plugin";
import {browser} from "@web/core/browser/browser";
import {patch} from "@web/core/utils/patch";
import {useService} from "@web/core/utils/hooks";
import {user} from "@web/core/user";

const DEFAULT_INTERVAL = 2000;
const DEFAULT_SPREAD = 1000;
const MAX_RETRY_INTERVAL = 60000;

/**
 * Subscribe a view controller to the `polimex.<resModel>` bus channel and reload
 * its model when records change or are created. Returns nothing - meant to be
 * called from a controller `setup()`.
 *
 * Behaviour:
 *  - record_changed: reload only when one of the visible records is affected
 *    (or always, when `reloadOnAnyChange` is true - for a view whose
 *    `model.root.records` are not all the records it shows).
 *  - record_created: reload when one of the active companies is in the payload.
 *
 * Concurrent notifications are serialized: a burst of bus events triggers at
 * most one extra reload after the current one completes. A screen waits
 * DEFAULT_INTERVAL between two reloads, and before each one up to DEFAULT_SPREAD
 * more, different for every screen: all of them hear the same notice at once and
 * must not all ask the server at once.
 *
 * A reload that found no connection is tried again by itself, later and later up
 * to MAX_RETRY_INTERVAL: nobody announces the change it was for a second time.
 * Until the server answers nothing is read: without a connection core answers a
 * read with the data of the last one, as if it had succeeded.
 *
 * Options for a view that is not a list of records (a map, a dashboard):
 *  - minInterval: milliseconds between the starts of two reloads. What arrives
 *    earlier is held back and reloaded once, when the time is up. It takes the
 *    place of DEFAULT_INTERVAL, and nothing is added to it.
 *  - reload(recordIds): called instead of `model.load()` with the ids of all
 *    records changed since the last call, visible or not. `null` means "read
 *    everything": a record was created, or the previous reload failed. Its
 *    promise must settle; when it loads the model, it starts that load at once
 *    (before any await), so a search that replaces the load is noticed.
 *  - retriesItself: true for a view that already tries again after a lost
 *    connection.
 */
export function useBusRefresh({
    resModel,
    model,
    reloadOnAnyChange = false,
    minInterval,
    reload = null,
    retriesItself = false,
}) {
    const scope = useScope();
    // Who chose an interval decided how often: nothing is added to it.
    const [interval, spread] =
        minInterval === undefined ? [DEFAULT_INTERVAL, DEFAULT_SPREAD] : [minInterval, 0];
    const busService = useService("bus_service");
    const offline = usePlugin(OfflinePlugin);
    const channelName = `polimex.${resModel}`;

    // What the notices asked for and no reload has started on yet.
    let wanted = null;
    let running = false;
    let holdBack = null;
    let spreadIsOver = false;
    let previousFailed = false;
    let lostConnections = 0;
    // Without a connection the search too is answered from core's cache.
    let shownMayBeCached = false;

    const isAlive = () => !scope.isDestroyed();

    // The last read of the model, not only ours. The search loads it with a new
    // domain, and core runs only the LAST read started (keepLast) while it
    // takes the new configuration only once the data is back
    // (RelationalModel.load). A reload started in between runs on the old
    // configuration and wins: the unfiltered list under an active filter.
    // The promise of a read that a newer one replaced never settles, so a read
    // is over when it lands OR when the next one starts.
    let lastRead = null;
    const startRead = (isLoad) => {
        lastRead?.markReplaced(true);
        const {promise, resolve} = Promise.withResolvers();
        lastRead = {isLoad, landed: null, replaced: promise, markReplaced: resolve};
        return lastRead;
    };
    const unpatches = [
        patch(model, {
            load(...args) {
                const read = startRead(true);
                shownMayBeCached ||= offline.isOffline();
                read.landed = super.load(...args);
                return read.landed;
            },
        }),
    ];
    if (model.keepLast) {
        // Counting the records or opening a branch of a hierarchy also
        // replaces the read before it.
        unpatches.push(
            patch(model.keepLast, {
                add(promise) {
                    const landed = super.add(promise);
                    if (lastRead?.isLoad) {
                        lastRead.isLoad = false; // the data of that load
                    } else {
                        startRead(false).landed = landed;
                    }
                    return landed;
                },
            })
        );
    }

    // Asked when the reload is about to start, after the reads on their way have
    // landed: until then the model holds the records of the search before.
    const isShown = (ids) => {
        const shown = model.root?.records;
        return (
            Boolean(reload) ||
            reloadOnAnyChange ||
            previousFailed ||
            shownMayBeCached ||
            // The first load of the view failed: nothing is on the screen yet.
            model.isReady?.() === false ||
            !shown ||
            shown.some((record) => ids.has(record.resId))
        );
    };

    const isReplaced = ({replaced}, reloaded) =>
        Promise.race([Promise.resolve(reloaded).then(() => false), replaced]);

    const runAfter = (delay) => {
        holdBack = browser.setTimeout(() => {
            holdBack = null;
            run();
        }, delay);
    };

    const runAfterLostConnection = () => {
        shownMayBeCached = true;
        const later = DEFAULT_INTERVAL * 2 ** lostConnections;
        lostConnections++;
        browser.clearTimeout(holdBack);
        runAfter(Math.max(interval, Math.min(later, MAX_RETRY_INTERVAL)));
    };

    const isServerAway = async () => {
        if (!retriesItself && offline.isOffline()) {
            shownMayBeCached = true;
            await offline.checkConnection();
            return offline.isOffline();
        }
        return false;
    };

    // Whatever is already on its way lands first, so the reload starts from
    // what the user asked for last.
    const readsLanded = async () => {
        for (let read = null; read !== lastRead; ) {
            read = lastRead;
            await Promise.allSettled([Promise.race([read.landed, read.replaced])]);
        }
    };

    const run = async () => {
        if (running || holdBack || !wanted) {
            return;
        }
        if (spread && !spreadIsOver) {
            spreadIsOver = true;
            runAfter(Math.random() * spread);
            return;
        }
        spreadIsOver = false;
        running = true;
        const hadFailed = previousFailed;
        let recordIds = null;
        try {
            // The connection may be lost by the very read that is waited for,
            // and a read may start while the server is asked.
            for (let read = undefined; read !== lastRead; ) {
                await readsLanded();
                if (!isAlive()) {
                    return;
                }
                read = lastRead;
                const isAway = await isServerAway();
                if (!isAlive()) {
                    return;
                }
                if (isAway) {
                    runAfterLostConnection();
                    return;
                }
            }
            if (!wanted.everything && !isShown(wanted.ids)) {
                wanted = null;
                return;
            }
            recordIds = wanted.everything || previousFailed ? null : [...wanted.ids];
            wanted = null;
            if (interval) {
                runAfter(interval);
            }
            previousFailed = true;
            const before = lastRead;
            const reloaded = reload ? reload(recordIds) : model.load();
            if (lastRead === before) {
                await reloaded;
            } else if (await isReplaced(lastRead, reloaded)) {
                // Its data never came: once more, after the read that won.
                previousFailed = hadFailed;
                request(recordIds);
                return;
            }
            previousFailed = false;
            lostConnections = 0;
            shownMayBeCached = false;
            if (!reload && model.isReady?.() === false) {
                // The first load of the view failed; core shows no records
                // before one has succeeded.
                model.whenReady.resolve();
            }
        } catch (error) {
            if (error instanceof ConnectionLostError && !retriesItself && isAlive()) {
                previousFailed = hadFailed;
                runAfterLostConnection();
                request(recordIds);
            }
            throw error;
        } finally {
            running = false;
            if (isAlive()) {
                run();
            }
        }
    };

    /** @param {number[]|null} recordIds null: read everything */
    const request = (recordIds) => {
        wanted ??= {everything: false, ids: new Set()};
        if (recordIds) {
            recordIds.forEach((id) => wanted.ids.add(id));
        } else {
            wanted.everything = true;
        }
        run();
    };

    const onRecordUpdate = (payload) => {
        if (!isAlive()) {
            return;
        }
        // One write on several records is one notice.
        const changedIds = payload.record_ids || [];
        request(changedIds.length ? changedIds : null);
    };

    const onRecordCreate = (payload) => {
        if (!isAlive()) {
            return;
        }
        const allowed =
            payload.company_ids || (payload.company_id ? [payload.company_id] : []);
        const sameCompany =
            !allowed.length ||
            user.activeCompanies.some((company) => allowed.includes(company.id));
        if (sameCompany) {
            request(null);
        }
    };

    busService.addChannel(channelName);
    busService.subscribe(`${channelName}.record_changed`, onRecordUpdate);
    busService.subscribe(`${channelName}.record_created`, onRecordCreate);

    onWillDestroy(() => {
        browser.clearTimeout(holdBack);
        unpatches.forEach((unpatch) => unpatch());
        busService.unsubscribe(`${channelName}.record_changed`, onRecordUpdate);
        busService.unsubscribe(`${channelName}.record_created`, onRecordCreate);
        busService.deleteChannel(channelName);
    });
}
