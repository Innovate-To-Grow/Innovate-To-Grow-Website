(function () {
    'use strict';
    /**
     * The "Add an item" palette (window.ITGDynamicFormBuilder.palette): one button per field type, grouped by the
     * type's category. A new item goes right after the selected card (the last card that had focus), or at the end.
     */
    var NS = (window.ITGDynamicFormBuilder = window.ITGDynamicFormBuilder || {});
    var CATEGORY_ORDER = ['text', 'choice', 'temporal', 'other', 'layout'];
    var CATEGORY_LABELS = {
        text: 'Text and identity',
        choice: 'Numbers and choices',
        temporal: 'Date and time',
        other: 'Other inputs',
        layout: 'Layout',
    };

    function groups(fieldTypes) {
        var byCategory = {};
        var labels = {};
        var order = CATEGORY_ORDER.slice();
        fieldTypes.forEach(function (spec) {
            var category = spec.category || 'other';
            if (spec.category_label && !labels[category]) labels[category] = spec.category_label;
            if (order.indexOf(category) < 0) order.push(category);
            (byCategory[category] = byCategory[category] || []).push(spec);
        });
        return order.filter(function (category) { return byCategory[category]; }).map(function (category) {
            return {category: category, label: labels[category] || CATEGORY_LABELS[category] || category, types: byCategory[category]};
        });
    }

    function render(app) {
        var el = NS.util.el;
        return el('aside', {className: 'df-palette', 'aria-labelledby': 'df-palette-title', 'data-df-palette': ''}, [
            el('h3', {className: 'df-palette__title', id: 'df-palette-title', text: 'Add an item'}),
            el('p', {className: 'df-field__hint', 'data-df-insert-hint': ''}),
        ].concat(groups(app.store.fieldTypes()).map(function (group) {
            var headingId = 'df-palette-' + group.category;
            return el('div', {className: 'df-palette__group', role: 'group', 'aria-labelledby': headingId}, [
                el('p', {className: 'df-palette__heading', id: headingId, text: group.label}),
                el('div', {className: 'df-palette__buttons'}, group.types.map(function (spec) {
                    return el('button', {
                        type: 'button',
                        className: 'df-palette__button df-palette__button--' + group.category,
                        'data-df-action': 'add',
                        'data-df-type': spec.type,
                        'data-df-focus-key': 'palette|' + spec.type,
                        'aria-label': 'Add ' + (spec.label || spec.type),
                        title: spec.description || null,
                        text: spec.label || spec.type,
                    });
                })),
            ]);
        })));
    }

    /** Say where the next new item will go. */
    function refreshHint(app) {
        var hint = app.root.querySelector('[data-df-insert-hint]');
        if (!hint) return;
        var index = app.ui.activeId ? app.store.indexOf(app.ui.activeId) : -1;
        if (index < 0) {
            hint.textContent = 'New items are added at the end of the form.';
            return;
        }
        var item = app.store.items()[index];
        hint.textContent = 'New items are added after item ' + (index + 1) + ' (' + NS.card.titleOf(item, app.store.specOf(item), NS.list.layout(app)[index]) + ').';
    }

    NS.palette = {render: render, refreshHint: refreshHint, groups: groups, CATEGORY_LABELS: CATEGORY_LABELS};
})();
