/**
 * The sheet-sync table editor: moving a table that is already synced (see core.js).
 *
 * A synced table is moved on the worksheet itself, not through the settings form: dropping its handle opens the
 * move review (action review_move), which shows the old and new ranges and asks for a backup before anything changes
 * (services/registration_sheet_sync/move/). After the move the sync manages the table again at its new place. The
 * canvas's "table" says where the synced block is, what content beside it would stay behind, and why it cannot move
 * (only while the worksheet has conflicts); the server checks the drop again with every row of the tab, refuses one
 * that would paste over content and lists what the operator must accept.
 */
(function (E) {
    "use strict";
    if (!E) return;

    E.canMove = function () {
        return !E.readonly && !!E.canvas.table && !E.canvas.table.blocked;
    };

    // Where the block's left edge lands when the handle (on the first included field) is dropped on `column`.
    E.blockColumn = function (state, column) {
        return column - (state.start - E.canvas.table.first_column);
    };

    E.moveTarget = function (cell) {
        var state = E.model();
        var table = E.canvas.table;
        var row = parseInt(cell.dataset.r, 10);
        var column = E.blockColumn(state, parseInt(cell.dataset.c, 10));
        var width = table.last_column - table.first_column + 1;
        var inBlock = function (r, c) {
            return r >= state.headerRow && c >= table.first_column && c <= table.last_column;
        };
        var height = table.last_row - state.headerRow + 1;
        var bad = column < 1;
        // A move never pastes over content outside the table (move/plan.py), as far as the drawn rows show.
        for (var r = row; r < row + height && r <= E.canvas.rows.length && !bad; r++) {
            for (var c = Math.max(1, column); c < column + width; c++) {
                if (E.cellText(r, c).trim() && !inBlock(r, c)) {
                    bad = true;
                    break;
                }
            }
        }
        return { row: row, column: Math.max(1, column), width: width, bad: bad };
    };

    E.requestMove = function (row, column) {
        var table = E.canvas.table;
        if (!E.canMove() || row < 1 || column < 1) return E.render();
        if (row === E.canvas.header_row && column === table.first_column) return E.render();
        var token = E.form.querySelector('input[name="csrfmiddlewaretoken"]');
        var post = E.el("form");
        post.method = "post";
        post.action = E.form.getAttribute("action") || window.location.pathname;
        post.hidden = true;
        [["csrfmiddlewaretoken", token ? token.value : ""], ["action", "review_move"], ["move_row", row], ["move_column", column]].forEach(function (pair) {
            var input = E.el("input");
            input.type = "hidden";
            input.name = pair[0];
            input.value = String(pair[1]);
            post.appendChild(input);
        });
        document.body.appendChild(post);
        E.moving = E.letter(column) + row;
        E.render();
        post.submit();
    };

    E.moveNote = function () {
        var table = E.canvas.table;
        if (E.moving) return ["Opening the review to move the table to " + E.moving + "…", "info"];
        if (!table) return ["This tab is already synced. Fields you turn on are added at the right.", "info"];
        if (table.blocked) return ["This tab is already synced, and the table can't be moved: " + table.blocked, "warn"];
        if (E.readonly) return ["This tab is already synced.", "info"];
        var move = "This tab is already synced. Drag ⠿ to move the table: you review the move, and a backup of the tab is made, before anything changes; the sync then manages the table again at its new place.";
        if (table.beside) return [move + " " + table.beside + " You accept this in the review.", "warn"];
        return [move + " Fields you turn on are added at the right.", "info"];
    };
}(window.I2GSheetEditor));
