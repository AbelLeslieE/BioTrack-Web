/* ==========================================================
   BIOTRACK ENGINEER DASHBOARD
   engineerDashboard.js
========================================================== */
/* ==========================================================
   RENDER ENGINEER DASHBOARD
========================================================== */
function renderEngineerDashboard() {

    if (engineerRefreshTimer) {

        clearInterval(engineerRefreshTimer);

    }

    const pageContent = document.getElementById("page-content");

    pageContent.innerHTML = engineerDashboardView();

    if (window.lucide) {

        lucide.createIcons();

    }

    startEngineerDashboard();

}

function renderElectricalDashboard() {

    renderEngineerDashboard();

}

function renderITDashboard() {

    renderEngineerDashboard();

}
/* ==========================================================
   INITIALIZE
========================================================== */

async function initializeEngineerDashboard() {

    initializeEngineerButtons();

    await refreshWaitingCallDispatch();

    await loadEngineerDashboard();

    startEngineerAutoRefresh();

}

async function refreshWaitingCallDispatch() {
    try {
        await fetch("/api/engineer/dispatch-waiting", { method: "POST" });
    } catch (error) {
        console.error("Automatic dispatch refresh failed", error);
    }
}

/* ==========================================================
   DASHBOARD LOADER
========================================================== */

async function loadEngineerDashboard() {

    try {

        const response = await fetch("/api/engineer/dashboard");

        if (!response.ok) {

            throw new Error("Failed to load engineer dashboard.");

        }

        const data = await response.json();

        updateEngineerKPIs(data);

        renderEngineerAvailability(data.availability);

        renderAssignedCalls(data.assigned || []);

        renderEquipmentStatus(data);

        renderActivityFeed(Array.isArray(data.activity) ? data.activity : []);

    }

    catch (error) {

        console.error(error);

    }

}

function renderEngineerAvailability(availability) {
    const panel = document.getElementById("engineerAvailability");
    const status = document.getElementById("engineerAvailabilityStatus");
    const detail = document.getElementById("engineerAvailabilityDetail");
    const button = document.getElementById("engineerAvailabilityButton");
    if (!panel || !status || !detail || !button || !availability) return;
    panel.className = `engineer-availability is-${String(availability.status || "available").toLowerCase().replace(/\s+/g, "-")}`;
    status.textContent = availability.status || "Available";
    const capacity = Number(availability.capacity || 1);
    const active = Number(availability.active_calls || 0);
    detail.textContent = availability.absent_today
        ? `${availability.absence_type || "Absence"} · no new calls during this period.`
        : `${active} of ${capacity} active call${capacity === 1 ? "" : "s"}; ${Math.max(0, capacity - active)} slot${capacity - active === 1 ? "" : "s"} available.`;
    button.disabled = false;
    button.dataset.absent = availability.absent_today ? "true" : "false";
    button.dataset.from = availability.unavailable_from || "";
    button.dataset.until = availability.unavailable_until || "";
    button.dataset.type = availability.absence_type || "Annual leave";
    button.dataset.note = availability.note || "";
    button.textContent = availability.absent_today ? "Manage absence" : "Manage";
}

function engineerLocalDateTime(value) {
    if (value) return String(value).slice(0, 16);
    const date = new Date();
    date.setMinutes(Math.ceil(date.getMinutes() / 15) * 15, 0, 0);
    return new Date(date.getTime() - date.getTimezoneOffset() * 60000).toISOString().slice(0, 16);
}

function openEngineerAvailabilityDialog() {
    const button = document.getElementById("engineerAvailabilityButton");
    if (!button || button.disabled) return;
    closeEngineerAvailabilityDialog();
    const start = engineerLocalDateTime(button.dataset.from);
    const defaultEnd = new Date(new Date(start).getTime() + 4 * 60 * 60 * 1000);
    const end = button.dataset.until || new Date(defaultEnd.getTime() - defaultEnd.getTimezoneOffset() * 60000).toISOString().slice(0, 16);
    const modal = document.createElement("div");
    modal.id = "engineerAvailabilityDialog";
    modal.className = "engineer-absence-backdrop";
    modal.innerHTML = `<section class="engineer-absence-dialog" role="dialog" aria-modal="true" aria-labelledby="engineerAbsenceTitle">
        <header><span><i data-lucide="calendar-off"></i></span><div><small>Automatic dispatch</small><h2 id="engineerAbsenceTitle">Plan an absence period</h2><p>Calls will only be assigned outside this period and within your capacity.</p></div><button type="button" onclick="closeEngineerAvailabilityDialog()" aria-label="Close"><i data-lucide="x"></i></button></header>
        <form onsubmit="saveEngineerAbsence(event)"><div class="engineer-absence-grid">
            <label><span>Absence type</span><select name="absence_type"><option>Half-day</option><option>Annual leave</option><option>Training</option><option>Emergency leave</option><option>Other</option></select></label>
            <label><span>From</span><input name="unavailable_from" type="datetime-local" value="${start}" required></label>
            <label><span>Until</span><input name="unavailable_until" type="datetime-local" value="${String(end).slice(0, 16)}" required></label>
            <label class="is-wide"><span>Note</span><textarea name="note" maxlength="300" placeholder="Optional handover or availability note">${escapeHTML(button.dataset.note || "")}</textarea></label>
            <p id="engineerAbsenceError" class="engineer-absence-error"></p>
        </div><footer>${button.dataset.absent === "true" ? '<button class="is-available" type="button" onclick="restoreEngineerAvailability()">Available now</button>' : ""}<button type="button" onclick="closeEngineerAvailabilityDialog()">Cancel</button><button class="is-primary" type="submit"><i data-lucide="check"></i> Save period</button></footer></form>
    </section>`;
    document.body.appendChild(modal);
    modal.querySelector('[name="absence_type"]').value = button.dataset.type || "Annual leave";
    window.lucide?.createIcons();
}

function closeEngineerAvailabilityDialog() {
    document.getElementById("engineerAvailabilityDialog")?.remove();
}

async function updateEngineerAvailability(payload) {
    const response = await fetch("/api/engineer/availability", {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
    });
    const result = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(result.detail || "Unable to update availability.");
    closeEngineerAvailabilityDialog();
    renderEngineerAvailability(result);
    const moved = Array.isArray(result.released_calls) ? result.released_calls.length : 0;
    BioTrackToast.success("Availability updated", moved ? `${moved} unstarted call${moved === 1 ? " was" : "s were"} safely returned to dispatch.` : "Your dispatch availability is up to date.");
    await loadEngineerDashboard();
}

async function saveEngineerAbsence(event) {
    event.preventDefault();
    const form = event.currentTarget;
    const submit = form.querySelector('[type="submit"]');
    const error = document.getElementById("engineerAbsenceError");
    try {
        submit.disabled = true;
        error.textContent = "";
        const data = new FormData(form);
        await updateEngineerAvailability({
            available: false,
            absence_type: data.get("absence_type"),
            unavailable_from: data.get("unavailable_from"),
            unavailable_until: data.get("unavailable_until"),
            note: data.get("note") || "",
        });
    } catch (exception) {
        error.textContent = exception.message;
        submit.disabled = false;
    }
}

async function restoreEngineerAvailability() {
    const error = document.getElementById("engineerAbsenceError");
    try {
        await updateEngineerAvailability({ available: true });
    } catch (exception) {
        if (error) error.textContent = exception.message;
    }
}

/* ==========================================================
   KPI CARDS
========================================================== */

function updateEngineerKPIs(data) {

    setEngineerValue(
        "assignedCalls",
        data.assigned_calls
    );

    setEngineerValue(
        "progressCalls",
        data.in_progress
    );

    setEngineerValue(
        "criticalCalls",
        data.critical_calls
    );

    setEngineerValue(
        "completedCalls",
        data.completed_today
    );

}

function setEngineerValue(id, value) {

    const element = document.getElementById(id);

    if (element) {

        element.textContent = value ?? 0;

    }

}

/* ==========================================================
   BUTTONS
========================================================== */

function initializeEngineerButtons() {

    document

        .querySelectorAll(".quick-actions button")

        .forEach(button => {

            button.addEventListener(

                "click",

                createEngineerRipple

            );

        });

}

/* ==========================================================
   RIPPLE EFFECT
========================================================== */

function createEngineerRipple(event) {

    const button = event.currentTarget;

    const ripple = document.createElement("span");

    const size = Math.max(

        button.clientWidth,

        button.clientHeight

    );

    const rect = button.getBoundingClientRect();

    ripple.className = "reports-ripple";

    ripple.style.width = size + "px";

    ripple.style.height = size + "px";

    ripple.style.left =

        event.clientX -

        rect.left -

        size / 2 +

        "px";

    ripple.style.top =

        event.clientY -

        rect.top -

        size / 2 +

        "px";

    button.appendChild(ripple);

    setTimeout(() => {

        ripple.remove();

    }, 600);

}

/* ==========================================================
   AUTO REFRESH
========================================================== */

let engineerRefreshTimer = null;

function startEngineerAutoRefresh() {

    if (engineerRefreshTimer) {

        clearInterval(engineerRefreshTimer);

    }

    engineerRefreshTimer = setInterval(

        loadEngineerDashboard,

        10000

    );

}
/* ==========================================================
   ASSIGNED CALLS
========================================================== */

function renderAssignedCalls(calls) {

    const container =
        document.getElementById("assignedList");

    if (!container) return;

    container.innerHTML = "";

    if (calls.length === 0) {

        container.innerHTML = `

            <div class="loading-card">

                No maintenance calls assigned.

            </div>

        `;

        return;

    }

    calls.forEach(call => {

        container.innerHTML += `

            <div class="call-card ${engineerClassToken(call.priority)}">

                <div class="call-header">

                    <div>

                        <h3>${escapeHTML(call.ticket)}</h3>

                        <small>${escapeHTML(call.department)}</small>

                    </div>

                    <span class="priority ${engineerClassToken(call.priority)}">

                        ${escapeHTML(call.priority)}

                    </span>

                </div>

                <div class="call-grid">

                    <div>

                        <label>Equipment</label>

                        <strong>${escapeHTML(call.equipment)}</strong>

                    </div>

                    <div>

                        <label>Equipment ID</label>

                        <strong>${escapeHTML(call.equipment_id)}</strong>

                    </div>

                    <div>

                        <label>Status</label>

                        <strong>${escapeHTML(call.status)}</strong>

                    </div>

                    <div>

                        <label>Reported</label>

                        <strong>${escapeHTML(call.reported_time)}</strong>

                    </div>

                </div>

                <p class="call-description">
                    <strong>${escapeHTML(call.issue || "Maintenance issue")}:</strong>
                    ${escapeHTML(call.description || "No description provided.")}
                </p>

                <div class="call-actions">

                    <button
                        class="primary-btn"
                        onclick="openEngineerTicket(${Number(call.id)})">

                        Open Ticket

                    </button>

                </div>

            </div>

        `;

    });

    if (window.lucide) {

        lucide.createIcons();

    }

}

function engineerClassToken(value) {
    return String(value || "normal").toLowerCase().replaceAll(/[^a-z0-9]+/g, "-");
}

/* ==========================================================
   EQUIPMENT STATUS
========================================================== */

function renderEquipmentStatus(data) {

    setEngineerValue(

        "onlineEquipment",

        data.online_equipment

    );

    setEngineerValue(

        "offlineEquipment",

        data.offline_equipment

    );

    setEngineerValue(

        "pmDueToday",

        data.pm_due_today

    );

}

/* ==========================================================
   ACTIVITY FEED
========================================================== */

function renderActivityFeed(activity) {

    const feed =
        document.getElementById("activityFeed");

    if (!feed) return;

    feed.innerHTML = "";

    if (!activity || activity.length === 0) {

        feed.innerHTML = `

            <p>No activity available.</p>

        `;

        return;

    }

    activity.forEach(item => {

        feed.innerHTML += `

            <div class="activity-item">

                <strong>${escapeHTML(item.title)}</strong>

                <small>${escapeHTML(item.time)}</small>

            </div>

        `;

    });

}

/* ==========================================================
   OPEN TICKET
========================================================== */

function openEngineerTicket(id) {

    localStorage.setItem(

        "selectedTicket",

        id

    );

    navigate("ticket");

}

function navigateToEngineerHome() {

    navigate(
        (localStorage.getItem("role") || "").toLowerCase() === "electrical"
            ? "electricalDashboard"
            : (localStorage.getItem("role") || "").toLowerCase() === "it"
                ? "itDashboard"
                : "engineerDashboard"
    );

}

/* ==========================================================
   MODULE STARTUP
========================================================== */

async function startEngineerDashboard() {

    await initializeEngineerDashboard();

}

window.startEngineerDashboard =
    startEngineerDashboard;
window.renderElectricalDashboard = renderElectricalDashboard;
window.renderITDashboard = renderITDashboard;
window.navigateToEngineerHome = navigateToEngineerHome;
window.toggleEngineerAbsence = toggleEngineerAbsence;
