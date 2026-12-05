const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");

const root = path.join(__dirname, "..");
const assets = fs.readFileSync(path.join(root, "frontend/dashboard_v2/views/assetsView.js"), "utf8");
const myAssets = fs.readFileSync(path.join(root, "frontend/dashboard_v2/views/myAssetsView.js"), "utf8");
const gatePass = fs.readFileSync(path.join(root, "frontend/dashboard_v2/js/gatePass.js"), "utf8");

test("asset registry exposes the external gate-pass workflow", () => {
    assert.match(assets, /assetGatePassBtn/);
    assert.match(assets, /Outward requests/);
    assert.match(myAssets, /Move outside hospital/);
    assert.match(myAssets, /departmentGatePassHistory/);
    assert.match(gatePass, /Send to Biomedical/);
    assert.match(gatePass, /biomedical-review/);
    assert.match(gatePass, /hod-decision/);
    assert.match(gatePass, /Approve & generate pass/);
    assert.match(gatePass, /Record exit/);
    assert.match(gatePass, /Receive return/);
    assert.match(gatePass, /print\.pdf/);
    assert.match(gatePass, /GatePass\.history/);
});

test("gate-pass forms keep entered data until an explicit action", () => {
    assert.doesNotMatch(gatePass, /overlay\.addEventListener\("click"/);
    assert.match(gatePass, /asset-management-close/);
    assert.match(gatePass, /cancelGatePassCreate/);
});
