/**
 * The form side of the Winners display page (winners_display_preview.js runs the preview): comparing settings,
 * showing a 400's field errors beside the fields, keeping each award label's "where this label comes from" hint in step
 * with what is typed, Reset to defaults, the preview's notes, the warning before leaving with unsaved changes, and the
 * typed confirmation a Save needs only when it turns Show winners on or off. The Custom HTML card's own buttons are in
 * winners_display_custom_html.js.
 */
(function () {
    "use strict";

    var LABEL_PREFIX = "award_label_";
    var SIZE_PREFIX = "size_"; // a text size's drop-down, e.g. size_heading (winners_form.py SIZE_FIELD_PREFIX)
    var REVEAL_CONFIRM = "reveal_confirm"; // the typed phrase: for Save only, never a setting or a preview change
    var EDIT_EVENT = "i2g-winners-display-edit"; // a custom HTML block added, removed or moved: no "input" event

    /** A drop-down's value: as the page rendered it (its ``selected`` option, else the first) or as it is now. */
    function selectValue(select, asRendered) {
        var chosen = asRendered
            ? Array.prototype.filter.call(select.options, function (option) { return option.defaultSelected; })[0]
            : select.options[select.selectedIndex];
        chosen = chosen || select.options[0];
        return chosen ? chosen.value : "";
    }

    /** The form as a string, to compare settings: as the page rendered it (``asRendered``) or as it is now. */
    function serialize(form, asRendered) {
        return Array.prototype.map.call(form.elements, function (field) {
            if (!field.name || field.name === "csrfmiddlewaretoken" || field.name === REVEAL_CONFIRM) return "";
            if (field.type === "submit") return "";
            if (field.type === "checkbox" || field.type === "radio") {
                return (asRendered ? field.defaultChecked : field.checked) ? field.name + "=" + field.value : "";
            }
            if (field.type === "select-one") return field.name + "=" + encodeURIComponent(selectValue(field, asRendered));
            return field.name + "=" + encodeURIComponent(asRendered ? field.defaultValue : field.value);
        }).filter(Boolean).join("&");
    }

    /** Replaces every field's live errors with ``errors`` ({field name: [message, ...]}); text only, never HTML. */
    function showErrors(form, errors) {
        form.querySelectorAll("[data-field-errors]").forEach(function (box) {
            var name = box.dataset.fieldErrors;
            var messages = Array.isArray(errors[name]) ? errors[name] : [];
            var list = document.createElement("ul");
            list.className = "errorlist";
            messages.forEach(function (text) {
                list.appendChild(document.createElement("li")).textContent = String(text);
            });
            box.replaceChildren(messages.length ? list : "");
            var field = form.elements.namedItem(name);
            if (field && field.setAttribute) field.setAttribute("aria-invalid", messages.length ? "true" : "false");
        });
    }

    /** The same order as the site and as the hint the page rendered: typed here, else the sheet's, else the default. */
    function updateLabelHint(input) {
        var row = input.closest("[data-label-row]");
        var hint = row && row.querySelector("[data-label-source]");
        if (!hint) return;
        var typed = input.value.replace(/\s+/g, " ").trim();
        var sheet = row.dataset.sheetLabel || "";
        if (typed) hint.textContent = "Typed here: " + typed + (sheet ? " (the sheet says " + sheet + ")" : "");
        else hint.textContent = sheet ? "From the sheet: " + sheet : "Default: " + (row.dataset.defaultLabel || "");
    }

    /**
     * Fills the display settings from ``defaults``, text sizes included; nothing is saved. Show winners (the reveal)
     * and the custom HTML blocks, which only their own Remove buttons take away, are left alone.
     */
    function resetToDefaults(form, defaults) {
        form.elements.namedItem("heading").value = defaults.heading;
        form.elements.namedItem("show_event_name").checked = defaults.show_event_name;
        form.elements.namedItem("grand_show").checked = defaults.grand.show;
        form.querySelectorAll("input[name=grand_style]").forEach(function (radio) {
            radio.checked = radio.value === defaults.grand.style;
        });
        form.elements.namedItem("tracks_show").checked = defaults.tracks.show;
        form.querySelectorAll("input[name^=" + LABEL_PREFIX + "]").forEach(function (input) {
            input.value = "";
            updateLabelHint(input);
        });
        form.querySelectorAll("select[name^=" + SIZE_PREFIX + "]").forEach(function (select) {
            var size = (defaults.sizes || {})[select.name.slice(SIZE_PREFIX.length)];
            if (size) select.value = size;
        });
    }

    function showNotes(list, notes) {
        list.replaceChildren.apply(list, notes.map(function (note) {
            var item = document.createElement("li");
            item.dataset.level = String(note.level || "info");
            item.textContent = String(note.text || "");
            return item;
        }));
    }

    /**
     * Calls ``onEdit(delayMs)`` after each edit: ``typingMs`` while typing in a text field or a text area, ``changeMs``
     * otherwise. The label hints are brought in line first, in case the browser restored typed values the page did not
     * render.
     */
    function watch(form, onEdit, typingMs, changeMs) {
        form.querySelectorAll("input[name^=" + LABEL_PREFIX + "]").forEach(updateLabelHint);
        form.addEventListener("input", function (event) {
            var target = event.target;
            if (!target || !target.name || target.name === REVEAL_CONFIRM) return;
            if (target.name.indexOf(LABEL_PREFIX) === 0) updateLabelHint(target);
            onEdit(target.type === "text" || target.type === "textarea" ? typingMs : changeMs);
        });
        form.addEventListener("change", function (event) {
            if (event.target && event.target.name && event.target.name !== REVEAL_CONFIRM) onEdit(changeMs);
        });
        form.addEventListener(EDIT_EVENT, function () {
            onEdit(changeMs);
        });
    }

    /** The preview request's body: the settings as typed, without the confirmation phrase. */
    function settingsData(form) {
        var data = new FormData(form);
        data.delete(REVEAL_CONFIRM);
        return data;
    }

    /**
     * Shows the typed confirmation (and requires it) only while Show winners differs from the saved value, which the
     * box carries in ``data-saved``: every other Save stays one click. The server checks the phrase either way.
     */
    function watchReveal(form) {
        var box = form.querySelector("[data-reveal-confirm]");
        var checkbox = form.elements.namedItem("show_winners");
        var input = form.elements.namedItem(REVEAL_CONFIRM);
        if (!box || !checkbox || !input) return;
        var saved = box.dataset.saved === "true";
        function update() {
            var changing = checkbox.checked !== saved;
            box.hidden = !changing;
            input.disabled = !changing;
            input.required = changing;
        }
        checkbox.addEventListener("change", update);
        update();
    }

    /** Asks before leaving while ``isUnsaved()``; submitting the form (Save) is not leaving. */
    function guardUnsaved(form, isUnsaved) {
        var submitting = false;
        form.addEventListener("submit", function () {
            submitting = true;
        });
        window.addEventListener("beforeunload", function (event) {
            if (submitting || !isUnsaved()) return;
            event.preventDefault();
            event.returnValue = "";
        });
    }

    window.I2GWinnersDisplayForm = {
        serialize: serialize,
        showErrors: showErrors,
        updateLabelHint: updateLabelHint,
        resetToDefaults: resetToDefaults,
        showNotes: showNotes,
        watch: watch,
        settingsData: settingsData,
        guardUnsaved: guardUnsaved,
    };

    // The confirmation must work even when the preview cannot start, so it is wired here, not by the preview script.
    var pageForm = document.getElementById("winners-display-form");
    if (pageForm) watchReveal(pageForm);
}());
