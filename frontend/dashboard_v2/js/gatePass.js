(function () {
    "use strict";

    let gatePasses = [];

    function formatDate(value) { return value ? new Date(value).toLocaleString("en-IN", { dateStyle: "medium", timeStyle: "short" }) : "—"; }
    function canApprove() { return ["admin", "manager"].includes(String(localStorage.getItem("role") || "").toLowerCase()); }

    async function openQueue(assetId = null) {
        if (typeof assetsCache !== "undefined" && !assetsCache.length) {
            try {
                const assetResponse = await fetch("/api/assets/?limit=500", { cache: "no-store" });
                const assetResult = await assetResponse.json().catch(() => []);
                if (assetResponse.ok && Array.isArray(assetResult)) assetsCache = assetResult;
            } catch (_) {}
        }
        document.getElementById("gatePassOverlay")?.remove();
        const overlay = document.createElement("div");
        overlay.id = "gatePassOverlay";
        overlay.className = "asset-management-overlay gate-pass-overlay";
        overlay.innerHTML = `<section class="asset-management-dialog gate-pass-dialog" role="dialog" aria-modal="true" aria-labelledby="gatePassTitle"><header><span><i data-lucide="door-open"></i></span><div><h2 id="gatePassTitle">External asset gate passes</h2><p>Authorize, print and track equipment leaving and returning to the hospital.</p></div><button type="button" class="asset-management-close" aria-label="Close"><i data-lucide="x"></i></button></header><div class="gate-pass-toolbar"><button id="createGatePassButton" type="button"><i data-lucide="plus"></i>Create gate pass</button><span>Only approved passes permit an asset to leave.</span></div><div id="gatePassCreatePanel" hidden></div><div id="gatePassList" class="gate-pass-list"><p>Loading gate passes…</p></div></section>`;
        document.body.appendChild(overlay);
        document.body.classList.add("asset-management-dialog-open");
        overlay.querySelector(".asset-management-close").addEventListener("click", closeQueue);
        overlay.querySelector("#createGatePassButton").addEventListener("click", () => renderCreateForm(assetId));
        window.lucide?.createIcons();
        if (assetId) renderCreateForm(assetId);
        await loadPasses();
    }

    function closeQueue() {
        document.getElementById("gatePassOverlay")?.remove();
        document.getElementById("gatePassActionOverlay")?.remove();
        document.body.classList.remove("asset-management-dialog-open");
    }

    function renderCreateForm(assetId) {
        const panel = document.getElementById("gatePassCreatePanel");
        if (!panel) return;
        panel.hidden = false;
        const availableAssets = typeof assetsCache !== "undefined" ? assetsCache : [];
        panel.innerHTML = `<form id="gatePassCreateForm" class="gate-pass-form"><div class="gate-pass-form-grid"><label><span>Hospital asset *</span><select name="asset_id" required><option value="">Select an asset</option>${availableAssets.map(asset => `<option value="${Number(asset.id)}" ${Number(asset.id) === Number(assetId) ? "selected" : ""}>${escapeHTML(asset.asset_code)} — ${escapeHTML(asset.equipment_name)}</option>`).join("")}</select></label><label><span>Pass type *</span><select name="pass_type"><option>Returnable</option><option>Non-returnable</option></select></label><label class="gate-pass-wide"><span>Purpose *</span><textarea name="purpose" minlength="3" maxlength="2000" required placeholder="External repair, calibration, demonstration, disposal…"></textarea></label><label><span>Destination *</span><input name="destination" minlength="2" maxlength="300" required placeholder="Vendor / service centre and address"></label><label><span>Recipient / contact</span><input name="recipient_name" maxlength="200" placeholder="Person receiving the asset"></label><label><span>Carrier</span><input name="carrier_name" maxlength="200" placeholder="Employee, courier or vendor"></label><label><span>Vehicle number</span><input name="vehicle_number" maxlength="100" placeholder="KL-00-AA-0000"></label><label><span>Planned exit</span><input name="expected_exit_at" type="datetime-local"></label><label id="gatePassReturnLabel"><span>Expected return *</span><input name="expected_return_at" type="datetime-local"></label></div><p id="gatePassCreateError" class="gate-pass-error"></p><footer><button type="button" class="asset-dialog-secondary" id="cancelGatePassCreate">Cancel</button><button type="submit" class="asset-dialog-primary"><i data-lucide="send"></i>Submit for approval</button></footer></form>`;
        const form = panel.querySelector("form");
        const type = form.elements.pass_type;
        const syncReturn = () => { const returnInput = form.elements.expected_return_at; const needed = type.value === "Returnable"; returnInput.required = needed; document.getElementById("gatePassReturnLabel").hidden = !needed; };
        type.addEventListener("change", syncReturn); syncReturn();
        form.addEventListener("submit", createPass);
        panel.querySelector("#cancelGatePassCreate").addEventListener("click", () => { panel.hidden = true; panel.innerHTML = ""; });
        window.lucide?.createIcons();
    }

    async function createPass(event) {
        event.preventDefault();
        const form = event.currentTarget;
        const data = new FormData(form);
        const payload = Object.fromEntries(data.entries());
        payload.asset_id = Number(payload.asset_id);
        ["expected_exit_at", "expected_return_at"].forEach(key => { if (!payload[key]) payload[key] = null; });
        const button = form.querySelector('[type="submit"]');
        try {
            button.disabled = true;
            const response = await fetch("/api/gate-passes/", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload) });
            const result = await response.json().catch(() => ({}));
            if (!response.ok) throw new Error(result.detail || "Unable to create gate pass.");
            document.getElementById("gatePassCreatePanel").hidden = true;
            BioTrackToast.success("Gate pass submitted", `${result.gate_pass.pass_number} is waiting for approval.`);
            await loadPasses();
        } catch (error) { document.getElementById("gatePassCreateError").textContent = error.message; }
        finally { button.disabled = false; }
    }

    async function loadPasses() {
        const list = document.getElementById("gatePassList");
        try {
            const response = await fetch("/api/gate-passes/");
            const result = await response.json().catch(() => []);
            if (!response.ok) throw new Error(result.detail || "Unable to load gate passes.");
            gatePasses = result;
            list.innerHTML = gatePasses.length ? gatePasses.map(renderPass).join("") : '<div class="gate-pass-empty"><i data-lucide="door-closed"></i><strong>No gate passes yet</strong><p>Create a pass when registered equipment must leave the hospital.</p></div>';
            window.lucide?.createIcons();
        } catch (error) { list.innerHTML = `<p class="gate-pass-error">${escapeHTML(error.message)}</p>`; }
    }

    function renderPass(item) {
        const actions = [];
        if (item.status === "Pending Approval" && canApprove()) actions.push(`<button onclick="GatePass.action(${item.id},'approve')"><i data-lucide="shield-check"></i>Approve</button><button class="is-danger" onclick="GatePass.action(${item.id},'reject')"><i data-lucide="x-circle"></i>Reject</button>`);
        if (item.status === "Approved") actions.push(`<a href="/api/gate-passes/${item.id}/print.pdf" download><i data-lucide="printer"></i>Print pass</a><button onclick="GatePass.action(${item.id},'exit')"><i data-lucide="log-out"></i>Record exit</button>`);
        if (["Exited", "Returned"].includes(item.status)) actions.push(`<a href="/api/gate-passes/${item.id}/print.pdf" download><i data-lucide="printer"></i>Print pass</a>`);
        if (item.status === "Exited" && item.pass_type === "Returnable") actions.push(`<button onclick="GatePass.action(${item.id},'return')"><i data-lucide="log-in"></i>Receive return</button>`);
        return `<article class="gate-pass-card"><header><div><strong>${escapeHTML(item.pass_number)}</strong><span class="is-${item.status.toLowerCase().replaceAll(" ", "-")}">${escapeHTML(item.status)}</span></div><small>${escapeHTML(item.pass_type)} · ${formatDate(item.created_at)}</small></header><div class="gate-pass-asset"><span><i data-lucide="package-open"></i></span><div><strong>${escapeHTML(item.equipment_name)}</strong><small>${escapeHTML(item.asset_code)} · ${escapeHTML(item.department || "No department")}</small></div></div><dl><div><dt>Destination</dt><dd>${escapeHTML(item.destination)}</dd></div><div><dt>Purpose</dt><dd>${escapeHTML(item.purpose)}</dd></div><div><dt>Expected return</dt><dd>${formatDate(item.expected_return_at)}</dd></div><div><dt>Requested by</dt><dd>${escapeHTML(item.requested_by)}</dd></div></dl><footer>${actions.join("") || '<span>No action required</span>'}</footer></article>`;
    }

    function action(id, kind) {
        const item = gatePasses.find(pass => Number(pass.id) === Number(id));
        if (!item) return;
        document.getElementById("gatePassActionOverlay")?.remove();
        const overlay = document.createElement("div");
        overlay.id = "gatePassActionOverlay";
        overlay.className = "asset-management-overlay gate-pass-action-overlay";
        const labels = { approve: "Approve gate pass", reject: "Reject gate pass", exit: "Record asset exit", return: "Receive returned asset" };
        overlay.innerHTML = `<section class="asset-management-dialog gate-pass-action-dialog" role="dialog" aria-modal="true"><header><span><i data-lucide="clipboard-check"></i></span><div><h2>${labels[kind]}</h2><p>${escapeHTML(item.pass_number)} · ${escapeHTML(item.equipment_name)}</p></div></header><form><label><span>${kind === "return" ? "Return note / condition" : "Reason / verification note"} *</span><textarea name="note" minlength="3" maxlength="1000" required></textarea></label>${kind === "return" ? '<label><span>Equipment condition on return *</span><input name="return_condition" minlength="3" maxlength="1000" required placeholder="Good, damaged, accessories received…"></label>' : ""}<p class="gate-pass-error"></p><footer><button type="button" class="asset-dialog-secondary">Cancel</button><button type="submit" class="asset-dialog-primary">Confirm</button></footer></form></section>`;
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
        if (["approve", "reject"].includes(kind)) { path = "decision"; payload = { approved: kind === "approve", note: data.get("note") }; }
        const button = form.querySelector('[type="submit"]');
        try {
            button.disabled = true;
            const response = await fetch(`/api/gate-passes/${item.id}/${path}`, { method: "PATCH", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload) });
            const result = await response.json().catch(() => ({}));
            if (!response.ok) throw new Error(result.detail || "Gate pass action failed.");
            overlay.remove(); BioTrackToast.success("Gate pass updated", `${item.pass_number} is now ${result.status}.`); await loadPasses();
        } catch (error) { form.querySelector(".gate-pass-error").textContent = error.message; button.disabled = false; }
    }

    window.GatePass = { openQueue, action };
}());
