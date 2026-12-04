let hodDashboardRefreshTimer = null;

function hodPortalIdentity() {
    const role = String(localStorage.getItem("role") || "").toLowerCase();
    if (role === "electricalhod") return { team: "Electrical", icon: "plug-zap", tone: "electrical" };
    if (role === "ithod") return { team: "IT", icon: "server-cog", tone: "it" };
    return { team: "Biomedical", icon: "heart-pulse", tone: "biomedical" };
}

function renderHODDashboard() {
    const identity = hodPortalIdentity();
    if (hodDashboardRefreshTimer) clearInterval(hodDashboardRefreshTimer);
    pageContent.innerHTML = `<section class="hod-dashboard is-${identity.tone}"><header class="hod-hero"><div><span class="hod-eyebrow"><i data-lucide="shield-check"></i>${identity.team} engineering leadership</span><h1>${identity.team} HOD Portal</h1><p>Supervise your engineering team, respond to overdue maintenance calls and prevent unresolved work from escalating to the administrator.</p></div><button id="hodRefreshButton" type="button"><i data-lucide="refresh-cw"></i>Refresh</button></header><section class="hod-kpis"><article><span><i data-lucide="activity"></i></span><div><small>Active calls</small><strong id="hodActiveCalls">0</strong></div></article><article><span><i data-lucide="user-x"></i></span><div><small>Unassigned</small><strong id="hodUnassignedCalls">0</strong></div></article><article><span><i data-lucide="siren"></i></span><div><small>Critical calls</small><strong id="hodCriticalCalls">0</strong></div></article><article class="is-warning"><span><i data-lucide="shield-alert"></i></span><div><small>HOD action</small><strong id="hodEscalations">0</strong></div></article><article class="is-critical"><span><i data-lucide="arrow-up-circle"></i></span><div><small>At administrator</small><strong id="hodAdminEscalations">0</strong></div></article></section><section class="hod-grid"><div class="hod-panel"><header><div><span>Escalation queue</span><h2>Calls requiring leadership action</h2></div><button type="button" onclick="navigate('callManagement')">Open all calls <i data-lucide="arrow-right"></i></button></header><div id="hodEscalationList" class="hod-escalation-list"><p>Loading escalated calls…</p></div></div><aside class="hod-panel"><header><div><span>Team capacity</span><h2>${identity.team} engineers</h2></div></header><div id="hodEngineerList" class="hod-engineer-list"><p>Loading team availability…</p></div></aside></section></section>`;
    document.getElementById("hodRefreshButton")?.addEventListener("click", loadHODDashboard);
    window.lucide?.createIcons();
    loadHODDashboard();
    hodDashboardRefreshTimer = setInterval(() => { if (document.getElementById("hodEscalationList")) loadHODDashboard(true); else clearInterval(hodDashboardRefreshTimer); }, 30000);
}

async function loadHODDashboard(silent = false) {
    const button = document.getElementById("hodRefreshButton");
    if (button) button.disabled = true;
    try {
        const response = await fetch("/api/engineer/hod-dashboard", { cache: "no-store" });
        const data = await response.json().catch(() => ({}));
        if (!response.ok) throw new Error(data.detail || "Unable to load the HOD portal.");
        const values = { hodActiveCalls: data.active_calls, hodUnassignedCalls: data.unassigned_calls, hodCriticalCalls: data.critical_calls, hodEscalations: data.hod_escalations, hodAdminEscalations: data.admin_escalations };
        Object.entries(values).forEach(([id, value]) => { const element = document.getElementById(id); if (element) element.textContent = Number(value || 0); });
        renderHODEscalations(data.escalated_calls || []);
        renderHODEngineers(data.engineers || []);
    } catch (error) {
        if (!silent) BioTrackToast.error("HOD portal unavailable", error.message);
        const list = document.getElementById("hodEscalationList");
        if (list) list.innerHTML = `<p class="hod-empty">${escapeHTML(error.message)}</p>`;
    } finally { if (button) button.disabled = false; }
}

function renderHODEscalations(calls) {
    const container = document.getElementById("hodEscalationList");
    if (!container) return;
    container.innerHTML = calls.length ? calls.map(call => `<article class="${Number(call.escalation_level) >= 2 ? "is-admin" : "is-hod"}"><div class="hod-call-icon"><i data-lucide="${Number(call.escalation_level) >= 2 ? "arrow-up-circle" : "shield-alert"}"></i></div><div class="hod-call-copy"><header><strong>${escapeHTML(call.ticket || "Maintenance call")}</strong><span>${Number(call.escalation_level) >= 2 ? "Administrator escalated" : "HOD action required"}</span></header><h3>${escapeHTML(call.equipment || "Equipment")}</h3><p>${escapeHTML(call.department || "No department")} · ${escapeHTML(call.location || "No location")} · Assigned to ${escapeHTML(call.assigned_to_name || "Unassigned")}</p><small>${escapeHTML(call.priority || "Normal")} priority · ${escapeHTML(call.status || "Open")}${call.hod_acknowledged_at ? ` · acknowledged by ${escapeHTML(call.hod_acknowledged_by || "HOD")}` : ""}</small></div><div class="hod-call-actions">${Number(call.escalation_level) === 1 ? `<button type="button" onclick="openHODAcknowledge(${Number(call.id)}, '${escapeHTML(call.ticket || "call")}')"><i data-lucide="check-check"></i>Acknowledge</button>` : ""}<button type="button" onclick="openTicket(${Number(call.id)})"><i data-lucide="user-round-cog"></i>Review & assign</button></div></article>`).join("") : '<div class="hod-empty"><i data-lucide="circle-check-big"></i><strong>No leadership escalations</strong><p>All maintenance calls are currently within their response windows.</p></div>';
    window.lucide?.createIcons();
}

function renderHODEngineers(engineers) {
    const container = document.getElementById("hodEngineerList");
    if (!container) return;
    container.innerHTML = engineers.length ? engineers.map(engineer => { const active = Number(engineer.active_calls || 0), capacity = Math.max(1, Number(engineer.capacity || 1)); return `<article><span class="is-${String(engineer.status || "available").toLowerCase().replaceAll(" ", "-")}"><i data-lucide="user-round"></i></span><div><strong>${escapeHTML(engineer.name)}</strong><small>${escapeHTML(engineer.status)} · ${active}/${capacity} active calls</small><i><b style="width:${Math.min(100, active / capacity * 100)}%"></b></i></div></article>`; }).join("") : '<p class="hod-empty">No active engineers are configured for this team.</p>';
    window.lucide?.createIcons();
}

function openHODAcknowledge(ticketId, ticketNumber) {
    document.getElementById("hodAcknowledgeDialog")?.remove();
    const modal = document.createElement("div");
    modal.id = "hodAcknowledgeDialog";
    modal.className = "hod-modal-backdrop";
    modal.innerHTML = `<section class="hod-modal" role="dialog" aria-modal="true"><header><span><i data-lucide="shield-check"></i></span><div><h2>Acknowledge escalation</h2><p>${escapeHTML(ticketNumber)} will remain under HOD supervision until an engineer accepts it.</p></div></header><form><label><span>Action note *</span><textarea minlength="3" maxlength="500" required placeholder="Engineer contacted, reassignment planned, vendor support arranged…"></textarea></label><p class="hod-modal-error"></p><footer><button type="button" class="is-secondary">Cancel</button><button type="submit">Acknowledge</button></footer></form></section>`;
    document.body.appendChild(modal);
    modal.querySelector(".is-secondary").addEventListener("click", () => modal.remove());
    modal.querySelector("form").addEventListener("submit", event => submitHODAcknowledge(event, ticketId, modal));
    window.lucide?.createIcons(); modal.querySelector("textarea").focus();
}

async function submitHODAcknowledge(event, ticketId, modal) {
    event.preventDefault();
    const form = event.currentTarget, button = form.querySelector('[type="submit"]'), note = form.querySelector("textarea").value.trim();
    try {
        button.disabled = true;
        const response = await fetch(`/api/engineer/ticket/${ticketId}/hod-acknowledge`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ note }) });
        const result = await response.json().catch(() => ({}));
        if (!response.ok) throw new Error(result.detail || "Unable to acknowledge this escalation.");
        modal.remove(); BioTrackToast.success("Escalation acknowledged", "The action and response window were recorded."); await loadHODDashboard();
    } catch (error) { form.querySelector(".hod-modal-error").textContent = error.message; button.disabled = false; }
}

window.renderHODDashboard = renderHODDashboard;
window.openHODAcknowledge = openHODAcknowledge;
