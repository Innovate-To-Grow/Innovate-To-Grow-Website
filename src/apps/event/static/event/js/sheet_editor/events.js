/** The sheet-sync table editor: pointer, keyboard and drag input, keeping in step with the form and the preview, and startup (see core.js). */
(function (E) {
    "use strict";
    if (!E) return;

    // ---- dragging the table ----------------------------------------------------------------------------------------

    E.body.addEventListener("pointerdown", function (event) {
        var grip = event.target.closest("[data-grip]");
        if (!grip || event.button !== 0) return;
        event.preventDefault();
        grip.setPointerCapture(event.pointerId);
        E.drag = { active: true, target: null, pointer: event.pointerId };
        E.body.classList.add("is-dragging");
    });

    E.body.addEventListener("pointermove", function (event) {
        if (!E.drag || !E.drag.active || event.pointerId !== E.drag.pointer) return;
        E.autoScroll(event.clientX, event.clientY);
        var cell = E.cellAt(event.clientX, event.clientY);
        E.drag.target = cell ? E.dropTarget(cell) : null;
        E.paintDrop();
    });

    E.endDrag = function (commit) {
        if (!E.drag) return;
        var target = E.drag.target;
        E.drag = null;
        E.body.classList.remove("is-dragging");
        if (commit && target && E.canvas.managed) E.requestMove(target.row, target.column);
        else if (commit && target) E.place(target.row, target.column);
        else E.render();
    };

    E.body.addEventListener("pointerup", function (event) {
        if (E.drag && event.pointerId === E.drag.pointer) E.endDrag(true);
    });
    E.body.addEventListener("pointercancel", function () {
        E.endDrag(false);
    });
    document.addEventListener("keydown", function (event) {
        if (E.drag && event.key === "Escape") E.endDrag(false);
    });

    E.body.addEventListener("keydown", function (event) {
        var grip = event.target.closest("[data-grip]");
        if (grip) {
            var moves = { ArrowUp: [-1, 0], ArrowDown: [1, 0], ArrowLeft: [0, -1], ArrowRight: [0, 1] };
            var move = moves[event.key];
            if (!move) return;
            event.preventDefault();
            var state = E.model();
            E.reveal = true;
            if (state.managed) return E.requestMove(state.headerRow + move[0], E.canvas.table.first_column + move[1]);
            E.place(Math.max(1, state.headerRow + move[0]), Math.max(1, state.start + move[1]));
            return;
        }
        var input = event.target.closest("[data-rename-input]");
        if (input && (event.key === "Enter" || event.key === "Escape")) {
            event.preventDefault();
            var key = input.dataset.renameInput;
            E.renaming = null;
            if (event.key === "Enter" && input.value.trim()) E.rename(key, input.value.trim());
            else E.render();
        }
    });

    E.body.addEventListener("focusout", function (event) {
        var input = event.target.closest && event.target.closest("[data-rename-input]");
        if (!input || E.renaming !== input.dataset.renameInput) return;
        E.renaming = null;
        if (input.value.trim()) E.rename(input.dataset.renameInput, input.value.trim());
        else E.render();
    });

    // ---- reordering, renaming, leaving out ---------------------------------------------------------------------------

    E.body.addEventListener("dragstart", function (event) {
        var box = event.target.closest && event.target.closest("[data-chip]");
        if (!box || E.drag) return event.preventDefault();
        event.dataTransfer.setData("text/plain", box.dataset.chip);
        event.dataTransfer.effectAllowed = "move";
        box.classList.add("is-lifted");
    });
    E.body.addEventListener("dragover", function (event) {
        var cell = event.target.closest && event.target.closest("td.is-head");
        if (!cell) return;
        event.preventDefault();
        E.body.querySelectorAll(".is-dropping").forEach(function (other) {
            other.classList.remove("is-dropping");
        });
        cell.classList.add("is-dropping");
    });
    E.body.addEventListener("drop", function (event) {
        var cell = event.target.closest && event.target.closest("td.is-head");
        var target = cell && cell.querySelector("[data-chip]");
        if (!target) return;
        event.preventDefault();
        E.reorder(event.dataTransfer.getData("text/plain"), target.dataset.chip);
    });
    E.body.addEventListener("dragend", function () {
        E.body.querySelectorAll(".is-dropping, .is-lifted").forEach(function (node) {
            node.classList.remove("is-dropping", "is-lifted");
        });
    });

    E.body.addEventListener("dblclick", function (event) {
        var name = event.target.closest("[data-rename]");
        if (!name) return;
        E.renaming = name.dataset.rename;
        E.render();
    });

    E.body.addEventListener("click", function (event) {
        var target = event.target.closest("[data-exclude],[data-include],[data-automatic],[data-load]");
        if (!target) return;
        if (target.hasAttribute("data-load")) {
            target.disabled = true;
            target.textContent = "Reading the worksheet…";
            window.I2GSheetSyncPreview.load();
        } else if (target.hasAttribute("data-automatic")) {
            E.automatic();
        } else if (target.dataset.exclude) {
            E.toggle(target.dataset.exclude, false);
        } else {
            E.toggle(target.dataset.include, true);
        }
    });

    // ---- keeping in step with the form and the preview -------------------------------------------------------------

    var FORM_FIELDS = /^(header_row|sync_mode|interval_minutes|spreadsheet|field_\d+_(enabled|label|column))$/;
    E.formChanged = function (event) {
        var name = event.target && event.target.name;
        if (!name || !FORM_FIELDS.test(name)) return;
        // A column typed in the field list replaces the order dragged here.
        if (/_column$/.test(name) && event.isTrusted) E.order = null;
        E.render();
    };
    E.form.addEventListener("change", E.formChanged);
    E.form.addEventListener("input", function (event) {
        if (event.target && /_label$/.test(event.target.name || "")) E.formChanged(event);
    });
    document.addEventListener("sheet-sync:preview", function () {
        var fresh = E.readCanvas();
        if (fresh) {
            E.reveal = !E.canvas || E.canvas.title !== fresh.title;
            E.canvas = fresh;
        }
        E.loadFailed = !fresh && !E.canvas; // the first read failed: offer Load the worksheet again
        E.render();
    });

    E.canvas = E.readCanvas();
    E.render();
}(window.I2GSheetEditor));
