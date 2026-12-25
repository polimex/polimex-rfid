/** @odoo-module **/

import {describe, expect, test} from "@odoo/hoot";
import {advanceTime, animationFrame} from "@odoo/hoot-mock";
import {
    MockServer,
    contains,
    defineModels,
    fields,
    mockService,
    models,
    mountView,
} from "@web/../tests/web_test_helpers";
import "@refresh_mixin/js/hierarchy_refresh_view";

describe.current.tags("desktop", "refresh_mixin");

class Zone extends models.Model {
    _name = "x.zone";

    name = fields.Char();
    parent_id = fields.Many2one({relation: "x.zone"});
    child_ids = fields.One2many({relation: "x.zone", relation_field: "parent_id"});

    _records = [
        {id: 1, name: "Building", parent_id: false, child_ids: [2, 3]},
        {id: 2, name: "Garage", parent_id: 1, child_ids: []},
        {id: 3, name: "Floor", parent_id: 1, child_ids: [4]},
        {id: 4, name: "Office", parent_id: 3, child_ids: []},
    ];
}

defineModels([Zone]);

test("a branch the user opened stays open when the hierarchy refreshes", async () => {
    const handlers = {};
    mockService("bus_service", {
        addChannel() {},
        deleteChannel() {},
        subscribe(eventName, callback) {
            handlers[eventName] = callback;
        },
        unsubscribe() {},
    });
    await mountView({
        type: "hierarchy",
        resModel: "x.zone",
        arch: `
            <hierarchy js_class="hierarchy_refresh_view">
                <templates>
                    <t t-name="hierarchy-box">
                        <div class="o_hierarchy_node_header"><field name="name"/></div>
                    </t>
                </templates>
            </hierarchy>`,
    });
    expect(".o_hierarchy_node").toHaveCount(3);
    await contains(".o_hierarchy_node_button.btn-primary").click();
    await animationFrame();
    expect(".o_hierarchy_node").toHaveCount(4);

    MockServer.env["x.zone"].write([4], {name: "Meeting room"});
    handlers["polimex.x.zone.record_changed"]({record_ids: [4]});
    await advanceTime(1000); // within a second of the change
    await animationFrame();
    await animationFrame();
    expect(".o_hierarchy_node").toHaveCount(4);
    expect(".o_hierarchy_node:contains(Meeting room)").toHaveCount(1);
});
