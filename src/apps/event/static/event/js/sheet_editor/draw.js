/** The sheet-sync table editor: the worksheet grid with the table on it (see core.js). */
(function (E) {
    "use strict";
    if (!E) return;

    E.chip = function (field, state, first) {
        var box = E.el("div", "sheet-editor-chip");
        var movable = !E.readonly && !state.managed;
        if (first && (movable || (state.managed && E.canMove()))) {
            var grip = E.el("button", "sheet-editor-grip", "⠿");
            grip.type = "button";
            grip.dataset.grip = "";
            grip.title = state.managed
                ? "Drag to move the synced table; you review the move first. Arrow keys move it one cell."
                : "Drag to move the table. Arrow keys move it one cell.";
            grip.setAttribute("aria-label", "Move the table, now at " + E.letter(state.start) + state.headerRow);
            box.appendChild(grip);
        }
        if (E.renaming === field.key) {
            var input = E.el("input", "sheet-editor-rename");
            input.value = field.label;
            input.maxLength = 500;
            input.setAttribute("aria-label", "Column label for " + field.label);
            input.dataset.renameInput = field.key;
            box.appendChild(input);
            setTimeout(function () {
                input.focus();
                input.select();
            });
        } else {
            var name = E.el("span", "sheet-editor-chip-label", field.label);
            name.title = E.readonly ? field.label : field.label + " — double-click to rename";
            if (!E.readonly) name.dataset.rename = field.key;
            box.appendChild(name);
        }
        if (movable || (state.managed && field.locked && E.canMove())) {
            box.draggable = true;
            box.dataset.chip = field.key;
        }
        if (!field.required && !E.readonly) {
            var off = E.el("button", "sheet-editor-off", "×");
            off.type = "button";
            off.dataset.exclude = field.key;
            off.setAttribute("aria-label", "Leave out " + field.label);
            off.title = "Leave this field out";
            box.appendChild(off);
        }
        if (field.replaces) box.appendChild(E.el("small", "sheet-editor-replaces", "replaces “" + field.replaces + "”"));
        else if (field.kept) box.appendChild(E.el("small", "sheet-editor-replaces", "taken over: " + field.form_label));
        return box;
    };

    E.draw = function () {
        var state = E.model();
        var drawn = E.rowsToDraw(state);
        var lastField = Math.max.apply(null, [state.start + state.included.length - 1].concat(Object.keys(state.byColumn).map(Number)));
        var columns = Math.max(E.canvas.columns, lastField + 3);
        var firstIncluded = state.included.length ? state.included[0].key : null;
        var dropCells = E.drag && E.drag.target ? E.drag.target : null;

        var table = E.el("table", "sheet-editor-grid");
        table.setAttribute("aria-label", "Worksheet “" + E.canvas.title + "” with the registration table");
        var head = E.el("thead");
        var letters = E.el("tr");
        letters.appendChild(E.el("th", "sheet-editor-corner"));
        for (var column = 1; column <= columns; column++) {
            var th = E.el("th", "sheet-editor-letter", E.letter(column));
            if (column > E.canvas.grid.columns) th.classList.add("is-beyond");
            th.scope = "col";
            letters.appendChild(th);
        }
        head.appendChild(letters);
        table.appendChild(head);

        var tbody = E.el("tbody");
        var previous = 0;
        drawn.list.forEach(function (row) {
            if (row > previous + 1) {
                var gap = E.el("tr", "sheet-editor-gaprow");
                gap.appendChild(E.el("th", "sheet-editor-rownum", "⋮"));
                var note = E.el("td", "", previous + 1 === row - 1 ? "Row " + (previous + 1) + " not shown" : "Rows " + (previous + 1) + "–" + (row - 1) + " not shown");
                note.colSpan = columns;
                gap.appendChild(note);
                tbody.appendChild(gap);
            }
            previous = row;
            var tr = E.el("tr", row === state.headerRow ? "is-header-row" : "");
            var number = E.el("th", "sheet-editor-rownum", String(row));
            number.scope = "row";
            tr.appendChild(number);
            var ghostIndex = row - state.nextRow;
            for (var column = 1; column <= columns; column++) {
                var field = state.byColumn[column];
                var included = field && field.enabled;
                var value = E.cellText(row, column);
                var td = E.el("td");
                td.dataset.r = row;
                td.dataset.c = column;
                if (column > E.canvas.grid.columns) td.classList.add("is-beyond");
                if (row === state.headerRow && included) {
                    td.classList.add("is-head");
                    if (field.locked) td.classList.add("is-locked");
                    td.appendChild(E.chip(field, state, field.key === firstIncluded));
                } else if (row === state.headerRow && field && field.locked) {
                    td.classList.add("is-paused");
                    td.appendChild(E.el("span", "", field.label));
                    td.appendChild(E.el("small", "", "turned off"));
                } else if (included && row > state.headerRow && row < state.nextRow) {
                    td.classList.add(state.managed ? "is-synced" : value.trim() ? "is-clash" : "is-body");
                    td.textContent = value;
                } else if (included && ghostIndex >= 0 && ghostIndex < drawn.ghosts) {
                    td.classList.add("is-new");
                    if (field.key === firstIncluded) td.textContent = "New registration " + (ghostIndex + 1);
                } else {
                    if (row === state.headerRow) td.classList.add("is-headrow");
                    if (row < state.headerRow) td.classList.add("is-above");
                    td.textContent = value;
                }
                if (value) td.title = value;
                if (dropCells && row === dropCells.row && column >= dropCells.column && column < dropCells.column + dropCells.width) {
                    td.classList.add(dropCells.bad ? "is-drop-bad" : "is-drop");
                }
                tr.appendChild(td);
            }
            tbody.appendChild(tr);
            if (ghostIndex === drawn.ghosts - 1 && state.included.length) tbody.appendChild(E.appendRow(state, columns));
        });
        table.appendChild(tbody);
        return table;
    };

    E.appendRow = function (state, columns) {
        var tr = E.el("tr", "sheet-editor-append");
        tr.appendChild(E.el("th", "sheet-editor-rownum", "↓"));
        var cols = state.included.map(function (field) {
            return field.column;
        }).filter(Boolean);
        var first = cols.length ? Math.min.apply(null, cols) : 1;
        var last = cols.length ? Math.max.apply(null, cols) : 1;
        if (first > 1) {
            var before = E.el("td");
            before.colSpan = first - 1;
            tr.appendChild(before);
        }
        var zone = E.el("td", "sheet-editor-append-zone", E.appendText(state));
        zone.colSpan = last - first + 1;
        tr.appendChild(zone);
        if (last < columns) {
            var after = E.el("td");
            after.colSpan = columns - last;
            tr.appendChild(after);
        }
        return tr;
    };
}(window.I2GSheetEditor));
