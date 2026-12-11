const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");

const root = path.join(__dirname, "..");
const router = fs.readFileSync(path.join(root, "frontend/dashboard_v2/js/router.js"), "utf8");
const sidebar = fs.readFileSync(path.join(root, "frontend/dashboard_v2/js/sidebar.js"), "utf8");
const users = fs.readFileSync(path.join(root, "frontend/dashboard_v2/views/usersView.js"), "utf8");
const portal = fs.readFileSync(path.join(root, "frontend/dashboard_v2/views/hodDashboardView.js"), "utf8");

test("all three engineering HOD roles have a protected portal", () => {
    for (const role of ["biomedicalhod", "electricalhod", "ithod"]) {
        assert.match(router, new RegExp(`${role}: "hodDashboard"`));
        assert.match(sidebar, new RegExp(`case "${role}"`));
    }
    assert.match(users, /BiomedicalHOD/);
    assert.match(users, /ElectricalHOD/);
    assert.match(users, /ITHOD/);
});

test("user registration assigns HOD from the selected department instead of role options", () => {
    assert.match(users, /id="newIsHod" type="checkbox"/);
    assert.match(users, /"Plumbing Department": \{ role: "User", label: "Plumbing HOD" \}/);
    assert.match(users, /"Finance Department": \{ role: "Business", label: "Finance HOD" \}/);
    assert.match(users, /is_hod: Boolean\(document\.getElementById\("newIsHod"\)\?\.checked\)/);
    assert.doesNotMatch(users, /<option value="BiomedicalHOD">/);
    assert.doesNotMatch(users, /<option value="ElectricalHOD">/);
    assert.doesNotMatch(users, /<option value="ITHOD">/);
});

test("HOD portal exposes escalation acknowledgement and reassignment workflow", () => {
    assert.match(portal, /\/api\/engineer\/hod-dashboard/);
    assert.match(portal, /hod-acknowledge/);
    assert.match(portal, /Review & assign/);
    assert.match(portal, /At administrator/);
    assert.doesNotMatch(portal, /modal\.addEventListener\("click"/);
});
