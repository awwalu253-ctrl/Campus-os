
(function () {
    "use strict";

    const cfg = window.CAMPUS_OS;
    if (!cfg) return;

    const searchInput = document.getElementById("map-search");
    const categorySelect = document.getElementById("map-category");
    const locationResults = document.getElementById("location-results");
    const locationCount = document.getElementById("location-count");
    const statusEl = document.getElementById("map-status");
    const pulseResults = document.getElementById("pulse-results");
    const pulseToggle = document.getElementById("toggle-pulse");

    if (
        !searchInput ||
        !categorySelect ||
        !locationResults ||
        !pulseResults
    ) return;

    let locationRequest = null;
    let searchTimer = null;
    let pulseTimer = null;

    function createElement(tag, className, text) {
        const element = document.createElement(tag);

        if (className) element.className = className;
        if (text !== undefined && text !== null) {
            element.textContent = String(text);
        }

        return element;
    }

    function validCoordinates(lat, lng) {
        return (
            typeof lat === "number" &&
            typeof lng === "number" &&
            Number.isFinite(lat) &&
            Number.isFinite(lng) &&
            lat >= -90 &&
            lat <= 90 &&
            lng >= -180 &&
            lng <= 180
        );
    }

    function googleMapsUrl(location) {
        const url = new URL("https://www.google.com/maps/dir/");

        url.searchParams.set("api", "1");
        url.searchParams.set("travelmode", "walking");

        if (validCoordinates(location.lat, location.lng)) {
            url.searchParams.set(
                "destination",
                `${location.lat},${location.lng}`
            );
        } else {
            const query = [
                location.name,
                cfg.campusName,
                cfg.universityName
            ].filter(Boolean).join(", ");

            url.searchParams.set("destination", query);
        }

        return url.toString();
    }

    function makeExternalLink(label, href, primary = false) {
        const link = createElement(
            "a",
            primary
                ? "directory-action directory-action--primary"
                : "directory-action",
            label
        );

        link.href = href;
        link.target = "_blank";
        link.rel = "noopener noreferrer";

        return link;
    }

    function renderLocations(locations) {
        locationResults.replaceChildren();

        locationCount.textContent =
            `${locations.length} ${locations.length === 1 ? "place" : "places"}`;

        if (!locations.length) {
            locationResults.appendChild(
                createElement(
                    "div",
                    "directory-empty",
                    "No locations found. Try another search or suggest a campus location."
                )
            );
            return;
        }

        locations.forEach((location) => {
            const card = createElement("article", "campus-location-card");

            card.appendChild(
                createElement(
                    "span",
                    "campus-location-card__category",
                    String(location.category || "Other").replace(/_/g, " ")
                )
            );

            card.appendChild(createElement("h3", "", location.name));

            if (location.description) {
                card.appendChild(
                    createElement(
                        "p",
                        "campus-location-card__description",
                        location.description
                    )
                );
            }

            const meta = createElement("div", "campus-location-card__meta");

            if (location.opening_hours) {
                meta.appendChild(
                    createElement("span", "", `Hours: ${location.opening_hours}`)
                );
            }

            if (location.phone) {
                meta.appendChild(
                    createElement("span", "", `Phone: ${location.phone}`)
                );
            }

            if (meta.childElementCount) card.appendChild(meta);

            const actions = createElement("div", "campus-location-card__actions");

            actions.appendChild(
                makeExternalLink(
                    "Get walking directions",
                    googleMapsUrl(location),
                    true
                )
            );

            if (location.id) {
                const detailLink = createElement(
                    "a",
                    "directory-action",
                    "View details"
                );

                detailLink.href =
                    `/map/location/${encodeURIComponent(location.id)}`;

                actions.appendChild(detailLink);
            }

            card.appendChild(actions);
            locationResults.appendChild(card);
        });
    }

    async function loadLocations() {
        if (locationRequest) locationRequest.abort();

        locationRequest = new AbortController();

        const url = new URL(cfg.apiLocations, window.location.origin);
        const search = searchInput.value.trim();
        const category = categorySelect.value.trim();

        if (search) url.searchParams.set("q", search);
        if (category) url.searchParams.set("category", category);

        statusEl.textContent = "Loading campus locations...";

        try {
            const response = await fetch(url, {
                credentials: "same-origin",
                signal: locationRequest.signal,
                headers: { Accept: "application/json" }
            });

            if (!response.ok) {
                throw new Error(`Locations request failed: ${response.status}`);
            }

            const data = await response.json();
            const locations = Array.isArray(data.locations)
                ? data.locations
                : [];

            renderLocations(locations);

            statusEl.textContent = search || category
                ? `${locations.length} matching ${locations.length === 1 ? "place" : "places"}.`
                : `${locations.length} ${locations.length === 1 ? "place" : "places"} available on this campus.`;

        } catch (error) {
            if (error.name === "AbortError") return;

            console.error("Campus locations could not be loaded:", error);

            statusEl.textContent =
                "Couldn't load campus locations. Please try again.";

            locationResults.replaceChildren(
                createElement(
                    "div",
                    "directory-empty",
                    "Something went wrong while loading locations."
                )
            );

            locationCount.textContent = "Unavailable";
        }
    }

    function formatDate(value) {
        if (!value) return "Date unavailable";

        const date = new Date(value);

        if (Number.isNaN(date.getTime())) {
            return "Date unavailable";
        }

        return new Intl.DateTimeFormat(undefined, {
            dateStyle: "medium",
            timeStyle: "short"
        }).format(date);
    }

    function renderPulse(reports) {
        pulseResults.replaceChildren();

        if (!pulseToggle.checked) {
            pulseResults.hidden = true;
            return;
        }

        pulseResults.hidden = false;

        if (!reports.length) {
            pulseResults.appendChild(
                createElement(
                    "div",
                    "directory-empty",
                    "No active Pulse reports linked to campus locations."
                )
            );
            return;
        }

        reports.forEach((report) => {
            const card = createElement("article", "pulse-report-card");
            const content = createElement("div", "pulse-report-card__content");

            const category = String(report.category || "Report")
                .replace(/_/g, " ");

            content.appendChild(
                createElement("h3", "", category)
            );

            if (report.description) {
                content.appendChild(
                    createElement(
                        "p",
                        "pulse-report-card__description",
                        report.description
                    )
                );
            }

            content.appendChild(
                createElement(
                    "span",
                    "pulse-report-card__date",
                    formatDate(report.reported_at)
                )
            );

            card.appendChild(content);

            if (report.url) {
                const link = createElement(
                    "a",
                    "directory-action",
                    "View report"
                );

                link.href = report.url;
                card.appendChild(link);
            }

            pulseResults.appendChild(card);
        });
    }

    async function loadPulse() {
        if (!pulseToggle.checked) {
            pulseResults.hidden = true;
            return;
        }

        try {
            const response = await fetch(cfg.apiPulse, {
                credentials: "same-origin",
                headers: { Accept: "application/json" }
            });

            if (!response.ok) {
                throw new Error(`Pulse request failed: ${response.status}`);
            }

            const data = await response.json();
            const reports = Array.isArray(data.reports)
                ? data.reports
                : [];

            renderPulse(reports);

        } catch (error) {
            console.error("Pulse reports could not be loaded:", error);

            pulseResults.replaceChildren(
                createElement(
                    "div",
                    "directory-empty",
                    "Couldn't load Pulse reports. Please try again later."
                )
            );
        }
    }

    function scheduleSearch() {
        clearTimeout(searchTimer);
        searchTimer = setTimeout(loadLocations, 300);
    }

    searchInput.addEventListener("input", scheduleSearch);
    categorySelect.addEventListener("change", loadLocations);

    pulseToggle.addEventListener("change", () => {
        if (pulseToggle.checked) {
            loadPulse();
        } else {
            pulseResults.hidden = true;
        }
    });

    function stopPulsePolling() {
        if (pulseTimer !== null) {
            clearInterval(pulseTimer);
            pulseTimer = null;
        }
    }

    function startPulsePolling() {
        if (pulseTimer !== null) return;

        pulseTimer = setInterval(() => {
            if (
                document.visibilityState === "visible" &&
                pulseToggle.checked
            ) {
                loadPulse();
            }
        }, 60000);
    }

    document.addEventListener("visibilitychange", () => {
        if (document.visibilityState === "visible") {
            loadPulse();
            startPulsePolling();
        } else {
            stopPulsePolling();
        }
    });

    window.addEventListener("pagehide", stopPulsePolling);

    loadLocations();
    loadPulse();
    startPulsePolling();
})();
