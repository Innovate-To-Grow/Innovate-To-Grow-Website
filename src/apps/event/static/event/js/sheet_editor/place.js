/** The sheet-sync table editor: what each edit does to the settings form, and where a dragged table would land (see core.js). */
(function (E) {
    "use strict";
    if (!E) return;

    E.readCanvas = function () {
        var script = document.getElementById("sheet-sync-canvas");
        if (!script) return null;
        try {
            return JSON.parse(script.textContent);
        } catch (error) {
            return null;
        }
    }

    E.cellText = function (row, column) {
        var values = E.canvas.rows[row - 1];
        return values && column <= values.length ? String(values[column - 1]) : "";
    }

    // Place the table with its top-left corner at (row, column): consecutive columns in the table's order.
    E.place = function (row, column, included) {
        if (E.readonly || E.canvas.managed) return;
        var current = included || E.model().included;
        E.order = current.map(function (field) {
            return field.key;
        });
        E.setValue(E.headerInput(), Math.max(1, Math.min(1000, row)));
        E.canvas.fields.forEach(function (field) {
            var at = E.order.indexOf(field.key);
            E.setValue(E.inputFor(field.key, "column"), at === -1 ? "" : E.letter(Math.max(1, column) + at));
        });
        E.render();
    };

    E.automatic = function () {
        E.order = null;
        E.canvas.fields.forEach(function (field) {
            E.setValue(E.inputFor(field.key, "column"), "");
        });
        E.render();
    };

    E.toggle = function (key, on) {
        var state = E.model();
        E.setValue(E.inputFor(key, "enabled"), on);
        if (E.canvas.managed) return E.render();
        if (state.explicit) {
            var included = E.model().included;
            if (on && E.order && E.order.indexOf(key) === -1) E.order.push(key);
            return E.place(state.headerRow, state.start, E.order ? E.sortBy(included, E.order) : included);
        }
        E.setValue(E.inputFor(key, "column"), "");
        E.render();
    };

    E.sortBy = function (fields, keys) {
        return fields.slice().sort(function (a, b) {
            return keys.indexOf(a.key) - keys.indexOf(b.key);
        });
    };

    E.reorder = function (fromKey, toKey) {
        if (E.canvas.managed) return E.requestReorder(fromKey, toKey);
        var state = E.model();
        var keys = state.included.map(function (field) {
            return field.key;
        });
        var from = keys.indexOf(fromKey);
        var to = keys.indexOf(toKey);
        if (from === -1 || to === -1 || from === to) return;
        keys.splice(to, 0, keys.splice(from, 1)[0]);
        E.place(state.headerRow, state.start, E.sortBy(state.included, keys));
    };

    E.rename = function (key, label) {
        E.setValue(E.inputFor(key, "label"), label, "input");
        E.render();
    };

    E.appendText = function (state) {
        var waiting = E.canvas.added > 1
            ? E.canvas.added + " registrations not in the sheet yet go to rows " + state.nextRow + "–" + (state.nextRow + E.canvas.added - 1) + ". "
            : E.canvas.added === 1 ? "1 registration not in the sheet yet goes to row " + state.nextRow + ". " : "";
        var where = waiting + "After that, new registrations are added to the next empty row";
        var mode = E.syncMode();
        if (mode === "automatic") return where + " automatically, about 15 seconds after each change.";
        if (mode === "interval") {
            var interval = E.form.elements.namedItem("interval_minutes");
            var minutes = interval ? interval.value : "5";
            return where + " in a batch every " + minutes + " minute" + (minutes === "1" ? "" : "s") + ".";
        }
        return where + " when you choose Sync now.";
    };

    E.rowsToDraw = function (state) {
        var rows = {};
        var add = function (row) {
            if (row >= 1) rows[row] = true;
        };
        for (var row = 1; row <= E.canvas.rows.length; row++) add(row);
        add(state.headerRow);
        var ghosts = Math.max(1, Math.min(E.GHOST_ROWS, E.canvas.added || 1));
        for (row = state.nextRow; row < state.nextRow + ghosts; row++) add(row);
        if (!E.canvas.more_rows) {
            var last = Math.max(state.nextRow + ghosts - 1, E.canvas.rows.length, state.headerRow) + E.EXTRA_ROWS;
            for (row = 1; row <= last; row++) add(row);
        }
        return {
            list: Object.keys(rows).map(Number).sort(function (a, b) {
                return a - b;
            }),
            ghosts: ghosts,
        };
    };

    E.cellAt = function (x, y) {
        var target = document.elementFromPoint(x, y);
        var cell = target && target.closest ? target.closest("td[data-r][data-c]") : null;
        return cell && E.body.contains(cell) ? cell : null;
    };

    E.dropTarget = function (cell) {
        if (E.canvas.managed) return E.moveTarget(cell);
        var state = E.model();
        var row = parseInt(cell.dataset.r, 10);
        var column = parseInt(cell.dataset.c, 10);
        var width = state.included.length;
        var nextRow = Math.max(row, state.total) + 1;
        var bad = false;
        for (var c = column; c < column + width && !bad; c++) {
            for (var r = row + 1; r < nextRow && r <= E.canvas.rows.length; r++) {
                if (E.cellText(r, c).trim()) {
                    bad = true;
                    break;
                }
            }
        }
        return { row: row, column: column, width: width, bad: bad };
    };

    E.paintDrop = function () {
        E.body.querySelectorAll(".is-drop, .is-drop-bad").forEach(function (cell) {
            cell.classList.remove("is-drop", "is-drop-bad");
        });
        if (!E.drag || !E.drag.target) return;
        var t = E.drag.target;
        for (var c = t.column; c < t.column + t.width; c++) {
            var cell = E.body.querySelector('td[data-r="' + t.row + '"][data-c="' + c + '"]');
            if (cell) cell.classList.add(t.bad ? "is-drop-bad" : "is-drop");
        }
    };

    E.autoScroll = function (x, y) {
        var scroll = E.body.querySelector(".sheet-editor-scroll");
        if (!scroll) return;
        var box = scroll.getBoundingClientRect();
        var edge = 40;
        if (x > box.right - edge) scroll.scrollLeft += 20;
        else if (x < box.left + edge) scroll.scrollLeft -= 20;
        if (y > box.bottom - edge) scroll.scrollTop += 20;
        else if (y < box.top + edge) scroll.scrollTop -= 20;
    };
}(window.I2GSheetEditor));
