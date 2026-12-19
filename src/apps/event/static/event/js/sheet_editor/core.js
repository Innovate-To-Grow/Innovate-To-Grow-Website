/**
 * The table editor on the registration sheet-sync page: the selected tab drawn as a grid (from the preview card's
 * canvas, services/registration_sheet_sync/preview/canvas.py) with the registration table placed on it.
 *
 * Staff drag the table's handle to a cell, which becomes the table's top-left corner: the header row and each
 * included field's Sheet column (consecutive, in the table's order) are filled in on the settings form below. Fields
 * are reordered by dragging their header, renamed by double-clicking it, and turned off with ×. Every edit only
 * changes the form, whose change events update the live preview (registration_sheet_sync_preview.js); nothing is
 * saved until Save settings.
 *
 * Once the tab is managed, the sync follows its columns wherever they are moved in Google Sheets, and mappings no
 * longer apply (worksheet/columns.py), so the settings no longer place the table: dragging it opens a review that
 * moves it on the worksheet (move.js), and fields can still be turned on or off. The editor never reads the
 * spreadsheet itself: the preview card brings the canvas.
 *
 * The editor is split into six scripts loaded in order (sheet_sync.html): core (state, helpers, the field model),
 * place (what an edit does to the form), move (moving a synced table), draw (the grid), panel (notes, tray, render)
 * and events (input, startup).
 * They share window.I2GSheetEditor.
 */
window.I2GSheetEditor = (function () {
    "use strict";

    var root = document.querySelector("[data-sheet-editor]");
    var form = document.getElementById("sheet-sync-settings-form");
    if (!root || !form) return null;
    var E = {
        root: root,
        form: form,
        body: root.querySelector("[data-editor-body]"),
        readonly: root.hasAttribute("data-readonly"),
        GHOST_ROWS: 3, // new-registration rows drawn below the table
        EXTRA_ROWS: 6, // blank rows drawn after them, to drag the table down into
        canvas: null,
        drag: null,
        order: null, // the table's field keys, left to right, as staff arranged them
        renaming: null,
        reveal: true, // scroll to the table at the next draw
        moving: null, // the cell a synced table is being moved to, while its review opens (move.js)
    };

    E.letter = function (column) {
        var letters = "";
        while (column > 0) {
            var rest = (column - 1) % 26;
            letters = String.fromCharCode(65 + rest) + letters;
            column = Math.floor((column - 1) / 26);
        }
        return letters;
    };

    E.columnNumber = function (text) {
        var value = String(text || "").trim().toUpperCase();
        if (/^\d+$/.test(value)) return parseInt(value, 10) || null;
        if (!/^[A-Z]{1,3}$/.test(value)) return null;
        var number = 0;
        for (var index = 0; index < value.length; index++) number = number * 26 + value.charCodeAt(index) - 64;
        return number;
    };

    E.span = function (first, last) {
        return first === last ? E.letter(first) : E.letter(first) + "–" + E.letter(last);
    };

    E.el = function (tag, className, text) {
        var node = document.createElement(tag);
        if (className) node.className = className;
        if (text !== undefined && text !== null) node.textContent = text;
        return node;
    };

    E.inputFor = function (key, part) {
        var row = E.form.querySelector('tr[data-sync-field="' + (window.CSS && CSS.escape ? CSS.escape(key) : key) + '"]');
        return row ? row.querySelector('[name$="_' + part + '"]') : null;
    };

    E.headerInput = function () {
        return E.form.elements.namedItem("header_row");
    };

    E.syncMode = function () {
        var checked = E.form.querySelector('input[name="sync_mode"]:checked');
        return checked ? checked.value : "automatic";
    };

    E.setValue = function (input, value, kind) {
        if (!input || input.disabled) return;
        if (input.type === "checkbox") {
            if (input.checked === value) return;
            input.checked = value;
        } else {
            if (input.value === String(value)) return;
            input.value = String(value);
        }
        input.dispatchEvent(new Event(kind || "change", { bubbles: true }));
    };

    // The fields as the form has them now, with the column each one is drawn in.
    E.model = function () {
        var headerRow = parseInt((E.headerInput() || {}).value, 10) || E.canvas.header_row;
        var managed = E.canvas.managed;
        var fields = E.canvas.fields.map(function (field, index) {
            var enabledInput = E.inputFor(field.key, "enabled");
            var labelInput = E.inputFor(field.key, "label");
            var explicit = E.columnNumber((E.inputFor(field.key, "column") || {}).value);
            var enabled = field.required || (enabledInput ? enabledInput.checked : field.enabled);
            var column = field.locked ? field.column : explicit || (enabled ? field.column : null);
            var label = (labelInput && labelInput.value.trim()) || field.label;
            var header = !managed && column ? E.cellText(headerRow, column).trim() : "";
            var row = labelInput ? labelInput.closest("tr") : null;
            var custom = row && row.dataset.defaultLabel !== undefined && label !== row.dataset.defaultLabel;
            // A column taken over keeps its header text unless the label was changed (worksheet/columns.py).
            var kept = !!header && !custom && header.toLowerCase() !== label.toLowerCase();
            return {
                key: field.key,
                index: index,
                label: field.locked ? field.label : kept ? header : label,
                form_label: label,
                enabled: enabled,
                required: field.required,
                locked: field.locked,
                explicit: !!explicit,
                column: column,
                kept: kept,
                replaces: custom && header && header.toLowerCase() !== label.toLowerCase() ? header : "",
            };
        });
        var included = fields.filter(function (field) {
            return field.enabled;
        });
        if (E.order) {
            var position = {};
            E.order.forEach(function (key, index) {
                position[key] = index;
            });
            included.sort(function (a, b) {
                var pa = position[a.key] === undefined ? 1e6 + a.index : position[a.key];
                var pb = position[b.key] === undefined ? 1e6 + b.index : position[b.key];
                return pa - pb;
            });
        } else {
            included.sort(function (a, b) {
                return (a.column || 1e6 + a.index) - (b.column || 1e6 + b.index);
            });
        }
        var columns = included.map(function (field) {
            return field.column;
        }).filter(Boolean);
        var start = columns.length ? Math.min.apply(null, columns) : 1;
        var sorted = columns.slice().sort(function (a, b) {
            return a - b;
        });
        var together = sorted.length === included.length && sorted.every(function (column, index) {
            return column === sorted[0] + index;
        });
        var total = E.canvas.rows.length + E.canvas.more_rows;
        return {
            headerRow: headerRow,
            managed: managed,
            fields: fields,
            included: included,
            excluded: fields.filter(function (field) {
                return !field.enabled;
            }),
            byColumn: fields.reduce(function (map, field) {
                if (field.column) map[field.column] = field;
                return map;
            }, {}),
            start: start,
            together: together,
            explicit: included.some(function (field) {
                return field.explicit;
            }),
            total: total,
            nextRow: Math.max(headerRow, total) + 1,
        };
    };

    return E;
}());
