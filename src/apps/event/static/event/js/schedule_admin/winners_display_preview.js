/**
 * Live preview on a schedule's Winners display page (event/admin/schedule/winners_display.py). A change POSTs the
 * unsaved form to the read-only preview endpoint, which validates it like Save and answers with the schedule's winners
 * and the normalized settings; the page hands them to the site's preview frame (winners_display_frame.js), which renders
 * the real winners section. Requests wait for typing to pause, go one at a time, skip settings already shown, give up
 * after 10 s and back off after a 429 (admin/js/poll-backoff.js). Each render carries a sequence number, and the status
 * line calls the preview current only once the frame confirms the latest one. A 400's field errors show beside the
 * fields while the preview keeps the last valid settings. The form helpers are in winners_display_form.js.
 */
(function () {
    "use strict";

    var form = document.getElementById("winners-display-form");
    var panel = document.getElementById("winners-display-preview");
    var savedData = document.getElementById("winners-display-saved");
    var helpers = window.I2GWinnersDisplayForm;
    if (!form || !panel || !savedData || !helpers || !window.I2GWinnersPreviewFrame) return;

    var TYPING_MS = 400; // after the last keystroke in a text field
    var CHANGE_MS = 100; // after a checkbox or a radio button
    var MIN_GAP_MS = 250; // between two requests (database reads only)
    var TIMEOUT_MS = 10000; // a request not answered by then is given up
    var url = panel.dataset.previewUrl || "";
    var statusLine = panel.querySelector("[data-preview-status]");
    var busyLine = panel.querySelector("[data-preview-busy]");
    var notesList = panel.querySelector("[data-preview-notes]");
    var backoff = window.I2GPollBackoff;
    var gate = backoff && url ? backoff.createGate({ baseMs: 2000, maxMs: 60000 }) : null;
    var defaults = JSON.parse(document.getElementById("winners-display-defaults").textContent);
    var payload = JSON.parse(savedData.textContent).payload; // the last valid settings: what the frame shows
    var bound = form.hasAttribute("data-form-bound"); // re-rendered after a refused Save: nothing on it is saved
    var initial = helpers.serialize(form, true);
    var lastShown = bound ? null : initial;
    var seq = 0;
    var ackedSeq = 0;
    var timer = null;
    var busy = false;
    var queued = false;
    var lastStart = 0;
    var problem = "";

    function isUnsaved() {
        return bound || helpers.serialize(form, false) !== initial;
    }

    function setStatus(text, state) {
        statusLine.textContent = text;
        statusLine.dataset.state = state || "";
    }

    function setBusy(on) {
        panel.setAttribute("aria-busy", on ? "true" : "false");
        if (busyLine) busyLine.hidden = !on;
    }

    // Screen readers hear only the final state: the status changes once nothing is waiting any more.
    function settle() {
        if (busy || queued || timer || seq !== ackedSeq || !frame || !frame.isReady()) return;
        setBusy(false);
        if (problem) return setStatus(problem, "error");
        setStatus(isUnsaved() ? "Preview: your unsaved settings." : "Preview: the saved settings.", "current");
    }

    function render() {
        if (!frame || !frame.isReady()) return;
        seq += 1;
        setBusy(true);
        frame.post(seq, payload);
    }

    function schedule(delay) {
        if (!url) return;
        if (timer) clearTimeout(timer);
        // Leaving a text field fires "change" with nothing new: no "Updating the preview…" flash for that.
        if (helpers.serialize(form, false) !== lastShown) setBusy(true);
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
        var shown = helpers.serialize(form, false);
        if (shown === lastShown) return settle();
        busy = true;
        lastStart = Date.now();
        var controller = new AbortController();
        var deadline = setTimeout(function () {
            controller.abort();
        }, TIMEOUT_MS);
        fetch(url, {
            method: "POST",
            body: helpers.settingsData(form),
            credentials: "same-origin",
            headers: { "X-Requested-With": "XMLHttpRequest" },
            signal: controller.signal,
        }).then(function (response) {
            return handle(response, shown);
        }).catch(function () {
            problem = controller.signal.aborted
                ? "The preview took too long to update. It tries again at the next change."
                : "The preview could not be updated. It tries again at the next change.";
        }).then(function () {
            clearTimeout(deadline);
            busy = false;
            if (queued) {
                queued = false;
                refresh();
            }
            settle();
        });
    }

    function handle(response, shown) {
        if (response.redirected) {
            problem = "Sign in again to update the preview.";
            return;
        }
        if (response.status === 429 && gate) {
            var wait = gate.refused(backoff.retryAfterMs(response));
            setStatus("Requests are limited for a moment; the preview updates " + backoff.waitText(wait) + ".", "busy");
            schedule(wait);
            return;
        }
        if (gate) gate.succeeded();
        return response.json().then(function (data) {
            if (response.status === 400 && data && data.errors) {
                helpers.showErrors(form, data.errors);
                lastShown = shown;
                problem = "Correct the highlighted settings. The preview shows the last valid ones.";
            } else if (response.status !== 200 || !data || !data.payload) {
                problem = "The preview could not be updated (error " + response.status + ").";
            } else {
                helpers.showErrors(form, {});
                if (notesList) helpers.showNotes(notesList, data.notes || []);
                // The synced info with these settings' values, for the custom HTML buttons and table.
                if (Array.isArray(data.placeholders)) {
                    form.dispatchEvent(new CustomEvent("i2g-winners-placeholders", { detail: data.placeholders }));
                }
                problem = "";
                lastShown = shown;
                payload = data.payload;
                render();
            }
        });
    }

    var frame = window.I2GWinnersPreviewFrame.create(panel.querySelector("[data-preview-frame]"),
        panel.querySelector("[data-preview-stage]"), {
            ready: render,
            rendered: function (renderedSeq) {
                if (renderedSeq !== seq) return; // an older render: a newer one is on its way
                ackedSeq = renderedSeq;
                settle();
            },
            unavailable: function (text) {
                setBusy(false);
                setStatus(text + " Save still works.", "error");
            },
        });

    helpers.watch(form, schedule, TYPING_MS, CHANGE_MS);
    helpers.guardUnsaved(form, isUnsaved);
    panel.querySelectorAll("[data-device]").forEach(function (button, index, buttons) {
        button.addEventListener("click", function () {
            if (frame) frame.setDevice(button.dataset.device);
            buttons.forEach(function (other) {
                other.setAttribute("aria-pressed", other === button ? "true" : "false");
            });
        });
    });
    var reset = form.querySelector("[data-reset-defaults]");
    if (reset && url) {
        reset.hidden = false;
        reset.addEventListener("click", function () {
            helpers.resetToDefaults(form, defaults);
            schedule(0);
        });
    }
    if (frame) setStatus("Loading the preview…", "busy");
    if (frame && (lastShown === null || helpers.serialize(form, false) !== initial)) schedule(0);
}());
