const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");
const path = require("node:path");

function createRouter(role) {
    const renders = [];
    const functionNames = [
        "renderDashboard", "renderTicket", "renderUserDashboard", "renderNewRequest",
        "renderMyRequests", "renderMyAssets", "renderDepartmentPMSchedule",
        "renderRequestDetails", "renderEngineerDashboard", "renderElectricalDashboard",
        "renderITDashboard", "renderMaintenance", "renderMaintenanceModule", "renderAssets",
        "renderAssetForm", "renderAssetDetails", "renderInventory", "renderPM",
        "renderReports", "renderAI", "renderUsers", "renderQRScannerModule", "renderQRAssetProfile", "renderSettings",
        "renderWardBoyDashboard", "renderCentralStore", "renderStoreRequests",
        "renderBusinessPortal", "renderHODDashboard",
    ];
    const context = {
        console: { log() {}, warn() {}, error() {} },
        localStorage: { getItem(key) { return key === "role" ? role : null; } },
        document: {
            getElementById() { return {}; },
            addEventListener() {},
            querySelectorAll() { return []; },
            querySelector() { return null; },
        },
        lucide: { createIcons() {} },
        openQRScanner() { renders.push("qr"); },
        setTimeout(callback) { callback(); },
        renders,
    };
    functionNames.forEach(name => {
        context[name] = () => renders.push(name);
    });
    context.window = context;
    context.location = { href: "/dashboard_v2" };
    vm.createContext(context);
    const source = fs.readFileSync(path.join(__dirname, "../frontend/dashboard_v2/js/router.js"), "utf8");
    vm.runInContext(source, context);
    return context;
}

test("manager and BME roles normalize to their correct dashboards", () => {
    const manager = createRouter("manager");
    manager.navigate("dashboard");
    assert.deepEqual(manager.renders, ["renderDashboard"]);

    const bme = createRouter("bme");
    bme.navigate("dashboard");
    assert.deepEqual(bme.renders, ["renderEngineerDashboard"]);
});

test("department users can open scoped asset details and launch the scanner", () => {
    const user = createRouter("user");
    user.navigate("assetDetails");
    user.navigate("qr");
    assert.deepEqual(user.renders, ["renderAssetDetails", "renderQRScannerModule", "qr"]);
});

test("Ward Boy accounts open only the transport dashboard", () => {
    const wardBoy = createRouter("wardboy");
    wardBoy.navigate("wardBoyDashboard");
    wardBoy.navigate("assets");
    assert.deepEqual(wardBoy.renders, ["renderWardBoyDashboard", "renderWardBoyDashboard"]);
});

test("Central Store and engineers receive their scoped supply pages", () => {
    const store = createRouter("centralstore");
    store.navigate("centralStore");
    store.navigate("assets");
    assert.deepEqual(store.renders, ["renderCentralStore", "renderCentralStore"]);

    const bme = createRouter("bme");
    bme.navigate("storeRequests");
    assert.deepEqual(bme.renders, ["renderStoreRequests"]);
});

test("Business Office accounts open only the institutional finance portal", () => {
    const business = createRouter("business");
    business.navigate("businessPortal");
    business.navigate("assets");
    assert.deepEqual(business.renders, ["renderBusinessPortal", "renderBusinessPortal"]);

    const manager = createRouter("manager");
    manager.navigate("businessPortal");
    assert.deepEqual(manager.renders, ["renderBusinessPortal"]);
});

test("engineering HOD accounts open their team escalation portal", () => {
    for (const role of ["biomedicalhod", "electricalhod", "ithod"]) {
        const hod = createRouter(role);
        hod.navigate("hodDashboard");
        assert.deepEqual(hod.renders, ["renderHODDashboard"]);

        hod.navigate("dashboard");
        assert.deepEqual(hod.renders, ["renderHODDashboard", "renderHODDashboard"]);
    }
});

test("unknown roles are returned to login instead of receiving a dashboard", () => {
    const unknown = createRouter("unexpected-role");
    unknown.navigate("dashboard");
    assert.equal(unknown.window.location.href, "/");
    assert.deepEqual(unknown.renders, []);
});
