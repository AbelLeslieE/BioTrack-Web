// ==========================================
// CURRENT REQUEST
// ==========================================

let currentRequestTicket = null;


// ==========================================
// INITIALIZE PAGE
// ==========================================

async function initializeRequestDetails() {

    currentRequestTicket =
        localStorage.getItem("selectedRequest");

    if (!currentRequestTicket) {

        navigate("myRequests");

        return;

    }

    await loadRequestDetails();

}


// ==========================================
// LOAD REQUEST DETAILS
// ==========================================

async function loadRequestDetails() {

    try {

        const response = await fetch(

            `/api/user/request-details/${encodeURIComponent(currentRequestTicket)}`,

            {

                cache: "no-store"

            }

        );

        if (!response.ok) {

            const result = await response.json().catch(() => ({}));

            throw new Error(

                result.detail || "Unable to load request."

            );

        }

        const request = await response.json();

        populateRequestDetails(request);

    }

    catch (error) {

        console.error(error);

        const title =
            document.getElementById("requestTicketNumber");

        const badge =
            document.getElementById("requestStatusBadge");

        if (title) {

            title.textContent = "Unable to load this request";

        }

        if (badge) {

            badge.textContent = "Unavailable";

            badge.className = "status-badge closed";

        }

        showSuccess({

            title: "Unable to Load Request",

            message: error.message

        });

    }

}


// ==========================================
// POPULATE PAGE
// ==========================================

function populateRequestDetails(request) {

    document.getElementById("requestTicketNumber").textContent =
        `Ticket #${request.ticket}`;

    const badge =
        document.getElementById("requestStatusBadge");

    badge.textContent =
        request.status;

    badge.className =
        `status-badge ${request.status.toLowerCase().replaceAll(" ","-")}`;

    document.getElementById("equipmentName").textContent =
        request.equipment;

    document.getElementById("equipmentId").textContent =
        request.equipment_id;

    document.getElementById("departmentName").textContent =
        request.department;

    document.getElementById("priorityLevel").textContent =
        request.priority;

    document.getElementById("reportedDate").textContent =
        formatDateTime(request.received);

    const engineerName = document.getElementById("engineerName");
    if (engineerName) engineerName.textContent = request.assigned_to_name || "Not assigned";
    const engineerRole = document.getElementById("engineerRole");
    if (engineerRole) engineerRole.textContent = `${request.service_team || "Biomedical"} maintenance`;

    document.getElementById("engineerNotes").textContent =
        request.notes || "No engineer notes available.";

    document.getElementById("workPerformed").textContent =
        request.work_done || "No work has been recorded.";

    document.getElementById("resolutionText").textContent =

        ["Awaiting Verification", "Completed", "Closed"].includes(request.status)

        ? "Maintenance completed successfully."

        : "Maintenance is still in progress.";

    buildTimeline(request);

    buildSpareParts(request);

    const verificationCard = document.getElementById("repairVerificationCard");
    if (verificationCard) verificationCard.hidden = request.status !== "Awaiting Verification";

}


// ==========================================
// BUILD TIMELINE
// ==========================================

function buildTimeline(request) {

    const timeline =
        document.getElementById("timelineContainer");

    const events = Array.isArray(request.timeline) ? request.timeline : [];
    timeline.innerHTML = events.length ? events.map(event => `
        <div class="timeline-item">
            <div class="timeline-dot ${event.type === "repair_verified" ? "success" : event.type === "repair_reopened" ? "warning" : "active"}"></div>
            <div>
                <strong>${escapeHTML(event.label || "Maintenance update")}</strong>
                <p>${formatDateTime(event.occurred_at)}${event.actor ? ` · ${escapeHTML(event.actor)}` : ""}</p>
                ${event.note ? `<small>${escapeHTML(event.note)}</small>` : ""}
            </div>
        </div>
    `).join("") : "<p>No timeline events are available yet.</p>";

}


// ==========================================
// BUILD SPARE PARTS
// ==========================================

function buildSpareParts(request) {

    const tbody =
        document.getElementById("sparePartsBody");

    tbody.innerHTML = "";

    if (!request.spare_parts) {

        tbody.innerHTML = `

            <tr>

                <td colspan="2">

                    No spare parts used.

                </td>

            </tr>

        `;

        return;

    }

    request.spare_parts
        .split(",")

        .forEach(part => {

            tbody.innerHTML += `

                <tr>

                    <td>${escapeHTML(part.trim())}</td>

                    <td>1</td>

                </tr>

            `;

        });

}


// ==========================================
// GLOBAL
// ==========================================

window.initializeRequestDetails =
    initializeRequestDetails;

async function submitRepairVerification(resolved) {
    const note = document.getElementById("repairVerificationNote")?.value.trim() || "";
    const scores = ["satisfactionResponse", "satisfactionQuality", "satisfactionCommunication"].map(id => document.getElementById(id)?.value || "");
    if (!resolved && !note) {
        BioTrackToast.warning("Tell the maintenance team what remains unresolved", "Add a short note before reopening this repair.");
        return;
    }
    if (resolved && scores.some(Boolean) && !scores.every(Boolean)) { BioTrackToast.warning("Complete all three ratings", "Response time, repair quality and communication must be rated together."); return; }
    const buttons = document.querySelectorAll(".repair-verification-actions button");
    buttons.forEach(button => button.disabled = true);
    try {
        const response = await fetch(`/api/user/request-details/${encodeURIComponent(currentRequestTicket)}/verification`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ resolved, note, response_time_score: scores[0] ? Number(scores[0]) : null, repair_quality_score: scores[1] ? Number(scores[1]) : null, communication_score: scores[2] ? Number(scores[2]) : null, satisfaction_comment: document.getElementById("satisfactionComment")?.value.trim() || "" }),
        });
        const result = await response.json();
        if (!response.ok) throw new Error(result.detail || "Unable to verify this repair.");
        BioTrackToast.success(resolved ? "Repair verified" : "Repair reopened", result.message);
        populateRequestDetails(result.request);
        if (window.lucide) lucide.createIcons();
    } catch (error) {
        BioTrackToast.error("Verification failed", error.message);
    } finally {
        buttons.forEach(button => button.disabled = false);
    }
}

window.submitRepairVerification = submitRepairVerification;
