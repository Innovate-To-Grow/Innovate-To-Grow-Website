/**
 * Help with the custom HTML blocks of the Winners display page (_winners_custom_html_row.html): above each HTML box,
 * Start from an example buttons put one of the page's examples in the box, and Insert synced info buttons add a code
 * such as {{winner 1}} where the cursor is (at the end until the admin puts the cursor in the box), which the site
 * fills in (winnersPlaceholders.ts). Both edit the box as typing does: the preview follows and, where the browser
 * allows, Undo works. The buttons and the table of synced info follow the latest preview's values, so a typed heading
 * or award label shows before Save ("i2g-winners-placeholders", winners_display_preview.js); a block added by
 * winners_display_custom_html.js gets its buttons on "i2g-winners-display-edit". View-only admins get none.
 */
(function () {
    "use strict";

    var EDIT_EVENT = "i2g-winners-display-edit";
    var VALUES_EVENT = "i2g-winners-placeholders";
    var SHORT = 40; // characters of a value on its button; the tooltip has all of it
    var NOT_PLACING = ["Tab", "Shift", "Control", "Alt", "Meta", "Escape"]; // keys that leave the cursor where it was

    var form = document.getElementById("winners-display-form");
    var card = form && form.querySelector("[data-custom-html]");
    var list = card && card.querySelector("[data-custom-html-list]");
    if (!list || card.closest("fieldset[disabled]")) return;
    var template = card.querySelector("[data-custom-html-template]");
    var starterField = template && template.content.querySelector("textarea");
    var starter = starterField ? starterField.defaultValue : "";
    var examples = readList("winners-custom-html-examples");
    var groups = readList("winners-display-saved", "placeholders");
    var placed = new WeakSet(); // the boxes the admin has put the cursor in

    /** A list from one of the page's JSON scripts (or one of its keys); an empty one when it is missing or broken. */
    function readList(id, key) {
        var node = document.getElementById(id);
        try {
            var data = node ? JSON.parse(node.textContent) : null;
            var value = key && data ? data[key] : data;
            return Array.isArray(value) ? value : [];
        } catch (error) {
            return [];
        }
    }

    function rows() {
        return list.querySelectorAll("[data-custom-html-row]");
    }

    function element(tag, className, text) {
        var node = document.createElement(tag);
        if (className) node.className = className;
        if (text) node.textContent = text;
        return node;
    }

    function describe(button, entry) {
        var value = entry.value || "";
        var shown = value.length > SHORT ? value.slice(0, SHORT - 1).replace(/\s+$/, "") + "…" : value;
        button.textContent = entry.label + " — " + (shown || "(blank)");
        button.title = "Adds " + entry.token + (value ? ", which shows: " + value : ", which is blank now");
    }

    function cluster(group) {
        var box = element("div", "winners-placeholder-group");
        box.setAttribute("role", "group");
        box.setAttribute("aria-label", group.title);
        box.appendChild(element("span", "winners-placeholder-caption", group.title));
        group.entries.forEach(function (entry) {
            var button = element("button", "winners-placeholder-chip");
            button.type = "button";
            button.dataset.placeholderToken = entry.token;
            describe(button, entry);
            box.appendChild(button);
        });
        return box;
    }

    /** The groups as buttons: the event's and each grand award's, then the track winners folded away (they are many). */
    function build(box) {
        var more = element("details", "winners-placeholder-tracks");
        var tracks = 0;
        box.replaceChildren();
        groups.forEach(function (group) {
            if (group.kind === "track") tracks += 1;
            (group.kind === "track" ? more : box).appendChild(cluster(group));
        });
        if (!tracks) return;
        more.insertBefore(element("summary", "", "Track winners (" + tracks + ")"), more.firstChild);
        box.appendChild(more);
    }

    /** Builds a block's buttons, or only updates their values while the same synced info is on offer. */
    function showChips(row, tokens, entries) {
        var box = row.querySelector("[data-placeholder-chips]");
        if (!box) return;
        if (box.dataset.tokens !== tokens) {
            box.dataset.tokens = tokens;
            build(box);
        } else {
            box.querySelectorAll("[data-placeholder-token]").forEach(function (button) {
                describe(button, entries[button.dataset.placeholderToken]);
            });
        }
        box.closest("[data-placeholder-insert]").hidden = !groups.length;
    }

    function showExamples(row) {
        var box = row.querySelector("[data-custom-html-examples]");
        if (!box || box.childElementCount || !examples.length) return;
        box.appendChild(element("span", "winners-placeholder-caption", "Start from an example:"));
        examples.forEach(function (example) {
            var button = element("button", "winners-display-button", example.label);
            button.type = "button";
            button.dataset.customHtmlExample = example.key;
            box.appendChild(button);
        });
        box.hidden = false;
    }

    function showAll() {
        var entries = {};
        var tokens = JSON.stringify(groups.map(function (group) {
            return [group.title].concat(group.entries.map(function (entry) {
                entries[entry.token] = entry;
                return entry.token;
            }));
        }));
        rows().forEach(function (row) {
            showExamples(row);
            showChips(row, tokens, entries);
        });
        card.querySelectorAll("[data-placeholder-now]").forEach(function (cell) {
            var entry = entries[cell.getAttribute("data-placeholder-now")];
            if (entry) cell.textContent = entry.value || "(blank)";
        });
    }

    /** Replaces start..end of the box with text as typing would: the browser's own edit (Undo works), else by hand. */
    function put(field, text, start, end) {
        var typed;
        field.focus();
        field.setSelectionRange(start, end);
        try {
            typed = document.execCommand("insertText", false, text);
        } catch (error) {
            typed = false; // a browser without it: by hand below
        }
        if (!typed) {
            field.setRangeText(text, start, end, "end");
            field.dispatchEvent(new Event("input", { bubbles: true }));
        }
        placed.add(field);
    }

    function insert(row, token) {
        var field = row.querySelector("textarea");
        var start = placed.has(field) ? field.selectionStart : field.value.length;
        put(field, token, start, placed.has(field) ? field.selectionEnd : start);
    }

    function isUntouched(text) {
        var html = text.trim();
        return !html || html === starter.trim() || examples.some(function (example) {
            return example.html.trim() === html;
        });
    }

    function useExample(row, key) {
        var example = examples.filter(function (item) {
            return item.key === key;
        })[0];
        var field = row.querySelector("textarea");
        var question = example && "Replace this block's HTML with the “" + example.label + "” example?";
        if (!example || (!isUntouched(field.value) && !window.confirm(question))) return;
        put(field, example.html, 0, field.value.length);
    }

    function notePlaced(event) {
        var key = event.type === "keyup" ? event.key : "";
        if (event.target.tagName === "TEXTAREA" && NOT_PLACING.indexOf(key) < 0) placed.add(event.target);
    }

    ["mouseup", "keyup", "input"].forEach(function (name) {
        list.addEventListener(name, notePlaced);
    });
    list.addEventListener("mousedown", function (event) {
        // A click would move the focus, and with it the cursor, out of the box before the button runs.
        if (event.target.closest("[data-placeholder-token]")) event.preventDefault();
    });
    list.addEventListener("click", function (event) {
        var button = event.target.closest("button");
        var row = button && button.closest("[data-custom-html-row]");
        if (!row) return;
        if (button.dataset.placeholderToken) insert(row, button.dataset.placeholderToken);
        else if (button.dataset.customHtmlExample) useExample(row, button.dataset.customHtmlExample);
    });
    form.addEventListener(EDIT_EVENT, showAll);
    form.addEventListener(VALUES_EVENT, function (event) {
        if (!Array.isArray(event.detail)) return;
        groups = event.detail;
        showAll();
    });
    showAll();
}());
