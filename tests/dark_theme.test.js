const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");

const root = path.join(__dirname, "..");
const dashboardStyles = fs.readFileSync(path.join(root, "frontend/dashboard_v2/dist/dashboard.bundle.css"), "utf8");
const darkTheme = fs.readFileSync(path.join(root, "frontend/dashboard_v2/css/dark_theme.css"), "utf8");

test("dark theme stylesheet loads after all module styles", () => {
    const darkIndex = dashboardStyles.indexOf("source: dashboard_v2/css/dark_theme.css");
    assert.notEqual(darkIndex, -1);
    assert.ok(darkIndex > dashboardStyles.indexOf("source: dashboard_v2/css/responsive_overrides.css"));
});

test("dark theme covers every role portal and primary module surface", () => {
    [
        ".admin-summary-card",
        ".engineer-dashboard",
        ".user-home-page",
        ".maintenance-page",
        ".asset-page",
        ".inventory-page",
        ".pm-page",
        ".reports-page",
        ".users-page",
        ".qr-scanner-module-page",
        ".settings-page",
        ".user-editor-modal",
        ".asset-drawer",
        ".pm-drawer",
        ".asset-hero",
        ".admin-insight-section",
        ".pm-header",
        "#pmCalendar",
        ".users-stats article",
        ".qr-module-grid article",
        ".reports-header",
        ".about-item",
        ".admin-team-action",
        ".admin-status-pill.is-completed",
        ".admin-attention-row button",
    ".mini-stats>div",
    ".user-home-hero",
    ".user-home-metric",
    ".user-home-empty-state",
    ".header-badge",
    ".back-btn",
    ".ticket-text",
    ".ticket-textarea",
    ].forEach(selector => assert.ok(darkTheme.includes(selector), `missing ${selector}`));
});
test("dashboard applies dark, system, and cross-tab preferences before the app initializes", () => {
    const vm = require("node:vm");
    const preferences = fs.readFileSync(path.join(root, "frontend/dashboard_v2/js/preferences.js"), "utf8");
    const dashboard = fs.readFileSync(path.join(root, "frontend/dashboard_v2/dashboard.html"), "utf8");
    assert.ok(dashboard.indexOf("biotrack-theme-bootstrap") !== -1 && dashboard.indexOf("biotrack-theme-bootstrap") < dashboard.indexOf('<div class="dashboard">'));
    const classes = new Set();
    const listeners = {};
    const values = new Map([["biotrack-theme", "dark"]]);
    const events = [];
    const statusBar = {};
    const os = { matches: false, addEventListener(name, cb) { listeners.os = cb; } };
    const document = {
        body: { classList: { contains: c => classes.has(c), toggle(c, add) { return add ? classes.add(c) : classes.delete(c); } } },
        documentElement: { style: {} }, querySelector: () => statusBar, addEventListener() {}
    };
    const window = {
        matchMedia: () => os, addEventListener(name, cb) { listeners[name] = cb; },
        dispatchEvent(event) { events.push(event.type); }
    };
    vm.runInNewContext(preferences, { window, document, localStorage: { getItem: key => values.get(key) },
        CustomEvent: class { constructor(type) { this.type = type; } } });
    assert.equal(document.documentElement.style.colorScheme, "dark");
    assert.equal(statusBar.content, "#08111f");
    assert.equal(classes.has("dark-theme"), true);
    values.set("biotrack-theme", "system");
    listeners.storage({ key: "biotrack-theme" });
    assert.equal(classes.has("dark-theme"), false);
    os.matches = true;
    listeners.os();
    assert.equal(classes.has("dark-theme"), true);
    assert.deepEqual(events, Array(3).fill("biotrack:themechange"));
});

test("dark theme covers PM dates and lower confirmations with semantic colors", () => {
    for (const selector of [".pm-day.other-month .pm-day-number", ".pm-overview-card", ".pm-overview-row",
        ".pm-overview-actions button", ".pm-overview-response-badge.pending", ".pm-overview-response-badge.denied"]) {
        assert.ok(darkTheme.includes(selector), "missing " + selector);
    }
    assert.notEqual(darkTheme.indexOf("--dark-warning-bg"), darkTheme.indexOf("--dark-danger-bg"));
    assert.ok(darkTheme.includes("body.dark-theme .pm-page .pm-day.today"));
});
