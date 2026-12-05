(function () {
    "use strict";

    let gatePasses = [];
    const role = () => String(localStorage.getItem("role") || "").toLowerCase();
    const canCreate = () => ["user", "admin", "manager"].includes(role());
    const canBiomedicalReview = () => ["bme", "engineer"].includes(role());
    const canHODApprove = () => role() === "biomedicalhod";
    const canRecordMovement = () => ["admin", "manager", "bme", "engineer", "biomedicalhod"].includes(role());
    const formatDate = value => value ? new Date(value).toLocaleString("en-IN", { dateStyle: "medium", timeStyle: "short" }) : "—";
    const reference = item => item.pass_number || item.request_number || "Gate-pass request";

    async function openQueue(assetId = null) {
        if (canCreate() && typeof assetsCache !== "undefined" && !assetsCache.length) {
            try {
                const response = await fetch("/api/assets/?limit=500", { cache: "no-store" });
                const result = await response.json().catch(() => []);
                if (response.ok && Array.isArray(result)) assetsCache = result;
            } catch (_) {}
        }
        document.getElementById("gatePassOverlay")?.remove();
        const overlay = document.createElement("div");
        overlay.id = "gatePassOverlay";
        overlay.className = "asset-management-overlay gate-pass-overlay";
        overlay.innerHTML = `<section class="asset-management-dialog gate-pass-dialog" role="dialog" aria-modal="true" aria-labelledby="gatePassTitle">
            <header><span><i data-lucide="door-open"></i></span><div><h2 id="gatePassTitle">Asset outward requests & gate passes</h2><p>Department request → Biomedical verification → Biomedical HOD approval → printed gate pass → exit and return.</p></div><button type="button" class="asset-management-close" aria-label="Close"><i data-lucide="x"></i></button></header>
            <div class="gate-pass-workflow" aria-label="Gate-pass workflow"><span><b>1</b>Department request</span><i data-lucide="chevron-right"></i><span><b>2</b>Biomedical review</span><i data-lucide="chevron-right"></i><span><b>3</b>HOD approval</span><i data-lucide="chevron-right"></i><span><b>4</b>Print & dispatch</span></div>
            <div class="gate-pass-toolbar">${canCreate() ? '<button id="createGatePassButton" type="button"><i data-lucide="plus"></i>Request outward movement</button>' : ""}<span>The final gate pass is generated only after Biomedical HOD approval.</span></div>
            <div id="gatePassCreatePanel" hidden></div><div id="gatePassList" class="gate-pass-list"><p>Loading gate-pass history…</p></div>
        </section>`;
        document.body.appendChild(overlay);
        document.body.classList.add("asset-management-dialog-open");
        overlay.querySelector(".asset-management-close").addEventListener("click", closeQueue);
        overlay.querySelector("#createGatePassButton")?.addEventListener("click", () => renderCreateForm(assetId));
        window.lucide?.createIcons();
        if (assetId && canCreate()) renderCreateForm(assetId);
        await loadPasses();
    }

    function closeQueue() {
        document.getElementById("gatePassOverlay")?.remove();
        document.getElementById("gatePassActionOverlay")?.remove();
        document.body.classList.remove("asset-management-dialog-open");
    }

    function renderCreateForm(assetId) {
        const panel = document.getElementById("gatePassCreatePanel");
        if (!panel || !canCreate()) return;
        panel.hidden = false;
        const availableAssets = typeof assetsCache !== "undefined" ? assetsCache : [];
        panel.innerHTML = `<form id="gatePassCreateForm" class="gate-pass-form"><div class="gate-pass-form-intro"><i data-lucide="building-2"></i><span><strong>Department outward request</strong><small>Enter where the equipment is going and why. Biomedical Engineering will verify the physical asset before HOD approval.</small></span></div><div class="gate-pass-form-grid">
            <label><span>Hospital asset *</span><select name="asset_id" required><option value="">Select an asset</option>${availableAssets.map(asset => `<option value="${Number(asset.id)}" ${Number(asset.id) === Number(assetId) ? "selected" : ""}>${escapeHTML(asset.asset_code)} — ${escapeHTML(asset.equipment_name)}</option>`).join("")}</select></label>
            <label><span>Movement type *</span><select name="pass_type"><option>Returnable</option><option>Non-returnable</option></select></label>
            <label class="gate-pass-wide"><span>Reason for taking the asset outside *</span><textarea name="purpose" minlength="3" maxlength="2000" required placeholder="External repair, calibration, manufacturer inspection, disposal…"></textarea></label>
            <label><span>Destination / service centre *</span><input name="destination" minlength="2" maxlength="300" required placeholder="Vendor, service centre and address"></label>
            <label><span>Recipient / contact</span><input name="recipient_name" maxlength="200" placeholder="Person receiving the asset"></label>
            <label><span>Carrier</span><input name="carrier_name" maxlength="200" placeholder="Employee, courier or vendor"></label>
            <label><span>Vehicle number</span><input name="vehicle_number" maxlength="100" placeholder="KL-00-AA-0000"></label>
            <label><span>Planned exit</span><input name="expected_exit_at" type="datetime-local"></label>
            <label id="gatePassReturnLabel"><span>Expected return *</span><input name="expected_return_at" type="datetime-local"></label>
        </div><p id="gatePassCreateError" class="gate-pass-error"></p><footer><button type="button" class="asset-dialog-secondary" id="cancelGatePassCreate">Cancel</button><button type="submit" class="asset-dialog-primary"><i data-lucide="send"></i>Send to Biomedical</button></footer></form>`;
        const form = panel.querySelector("form");
        const type = form.elements.pass_type;
        const syncReturn = () => { const input = form.elements.expected_return_at; const needed = type.value === "Returnable"; input.required = needed; panel.querySelector("#gatePassReturnLabel").hidden = !needed; };
        type.addEventListener("change", syncReturn); syncReturn();
        form.addEventListener("submit", createPass);
        panel.querySelector("#cancelGatePassCreate").addEventListener("click", () => { panel.hidden = true; panel.innerHTML = ""; });
        window.lucide?.createIcons();
    }

    async function createPass(event) {
        event.preventDefault();
        const form = event.currentTarget;
        const payload = Object.fromEntries(new FormData(form).entries());
        payload.asset_id = Number(payload.asset_id);
        ["expected_exit_at", "expected_return_at"].forEach(key => { if (!payload[key]) payload[key] = null; });
        const button = form.querySelector('[type="submit"]');
        try {
            button.disabled = true;
            const response = await fetch("/api/gate-passes/", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload) });
            const result = await response.json().catch(() => ({}));
            if (!response.ok) throw new Error(result.detail || "Unable to submit the outward request.");
            document.getElementById("gatePassCreatePanel").hidden = true;
            BioTrackToast.success("Request sent to Biomedical", `${result.gate_pass.request_number} is waiting for physical verification.`);
            await loadPasses();
        } catch (error) { document.getElementById("gatePassCreateError").textContent = error.message; }
        finally { button.disabled = false; }
    }

    async function loadPasses() {
        const list = document.getElementById("gatePassList");
        if (!list) return;
        try {
            const response = await fetch("/api/gate-passes/", { cache: "no-store" });
            const result = await response.json().catch(() => []);
            if (!response.ok) throw new Error(result.detail || "Unable to load gate-pass history.");
            gatePasses = Array.isArray(result) ? result : [];
            list.innerHTML = gatePasses.length ? gatePasses.map(renderPass).join("") : '<div class="gate-pass-empty"><i data-lucide="door-closed"></i><strong>No outward requests yet</strong><p>Department requests and completed gate-pass history will appear here.</p></div>';
            window.lucide?.createIcons();
        } catch (error) { list.innerHTML = `<p class="gate-pass-error">${escapeHTML(error.message)}</p>`; }
    }

    function renderPass(item) {
        const actions = [];
        if (["Biomedical Review", "Pending Approval"].includes(item.status) && canBiomedicalReview()) {
            actions.push(`<button onclick="GatePass.action(${item.id},'biomedical-forward')"><i data-lucide="send"></i>Verify & send to HOD</button><button class="is-danger" onclick="GatePass.action(${item.id},'biomedical-reject')"><i data-lucide="x-circle"></i>Reject</button>`);
        }
        if (item.status === "Pending HOD Approval" && canHODApprove()) {
            actions.push(`<button onclick="GatePass.action(${item.id},'hod-approve')"><i data-lucide="shield-check"></i>Approve & generate pass</button><button class="is-danger" onclick="GatePass.action(${item.id},'hod-reject')"><i data-lucide="x-circle"></i>Reject</button>`);
        }
        if (["Approved", "Exited", "Returned"].includes(item.status)) actions.push(`<a href="/api/gate-passes/${item.id}/print.pdf" download><i data-lucide="printer"></i>Print gate pass</a>`);
        if (item.status === "Approved" && canRecordMovement()) actions.push(`<button onclick="GatePass.action(${item.id},'exit')"><i data-lucide="log-out"></i>Record exit</button>`);
        if (item.status === "Exited" && item.pass_type === "Returnable" && canRecordMovement()) actions.push(`<button onclick="GatePass.action(${item.id},'return')"><i data-lucide="log-in"></i>Receive return</button>`);
        actions.push(`<button class="gate-pass-history-button" onclick="GatePass.history(${item.id})"><i data-lucide="history"></i>History</button>`);
        const title = item.pass_number || item.request_number;
        const subtitle = item.pass_number ? `Request ${item.request_number}` : "Gate pass not generated yet";
        return `<article class="gate-pass-card"><header><div><strong>${escapeHTML(title)}</strong><span class="is-${item.status.toLowerCase().replaceAll(/[^a-z0-9]+/g, "-")}">${escapeHTML(item.status)}</span></div><small>${escapeHTML(subtitle)} · ${formatDate(item.created_at)}</small></header>
            <div class="gate-pass-asset"><span><i data-lucide="package-open"></i></span><div><strong>${escapeHTML(item.equipment_name)}</strong><small>${escapeHTML(item.asset_code)} · ${escapeHTML(item.manufacturer || "Maker not recorded")} · ${escapeHTML(item.model || "Model not recorded")}</small><small>Serial: ${escapeHTML(item.serial_number || "—")} · ${escapeHTML(item.department || "No department")}</small></div></div>
            <div class="gate-pass-progress"><span class="is-done">Department request</span><span class="${["Pending HOD Approval", "Approved", "Exited", "Returned"].includes(item.status) ? "is-done" : ""}">Biomedical</span><span class="${["Approved", "Exited", "Returned"].includes(item.status) ? "is-done" : ""}">HOD approval</span><span class="${["Exited", "Returned"].includes(item.status) ? "is-done" : ""}">Outside hospital</span></div>
            <dl><div><dt>Destination</dt><dd>${escapeHTML(item.destination)}</dd></div><div><dt>Purpose</dt><dd>${escapeHTML(item.purpose)}</dd></div><div><dt>Expected return</dt><dd>${formatDate(item.expected_return_at)}</dd></div><div><dt>Requested by</dt><dd>${escapeHTML(item.requested_by)} · ${escapeHTML(item.requester_department || item.department || "—")}</dd></div></dl>
            <footer>${actions.join("")}</footer></article>`;
    }

    function action(id, kind) {
        const item = gatePasses.find(pass => Number(pass.id) === Number(id));
        if (!item) return;
        document.getElementById("gatePassActionOverlay")?.remove();
        const labels = {
            "biomedical-forward": ["Verify and send to HOD", "Record the physical verification and why the asset is ready for HOD approval."],
            "biomedical-reject": ["Reject outward request", "Explain what the department must correct or why the asset cannot leave."],
            "hod-approve": ["Approve and generate gate pass", "Your approval creates the final printable gate pass."],
            "hod-reject": ["Reject outward request", "Record the HOD decision for the permanent history."],
            exit: ["Record asset exit", "Confirm that security released the asset with the printed pass."],
            return: ["Receive returned asset", "Record the equipment condition and all returned accessories."],
        };
        const [title, help] = labels[kind];
        const overlay = document.createElement("div");
        overlay.id = "gatePassActionOverlay";
        overlay.className = "asset-management-overlay gate-pass-action-overlay";
        overlay.innerHTML = `<section class="asset-management-dialog gate-pass-action-dialog" role="dialog" aria-modal="true"><header><span><i data-lucide="clipboard-check"></i></span><div><h2>${title}</h2><p>${escapeHTML(reference(item))} · ${escapeHTML(item.equipment_name)}</p></div></header><form><p class="gate-pass-action-help">${help}</p><label><span>${kind === "return" ? "Return note" : "Reason / verification note"} *</span><textarea name="note" minlength="3" maxlength="1000" required></textarea></label>${kind === "return" ? '<label><span>Equipment condition on return *</span><input name="return_condition" minlength="3" maxlength="1000" required placeholder="Good, damaged, accessories received…"></label>' : ""}<p class="gate-pass-error"></p><footer><button type="button" class="asset-dialog-secondary">Cancel</button><button type="submit" class="asset-dialog-primary">Confirm</button></footer></form></section>`;
        document.body.appendChild(overlay);
        overlay.querySelector(".asset-dialog-secondary").addEventListener("click", () => overlay.remove());
        overlay.querySelector("form").addEventListener("submit", event => submitAction(event, item, kind, overlay));
        window.lucide?.createIcons(); overlay.querySelector("textarea").focus();
    }

    async function submitAction(event, item, kind, overlay) {
        event.preventDefault();
        const form = event.currentTarget;
        const data = new FormData(form);
        let path = kind;
        let payload = { note: data.get("note"), return_condition: data.get("return_condition") || "" };
        if (kind.startsWith("biomedical-")) { path = "biomedical-review"; payload = { approved: kind === "biomedical-forward", note: data.get("note") }; }
        if (kind.startsWith("hod-")) { path = "hod-decision"; payload = { approved: kind === "hod-approve", note: data.get("note") }; }
        const button = form.querySelector('[type="submit"]');
        try {
            button.disabled = true;
            const response = await fetch(`/api/gate-passes/${item.id}/${path}`, { method: "PATCH", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload) });
            const result = await response.json().catch(() => ({}));
            if (!response.ok) throw new Error(result.detail || "Gate-pass action failed.");
            overlay.remove();
            const message = result.pass_number ? `${result.pass_number} has been generated and is ready to print.` : `${item.request_number} is now ${result.status}.`;
            BioTrackToast.success("Gate-pass workflow updated", message);
            await loadPasses();
        } catch (error) { form.querySelector(".gate-pass-error").textContent = error.message; button.disabled = false; }
    }

    async function history(id) {
        const item = gatePasses.find(pass => Number(pass.id) === Number(id));
        if (!item) return;
        document.getElementById("gatePassActionOverlay")?.remove();
        const overlay = document.createElement("div");
        overlay.id = "gatePassActionOverlay";
        overlay.className = "asset-management-overlay gate-pass-action-overlay";
        overlay.innerHTML = `<section class="asset-management-dialog gate-pass-action-dialog gate-pass-history-dialog" role="dialog" aria-modal="true"><header><span><i data-lucide="history"></i></span><div><h2>Gate-pass history</h2><p>${escapeHTML(reference(item))} · ${escapeHTML(item.equipment_name)}</p></div></header><div id="gatePassHistoryList" class="gate-pass-history"><p>Loading complete history…</p></div><footer><button type="button" class="asset-dialog-secondary">Close</button></footer></section>`;
        document.body.appendChild(overlay);
        overlay.querySelector(".asset-dialog-secondary").addEventListener("click", () => overlay.remove());
        window.lucide?.createIcons();
        const list = overlay.querySelector("#gatePassHistoryList");
        try {
            const response = await fetch(`/api/gate-passes/${id}/history`, { cache: "no-store" });
            const entries = await response.json().catch(() => []);
            if (!response.ok) throw new Error(entries.detail || "Unable to load history.");
            list.innerHTML = entries.length ? entries.map(entry => `<article><span><i data-lucide="check"></i></span><div><strong>${escapeHTML(entry.label)}</strong><small>${formatDate(entry.created_at)} · ${escapeHTML(entry.actor)}${entry.actor_role ? ` (${escapeHTML(entry.actor_role)})` : ""}</small><p>${escapeHTML(entry.reason)}</p></div></article>`).join("") : "<p>No history entries are available.</p>";
            window.lucide?.createIcons();
        } catch (error) { list.innerHTML = `<p class="gate-pass-error">${escapeHTML(error.message)}</p>`; }
    }

    window.GatePass = { openQueue, action, history };
}());
