/**
 * Live preview on the registration sheet-sync page. When the spreadsheet, worksheet, header row or a field's
 * include / label / column setting changes, the unsaved settings form is posted to the read-only preview view
 * (admin/registration_sheet/live_preview.py) and its answer replaces the preview card. Nothing is saved. A saved
 * spreadsheet (data-auto-load) is also read once as the page opens; the server never reads Google to render the page.
 *
 * Each preview reads the spreadsheet: four Sheets API reads, six with the tab list, out of the 60 a minute that the
 * service account shares with every sync job (docs/integrations/google-sheets/operations.md). So requests wait for
 * typing to pause, go one at a time at most every six seconds, give up after 30 seconds, skip settings already shown,
 * and back off after a 429, which Google's read quota or the site's own request limiter can send
 * (admin/js/poll-backoff.js). The tab list is read again only when the spreadsheet, worksheet or header row changed;
 * otherwise the last one stays.
 */
(function () {
    "use strict";

    var panel = document.getElementById("sheet-sync-preview-panel");
    var form = document.getElementById("sheet-sync-settings-form");
    if (!panel || !form || !panel.dataset.livePreviewUrl || !window.fetch || !window.FormData || !window.AbortController) return;

    var WATCHED = /^(spreadsheet|worksheet_id|header_row|field_\d+_(enabled|label|column))$/;
    var TYPING_MS = 1200; // after the last keystroke in a text field
    var CHANGE_MS = 300; // after a checkbox, or a text field losing focus
    var MIN_GAP_MS = 6000; // between two requests: at most 40 reads a minute, 60 with the tab list each time
    var TIMEOUT_MS = 30000; // a request not answered by then is given up, so later changes are not stuck behind it
    var status = form.querySelector("[data-live-preview-status]");
    var columnOptions = document.getElementById("sheet-column-options");
    var backoff = window.I2GPollBackoff;
    var gate = backoff ? backoff.createGate({ baseMs: 5000, maxMs: 120000 }) : null;
    var timer = null;
    var busy = false;
    var queued = false;
    var force = false;
    var lastShown = null; // the settings the card shows
    var lastSource = null; // the spreadsheet, worksheet and header row the tab list was read for
    var lastStart = 0;

    function settings() {
        var data = new FormData(form);
        data.delete("csrfmiddlewaretoken");
        return new URLSearchParams(data).toString();
    }

    function source() {
        return ["spreadsheet", "worksheet_id", "header_row"].map(function (name) {
            var input = form.elements.namedItem(name);
            return input ? input.value.trim() : "";
        }).join("\n");
    }

    function currentTabs() {
        return panel.querySelector("[data-preview-tabs]:not([data-tabs-kept])");
    }

    function setStatus(text, state) {
        if (!status) return;
        status.textContent = text;
        status.dataset.state = state || "";
    }

    function schedule(delay) {
        if (timer) clearTimeout(timer);
        timer = setTimeout(function () {
            timer = null;
            refresh();
        }, Math.max(0, delay));
    }

    function refresh() {
        if (busy) {
            queued = true;
            return;
        }
        if (gate && gate.blocked()) return schedule(gate.remainingMs());
        var wait = lastStart + MIN_GAP_MS - Date.now();
        if (wait > 0) return schedule(wait);
        var shown = settings();
        if (shown === lastShown && !force) return;
        var data = new FormData(form);
        var from = source();
        data.append("live_tabs", force || from !== lastSource || !currentTabs() ? "1" : "0");
        force = false;
        busy = true;
        lastStart = Date.now();
        panel.setAttribute("aria-busy", "true");
        setStatus("Reading the spreadsheet for the settings below…", "busy");
        var controller = new AbortController();
        var deadline = setTimeout(function () {
            controller.abort(); // also stops a body still arriving
        }, TIMEOUT_MS);
        fetch(panel.dataset.livePreviewUrl, {
            method: "POST",
            body: data,
            credentials: "same-origin",
            headers: { "X-Requested-With": "XMLHttpRequest" },
            signal: controller.signal,
        }).then(function (response) {
            return response.text().then(function (html) {
                show(response, html, shown, from, data.get("live_tabs") === "1");
            });
        }).catch(function () {
            setStatus(controller.signal.aborted
                ? "The preview took too long to update. It tries again at the next change."
                : "The preview could not be updated. It tries again at the next change.", "error");
        }).then(function () {
            clearTimeout(deadline);
            busy = false;
            panel.setAttribute("aria-busy", "false");
            if (queued) {
                queued = false;
                refresh();
            }
        });
    }

    function show(response, html, shown, from, readTabs) {
        if (response.redirected) {
            setStatus("Sign in again to update the preview.", "error");
            return;
        }
        if (response.status === 429 && gate) {
            var wait = gate.refused(backoff.retryAfterMs(response));
            // Not "Google": the site's request limiter answers 429 too, before the view runs.
            setStatus("Requests are limited for a moment; the preview updates " + backoff.waitText(wait) + ".", "busy");
            force = force || readTabs; // the retry reads the tab list again if this request was to
            schedule(wait);
            return;
        }
        if (gate) gate.succeeded();
        if (response.status !== 200 && response.status !== 400) {
            setStatus("The preview could not be updated (error " + response.status + ").", "error");
            return;
        }
        var tabs = currentTabs();
        panel.innerHTML = html;
        var kept = panel.querySelector("[data-tabs-kept]");
        if (kept && tabs) kept.replaceWith(tabs);
        lastShown = shown;
        lastSource = response.status === 200 && (readTabs || tabs) ? from : null;
        revealRefresh();
        var options = panel.querySelector("template[data-column-options]");
        if (columnOptions && options) columnOptions.innerHTML = options.innerHTML;
        var card = panel.querySelector("[data-preview-summary]");
        setStatus(card ? "Preview: " + card.dataset.previewSummary : "", card ? card.dataset.previewState : "");
        document.dispatchEvent(new CustomEvent("sheet-sync:preview")); // the table editor redraws from the new card
    }

    function revealRefresh() {
        var button = panel.querySelector("[data-live-preview-refresh]");
        if (button) button.hidden = !panel.querySelector("[data-preview-summary][data-preview-state]:not([data-preview-state=empty])");
    }

    function changed(event, delay) {
        var target = event.target;
        if (target && target.name && WATCHED.test(target.name)) schedule(delay);
    }

    form.addEventListener("input", function (event) {
        var typing = event.target && (event.target.type === "text" || event.target.type === "number");
        changed(event, typing ? TYPING_MS : CHANGE_MS);
    });
    form.addEventListener("change", function (event) {
        changed(event, CHANGE_MS);
    });

    panel.addEventListener("click", function (event) {
        var use = event.target.closest("[data-use-worksheet]");
        var again = event.target.closest("[data-live-preview-refresh]");
        if (again) {
            force = true;
            schedule(0);
        }
        if (!use) return;
        var input = form.elements.namedItem("worksheet_id");
        if (!input || input.disabled) return;
        input.value = use.dataset.useWorksheet;
        setStatus("Worksheet ID set to " + input.value + ". Save settings to keep it.", "busy");
        input.dispatchEvent(new Event("change", { bubbles: true }));
    });

    // The table editor asks for a read when staff choose Load the worksheet (the page itself never contacts Google).
    window.I2GSheetSyncPreview = {
        load: function () {
            force = true;
            schedule(0);
        },
    };

    // A card the page rendered (Check connection, Preview changes) already shows the settings in the form.
    if (panel.querySelector("[data-preview-state]:not([data-preview-state=empty])")) {
        lastShown = settings();
        lastSource = currentTabs() ? source() : null;
    }
    revealRefresh();
    setStatus("The preview above follows changes to the connection, header row and columns. Nothing is saved until Save settings.", "");
    if (panel.dataset.autoLoad && !lastShown) {
        force = true;
        schedule(0);
    }
}());
