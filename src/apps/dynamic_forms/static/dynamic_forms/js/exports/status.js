/**
 * Live progress of dynamic form exports (CMS → Dynamic Forms → Exports, list and detail page).
 *
 * Every `[data-export-status-url]` widget whose `data-status` is queued or running polls its status URL (JSON:
 * status, status_label, processed, total, percent, error, download_url) every few seconds, updates its text and
 * progress bar, and shows the download link once the export completes. Polling stops on a final status, backs off
 * when the server answers 429 (admin/js/poll-backoff.js), and stops after repeated errors. Only same-origin paths are
 * fetched or linked. The status text is a polite live region, so screen readers hear the progress.
 */
(function () {
    "use strict";

    var ACTIVE = { queued: true, running: true };
    var INTERVAL_MS = 2000;
    var MAX_ERRORS = 5;

    function responseCount(count) {
        return count + (count === 1 ? " response" : " responses");
    }

    function text(data) {
        var label = String(data.status_label || data.status || "");
        if (data.status === "running") return label + " — " + data.processed + " of " + responseCount(data.total);
        if (data.status === "completed") return label + " — " + responseCount(data.processed);
        // A failure, or the note of an automatic retry (queued again after a temporary error).
        if ((data.status === "failed" || data.status === "queued") && data.error) return label + ": " + data.error;
        return label;
    }

    // Same-origin paths only ("/admin/..."), never a protocol-relative "//host" URL.
    function isLocalPath(value) {
        return typeof value === "string" && value.charAt(0) === "/" && value.charAt(1) !== "/" && value.charAt(1) !== "\\";
    }

    function render(widget, data) {
        widget.setAttribute("data-status", data.status);
        var label = widget.querySelector("[data-export-status-text]");
        if (label) label.textContent = text(data);
        var row = widget.closest("tr");
        var expiry = row && row.querySelector(".field-expires_at");
        if (expiry && data.expires_display) expiry.textContent = data.expires_display;
        var bar = widget.querySelector("[data-export-progress]");
        if (bar) {
            bar.value = Number(data.percent) || 0;
            bar.hidden = !ACTIVE[data.status];
        }
        var link = widget.querySelector("[data-export-download]");
        if (link) {
            var url = isLocalPath(data.download_url) ? data.download_url : "";
            if (url) link.setAttribute("href", url);
            link.hidden = !url;
        }
    }

    function watch(widget) {
        var url = widget.getAttribute("data-export-status-url");
        if (!isLocalPath(url)) return;
        var backoff = window.I2GPollBackoff;
        var gate = backoff ? backoff.createGate({ baseMs: INTERVAL_MS }) : null;
        var errors = 0;
        var timer = null;
        var pending = false; // one request at a time: a slow answer never stacks up overlapping polls

        function stop() {
            if (timer !== null) window.clearInterval(timer);
            timer = null;
        }

        function poll() {
            if (pending || (gate && gate.blocked())) return;
            pending = true;
            window.fetch(url, { credentials: "same-origin", headers: { Accept: "application/json" } })
                .then(function (response) {
                    if (response.status === 429) {
                        if (gate) gate.refused(backoff.retryAfterMs(response, null));
                        return null;
                    }
                    if (gate) gate.succeeded();
                    if (!response.ok) throw new Error("status " + response.status);
                    return response.json();
                })
                .then(function (data) {
                    if (!data) return;
                    errors = 0;
                    render(widget, data);
                    if (!ACTIVE[data.status]) {
                        stop();
                        // Only the read-only detail page has actions. Refresh its server-rendered
                        // metadata and download/retry controls once, leaving other list rows alone.
                        if (document.querySelector("[data-export-actions]")) window.location.reload();
                    }
                })
                .catch(function () {
                    errors += 1;
                    if (errors >= MAX_ERRORS) stop();
                })
                .then(function () {
                    pending = false;
                });
        }

        timer = window.setInterval(poll, INTERVAL_MS);
    }

    function start() {
        var widgets = document.querySelectorAll("[data-export-status-url]");
        for (var i = 0; i < widgets.length; i += 1) {
            if (ACTIVE[widgets[i].getAttribute("data-status")]) watch(widgets[i]);
        }
    }

    if (document.readyState === "loading") {
        document.addEventListener("DOMContentLoaded", start);
    } else {
        start();
    }
})();
