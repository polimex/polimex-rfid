/** @odoo-module **/

import {onPatched, onWillDestroy, toRaw, untrack, useEffect, usePlugin, useScope} from "@odoo/owl";
import {ConnectionLostError} from "@web/core/network/rpc";
import {OfflinePlugin} from "@web/core/offline/offline_plugin";
import {browser} from "@web/core/browser/browser";
import {delay} from "@web/core/utils/concurrency";
import {patch} from "@web/core/utils/patch";
import {useService} from "@web/core/utils/hooks";
import {user} from "@web/core/user";

const DEFAULT_INTERVAL = 2000;
const DEFAULT_SPREAD = 1000;
const MAX_RETRY_INTERVAL = 60000;

/** The settings of the groups of a list, at every level. */
function copyGroups(groups) {
    return Object.fromEntries(
        Object.entries(groups).map(([value, group]) => {
            const list = {...group.list};
            if (list.groups) {
                list.groups = copyGroups(list.groups);
            }
            return [value, {...group, list}];
        })
    );
}

/**
 * The records on the screen by their place: the groups each is in and its id. A
 * reload makes new records; and grouped by a field with many values, the same
 * record is on the screen several times.
 */
function recordsByPlace(list, path = [], places = new Map()) {
    if (list.groups) {
        for (const group of list.groups.filter(({isFolded}) => !isFolded)) {
            recordsByPlace(group.list, [...path, group.value], places);
        }
    } else {
        for (const record of list.records) {
            places.set(JSON.stringify([...path, record.resId]), record);
        }
    }
    return places;
}

/**
 * The record ticked or unticked last on the screen of a model. A refresh puts there
 * the one it read again: only the records of now are held, however many refreshes.
 */
const lastTicked = new WeakMap();

/** Where a range (Shift) begins: at the record ticked last, if it is on the screen. */
export function startOfRange(list) {
    const last = lastTicked.get(toRaw(list.model));
    return list.records.find(({id}) => id === last?.id) || null;
}

export function rememberTicked(list, record) {
    lastTicked.set(toRaw(list.model), toRaw(record));
}

/**
 * Without a connection core schedules what was asked for and unselects the records
 * it was asked for (Delete, Archive). A refresh behind the question has put others
 * on the screen: they are unselected with them.
 */
function unselectWithScreen(root) {
    patch(root, {
        _unselectAll() {
            super._unselectAll();
            this.model.root._unselectAll();
        },
    });
}

/**
 * The number of the chosen records is from before the refresh. It is shown until they
 * are counted again and forgotten once they are unselected, so the next choice of all
 * counts them. Core asks the server for a number before it unselects too; here it
 * does not, or "Unselect All" would wait for the server and fail with it.
 */
function showOldCount(root, count) {
    root._nbRecordsMatchingDomain = count;
    patch(root, {
        selectDomain(value) {
            return value
                ? super.selectDomain(value)
                : this.model.mutex.exec(() => this._selectDomain(value));
        },
        _selectDomain(value) {
            super._selectDomain(value);
            if (!value) {
                this._nbRecordsMatchingDomain = null;
            }
        },
    });
}

/**
 * What the user has ticked stays ticked on the records read again; a record that
 * has moved to another group is ticked there. A range begins where it did.
 */
function keepTicked(before, after) {
    if (!before.records) {
        return; // a form
    }
    if (before.isDomainSelected) {
        after._selectDomain(true);
        if (!after.isRecordCountTrustable) {
            showOldCount(after, before.recordCount);
        }
    }
    const last = lastTicked.get(toRaw(after.model));
    const places = recordsByPlace(after);
    for (const [place, record] of recordsByPlace(before)) {
        const isLast = toRaw(record) === last;
        if (!record.selected && !isLast) {
            continue;
        }
        const again =
            places.get(place) || after.records.find(({resId}) => resId === record.resId);
        if (again && record.selected) {
            again._toggleSelection(true);
        }
        if (isLast) {
            rememberTicked(after, again);
        }
    }
    unselectWithScreen(before);
}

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
 * On a list or a board without a `reload` of its own, what the user does
 * meanwhile wins: a reload that began before a page was turned, an order chosen,
 * a group opened or a card moved is forgotten and asked for once more.
 *
 * While the user writes in a row of a list or in a new card of a board nothing is
 * reloaded: that would throw away what is not saved yet. The reload comes once
 * the row is saved or discarded, the card closed. The ticked records that are still
 * on the screen stay ticked.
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
 *
 * Option of a view where the user writes outside the records of the model:
 *  - isWriting(): true while a reload would throw away what is not saved. It
 *    reads a state of OWL (a proxy or a signal), so its end is noticed by itself.
 *    A reload already on its way is forgotten only when it loads a model with a
 *    `root` (list, board): any other view, and one with a `reload` of its own,
 *    ignores such an answer by itself.
 */
export function useBusRefresh({
    resModel,
    model,
    reloadOnAnyChange = false,
    minInterval,
    reload = null,
    retriesItself = false,
    isWriting = () => false,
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
    // Core opens a view with what it kept from the last visit, and shows the
    // answer of the server when it comes: this is the one still on its way.
    let answerAfterCache = null;
    // The records on the screen while a reload reads, until its data takes
    // their place.
    let rootBeforeReload = null;
    let gaveWay = false;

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

    // What the user does on the records of the screen (a page turned, a group
    // opened, a row saved) is no load of the model: core does it in the mutex or
    // in _updateConfig. It matters only as long as these records are there.
    const ongoing = new Set();
    let loadLanded = Promise.withResolvers();
    const follow = async (action) => {
        const {promise, resolve} = Promise.withResolvers();
        const work = {root: model.root, ended: promise};
        ongoing.add(work);
        try {
            return await action();
        } finally {
            ongoing.delete(work);
            resolve();
        }
    };

    const unpatches = [
        patch(model, {
            load(...args) {
                const read = startRead(true);
                shownMayBeCached ||= offline.isOffline();
                const answerBefore = answerAfterCache;
                read.landed = super.load(...args);
                Promise.resolve(read.landed).then(
                    () => {
                        if (answerAfterCache === answerBefore) {
                            answerAfterCache = null;
                        }
                        loadLanded.resolve();
                        loadLanded = Promise.withResolvers();
                    },
                    () => {} // what is on the screen is still from the cache
                );
                return read.landed;
            },
        }),
    ];
    if (model._getCacheParams) {
        unpatches.push(
            patch(model, {
                _getCacheParams() {
                    const params = super._getCacheParams(...arguments);
                    if (!params || params.noCache) {
                        return params;
                    }
                    const callback = async (...answer) => {
                        await params.callback(...answer);
                        if (answerAfterCache === callback) {
                            answerAfterCache = null;
                        }
                    };
                    answerAfterCache = callback;
                    return {...params, callback};
                },
            })
        );
    }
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

    // A reload that began before the user did something would bring the old page,
    // the closed group or the card back.
    const giveWay = () => {
        if (rootBeforeReload && model.root === rootBeforeReload) {
            rootBeforeReload = null;
            gaveWay = true;
            model.keepLast.add(Promise.resolve());
        }
    };
    if (model.mutex) {
        unpatches.push(
            patch(model.mutex, {
                exec() {
                    giveWay();
                    return follow(() => super.exec(...arguments));
                },
            })
        );
    }
    if (model._updateConfig) {
        unpatches.push(
            patch(model, {
                _updateConfig() {
                    giveWay();
                    return follow(() => super._updateConfig(...arguments));
                },
                // Core writes into the groups which of them are open as soon as
                // the answer is here, also when the answer is then forgotten.
                _getNextConfig() {
                    const config = super._getNextConfig(...arguments);
                    if (rootBeforeReload && config.groups) {
                        config.groups = copyGroups(config.groups);
                    }
                    return config;
                },
                // Before the new records are on the screen: what core does after
                // that (onRootLoaded) may ask the server once more, or fail.
                _createRoot() {
                    const root = super._createRoot(...arguments);
                    if (rootBeforeReload) {
                        keepTicked(rootBeforeReload, root);
                        // The next read may be a search: it begins with nothing.
                        rootBeforeReload = null;
                    }
                    return root;
                },
            })
        );
    }

    // Only a list has a record being edited.
    const isUnsaved = () => Boolean(model.root?.editedRecord) || isWriting();

    // Asked when the reload is about to start, after the reads on their way have
    // landed: until then the model holds the records of the search before.
    const isShown = (ids) => {
        const shown = model.root?.records;
        return (
            Boolean(reload) ||
            reloadOnAnyChange ||
            previousFailed ||
            shownMayBeCached ||
            Boolean(answerAfterCache) ||
            // The first load of the view failed: nothing is on the screen yet.
            model.isReady?.() === false ||
            !shown ||
            shown.some((record) => ids.has(record.resId))
        );
    };

    const isReplaced = ({replaced}, reloaded) =>
        Promise.race([Promise.resolve(reloaded).then(() => false), replaced]);

    const runAfter = (milliseconds) => {
        holdBack = browser.setTimeout(() => {
            holdBack = null;
            run();
        }, milliseconds);
    };

    const runAfterLostConnection = () => {
        shownMayBeCached = true;
        const later = DEFAULT_INTERVAL * 2 ** lostConnections;
        lostConnections++;
        browser.clearTimeout(holdBack);
        runAfter(Math.max(interval, Math.min(later, MAX_RETRY_INTERVAL)));
    };

    const waitsForServer = () => !retriesItself && offline.isOffline();

    const isServerAway = async () => {
        if (waitsForServer()) {
            shownMayBeCached = true;
            await offline.checkConnection();
            return offline.isOffline();
        }
        return false;
    };

    // Whatever is already on its way lands first, so the reload starts from
    // what the user asked for last. A load that lands takes other records to the
    // screen: what was still going on with the old ones is not waited for.
    const readsLanded = async () => {
        let read = null;
        let onTheseRecords = [];
        do {
            read = lastRead;
            if (read) {
                await Promise.allSettled([Promise.race([read.landed, read.replaced])]);
            }
            onTheseRecords = [...ongoing].filter(({root}) => root === model.root);
            if (onTheseRecords.length) {
                const ended = onTheseRecords.map((work) => work.ended);
                await Promise.race([Promise.all(ended), loadLanded.promise]);
                // Core marks a group as open only after its records are here.
                await delay(0);
            }
        } while (read !== lastRead || onTheseRecords.length);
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
        if (isUnsaved()) {
            return; // goes on at its end, at once: the spread is over
        }
        spreadIsOver = false;
        running = true;
        const hadFailed = previousFailed;
        let recordIds = null;
        try {
            // The connection may be lost by the very read that is waited for,
            // and the user may go on while the server is asked.
            do {
                const isAway = await isServerAway();
                if (!isAlive()) {
                    return;
                }
                if (isAway) {
                    runAfterLostConnection();
                    return;
                }
                await readsLanded();
                if (!isAlive()) {
                    return;
                }
            } while (waitsForServer());
            if (isUnsaved()) {
                spreadIsOver = true; // a row was opened meanwhile
                return;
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
            rootBeforeReload = reload ? null : model.root;
            gaveWay = false;
            const reloaded = reload ? reload(recordIds) : model.load();
            if (lastRead === before) {
                await reloaded;
            } else if (await isReplaced(lastRead, reloaded)) {
                // Its data never came: once more, after the read that won. What
                // it gave way to read only a part of the screen, or nothing: the
                // record may be out of sight now and still belong on it.
                previousFailed = hadFailed;
                request(gaveWay ? null : recordIds);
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
            const {root} = model;
            if (root?.isDomainSelected && root.isGrouped && root.count > root.limit) {
                // Only the number, as _ensureCorrectRecordCount of core asks for it.
                // Not in the mutex and nothing is chosen again: what the user does
                // meanwhile, "Unselect All" first of all, neither waits nor is undone.
                root._nbRecordsMatchingDomain = await model.orm.searchCount(
                    root.resModel,
                    root.domain,
                    {limit: model.initialCountLimit}
                );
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
            rootBeforeReload = null;
            if (isAlive()) {
                run();
            }
        }
    };

    // The view is drawn again when the row is saved or discarded.
    onPatched(() => {
        run();
    });
    // What is opened while a reload reads is not in what it brings.
    useEffect(() => {
        if (isWriting()) {
            giveWay();
        } else {
            untrack(run);
        }
    });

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
