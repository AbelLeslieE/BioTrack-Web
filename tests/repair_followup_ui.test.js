const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const assert = require("node:assert/strict");
const vm = require("node:vm");

const code = fs.readFileSync(path.join(__dirname, "../frontend/dashboard_v2/views/ticketView.js"), "utf8");

test("reopened tickets show previously consumed parts separately and submit only new stock for validation", async () => {
    const picker = { innerHTML: "" };
    const cost = { textContent: "" };
    const state = { textContent: "" };
    const context = vm.createContext({
        Intl,
        escapeHTML: String,
        window: { currentTicketServiceTeam: "Biomedical" },
        document: { getElementById: id => ({ sparePartsPicker: picker, ticketPartsCost: cost, ticketReservationState: state }[id]) },
        fetch: async () => ({
            ok: true,
            json: async () => [{ id: 2, item_name: "New cable", current_stock: 4, available_stock: 4, purchase_price: 30 }],
        }),
    });
    vm.runInContext(code, context);
    await vm.runInContext(`
        initializeSparePartsPicker({
            stock_deducted: true,
            parts_reserved: true,
            consumed_spare_parts: [{inventory_id: 1, quantity: 1}],
            pending_spare_parts: [{inventory_id: 2, quantity: 1}],
            incurred_parts_cost: 20,
        }, false)
    `, context);
    assert.match(picker.innerHTML, /Previously used parts \(already deducted\)/);
    assert.match(picker.innerHTML, /Item #1/);
    assert.match(picker.innerHTML, /Add another spare part/);
    assert.equal(cost.textContent, "₹50.00");
    assert.deepEqual(JSON.parse(vm.runInContext("JSON.stringify(getSparePartsPayload())", context)), [
        { inventory_id: 1, quantity: 1 }, { inventory_id: 2, quantity: 1 },
    ]);
});
