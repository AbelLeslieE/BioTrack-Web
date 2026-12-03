// Live PM schedule overview for Biomedical, Electrical, IT and administrators.
async function loadEngineeringPMSchedules() {
    const container = document.getElementById("pmScheduleOverview");
    if (!container) return;
    container.innerHTML = '<div class="pm-overview-loading">Loading scheduled PM visits…</div>';
    try {
        const response = await fetch("/api/pm/all");
        if (!response.ok) throw new Error("Unable to load PM schedules.");
        const schedules = await response.json();
        const items = Array.isArray(schedules) ? schedules : [];
        setPMEvents(items.map(item => ({ date: item.scheduled_date, status: item.status })));
        renderEngineeringPMSchedules(items);
    } catch (error) {
        console.error(error);
        container.innerHTML = `<div class="pm-overview-empty">${pmOverviewEscape(error.message)}</div>`;
    }
}

function renderEngineeringPMSchedules(schedules) {
    const container = document.getElementById("pmScheduleOverview");
    if (!container) return;
    if (!schedules.length) {
        container.innerHTML = `<div class="pm-overview-card"><div class="pm-overview-header"><div><span>Live schedule</span><h2>Department confirmations</h2></div></div><div class="pm-overview-empty">No PM visits have been scheduled yet.</div></div>`;
        return;
    }
    container.innerHTML = `
      <div class="pm-overview-card">
        <div class="pm-overview-header"><div><span>Live schedule</span><h2>Department confirmations</h2><p>PM dates, approval decisions and notes from department users.</p></div><button class="pm-overview-refresh" onclick="loadEngineeringPMSchedules()"><i data-lucide="refresh-cw"></i> Refresh</button></div>
        <div class="pm-overview-list">
          ${schedules.map(item => `
            <article class="pm-overview-row">
              <div class="pm-overview-date"><strong>${pmOverviewDay(item.scheduled_date)}</strong><span>${pmOverviewMonth(item.scheduled_date)}</span></div>
              <div class="pm-overview-equipment"><strong>${pmOverviewEscape(item.equipment_name || "Department equipment")}</strong><span>${pmOverviewEscape(item.asset_code || "-")} · ${pmOverviewEscape(item.department || "No department")}</span></div>
              <div class="pm-overview-state"><b class="pm-overview-badge ${pmOverviewClass(item.status)}">${pmOverviewEscape(item.status || "Upcoming")}</b><small>PM status</small></div>
              <div class="pm-overview-response"><b class="pm-overview-response-badge ${pmOverviewClass(item.department_response)}">${pmOverviewEscape(item.department_response || "Pending")}</b><small>Department response</small>${item.department_response_note ? `<p>“${pmOverviewEscape(item.department_response_note)}”</p>` : ""}</div>
              <div class="pm-overview-actions">
                ${item.status !== "Completed" ? `<button type="button" onclick="openPMReschedule(${Number(item.id)}, '${pmOverviewEscape(item.scheduled_date)}')"><i data-lucide="calendar-clock"></i> Reschedule</button>` : ""}
                <a class="pm-overview-calendar-link" href="${pmOverviewGoogleCalendarUrl(item)}" target="_blank" rel="noopener noreferrer" aria-label="Add ${pmOverviewEscape(item.equipment_name || "PM visit")} to Google Calendar"><i data-lucide="calendar-plus"></i> Calendar</a>
              </div>
            </article>
          `).join("")}
        </div>
      </div>
    `;
    if (window.lucide) lucide.createIcons();
}

function pmOverviewGoogleCalendarUrl(item) {
    const startDate = String(item.scheduled_date || "").replaceAll("-", "");
    const parsedDate = new Date(`${item.scheduled_date}T00:00:00Z`);
    if (!startDate || Number.isNaN(parsedDate.getTime())) return "https://calendar.google.com/calendar/";
    parsedDate.setUTCDate(parsedDate.getUTCDate() + 1);
    const endDate = parsedDate.toISOString().slice(0, 10).replaceAll("-", "");
    const title = `Preventive Maintenance — ${item.equipment_name || item.asset_code || "Equipment"}`;
    const details = [
        `BioTrack PM schedule #${item.id}`,
        `Asset: ${item.asset_code || "—"}`,
        `Department: ${item.department || "—"}`,
        `Location: ${item.location || "—"}`,
        `Status: ${item.status || "Upcoming"}`,
        item.remarks ? `Remarks: ${item.remarks}` : "",
    ].filter(Boolean).join("\n");
    const params = new URLSearchParams({
        action: "TEMPLATE",
        text: title,
        dates: `${startDate}/${endDate}`,
        details,
        location: item.location || "",
    });
    return `https://calendar.google.com/calendar/u/0/r/eventedit?${params.toString()}`;
}

function pmOverviewDay(value) {
    const date = new Date(`${value}T00:00:00`);
    return Number.isNaN(date.getTime()) ? "—" : String(date.getDate()).padStart(2, "0");
}
function pmOverviewMonth(value) {
    const date = new Date(`${value}T00:00:00`);
    return Number.isNaN(date.getTime()) ? "" : new Intl.DateTimeFormat(undefined, { month: "short" }).format(date);
}
function pmOverviewClass(value) {
    return String(value || "pending").toLowerCase().replaceAll(/[^a-z0-9]+/g, "-");
}
function pmOverviewEscape(value) {
    return String(value ?? "").replaceAll("&", "&amp;").replaceAll("<", "&lt;").replaceAll(">", "&gt;").replaceAll('"', "&quot;").replaceAll("'", "&#39;");
}

function openPMReschedule(scheduleId, currentDate) {
    document.getElementById("pmRescheduleOverlay")?.remove();
    const overlay = document.createElement("div");
    overlay.id = "pmRescheduleOverlay";
    overlay.className = "pm-reschedule-overlay";
    overlay.innerHTML = `
      <section class="pm-reschedule-dialog" role="dialog" aria-modal="true" aria-labelledby="pmRescheduleTitle">
        <div><span><i data-lucide="calendar-clock"></i></span><div><h3 id="pmRescheduleTitle">Reschedule PM visit</h3><p>The department will be asked to confirm the new date.</p></div></div>
        <label>New date<input id="pmRescheduleDate" type="date" min="${new Date().toISOString().slice(0, 10)}" value="${pmOverviewEscape(currentDate)}"></label>
        <label>Reason<textarea id="pmRescheduleReason" maxlength="1000" placeholder="Why is this PM visit being moved?"></textarea></label>
        <footer><button type="button" class="secondary" onclick="closePMReschedule()">Cancel</button><button type="button" class="primary" onclick="submitPMReschedule(${Number(scheduleId)})">Save new date</button></footer>
      </section>`;
    document.body.appendChild(overlay);
    if (window.lucide) lucide.createIcons();
}

function closePMReschedule() {
    document.getElementById("pmRescheduleOverlay")?.remove();
}

async function submitPMReschedule(scheduleId) {
    const scheduledDate = document.getElementById("pmRescheduleDate")?.value;
    const reason = document.getElementById("pmRescheduleReason")?.value.trim() || "";
    if (!scheduledDate || reason.length < 3) {
        BioTrackToast.warning("Add the new date and reason", "A short reason helps the department coordinate availability.");
        return;
    }
    const button = document.querySelector(".pm-reschedule-dialog .primary");
    try {
        button.disabled = true;
        const response = await fetch(`/api/pm/${scheduleId}/reschedule`, {
            method: "PATCH",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ scheduled_date: scheduledDate, reason }),
        });
        const result = await response.json();
        if (!response.ok) throw new Error(result.detail || "Unable to reschedule this PM visit.");
        closePMReschedule();
        BioTrackToast.success("PM visit rescheduled", "The department confirmation was reset for the new date.");
        await loadEngineeringPMSchedules();
    } catch (error) {
        BioTrackToast.error("Reschedule failed", error.message);
    } finally {
        if (button?.isConnected) button.disabled = false;
    }
}

window.openPMReschedule = openPMReschedule;
window.closePMReschedule = closePMReschedule;
window.submitPMReschedule = submitPMReschedule;
