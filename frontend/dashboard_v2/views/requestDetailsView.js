// ==========================================
// REQUEST DETAILS PAGE
// ==========================================

async function renderRequestDetails() {

    pageContent.innerHTML = `

    <div class="request-details-page">

        <!-- ==========================================
             PAGE HEADER
        =========================================== -->

        <div class="request-details-header">

            <button
                class="request-back-btn"
                onclick="navigate('myRequests')">

                <i data-lucide="arrow-left"></i>
                Back to My Requests

            </button>

            <div class="request-header-content">

                <div>

                    <h1 id="requestTicketNumber">
                        Ticket #--------
                    </h1>

                    <p>
                        View the complete progress of your maintenance request.
                    </p>

                </div>

                <span
                    id="requestStatusBadge"
                    class="status-badge">

                    Loading...

                </span>

            </div>

        </div>


        <!-- ==========================================
             INFORMATION GRID
        =========================================== -->

        <div class="request-info-grid">

            <!-- Equipment Information -->

            <div class="request-card">

                <div class="card-title">

                    <i data-lucide="monitor"></i>

                    <h3>Equipment Information</h3>

                </div>

                <div class="info-list">

                    <div class="info-row">
                        <span>Equipment</span>
                        <strong id="equipmentName">-</strong>
                    </div>

                    <div class="info-row">
                        <span>Equipment ID</span>
                        <strong id="equipmentId">-</strong>
                    </div>

                    <div class="info-row">
                        <span>Department</span>
                        <strong id="departmentName">-</strong>
                    </div>

                    <div class="info-row">
                        <span>Priority</span>
                        <strong id="priorityLevel">-</strong>
                    </div>

                    <div class="info-row">
                        <span>Reported</span>
                        <strong id="reportedDate">-</strong>
                    </div>

                </div>

            </div>


            <!-- Assigned Engineer -->

            <div class="request-card">

                <div class="card-title">

                    <i data-lucide="user-round"></i>

                    <h3>Assigned Engineer</h3>

                </div>

                <div class="engineer-profile">

                    <div class="engineer-avatar">

                        <i data-lucide="user"></i>

                    </div>

                    <div>

                        <h4 id="engineerName">
                            Not Assigned
                        </h4>

                        <p id="engineerRole">
                            Biomedical Engineer
                        </p>

                    </div>

                </div>

            </div>

        </div>


        <!-- ==========================================
             TIMELINE
        =========================================== -->

        <div class="request-card">

            <div class="card-title">

                <i data-lucide="history"></i>

                <h3>Maintenance Timeline</h3>

            </div>

            <div
                id="timelineContainer"
                class="timeline-container">

                Loading timeline...

            </div>

        </div>


        <!-- ==========================================
             ENGINEER NOTES
        =========================================== -->

        <div class="request-card">

            <div class="card-title">

                <i data-lucide="clipboard-pen"></i>

                <h3>Engineer Notes</h3>

            </div>

            <div
                id="engineerNotes"
                class="notes-box">

                No notes available.

            </div>

        </div>


        <!-- ==========================================
             WORK PERFORMED
        =========================================== -->

        <div class="request-card">

            <div class="card-title">

                <i data-lucide="wrench"></i>

                <h3>Work Performed</h3>

            </div>

            <div
                id="workPerformed"
                class="notes-box">

                No work recorded.

            </div>

        </div>


        <!-- ==========================================
             SPARE PARTS
        =========================================== -->

        <div class="request-card">

            <div class="card-title">

                <i data-lucide="package"></i>

                <h3>Spare Parts Used</h3>

            </div>

            <table class="spare-table">

                <thead>

                    <tr>

                        <th>Part Name</th>

                        <th>Quantity</th>

                    </tr>

                </thead>

                <tbody id="sparePartsBody">

                    <tr>

                        <td colspan="2">

                            No spare parts used.

                        </td>

                    </tr>

                </tbody>

            </table>

        </div>


        <!-- ==========================================
             RESOLUTION
        =========================================== -->

        <div class="request-card">

            <div class="card-title">

                <i data-lucide="badge-check"></i>

                <h3>Resolution</h3>

            </div>

            <div
                id="resolutionText"
                class="notes-box">

                Awaiting completion...

            </div>

        </div>

        <div id="repairVerificationCard" class="request-card repair-verification-card" hidden>
            <div class="card-title">
                <i data-lucide="shield-check"></i>
                <h3>Verify the Repair</h3>
            </div>
            <p>Please confirm whether the equipment is now working correctly. If it is not resolved, BioTrack will automatically reopen the call for the maintenance team.</p>
            <textarea id="repairVerificationNote" maxlength="2000" placeholder="Add a short verification note (required when reopening)"></textarea>
            <fieldset class="repair-satisfaction"><legend>Optional service rating</legend><p>If you rate the repair, complete all three scores.</p><div><label>Response time<select id="satisfactionResponse"><option value="">Not rated</option><option value="1">1 — Poor</option><option value="2">2</option><option value="3">3 — Good</option><option value="4">4</option><option value="5">5 — Excellent</option></select></label><label>Repair quality<select id="satisfactionQuality"><option value="">Not rated</option><option value="1">1 — Poor</option><option value="2">2</option><option value="3">3 — Good</option><option value="4">4</option><option value="5">5 — Excellent</option></select></label><label>Communication<select id="satisfactionCommunication"><option value="">Not rated</option><option value="1">1 — Poor</option><option value="2">2</option><option value="3">3 — Good</option><option value="4">4</option><option value="5">5 — Excellent</option></select></label></div><input id="satisfactionComment" maxlength="1000" placeholder="Optional feedback for the maintenance team"></fieldset>
            <div class="repair-verification-actions">
                <button type="button" class="is-reopen" onclick="submitRepairVerification(false)"><i data-lucide="rotate-ccw"></i> Issue remains — reopen</button>
                <button type="button" class="is-verified" onclick="submitRepairVerification(true)"><i data-lucide="circle-check-big"></i> Working — close call</button>
            </div>
        </div>

    </div>

    `;

await initializeRequestDetails();

if (window.lucide) {
    lucide.createIcons();
}
}
