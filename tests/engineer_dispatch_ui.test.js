const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const assert = require("node:assert/strict");

const root = path.resolve(__dirname, "..");
const read = file => fs.readFileSync(path.join(root, file), "utf8");

test("engineer dashboard provides same-day self-service absence controls", () => {
  const view = read("frontend/dashboard_v2/views/engineerDashboardView.js");
  const controller = read("frontend/js/biomedical_dashboard.js");
  assert.match(view, /Automatic assignment/);
  assert.match(view, /engineerAvailabilityButton/);
  assert.match(controller, /\/api\/engineer\/availability/);
  assert.match(controller, /Mark absent today/);
});

test("request confirmation reports automatic assignment and busy engineers are disabled", () => {
  const request = read("frontend/dashboard_v2/js/new_request.js");
  const maintenance = read("frontend/dashboard_v2/views/maintenanceView.js");
  const ticket = read("frontend/dashboard_v2/views/ticketView.js");
  assert.match(request, /assignment_message/);
  assert.match(maintenance, /!item\.available/);
  assert.match(ticket, /!technician\.available/);
});
