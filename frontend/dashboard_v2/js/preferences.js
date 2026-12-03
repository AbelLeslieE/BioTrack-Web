(function () {
    "use strict";

    const systemTheme = window.matchMedia?.("(prefers-color-scheme: dark)");
    const profilePhotoPattern = /^data:image\/(?:png|jpeg|webp);base64,[a-z0-9+/=\r\n]+$/i;

    function isSafeProfilePhoto(source) {
        return typeof source === "string"
            && source.length <= 2100000
            && profilePhotoPattern.test(source);
    }

    function storedPreference(key, fallback = "") {
        try {
            return localStorage.getItem(key) || fallback;
        } catch {
            return fallback;
        }
    }

    function applyBioTrackPreferences() {
        const selectedTheme = storedPreference("biotrack-theme", "light");
        const useDark = selectedTheme === "dark" || (selectedTheme === "system" && Boolean(systemTheme?.matches));
        const changed = document.body.classList.contains("dark-theme") !== useDark;
        document.body.classList.toggle("dark-theme", useDark);
        document.documentElement.style.colorScheme = useDark ? "dark" : "light";
        const themeColor = document.querySelector('meta[name="theme-color"]');
        if (themeColor) themeColor.content = useDark ? "#08111f" : "#f5f7fb";

        const density = storedPreference("biotrack-density", "comfortable");
        document.body.classList.toggle("compact-density", density === "compact");
        if (changed) window.dispatchEvent(new CustomEvent("biotrack:themechange"));
    }

    function applySavedProfilePhoto() {
        const source = storedPreference(`biotrack-profile-photo:${storedPreference("username", "user")}`);
        if (!isSafeProfilePhoto(source)) return;
        [document.getElementById("topAvatar"), document.getElementById("sidebarAvatar")].forEach(element => {
            if (!element) return;
            element.style.backgroundImage = `url("${source}")`;
            element.style.backgroundPosition = "center";
            element.style.backgroundSize = "cover";
            element.textContent = "";
        });
    }

    window.applyBioTrackPreferences = applyBioTrackPreferences;
    // Keep controls, status bar and density in sync with the initial page theme.
    applyBioTrackPreferences();
    document.addEventListener("DOMContentLoaded", () => {
        window.setTimeout(applySavedProfilePhoto, 0);
    });
    const applySystemPreference = () => {
        if (storedPreference("biotrack-theme", "light") === "system") applyBioTrackPreferences();
    };
    if (systemTheme?.addEventListener) systemTheme.addEventListener("change", applySystemPreference);
    else systemTheme?.addListener?.(applySystemPreference);
    window.addEventListener("storage", ({ key }) => {
        if (!key || key === "biotrack-theme" || key === "biotrack-density") applyBioTrackPreferences();
    });
}());
