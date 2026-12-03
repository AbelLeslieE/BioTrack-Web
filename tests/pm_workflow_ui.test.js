const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const read = (name) => fs.readFileSync(path.resolve(__dirname, "..", name), "utf8");

test("PM is reachable from both Electrical and IT role sidebars", () => {
    const router = read("frontend/dashboard_v2/js/router.js");
    const sidebar = read("frontend/dashboard_v2/js/sidebar.js");
    for (const role of ["electrical", "it"]) {
        const access = router.split("\n").find(line => line.startsWith(`    ${role}: new Set`));
        const menu = sidebar.split(`const ${role}Menu = \``)[1].split("`")[0];
        assert.match(access, /"pm"/);
        assert.match(menu, /data-page="pm"/);
    }
});

test("only active, nondeclined visits expose the completion action", () => {
    const element = { innerHTML: "" };
    const context = vm.createContext({
        document: { getElementById: () => element }, window: {},
        URLSearchParams,
    });
    const source = read("frontend/dashboard_v2/js/pmScheduleOverview.js");
    vm.runInContext(source, context);
    const row = {
        id: 1, equipment_name: "Synthetic PM equipment",
        scheduled_date: "2026-12-03", status: "Due", department_response: "Approved",
    };
    context.renderEngineeringPMSchedules([row]);
    assert.match(element.innerHTML, /openPMCompletion\(1, '2026-12-03'\)/);
    context.renderEngineeringPMSchedules([{ ...row, department_response: "Denied" }]);
    assert.doesNotMatch(element.innerHTML, /openPMCompletion/);
    assert.match(element.innerHTML, /Reschedule before completing/);
    context.renderEngineeringPMSchedules([{ ...row, status: "Completed" }]);
    assert.doesNotMatch(element.innerHTML, /openPMCompletion|openPMReschedule/);
});

test("PM completion posts the date from the visit the engineer confirmed", async () => {
    const actions = [];
    const context = vm.createContext({
        document: { getElementById: id => id === "pmCompleteRemarks" ? { value: " recorded " } : null },
        window: {},
        BioTrackToast: { success: () => actions.push("success"), error: message => assert.fail(message) },
        fetch: async (route, options) => {
            actions.push([route, options.method, JSON.parse(options.body)]);
            return { ok: true, json: async () => ({ next_pm_date: "2027-03-03" }) };
        },
    });
    vm.runInContext(read("frontend/dashboard_v2/js/pmScheduleOverview.js"), context);
    await context.submitPMCompletion(2, "2026-12-03", { disabled: false, isConnected: true });
    assert.deepEqual(actions, [
        ["/api/pm/2/complete", "POST", { scheduled_date: "2026-12-03", remarks: "recorded" }],
        "success",
    ]);
});
