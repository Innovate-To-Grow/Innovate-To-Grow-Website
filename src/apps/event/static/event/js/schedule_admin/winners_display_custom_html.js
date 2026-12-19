/**
 * The Custom HTML card of the Winners display page (_winners_custom_html.html): Add HTML block (a copy of the page's
 * <template> row, its HTML the example), Remove, Move up / Move down and Insert example. Blocks are numbered in page
 * order: every field is named custom_html-<n>-<field> from 0, the order the server stores. A change that fires no
 * "input" event of its own (adding, removing, moving) tells the preview with the form's "i2g-winners-display-edit".
 */
(function () {
    "use strict";

    var EDIT_EVENT = "i2g-winners-display-edit";
    var NUMBERED = /custom_html-[^-\s]+-/g; // custom_html-__index__- in the <template>, custom_html-<n>- on the page
    var ATTRIBUTES = ["name", "id", "for", "data-field-errors"];

    var form = document.getElementById("winners-display-form");
    var card = form && form.querySelector("[data-custom-html]");
    var list = card && card.querySelector("[data-custom-html-list]");
    if (!list) return;
    var template = card.querySelector("[data-custom-html-template]");
    var prototypeRow = template && template.content.querySelector("[data-custom-html-row]");
    var exampleField = prototypeRow && prototypeRow.querySelector("textarea");
    var example = exampleField ? exampleField.defaultValue : "";
    var addButton = card.querySelector("[data-custom-html-add]");
    var emptyNote = card.querySelector("[data-custom-html-empty]");
    var limitNote = card.querySelector("[data-custom-html-limit]");
    var max = parseInt(card.dataset.maxBlocks, 10) || 10;
    var editable = !card.closest("fieldset[disabled]");

    function rows() {
        return Array.prototype.filter.call(list.children, function (child) {
            return child.hasAttribute("data-custom-html-row");
        });
    }

    function button(row, selector) {
        return row.querySelector("[data-custom-html-" + selector + "]");
    }

    function isStarter(text) {
        return !text.trim() || text.trim() === example.trim();
    }

    /** Numbers the blocks in page order: titles, field names and ids, button names and which moves are possible. */
    function refresh() {
        var all = rows();
        all.forEach(function (row, index) {
            var number = String(index + 1);
            row.querySelector("[data-custom-html-number]").textContent = number;
            row.querySelectorAll("[name], [id], [for], [data-field-errors]").forEach(function (node) {
                ATTRIBUTES.forEach(function (attribute) {
                    var value = node.getAttribute(attribute);
                    if (value) node.setAttribute(attribute, value.replace(NUMBERED, "custom_html-" + index + "-"));
                });
            });
            button(row, "move=up").disabled = index === 0;
            button(row, "move=down").disabled = index === all.length - 1;
            button(row, "move=up").setAttribute("aria-label", "Move block " + number + " up");
            button(row, "move=down").setAttribute("aria-label", "Move block " + number + " down");
            button(row, "remove").setAttribute("aria-label", "Remove block " + number);
            button(row, "example").setAttribute("aria-label", "Insert the example into block " + number);
        });
        if (emptyNote) emptyNote.hidden = all.length > 0;
        if (addButton) addButton.disabled = all.length >= max;
        if (limitNote) limitNote.hidden = all.length < max;
    }

    function changed() {
        refresh();
        form.dispatchEvent(new CustomEvent(EDIT_EVENT));
    }

    function showTools(row) {
        row.querySelectorAll("[data-custom-html-tools]").forEach(function (tools) {
            tools.hidden = false;
        });
    }

    function newId() {
        var crypto = window.crypto;
        if (crypto && typeof crypto.randomUUID === "function") return crypto.randomUUID();
        return "html-" + Date.now().toString(36) + Math.random().toString(36).slice(2, 10);
    }

    function add() {
        if (!prototypeRow || rows().length >= max) return;
        var row = document.importNode(prototypeRow, true);
        list.appendChild(row);
        row.querySelector("input[type=hidden]").value = newId();
        showTools(row);
        changed();
        row.querySelector("textarea").focus();
    }

    function remove(row) {
        if (!isStarter(row.querySelector("textarea").value) && !window.confirm("Remove this block and its HTML?")) return;
        var neighbour = row.nextElementSibling || row.previousElementSibling;
        row.remove();
        changed();
        var next = neighbour ? button(neighbour, "remove") : addButton;
        if (next) next.focus();
    }

    function move(row, direction) {
        var sibling = direction === "up" ? row.previousElementSibling : row.nextElementSibling;
        if (!sibling) return;
        list.insertBefore(row, direction === "up" ? sibling : sibling.nextElementSibling);
        changed();
        var same = button(row, "move=" + direction);
        (same.disabled ? button(row, "move=" + (direction === "up" ? "down" : "up")) : same).focus();
    }

    function insertExample(row) {
        var field = row.querySelector("textarea");
        if (!isStarter(field.value) && !window.confirm("Replace this block's HTML with the example?")) return;
        field.value = example;
        field.dispatchEvent(new Event("input", { bubbles: true }));
        field.focus();
    }

    list.addEventListener("click", function (event) {
        var target = event.target.closest("button");
        var row = target && target.closest("[data-custom-html-row]");
        if (!row || !editable) return;
        if (target.hasAttribute("data-custom-html-remove")) remove(row);
        else if (target.hasAttribute("data-custom-html-example")) insertExample(row);
        else if (target.dataset.customHtmlMove) move(row, target.dataset.customHtmlMove);
    });
    if (addButton) addButton.addEventListener("click", add);
    if (editable) {
        rows().forEach(showTools);
        if (addButton) addButton.hidden = false;
    }
    refresh();
}());
