const CACHE_VERSION = "biotrack-shell-v37";
const OFFLINE_DB_NAME = "biotrack-offline";
const OFFLINE_STORE_NAME = "engineer-actions";
const OFFLINE_URL = "/offline";
const PRECACHE_URLS = [
    OFFLINE_URL,
    "/manifest.webmanifest",
    "/static/css/login.css",
    "/static/js/login.js",
    "/static/js/csrf.js",
    "/static/js/pwa.js",
    "/static/vendor/lucide.min.js?v=1.76.0",
    "/static/vendor/fontawesome/css/all.min.css?v=7.3.1",
    "/static/vendor/fontawesome/webfonts/fa-regular-400.woff2",
    "/static/vendor/fontawesome/webfonts/fa-solid-900.woff2",
    "/static/assets/icons/biotrack-192.png",
    "/static/assets/icons/biotrack-512.png",
    "/static/assets/icons/biotrack-maskable-512.png"
];

self.addEventListener("install", function (event) {
    event.waitUntil(
        caches.open(CACHE_VERSION)
            .then(function (cache) {
                return cache.addAll(PRECACHE_URLS);
            })
            .then(function () {
                return self.skipWaiting();
            })
    );
});

self.addEventListener("activate", function (event) {
    event.waitUntil(
        caches.keys()
            .then(function (keys) {
                return Promise.all(
                    keys
                        .filter(function (key) {
                            return key.startsWith("biotrack-") && key !== CACHE_VERSION;
                        })
                        .map(function (key) {
                            return caches.delete(key);
                        })
                );
            })
            .then(function () {
                return self.clients.claim();
            })
    );
});

self.addEventListener("fetch", function (event) {
    const request = event.request;
    const url = new URL(request.url);

    if (request.method !== "GET" || url.origin !== self.location.origin) {
        return;
    }

    // Never cache authenticated endpoints or data returned by the hospital API.
    if (url.pathname.startsWith("/api/")) {
        event.respondWith(fetch(request));
        return;
    }

    if (request.mode === "navigate") {
        event.respondWith(
            fetch(request).catch(function () {
                return caches.match(OFFLINE_URL);
            })
        );
        return;
    }

    if (url.pathname.startsWith("/static/") || url.pathname === "/manifest.webmanifest") {
        event.respondWith(
            caches.match(request).then(function (cachedResponse) {
                const networkResponse = fetch(request, { cache: "no-cache" })
                    .then(function (response) {
                        if (response.ok) {
                            const responseCopy = response.clone();
                            caches.open(CACHE_VERSION).then(function (cache) {
                                cache.put(request, responseCopy);
                            });
                        }
                        return response;
                    })
                    .catch(function () {
                        return cachedResponse || Response.error();
                    });
                return cachedResponse || networkResponse;
            })
        );
    }
});

self.addEventListener("notificationclick", function (event) {
    event.notification.close();
    const page = event.notification.data && event.notification.data.page;
    const targetUrl = page
        ? `/dashboard?page=${encodeURIComponent(page)}`
        : "/dashboard";
    event.waitUntil(
        clients.matchAll({ type: "window", includeUncontrolled: true }).then(function (windowClients) {
            const dashboardClient = windowClients.find(function (client) {
                return ["/dashboard", "/dashboard_v2", "/dashboard-v2"].includes(new URL(client.url).pathname);
            });
            if (dashboardClient) {
                dashboardClient.postMessage({ type: "BIOTRACK_NAVIGATE", page: page });
                return dashboardClient.focus();
            }
            return clients.openWindow(targetUrl);
        })
    );
});

function openOfflineDatabase() {
    return new Promise(function (resolve, reject) {
        const request = indexedDB.open(OFFLINE_DB_NAME, 1);
        request.onupgradeneeded = function () {
            const database = request.result;
            if (!database.objectStoreNames.contains(OFFLINE_STORE_NAME)) database.createObjectStore(OFFLINE_STORE_NAME, { keyPath: "id", autoIncrement: true });
        };
        request.onsuccess = function () { resolve(request.result); };
        request.onerror = function () { reject(request.error); };
    });
}

async function replayEngineerActions() {
    const database = await openOfflineDatabase();
    const actions = await new Promise(function (resolve, reject) {
        const request = database.transaction(OFFLINE_STORE_NAME, "readonly").objectStore(OFFLINE_STORE_NAME).getAll();
        request.onsuccess = function () { resolve(request.result); };
        request.onerror = function () { reject(request.error); };
    });
    for (const action of actions) {
        const response = await fetch(action.url, { method: action.method, headers: action.headers, body: action.body, credentials: "same-origin" });
        if (!response.ok && (response.status >= 500 || [401, 403].includes(response.status))) break;
        await new Promise(function (resolve, reject) {
            const request = database.transaction(OFFLINE_STORE_NAME, "readwrite").objectStore(OFFLINE_STORE_NAME).delete(action.id);
            request.onsuccess = resolve;
            request.onerror = function () { reject(request.error); };
        });
    }
    database.close();
    const clientList = await clients.matchAll({ type: "window", includeUncontrolled: true });
    clientList.forEach(function (client) { client.postMessage({ type: "BIOTRACK_OFFLINE_SYNC_COMPLETE" }); });
}

self.addEventListener("sync", function (event) {
    if (event.tag === "biotrack-engineer-sync") event.waitUntil(replayEngineerActions());
});

self.addEventListener("message", function (event) {
    if (event.data?.type === "BIOTRACK_SYNC_NOW") event.waitUntil(replayEngineerActions());
});
