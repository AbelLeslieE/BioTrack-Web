const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const assert = require("node:assert/strict");

const root = path.resolve(__dirname, "..");
const read = file => fs.readFileSync(path.join(root, file), "utf8");

test("PM scheduling supports cross-team engineers and protected rescheduling", () => {
  const drawer = read("frontend/dashboard_v2/js/pmDrawer.js");
  const overview = read("frontend/dashboard_v2/js/pmScheduleOverview.js");
  assert.match(drawer, /service_team === asset\.service_team/);
  assert.match(overview, /\/reschedule/);
  assert.match(overview, /pm-reschedule-overlay/);
  assert.doesNotMatch(overview, /overlay\.addEventListener\([^)]*click/);
});

test("repair workflow exposes verification, timeline, cost, and replacement guidance", () => {
  const ticket = read("frontend/dashboard_v2/views/ticketView.js");
  const details = read("frontend/dashboard_v2/js/requestDetails.js");
  assert.match(ticket, /Additional repair\/service cost/);
  assert.match(ticket, /Replacement Recommended/);
  assert.ok(ticket.includes('ticket/${currentTicketId}/viewed'));
  assert.match(details, /submitRepairVerification/);
  assert.match(details, /request\.timeline/);
});
