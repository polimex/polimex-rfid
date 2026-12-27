/** @odoo-module **/

import {mockService} from "@web/../tests/web_test_helpers";

/**
 * Replaces the bus of the page, so a test sends the notices itself. As on the
 * server, a notice reaches only a page that has asked for its channel.
 *
 * @returns {(name: string, payload: Object) => void} sends a notice
 */
export function mockBusService() {
    const handlers = new Map();
    const channels = new Set();
    const notify = (name, payload) => {
        if (!channels.has(name.slice(0, name.lastIndexOf(".")))) {
            return;
        }
        for (const callback of handlers.get(name) || []) {
            callback(payload);
        }
    };
    mockService("bus_service", {
        addChannel(channel) {
            channels.add(channel);
        },
        deleteChannel(channel) {
            channels.delete(channel);
        },
        subscribe(name, callback) {
            if (!handlers.has(name)) {
                handlers.set(name, new Set());
            }
            handlers.get(name).add(callback);
        },
        unsubscribe(name, callback) {
            handlers.get(name)?.delete(callback);
        },
        _dispatch: notify,
    });
    return notify;
}
