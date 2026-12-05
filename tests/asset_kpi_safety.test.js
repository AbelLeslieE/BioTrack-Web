const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");

const root = path.join(__dirname, "..");
const assetsView = fs.readFileSync(
    path.join(root, "frontend/dashboard_v2/views/assetsView.js"),
    "utf8",
);

test("asset KPI updates tolerate routes without KPI cards", () => {
    assert.match(assetsView, /const setKpiValue = \(id, value\) =>/);
    assert.match(assetsView, /if \(element\) element\.textContent = String\(value\)/);
    assert.doesNotMatch(
        assetsView,
        /document\.getElementById\("totalAssets"\)\.textContent/,
    );
});
