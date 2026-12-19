/** The sheet-sync table editor: the notes, the left-out fields, the legend, and drawing it all (see core.js). */
(function (E) {
    "use strict";
    if (!E) return;

    E.notes = function (state) {
        var list = E.el("ul", "sheet-editor-notes");
        var add = function (text, kind) {
            list.appendChild(E.el("li", kind ? "is-" + kind : "", text));
        };
        var cols = state.included.map(function (field) {
            return field.column;
        }).filter(Boolean);
        if (state.managed) {
            add("This tab is already synced, so the table stays where it is. To move a column, move it in Google Sheets: the sync follows it. Fields you turn on are added at the right.", "info");
        } else if (cols.length) {
            add("Header in row " + state.headerRow + ", columns " + E.span(Math.min.apply(null, cols), Math.max.apply(null, cols)) + (state.explicit ? "." : ", placed automatically. Drag ⠿ to choose a place."));
        }
        if (!state.managed && state.included.length && !state.together) {
            add("The columns are not side by side. Drag ⠿ to put the table in one place.", "warn");
        }
        if (!state.managed) {
            var clashes = 0;
            var replaced = 0;
            var kept = 0;
            state.included.forEach(function (field) {
                if (!field.column) return;
                for (var row = state.headerRow + 1; row < state.nextRow && row <= E.canvas.rows.length; row++) {
                    if (E.cellText(row, field.column).trim()) clashes++;
                }
                if (field.replaces) replaced++;
                if (field.kept) kept++;
            });
            if (clashes) add(clashes + " cell" + (clashes === 1 ? "" : "s") + " under the header already hold content (red). Move the table to an empty area, or the preview may report conflicts.", "warn");
            if (kept) add(kept + " column" + (kept === 1 ? " already has a header" : "s already have headers") + " here: the sync takes " + (kept === 1 ? "it" : "them") + " over and keeps the header text.", "warn");
            if (replaced) add(replaced + " header cell" + (replaced === 1 ? "" : "s") + " would be replaced by the labels you set.", "warn");
        }
        if (state.nextRow > state.headerRow + 1) {
            var rows = state.headerRow + 2 === state.nextRow ? "Row " + (state.headerRow + 1) + " already holds" : "Rows " + (state.headerRow + 1) + "–" + (state.nextRow - 1) + " already hold";
            add(rows + " content, so the next new registration goes to row " + state.nextRow + ".", state.managed ? "" : "info");
        }
        (E.canvas.conflicts || []).forEach(function (conflict) {
            add("Conflict: " + conflict, "warn");
        });
        return list;
    };

    E.tray = function (state) {
        var box = E.el("div", "sheet-editor-tray");
        box.appendChild(E.el("span", "sheet-editor-tray-label", state.excluded.length ? "Left out:" : "Every field is in the table."));
        state.excluded.forEach(function (field) {
            var button = E.el("button", "sheet-editor-add", "+ " + field.label);
            button.type = "button";
            button.dataset.include = field.key;
            button.disabled = E.readonly;
            button.title = field.locked ? "Turn back on: it returns to its column " + E.letter(field.column) : "Add to the table";
            box.appendChild(button);
        });
        return box;
    };

    E.empty = function () {
        var spreadsheet = E.form.elements.namedItem("spreadsheet");
        var box = E.el("div", "sheet-editor-empty");
        if (!spreadsheet || !spreadsheet.value.trim()) {
            box.appendChild(E.el("p", "", "Enter a spreadsheet under Connection to place the table on it."));
            return box;
        }
        var panel = document.getElementById("sheet-sync-preview-panel");
        if (panel && panel.dataset.autoLoad && !E.loadFailed) {
            box.appendChild(E.el("p", "", "Reading the worksheet…"));
            return box;
        }
        box.appendChild(E.el("p", "", "Load the worksheet to see it and place the table."));
        if (!E.readonly && window.I2GSheetSyncPreview) {
            var button = E.el("button", "sheet-sync-button", "Load the worksheet");
            button.type = "button";
            button.dataset.load = "";
            box.appendChild(button);
        }
        return box;
    };

    E.render = function () {
        if (E.drag && E.drag.active) return;
        var scroll = E.body.querySelector(".sheet-editor-scroll");
        var keep = scroll ? { left: scroll.scrollLeft, top: scroll.scrollTop } : null;
        var focused = document.activeElement && document.activeElement.hasAttribute("data-grip");
        E.body.textContent = "";
        if (!E.canvas) {
            E.body.appendChild(E.empty());
            return;
        }
        var state = E.model();
        var toolbar = E.el("div", "sheet-editor-toolbar");
        toolbar.appendChild(E.el("strong", "sheet-editor-title", "“" + E.canvas.title + "”"));
        toolbar.appendChild(E.el("span", "sheet-editor-size", E.canvas.grid.rows + " rows × " + E.canvas.grid.columns + " columns"));
        if (!E.readonly && !state.managed && state.explicit) {
            var reset = E.el("button", "sheet-sync-button sheet-editor-reset", "Use automatic placement");
            reset.type = "button";
            reset.dataset.automatic = "";
            toolbar.appendChild(reset);
        }
        E.body.appendChild(toolbar);
        E.body.appendChild(E.notes(state));
        var wrap = E.el("div", "sheet-editor-scroll");
        wrap.tabIndex = 0;
        wrap.appendChild(E.draw());
        E.body.appendChild(wrap);
        E.body.appendChild(E.tray(state));
        E.body.appendChild(E.legend());
        if (keep && !E.reveal) {
            wrap.scrollLeft = keep.left;
            wrap.scrollTop = keep.top;
        } else {
            // A new canvas: scroll to the table, so a table far to the right is not off screen.
            var corner = wrap.querySelector("td.is-head");
            if (corner) {
                var rownum = wrap.querySelector(".sheet-editor-rownum");
                var box = wrap.getBoundingClientRect();
                var at = corner.getBoundingClientRect();
                wrap.scrollLeft = Math.max(0, at.left - box.left - (rownum ? rownum.offsetWidth : 0) - 24);
                wrap.scrollTop = Math.max(0, at.top - box.top - 120);
            }
        }
        E.reveal = false;
        if (focused) {
            var grip = E.body.querySelector("[data-grip]");
            if (grip) grip.focus();
        }
    };

    E.legend = function () {
        var list = E.el("ul", "sheet-editor-legend");
        [["is-head", "Table header"], ["is-new", "New registrations"], ["is-synced", "Already synced"], ["is-clash", "Content in the way"], ["is-beyond", "Columns the sync adds"]].forEach(function (item) {
            var entry = E.el("li");
            entry.appendChild(E.el("span", "sheet-editor-swatch " + item[0]));
            entry.appendChild(document.createTextNode(item[1]));
            list.appendChild(entry);
        });
        return list;
    };
}(window.I2GSheetEditor));
