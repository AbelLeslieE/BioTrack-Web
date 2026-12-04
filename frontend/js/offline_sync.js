(function () {
    "use strict";

    const DB_NAME = "biotrack-offline";
    const STORE_NAME = "engineer-actions";
    const DB_VERSION = 1;
    let syncing = false;

    function openDatabase() {
        return new Promise((resolve, reject) => {
            const request = indexedDB.open(DB_NAME, DB_VERSION);
            request.onupgradeneeded = () => {
                const database = request.result;
                if (!database.objectStoreNames.contains(STORE_NAME)) database.createObjectStore(STORE_NAME, { keyPath: "id", autoIncrement: true });
            };
            request.onsuccess = () => resolve(request.result);
            request.onerror = () => reject(request.error);
        });
    }

    async function withStore(mode, callback) {
        const database = await openDatabase();
        return new Promise((resolve, reject) => {
            const transaction = database.transaction(STORE_NAME, mode);
            const request = callback(transaction.objectStore(STORE_NAME));
            request.onsuccess = () => resolve(request.result);
            request.onerror = () => reject(request.error);
            transaction.oncomplete = () => database.close();
        });
    }

    function isQueueable(url, options) {
        const parsed = new URL(url, window.location.origin);
        const method = String(options.method || "GET").toUpperCase();
        if (parsed.origin !== window.location.origin) return false;
        if (method === "PUT" && /^\/api\/engineer\/ticket\/\d+$/.test(parsed.pathname)) return true;
        return method === "POST" && /^\/api\/engineer\/ticket\/\d+\/(accept|delay)$/.test(parsed.pathname);
    }

    async function queueAction(url, options) {
        const headers = {};
        new Headers(options.headers || {}).forEach((value, key) => { headers[key] = value; });
        await withStore("readwrite", store => store.add({
            url: new URL(url, window.location.origin).pathname,
            method: String(options.method || "GET").toUpperCase(),
            headers,
            body: typeof options.body === "string" ? options.body : null,
            queued_at: new Date().toISOString(),
        }));
        const registration = await navigator.serviceWorker?.ready.catch(() => null);
        if (registration?.sync) await registration.sync.register("biotrack-engineer-sync").catch(() => {});
        updateOfflineBanner();
    }

    async function queuedActions() { return withStore("readonly", store => store.getAll()); }
    async function removeAction(id) { return withStore("readwrite", store => store.delete(id)); }

    async function syncNow() {
        if (syncing || !navigator.onLine) return;
        syncing = true;
        try {
            for (const action of await queuedActions()) {
                const response = await originalFetch(action.url, { method: action.method, headers: action.headers, body: action.body, credentials: "same-origin" });
                if (response.ok || response.status < 500 && ![401, 403].includes(response.status)) await removeAction(action.id);
                else break;
            }
        } catch (_) {
            // The action remains queued for the next connectivity event.
        } finally {
            syncing = false;
            updateOfflineBanner();
        }
    }

    async function updateOfflineBanner() {
        let count = 0;
        try { count = (await queuedActions()).length; } catch (_) {}
        let banner = document.getElementById("biotrackOfflineBanner");
        if (!banner) {
            banner = document.createElement("div");
            banner.id = "biotrackOfflineBanner";
            banner.className = "biotrack-offline-banner";
            banner.setAttribute("role", "status");
            document.body.appendChild(banner);
        }
        banner.hidden = navigator.onLine && count === 0;
        banner.textContent = navigator.onLine
            ? `${count} offline update${count === 1 ? "" : "s"} waiting to synchronize.`
            : `Offline mode: ${count ? `${count} update${count === 1 ? "" : "s"} safely queued.` : "engineer updates will be saved on this device."}`;
    }

    const originalFetch = window.fetch.bind(window);
    window.fetch = async function (url, options = {}) {
        if (!isQueueable(url, options)) return originalFetch(url, options);
        try { return await originalFetch(url, options); }
        catch (_) {
            await queueAction(url, options);
            return new Response(JSON.stringify({ success: true, queued_offline: true, message: "Saved offline and will synchronize when the connection returns." }), { status: 202, headers: { "Content-Type": "application/json" } });
        }
    };

    window.addEventListener("online", syncNow);
    window.addEventListener("offline", updateOfflineBanner);
    window.addEventListener("DOMContentLoaded", () => { updateOfflineBanner(); syncNow(); });
    navigator.serviceWorker?.addEventListener("message", event => {
        if (event.data?.type === "BIOTRACK_OFFLINE_SYNC_COMPLETE") updateOfflineBanner();
    });
    window.BioTrackOffline = { syncNow, queuedActions };
}());
