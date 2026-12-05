const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const assert = require("node:assert/strict");

const root = path.resolve(__dirname, "..");
const read = file => fs.readFileSync(path.join(root, file), "utf8");

test("engineer dashboard provides range-based self-service absence controls", () => {
  const view = read("frontend/dashboard_v2/views/engineerDashboardView.js");
  const controller = read("frontend/js/biomedical_dashboard.js");
  assert.match(view, /Automatic assignment/);
  assert.match(view, /engineerAvailabilityButton/);
  assert.match(controller, /\/api\/engineer\/availability/);
  assert.match(controller, /Plan an absence period/);
  assert.match(controller, /Half-day/);
  assert.match(controller, /Annual leave/);
  assert.match(controller, /Emergency leave/);
  assert.match(controller, /unavailable_from/);
  assert.match(controller, /unavailable_until/);
  assert.doesNotMatch(
    controller,
    /window\.toggleEngineerAbsence\s*=\s*toggleEngineerAbsence/,
    "the dashboard must not export the removed toggleEngineerAbsence handler"
  );
});

test("request confirmation reports automatic assignment and busy engineers are disabled", () => {
  const request = read("frontend/dashboard_v2/js/new_request.js");
  const maintenance = read("frontend/dashboard_v2/views/maintenanceView.js");
  const ticket = read("frontend/dashboard_v2/views/ticketView.js");
  assert.match(request, /assignment_message/);
  assert.match(maintenance, /!item\.available/);
  assert.match(ticket, /!technician\.available/);
});

test("dispatch UI exposes capacity, handover, delays and performance reporting", () => {
  const users = read("frontend/dashboard_v2/views/usersView.js");
  const ticket = read("frontend/dashboard_v2/views/ticketView.js");
  const maintenance = read("frontend/dashboard_v2/views/maintenanceView.js");
  assert.match(users, /Active call capacity/);
  assert.match(users, /dispatch_capacity/);
  assert.match(ticket, /Accept Call/);
  assert.match(ticket, /Complete handover/);
  assert.match(ticket, /Report Delay/);
  assert.match(maintenance, /Dispatch performance/);
  assert.match(maintenance, /reassigned.*escalated.*handed over/);
});
